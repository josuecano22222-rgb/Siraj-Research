#!/usr/bin/env python3
# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Generate the governorate geo fixture from Natural Earth admin-1 geometry.

This is a **build-time** tool, not run at install. It derives every
``latitude`` / ``longitude`` / ``bbox`` / antimeridian flag / provenance value
from Natural Earth admin-1 geometry (no hand-typed coordinates), applies the
scale precedence 10m > 50m > 110m, and writes:

* ``siraj_research/setup/reference_data/governorate_geo.json`` -- one entry
  per matched seed code, with ``code``, ``latitude``, ``longitude``, ``bbox``
  (W,S,E,N), ``antimeridian_crossing``, ``source_dataset``, ``source_scale``,
  ``source_feature_id`` (and ``source_kind`` = "Online").
* ``siraj_research/setup/reference_data/governorate_geo_coverage_report.json``
  -- unmatched seed codes + per-country / per-scale coverage stats. Unmatched
  codes are reported here, never placed in the fixture.

Run it from the repository root, pointing at the provisioned Natural Earth
geojson files::

    python tools/generate_governorate_geo.py \
        --ne-10m /path/to/ne_10m_admin_1_states_provinces.geojson \
        --ne-50m /path/to/ne_50m_admin_1_states_provinces.geojson

The bundled 110m tier is found automatically under the app's
``public/natural_earth/110m`` directory. The geometry helpers
(``representative_point``, ``compute_bbox``, ``is_antimeridian_crossing``,
``_ne_feature_id``) are imported from ``siraj_research.api.governorate_geo``
so the fixture and the live fill use the *exact* same derivation.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

# Make the app importable when run from the repo root.
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from shapely.geometry import shape as _shapely_shape

from siraj_research.api.governorate_geo import (
    NE_SCALE_ORDER,
    SOURCE_NATURAL_EARTH,
    _bbox_to_text,
    _ne_feature_id,
    compute_bbox,
    is_antimeridian_crossing,
    normalize_code,
    representative_point,
)

REFERENCE_DATA = REPO_ROOT / "siraj_research" / "setup" / "reference_data"
SEED_PATH = REFERENCE_DATA / "governorates.json"
FIXTURE_PATH = REFERENCE_DATA / "governorate_geo.json"
COVERAGE_PATH = REFERENCE_DATA / "governorate_geo_coverage_report.json"
BUNDLED_110M = (
    REPO_ROOT
    / "siraj_research"
    / "public"
    / "natural_earth"
    / "110m"
    / "ne_110m_admin_1_states_provinces.geojson"
)

SCALE_FILENAME = {
    "10m": "ne_10m_admin_1_states_provinces.geojson",
    "50m": "ne_50m_admin_1_states_provinces.geojson",
    "110m": "ne_110m_admin_1_states_provinces.geojson",
}


