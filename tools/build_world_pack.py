#!/usr/bin/env python3
"""Build the bundled **world** pack: every country and every first-level unit.

The detailed pack (``admin_pack_v1``) covers the six configured countries with
fine geometry. This pack answers the other question — *where in the world is
this click?* — for the whole planet, offline, out of one deterministic file.

Sources (both public domain, both attributed in the manifest):

* ``ne_10m_admin_0_countries`` — 258 country polygons.
* ``ne_10m_admin_1_states_provinces`` — 4 596 first-level units across 251
  countries, each carrying an ``iso_3166_2`` code and, for 4 589 of them, an
  Arabic name.

Why one file and not 4 596 downloads: the Natural Earth vector repo ships both
layers as single blobs ``api.github.com`` can serve in seconds.

Sizing (measured, this machine): level 0 at 0.005° ≈ 1.8 MB gzipped, level 1 at
0.003° ≈ 4.4 MB. The artifact is deliberately *coarse* — it identifies a click,
it does not render a city — and it never reaches the browser, which keeps
fetching the small detail package for the active dataset.

Usage::

    python tools/build_world_pack.py \\
        --adm0 ne_10m_admin_0_countries.geojson \\
        --adm1 ne_10m_admin_1_states_provinces.geojson
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import re
import sys
import unicodedata
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: Reuse the detailed pack's geometry cleaning, rounding and feature shape so
#: both artifacts are byte-deterministic in exactly the same way.
_spec = importlib.util.spec_from_file_location(
    "_pack_builder", ROOT / "tools" / "build_offline_admin_pack.py")
_builder = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_builder)

PACK_VERSION = 1
PACK_ID = f"siraj-offline-world-{PACK_VERSION}"

#: Coarser than the detail pack on purpose: this layer identifies, it does not
#: draw. 0.005° ≈ 550 m, 0.003° ≈ 330 m.
SIMPLIFY_LEVEL0 = 0.005
SIMPLIFY_LEVEL1 = 0.003
COORD_PRECISION = 4

ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")

SOURCES = {
    "natural-earth:10m": {
        "name": "Natural Earth 1:10m Admin 0 – Countries",
        "url": "https://www.naturalearthdata.com/downloads/10m-cultural-vectors/",
        "license": "Public domain (CC0 1.0)",
        "attribution": "Made with Natural Earth. Free vector and raster map data @ naturalearthdata.com.",
    },
    "natural-earth:10m:admin1": {
        "name": "Natural Earth 1:10m Admin 1 – States, Provinces",
        "url": "https://www.naturalearthdata.com/downloads/10m-cultural-vectors/",
        "license": "Public domain (CC0 1.0)",
        "attribution": "Made with Natural Earth. Free vector and raster map data @ naturalearthdata.com.",
    },
}


def _iso2(props: dict) -> str | None:
    for key in ("ISO_A2", "ISO_A2_EH"):
        code = str(props.get(key) or "").strip().upper()
        if len(code) == 2 and code.isalpha() and code != "-9":
            return code
    return None


#: Natural Earth carries a few malformed codes (``AE-X01~``, trailing tildes,
#: four-character suffixes). A P-code is a durable key, so anything that is not
#: a clean ISO 3166-2 shape is rejected here rather than stored broken.
CODE = re.compile(r"^[A-Z]{2}-[A-Z0-9]{1,3}$")


#: Units the source files under a code that ISO 3166-2 gives to another unit.
#: Records are linked to a ``Governorate`` by code, so a stale code puts a point
#: in the wrong province. Keyed by the source's code and one of its names.
RECODED = {
    ("AF-PAR", "Panjshir"): "AF-PAN",
    ("AF-PIA", "Paktika"): "AF-PKA",
    ("AF-PKA", "Paktia"): "AF-PIA",
    ("AF-URU", "Wilayat-e Daykundi"): "AF-DAY",
    ("BA-SRP", "Posavina Canton"): "BA-BIH",
    ("CO-CUN", "Bogota"): "CO-DC",
    ("HR-12", "Požega-Slavonia"): "HR-11",
    ("IT-GE", "Liguria"): "IT-42",  # IT-GE is the Genoa metropolitan city (ISO 3166-2)
    ("LA-VI", "Vientiane Prefecture"): "LA-VT",
    ("MT-65", "Żebbuġ"): "MT-66",
    ("MT-66", "Żebbuġ Gozo"): "MT-65",
    ("MV-12", "Malé"): "MV-MLE",
    ("MZ-L", "Cidade de Maputo"): "MZ-MPM",
    ("PE-LIM", "Lima Province"): "PE-LMA",
    ("SB-CH", "Western"): "SB-WE",
    ("SD-DE", "Central Darfur"): "SD-DC",
    ("SD-DS", "East Darfur"): "SD-DE",
    # The seven regions of Republika Srpska carry placeholder codes.
    **{(f"BA-X0{n}", name): "BA-SRP" for n, name in enumerate((
        "Doboj", "Banja Luka", "Bijeljina", "Vlasenica", "Sarajevo-Romanija", "Foča", "Trebinje"), 1)},
}

#: ISO renumbered the provinces of Iran in 2020; the source has the old numbers.
IRAN = ("Markazi", "Gilan", "Mazandaran", "East Azerbaijan", "West Azerbaijan", "Kermanshah", "Khuzestan",
        "Fars", "Kerman", "Razavi Khorasan", "Isfahan", "Sistan and Baluchestan", "Kurdistan", "Hamadan",
        "Chaharmahal and Bakhtiari", "Lorestan", "Ilam", "Kohgiluyeh and Boyer-Ahmad", "Bushehr", "Zanjan",
        "Semnan", "Yazd", "Hormozgan", "Tehran", "Ardabil", "Qom", "Qazvin", "Golestan", "North Khorasan",
        "South Khorasan", "Alborz")

#: Countries whose polygons no longer match any unit of today. Without a
#: first-level polygon a point resolves to its country, which is still true.
OUTDATED = {"MA": "the source still draws the 16 regions that Morocco abolished in 2015"}

#: Units whose English name in the source is that of a part, a neighbour or a
#: wider region. They take the registry's name, like units merged from parts.
MISNAMED = {"AF-DAY", "AF-PAN", "AR-C", "BG-22", "BY-HM", "DK-84", "ES-M", "ES-PM", "GY-ES", "KH-5", "LV-094",
            "LV-102", "MD-GA", "ML-3", "PA-1", "PE-LMA", "PH-SUN", "RU-ALT", "RU-MOW", "SC-13", "SD-DW",
            "TJ-SU", "UZ-TK", "VN-39", "VN-53", "VN-66"}

REGISTRY = {row["code"]: row for row in json.loads(
    (ROOT / "siraj_research" / "setup" / "reference_data" / "governorates.json").read_text(encoding="utf-8"))}


def _current_code(code: str, props: dict) -> str:
    """Today's ISO 3166-2 code of a source feature."""
    if code.startswith("IR-"):
        return f"IR-{IRAN.index(props['name_en']):02d}"
    if code.startswith("PH-MNL"):
        return "PH-00"  # Metro Manila
    return next((RECODED[code, props[key]] for key in ("name", "name_en", "gn_name")
                 if (code, props.get(key)) in RECODED), code)


