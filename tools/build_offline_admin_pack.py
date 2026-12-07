#!/usr/bin/env python3
"""Build the bundled offline administrative pack.

The pack is the *data* half of SIRAJ's offline GIS: one deterministic
GeoJSON file, shipped inside the app, that carries the country polygons and
the first-level administrative divisions for every country SIRAJ has a
hierarchy configuration for. Nothing is downloaded at runtime — this script
is run by a maintainer (or by CI) and its output is committed.

Inputs (both public, both attributed in the manifest):

* ``natural-earth:10m`` admin-0 countries — public domain.
  Used for level 0 (country).
* ``osm-country-levels`` (hyperknot/country-levels-export) iso2 medium —
  OpenStreetMap, © OpenStreetMap contributors, ODbL 1.0.
  Used for level 1 (the ISO 3166-2 subdivision, which SIRAJ seeds as the
  ``Governorate`` DocType for every country, whatever its local name).

Output (deterministic: same inputs → byte-identical files):

    siraj_research/offline_data/admin_pack_v1/pack.geojson.gz
    siraj_research/offline_data/admin_pack_v1/manifest.json

Usage::

    python tools/build_offline_admin_pack.py \\
        --country-source /path/to/ne_10m_admin_0_countries.geojson \\
        --adm1-dir /path/to/country-levels-export/geojson/medium/iso2 \\
        --out siraj_research/offline_data/admin_pack_v1

The list of countries and the expected P-codes come from the app itself
(``country_admin_config`` + ``setup/reference_data/governorates.json``), so
the pack can never drift from what the site seeds.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import math
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from siraj_research.country_admin_config import COUNTRY_ADMIN_CONFIG

DEFAULT_COUNTRIES = ("IL", "PS", "EG", "IQ", "LB", "NL")

#: A field labelled ``name_ar`` must contain Arabic, or nothing. OSM often has
#: no ``name:ar`` for a subdivision, and the old fallback chain filled the gap
#: with ``localname`` — which put Hebrew in the Arabic field of every Israeli
#: district that lacked a translation (``IL-TA``), and Dutch in Dutch ones
#: (``NL-BQ3``). The UI already falls back to ``name_en`` when ``name_ar`` is
#: empty, so empty is both correct and displayable.
ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")
PACK_VERSION = 1
PACK_ID = f"siraj-offline-admin-{PACK_VERSION}"

#: Degrees of latitude/longitude. 1e-5 ≈ 1.1 m at the equator; enough to keep
#: the pack small without moving a boundary on screen.
COORD_PRECISION = 5
#: Douglas-Peucker tolerance in degrees. The OSM "medium" export is already
#: generalised; this only removes vertices that add nothing at display scale.
SIMPLIFY_DEG = 0.0001

SOURCES = {
    "natural-earth:10m": {
        "name": "Natural Earth 1:10m Admin 0 - Countries",
        "url": "https://www.naturalearthdata.com/downloads/10m-cultural-vectors/",
        "license": "Public domain (CC0 1.0)",
        "attribution": "Made with Natural Earth. Free vector and raster map data @ naturalearthdata.com.",
    },
    "osm-country-levels:medium": {
        "name": "OSM administrative boundaries (country-levels-export, iso2 medium)",
        "url": "https://github.com/hyperknot/country-levels-export",
        "license": "ODbL 1.0",
        "attribution": "© OpenStreetMap contributors, ODbL 1.0 — https://www.openstreetmap.org/copyright",
    },
}


#: Sources used to *replace* a country's level-1 units when the OSM export is
#: incomplete for it. The whole set for that country comes from one source, so
#: its internal borders are consistent (mixing sources produces slivers where
#: two generalisations disagree).
SUPPLEMENT_SOURCES = {
    "geoboundaries:gbOpen-ADM2": {
        "name": "geoBoundaries gbOpen ADM2 (OCHA COD-derived governorates)",
        "url": "https://www.geoboundaries.org/",
        "license": "CC-BY-4.0",
        "attribution": "Administrative boundaries: geoBoundaries gbOpen (CC-BY-4.0) — "
                       "https://www.geoboundaries.org/",
    },
}


def _normalise_pcode(raw, country):
    """``PS-GZA*``/``PS_RBH*``/``PSJEN`` → ``PS-GZA``/``PS-RBH``/``PS-JEN``."""
    text = re.sub(r"[^A-Za-z0-9]", "", (raw or "").upper())
    if not text.startswith(country):
        return None
    rest = text[len(country):]
    return f"{country}-{rest}" if rest else None


def _load_reference_units(countries):
    """Return {country: [(pcode, name_en), …]} for every seeded level-1 unit."""
    path = ROOT / "siraj_research" / "setup" / "reference_data" / "governorates.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    units = {code: [] for code in countries}
    for row in rows:
        country = row.get("country")
        if country in units and row.get("code"):
            units[country].append((row["code"], row.get("label_en") or row["code"]))
    for code in units:
        units[code].sort()
    return units


def _load_country_labels():
    path = ROOT / "siraj_research" / "setup" / "reference_data" / "countries.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    return {row["code"]: row for row in rows if row.get("code")}


def _dedupe_ring(points):
    """Round, drop consecutive duplicates, and close the ring."""
    out = []
    for point in points:
        pair = [round(float(point[0]), COORD_PRECISION), round(float(point[1]), COORD_PRECISION)]
        if out and out[-1] == pair:
            continue
        out.append(pair)
    if out and out[0] != out[-1]:
        out.append(list(out[0]))
    return out


def _polygons(geom):
    """Every Polygon inside ``geom``, however deeply it is nested.

    ``make_valid`` turns a self-intersecting area into a GeometryCollection
    that may hold a MultiPolygon, so a one-level walk would silently drop the
    whole feature.
    """
    if geom.is_empty:
        return []
    if geom.geom_type == "Polygon":
        return [geom]
    if geom.geom_type == "MultiPolygon":
        return list(geom.geoms)
    out = []
    for part in getattr(geom, "geoms", []):
        out.extend(_polygons(part))
    return out


def _clean_geometry(geom, simplify=SIMPLIFY_DEG):
    """Return ``[[ring, …], …]`` (MultiPolygon coordinates) or None.

    Everything that cannot be drawn as an area is dropped: invalid rings are
    repaired, empty or zero-area parts are removed, and coordinates are
    rounded and de-duplicated so the pack is deterministic.
    """
    try:
        from shapely.geometry import shape
        from shapely.validation import make_valid
    except Exception as exc:  # pragma: no cover - build-time only
        raise SystemExit(f"shapely is required to build the pack: {exc}")
    if not geom:
        return None
    try:
        g = shape(geom)
    except Exception:
        return None
    if not g.is_valid:
        g = make_valid(g)
    if g.is_empty:
        return None
    parts = [part for part in _polygons(g) if not part.is_empty and part.area > 0]
    if not parts:
        return None
    if simplify:
        simplified = []
        for part in parts:
            reduced = part.simplify(simplify, preserve_topology=True)
            if reduced.geom_type == "Polygon" and not reduced.is_empty and reduced.area > 0:
                simplified.append(reduced)
            elif reduced.geom_type == "MultiPolygon":
                simplified.extend(p for p in reduced.geoms
                                  if not p.is_empty and p.area > 0)
        parts = simplified
        if not parts:
            return None
    polygons = []
    for part in parts:
        rings = []
        for ring in [part.exterior, *part.interiors]:
            points = _dedupe_ring(list(ring.coords))
            if len(points) >= 4:
                rings.append(points)
        if rings:
            polygons.append(rings)
    return polygons or None


def _area_km2(coords):
    """Spherical excess area of the outer rings (good to a fraction of a %)."""
    radius = 6371.0088
    total = 0.0
    for poly in coords:
        ring = poly[0] if poly else []
        if len(ring) < 3:
            continue
        area = 0.0
        for i in range(len(ring) - 1):
            lon1, lat1 = math.radians(ring[i][0]), math.radians(ring[i][1])
            lon2, lat2 = math.radians(ring[i + 1][0]), math.radians(ring[i + 1][1])
            area += (lon2 - lon1) * (2 + math.sin(lat1) + math.sin(lat2))
        total += abs(area) * radius * radius / 2.0
    return round(total, 3)


def _bbox(coords):
    xs = [pt[0] for poly in coords for pt in poly[0]]
    ys = [pt[1] for poly in coords for pt in poly[0]]
    return [round(min(xs), COORD_PRECISION), round(min(ys), COORD_PRECISION),
            round(max(xs), COORD_PRECISION), round(max(ys), COORD_PRECISION)]


def _feature(level, pcode, parent, name_en, name_ar, source, source_id, coords):
    return {
        "type": "Feature",
        "properties": {
            "lvl": level,
            "pcode": pcode,
            "parent": parent,
            "name_en": name_en,
            "name_ar": name_ar,
            "src": source,
            "src_id": source_id,
            "area_km2": _area_km2(coords),
            "bbox": _bbox(coords),
        },
        "geometry": {"type": "MultiPolygon", "coordinates": coords},
    }


def build_country_features(country_source, countries, labels, notes):
    data = json.loads(Path(country_source).read_text(encoding="utf-8"))
    wanted = set(countries)
    features = []
    for feat in data.get("features", []):
        props = {str(k).upper(): v for k, v in (feat.get("properties") or {}).items()}
        iso2 = str(props.get("ISO_A2") or "").upper()
        if iso2 not in wanted:
            continue
        coords = _clean_geometry(feat.get("geometry"), simplify=0.0005)
        if not coords:
            notes.append(f"{iso2}: unusable country geometry")
            continue
        label = labels.get(iso2) or {}
        features.append(_feature(
            0, iso2, None,
            label.get("label_en") or props.get("NAME_EN") or iso2,
            label.get("label_ar") or "",
            "natural-earth:10m", props.get("NE_ID") or iso2, coords,
        ))
        wanted.discard(iso2)
    for missing in sorted(wanted):
        notes.append(f"{missing}: no country polygon in the Natural Earth source")
    return features


def build_admin1_features(adm1_dir, units, notes):
    adm1_dir = Path(adm1_dir)
    features = []
    for country, codes in units.items():
        for pcode, reference_label in codes:
            path = adm1_dir / country / f"{pcode}.geojson"
            if not path.exists():
                notes.append(f"{pcode}: no level-1 polygon in the OSM source (falls back to the "
                             "configured bounding box)")
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            coords = _clean_geometry(data.get("geometry"))
            if not coords:
                notes.append(f"{pcode}: unusable level-1 geometry")
                continue
            props = data.get("properties") or {}
            osm = props.get("osm_data") or {}
            tags = osm.get("alltags") or {}
            name_en = (props.get("name") or tags.get("name:en") or reference_label).strip()
            # Never label a Hebrew/Dutch/Latin local name as Arabic.
            name_ar = (tags.get("name:ar") or "").strip()
            if name_ar and not ARABIC.search(name_ar):
                name_ar = ""
            features.append(_feature(
                1, pcode, country, name_en, name_ar,
                "osm-country-levels:medium", props.get("osm_id") or pcode, coords,
            ))
    return features


def write_pack(out_dir, features, notes, generated, with_sources=True, extra=None):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    features.sort(key=lambda f: (f["properties"]["lvl"], f["properties"]["pcode"]))
    collection = {
        "type": "FeatureCollection",
        "name": PACK_ID,
        "crs": {"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
        "features": features,
    }
    raw = json.dumps(collection, ensure_ascii=False, separators=(",", ":"),
                     sort_keys=True).encode("utf-8")
    buffer = io.BytesIO()
    # mtime=0 → byte-identical archive on every rebuild.
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0, compresslevel=9) as gz:
        gz.write(raw)
    payload = buffer.getvalue()
    pack_path = out_dir / "pack.geojson.gz"
    pack_path.write_bytes(payload)

    by_level = {}
    for feat in features:
        by_level.setdefault(feat["properties"]["lvl"], 0)
        by_level[feat["properties"]["lvl"]] += 1
    manifest = {
        "pack": PACK_ID,
        "pack_version": PACK_VERSION,
        "generated": generated,
        "crs": "EPSG:4326",
        "file": pack_path.name,
        "bytes": len(payload),
        "uncompressed_bytes": len(raw),
        "sha256": hashlib.sha256(payload).hexdigest(),
        "feature_count": len(features),
        "counts": {f"level_{k}": v for k, v in sorted(by_level.items())},
        "countries": sorted({f["properties"]["parent"] or f["properties"]["pcode"]
                             for f in features if f["properties"]["lvl"] == 0}),
        "gaps": sorted(notes),
    }
    if with_sources:
        manifest["sources"] = SOURCES
    if extra:
        manifest.update(extra)
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def supplement(out_dir, geojson_path, country, source_key="geoboundaries:gbOpen-ADM2"):
    """Replace one country's level-1 units from an authoritative source.

    Used where the OSM export is incomplete (``PS`` has 14 of 16 governorates).
    The *whole* country is replaced rather than topped up, so every internal
    border comes from the same generalisation; a half-OSM / half-other country
    would leave slivers where the two disagree by a few hundred metres.

    Names come from the app's own reference data (``governorates.json``), so the
    pack cannot drift from the ``Governorate`` rows the site seeds, and the
    Arabic names stay Arabic.
    """
    out_dir = Path(out_dir)
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    collection = json.loads(gzip.decompress((out_dir / "pack.geojson.gz").read_bytes()).decode())
    reference = {code: (label, arabic) for code, label, arabic in _reference_rows(country)}
    if not reference:
        raise SystemExit(f"no reference units configured for {country}")

    data = json.loads(Path(geojson_path).read_text(encoding="utf-8"))
    features = [f for f in collection["features"]
                if not (f["properties"]["lvl"] == 1 and f["properties"]["parent"] == country)]
    added, skipped = [], []
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        pcode = _normalise_pcode(props.get("shapeISO") or props.get("pcode") or "",
                                 country)
        if pcode not in reference:
            skipped.append(props.get("shapeISO") or props.get("shapeName"))
            continue
        coords = _clean_geometry(feat.get("geometry"), simplify=SIMPLIFY_DEG)
        if not coords:
            skipped.append(pcode)
            continue
        name_en, name_ar = reference[pcode]
        features.append(_feature(
            1, pcode, country, name_en, name_ar,
            source_key, str(props.get("shapeID") or props.get("shapeName") or pcode),
            coords,
        ))
        added.append(pcode)

    missing = sorted(set(reference) - set(added))
    notes = [note for note in (manifest.get("gaps") or [])
             if note.split(":", 1)[0] not in added and
             not (note.startswith(f"{country}-") and note.split(":", 1)[0] in reference)]
    for code in missing:
        notes.append(f"{code}: no level-1 polygon in the supplement source "
                     f"(falls back to the configured bounding box)")
    sources = dict(SOURCES)
    sources[source_key] = SUPPLEMENT_SOURCES[source_key]
    extra = {
        "sources": sources,
        "supplements": {country: {"source": source_key,
                                  "replaced_units": sorted(added),
                                  "still_missing": missing,
                                  "skipped_in_source": sorted(str(s) for s in skipped)}},
    }
    if manifest.get("renormalized"):
        extra["renormalized"] = manifest["renormalized"]
    updated = write_pack(out_dir, features, notes,
                         manifest.get("generated") or date.today().isoformat(),
                         with_sources=True, extra=extra)
    return {"added": sorted(added), "missing": missing,
            "skipped": sorted(str(s) for s in skipped), "manifest": updated}


def _reference_rows(country):
    path = ROOT / "siraj_research" / "setup" / "reference_data" / "governorates.json"
    for row in json.loads(path.read_text(encoding="utf-8")):
        if row.get("country") == country and row.get("code"):
            name_ar = (row.get("label_ar") or "").strip()
            yield (row["code"], row.get("label_en") or row["code"],
                   name_ar if ARABIC.search(name_ar) else "")


def renormalize(out_dir):
    """Re-apply the naming rules to a pack that was built before they existed.

    No downloads, no geometry changes: only ``name_ar`` values that carry no
    Arabic script are cleared. Re-serialising through :func:`write_pack` keeps
    the archive deterministic and recomputes ``bytes``/``sha256`` so the
    manifest still describes the file it ships with.
    """
    out_dir = Path(out_dir)
    pack_path = out_dir / "pack.geojson.gz"
    manifest_path = out_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    collection = json.loads(gzip.decompress(pack_path.read_bytes()).decode("utf-8"))
    cleared = []
    for feat in collection["features"]:
        props = feat["properties"]
        name_ar = (props.get("name_ar") or "").strip()
        if name_ar and not ARABIC.search(name_ar):
            cleared.append(props["pcode"])
            props["name_ar"] = ""
    extra = {"renormalized": {"arabic_only_names_cleared": sorted(cleared),
                              "rule": "name_ar holds Arabic script or nothing"}}
    if manifest.get("renormalized"):
        previous = set(manifest["renormalized"].get("arabic_only_names_cleared") or [])
        extra["renormalized"]["arabic_only_names_cleared"] = sorted(previous | set(cleared))
    updated = write_pack(out_dir, collection["features"], list(manifest.get("gaps") or []),
                         manifest.get("generated") or date.today().isoformat(),
                         with_sources="sources" in manifest, extra=extra)
    return {"cleared": sorted(cleared), "manifest": updated}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--country-source",
                        help="ne_10m_admin_0_countries.geojson")
    parser.add_argument("--adm1-dir",
                        help="country-levels-export/geojson/medium/iso2")
    parser.add_argument("--supplement",
                        help="offline: replace one country's level-1 units from this "
                             "GeoJSON (see SUPPLEMENT_SOURCES)")
    parser.add_argument("--supplement-country", default="PS",
                        help="country whose units the supplement file covers")
    parser.add_argument("--supplement-source", default="geoboundaries:gbOpen-ADM2",
                        choices=sorted(SUPPLEMENT_SOURCES))
    parser.add_argument("--renormalize", action="store_true",
                        help="offline: re-apply the naming rules to an existing pack "
                             "(clears name_ar values that carry no Arabic script)")
    parser.add_argument("--out", default=str(ROOT / "siraj_research" / "offline_data" / "admin_pack_v1"))
    parser.add_argument("--countries", nargs="*", default=list(DEFAULT_COUNTRIES))
    parser.add_argument("--generated", default=date.today().isoformat())
    args = parser.parse_args(argv)

    if args.supplement:
        result = supplement(args.out, args.supplement, args.supplement_country,
                            args.supplement_source)
        print(json.dumps({"added": result["added"], "missing": result["missing"],
                          "skipped": result["skipped"],
                          "sha256": result["manifest"]["sha256"],
                          "feature_count": result["manifest"]["feature_count"],
                          "counts": result["manifest"]["counts"],
                          "gaps": result["manifest"]["gaps"]}, indent=2))
        return 0

    if args.renormalize:
        result = renormalize(args.out)
        print(json.dumps({"cleared": result["cleared"],
                          "sha256": result["manifest"]["sha256"],
                          "bytes": result["manifest"]["bytes"],
                          "feature_count": result["manifest"]["feature_count"]}, indent=2))
        return 0

    if not args.country_source or not args.adm1_dir:
        parser.error("--country-source and --adm1-dir are required unless --renormalize is used")

    units = _load_reference_units(set(args.countries))
    labels = _load_country_labels()
    notes = []
    features = build_country_features(args.country_source, set(args.countries), labels, notes)
    features += build_admin1_features(args.adm1_dir, units, notes)
    manifest = write_pack(args.out, features, notes, args.generated)
    print(json.dumps({k: manifest[k] for k in ("pack", "bytes", "sha256", "feature_count", "counts")},
                     indent=2))
    if manifest["gaps"]:
        print("gaps:\n  " + "\n  ".join(manifest["gaps"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