def _load_features(path):
    """Load a NE geojson and return ``{normalized_code: feature_dict}``."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    by_code = {}
    for feat in data.get("features", []):
        props = feat.get("properties", {})
        code = normalize_code(props.get("iso_3166_2"))
        if code is None or code in by_code:
            continue
        geom = _shapely_shape(feat.get("geometry"))
        if geom is None or geom.is_empty:
            continue
        by_code[code] = {
            "geometry": geom,
            "iso_a2": props.get("iso_a2"),
            "ADM0_A3": props.get("ADM0_A3"),
            "raw": props.get("iso_3166_2"),
            "props": props,
        }
    return by_code


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ne-10m", type=Path, help="10m admin-1 states_provinces geojson")
    parser.add_argument("--ne-50m", type=Path, help="50m admin-1 states_provinces geojson")
    parser.add_argument("--ne-110m", type=Path, default=BUNDLED_110M,
                        help="110m admin-1 states_provinces geojson (default: bundled)")
    parser.add_argument("--out-dir", type=Path, default=REFERENCE_DATA,
                        help="output directory for fixture + coverage report")
    args = parser.parse_args(argv)

    paths = {"110m": args.ne_110m}
    if args.ne_10m:
        paths["10m"] = args.ne_10m
    if args.ne_50m:
        paths["50m"] = args.ne_50m
    if not paths.get("10m") and not paths.get("50m"):
        parser.error("provide at least one of --ne-10m / --ne-50m")

    # Load seed codes (the universe we fill).
    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    seed_codes = {normalize_code(g["code"]) for g in seed}
    seed_iso = {}
    for g in seed:
        code = normalize_code(g["code"])
        iso = code.split("-", 1)[0] if code and "-" in code else (code[:2] if code else "")
        seed_iso[code] = iso.upper()

    # Load each scale's features; keep the finest scale per code.
    by_scale = {}
    for scale in NE_SCALE_ORDER:  # 10m, 50m, 110m
        if scale not in paths:
            continue
        path = paths[scale]
        if not Path(path).is_file():
            print(f"WARNING: {scale} file not found: {path} (skipped)", file=sys.stderr)
            continue
        by_scale[scale] = _load_features(path)
        print(f"  loaded {scale}: {len(by_scale[scale])} unique codes")

    # Precedence 10m > 50m > 110m: finest scale wins.
    chosen = {}
    source_scale_of = {}
    for scale in NE_SCALE_ORDER:  # 10m first, coarser later never overrides
        if scale not in by_scale:
            continue
        for code, feat in by_scale[scale].items():
            if code in seed_codes and code not in chosen:
                chosen[code] = feat
                source_scale_of[code] = scale

    # Derive geometry values for each matched code.
    entries = []
    antimeridian_count = 0
    invalid_geometry = 0
    for code in sorted(chosen):
        feat = chosen[code]
        scale = source_scale_of[code]
        geom = feat["geometry"]
        try:
            lat, lon = representative_point(geom)
            bbox = compute_bbox(geom)
        except (ValueError, RuntimeError):
            # Invalid geometry: skip (never silently repaired); reported in the
            # coverage report, not placed in the fixture.
            invalid_geometry += 1
            continue
        antimeridian = is_antimeridian_crossing(geom)
        if antimeridian:
            antimeridian_count += 1
        props = feat["props"]
        entries.append({
            "code": code,
            "latitude": round(float(lat), 6),
            "longitude": round(float(lon), 6),
            "bbox": _bbox_to_text(bbox),
            "antimeridian_crossing": 1 if antimeridian else 0,
            "source_kind": SOURCE_NATURAL_EARTH,
            "source_dataset": f"Natural Earth {scale} admin_1_states_provinces",
            "source_scale": scale,
            "source_feature_id": _ne_feature_id(props, code, scale),
        })

    # Coverage report: unmatched codes + per-country / per-scale stats.
    # `matched` means the code actually appears in the fixture (valid geometry).
    matched_codes = {e["code"] for e in entries}
    unmatched = sorted(c for c in seed_codes if c not in matched_codes)

    per_country = defaultdict(lambda: {"total": 0, "matched": 0, "unmatched": 0})
    for code in seed_codes:
        iso = seed_iso.get(code, "??")
        pc = per_country[iso]
        pc["total"] += 1
        if code in matched_codes:
            pc["matched"] += 1
        else:
            pc["unmatched"] += 1

    by_scale_counts = defaultdict(int)
    for e in entries:
        by_scale_counts[e["source_scale"]] += 1

    coverage = {
        "seed_total": len(seed_codes),
        "matched": len(entries),
        "unmatched": len(unmatched),
        "invalid_geometry": invalid_geometry,
        "antimeridian_count": antimeridian_count,
        "by_scale": {s: by_scale_counts.get(s, 0) for s in NE_SCALE_ORDER},
        "source_dataset": "Natural Earth admin-1 (10m/50m/110m, precedence finest-first)",
        "license": "public domain (Natural Earth)",
        "unmatched_codes": unmatched,
        "per_country": dict(sorted(per_country.items())),
    }

    args.out_dir.mkdir(parents=True, exist_ok=True)
    FIXTURE_PATH_OUT = args.out_dir / FIXTURE_PATH.name
    COVERAGE_PATH_OUT = args.out_dir / COVERAGE_PATH.name
    FIXTURE_PATH_OUT.write_text(
        json.dumps(entries, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    COVERAGE_PATH_OUT.write_text(
        json.dumps(coverage, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")

    print(f"\nGovernorate geo fixture: {len(entries)} entries -> {FIXTURE_PATH_OUT}")
    print(f"Coverage report: matched={len(entries)} unmatched={len(unmatched)} "
          f"invalid_geometry={invalid_geometry} -> {COVERAGE_PATH_OUT}")
    print(f"by_scale: {dict(by_scale_counts)}  antimeridian: {antimeridian_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