def _clean_code(value) -> str | None:
    text = re.sub(r"[^A-Z0-9-]", "", str(value or "").strip().upper())
    text = re.sub(r"-{2,}", "-", text).strip("-")
    if "-" not in text:
        return None
    return text if CODE.match(text) else None


def _arabic(value) -> str:
    text = str(value or "").strip()
    return text if text and ARABIC.search(text) else ""


def _clean(geom, simplify, code, notes):
    coords = _builder._clean_geometry(geom, simplify=simplify)
    if not coords:
        notes.append(f"{code}: unusable geometry")
    return coords


def _merge_by_code(features):
    """Union the parts of any code that appears more than once.

    Natural Earth splits some countries and provinces across several features
    (mainland + islands, disputed halves). Keeping only the largest part
    silently loses territory; unioning keeps it and stays deterministic.
    """
    from shapely.geometry import mapping, shape
    from shapely.ops import unary_union

    grouped: dict[str, list[dict]] = {}
    for feat in features:
        grouped.setdefault(feat["properties"]["pcode"], []).append(feat)
    merged, dropped = [], []
    for code, feats in grouped.items():
        if len(feats) == 1:
            merged.append(feats[0])
            continue
        dropped.append(code)
        geometry = unary_union([shape(f["geometry"]) for f in feats])
        # Name the union after the part that is the province itself, not after
        # a city that was cut out of it.
        known = _registry_names(code)
        named = [f for f in feats if _fold(f["properties"]["name_en"]) in known]
        template = (named or [_with_registry_name(feats[0])])[0]
        keep = dict(template)
        keep["geometry"] = mapping(geometry) if geometry.geom_type != "GeometryCollection" \
            else template["geometry"]
        coords = _builder._clean_geometry(keep["geometry"],
                                         simplify=SIMPLIFY_LEVEL0 if template["properties"]["lvl"] == 0
                                         else SIMPLIFY_LEVEL1)
        if coords:
            props = dict(template["properties"])
            props["area_km2"] = _builder._area_km2(coords)
            props["bbox"] = _builder._bbox(coords)
            keep["geometry"] = {"type": "MultiPolygon", "coordinates": coords}
            keep["properties"] = props
        merged.append(keep)
    return merged, dropped


def _fold(name) -> str:
    letters = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", letters.lower()).strip()


def _registry_names(code) -> set[str]:
    row = REGISTRY.get(code)
    return {_fold(name) for name in (row["label_en"], *row["aliases"])} if row else set()


def _with_registry_name(feature):
    row = REGISTRY.get(feature["properties"]["pcode"])
    if not row:
        return feature
    names = {"name_en": row["label_en"], "name_ar": _arabic(row["label_ar"])}
    return {**feature, "properties": {**feature["properties"], **names}}


def build_country_features(path, notes):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    features, seen = [], set()
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        code = _iso2(props)
        if not code:
            notes.append(f"{props.get('NAME_EN') or props.get('NAME')}: no ISO alpha-2 code")
            continue
        seen.add(code)
        features.append(_builder._feature(
            0, code, None,
            str(props.get("NAME_EN") or props.get("NAME") or code),
            _arabic(props.get("NAME_AR")),
            "natural-earth:10m", props.get("NE_ID") or code,
            _clean(feat.get("geometry"), SIMPLIFY_LEVEL0, code, notes)))
    merged, dropped = _merge_by_code(features)
    for code in dropped:
        notes.append(f"{code}: listed more than once in the admin-0 layer; "
                     f"the parts were merged")
    return merged


def build_admin1_features(path, country_codes, notes):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    features: list[dict] = []
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        code = _clean_code(props.get("iso_3166_2"))
        if not code:
            notes.append(f"{props.get('name') or '?'}: no usable ISO 3166-2 code "
                         f"({props.get('iso_3166_2')!r})")
            continue
        parent = code.split("-")[0]
        if (country_codes is not None and parent not in country_codes) or parent in OUTDATED:
            continue
        code = _current_code(code, props)
        coords = _builder._clean_geometry(feat.get("geometry"), simplify=SIMPLIFY_LEVEL1)
        if not coords:
            notes.append(f"{code}: unusable first-level geometry")
            continue
        feature = _builder._feature(
            1, code, parent,
            str(props.get("name_en") or props.get("name") or code),
            _arabic(props.get("name_ar")),
            "natural-earth:10m:admin1", props.get("ne_id") or code, coords)
        features.append(_with_registry_name(feature) if code in MISNAMED else feature)
    notes.extend(f"{code}: no first-level units, because {reason}" for code, reason in OUTDATED.items())
    merged, dropped = _merge_by_code(features)
    for code in dropped:
        notes.append(f"{code}: listed more than once in the admin-1 layer; "
                     f"the parts were merged")
    return merged


def write_pack(out_dir, features, notes, generated, by_level_simplify):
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
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, mtime=0,
                       compresslevel=9) as gz:
        gz.write(raw)
    payload = buffer.getvalue()
    pack_path = out_dir / "pack.geojson.gz"
    pack_path.write_bytes(payload)

    by_level: dict[int, int] = {}
    for feat in features:
        lvl = feat["properties"]["lvl"]
        by_level[lvl] = by_level.get(lvl, 0) + 1
    countries = sorted({f["properties"]["pcode"] for f in features
                        if f["properties"]["lvl"] == 0})
    units_by_country: dict[str, int] = {}
    for feat in features:
        props = feat["properties"]
        if props["lvl"] == 1 and props["parent"] in countries:
            units_by_country[props["parent"]] = units_by_country.get(props["parent"], 0) + 1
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
        "countries": countries,
        "country_count": len(countries),
        "simplify": {"level_0": by_level_simplify[0], "level_1": by_level_simplify[1]},
        "coord_precision": COORD_PRECISION,
        "sources": SOURCES,
        "gaps": sorted(notes),
        "countries_without_units": sorted(set(countries) - set(units_by_country)),
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adm0", required=True, help="ne_10m_admin_0_countries.geojson")
    parser.add_argument("--adm1", required=True,
                        help="ne_10m_admin_1_states_provinces.geojson")
    parser.add_argument("--out", default=str(
        ROOT / "siraj_research" / "offline_data" / "world_pack_v1"))
    parser.add_argument("--generated", default=date.today().isoformat())
    args = parser.parse_args(argv)

    _builder.COORD_PRECISION = COORD_PRECISION
    notes: list[str] = []
    countries = build_country_features(args.adm0, notes)
    codes = {f["properties"]["pcode"] for f in countries}
    units = build_admin1_features(args.adm1, codes, notes)
    for code in sorted(codes - {f["properties"]["parent"] for f in units} - set(OUTDATED)):
        notes.append(f"{code}: no first-level polygon in the Natural Earth admin-1 layer")

    manifest = write_pack(args.out, countries + units, notes, args.generated,
                          {0: SIMPLIFY_LEVEL0, 1: SIMPLIFY_LEVEL1})
    print(json.dumps({k: manifest[k] for k in
                      ("pack", "bytes", "sha256", "feature_count", "counts",
                       "country_count", "countries_without_units")}, indent=2))
    if manifest["gaps"]:
        print(f"gaps: {len(manifest['gaps'])} (first 5: {manifest['gaps'][:5]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
