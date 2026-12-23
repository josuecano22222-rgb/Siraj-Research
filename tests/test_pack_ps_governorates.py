# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Palestine must be complete: all 16 governorates, one coherent tiling.

`site1.local` reported ``PS 14/16`` for the whole life of the pack: the OSM
export (country-levels, iso2 medium) ships 14 governorates, so Bethlehem fell
back to a bounding box and Jericho resolved to nothing at all.

The supplement pass replaces the *whole* PS level-1 layer from geoBoundaries
gbOpen ADM2 (OCHA COD-derived, CC-BY-4.0) rather than topping it up: a country
whose units come from two generalisations gets slivers and double assignments
wherever the two disagree by a few hundred metres.

These tests hold the data to that standard: complete, self-consistent, named
from the app's own reference rows, and actually clickable.
"""

import gzip
import json
import math
import re

import pytest

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
PACK = ROOT / "siraj_research" / "offline_data" / "admin_pack_v1"
ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")

shapely = pytest.importorskip("shapely")
from shapely.geometry import Point, shape
from shapely.ops import unary_union


@pytest.fixture(scope="module")
def features():
    raw = gzip.decompress((PACK / "pack.geojson.gz").read_bytes()).decode("utf-8")
    return json.loads(raw)["features"]


@pytest.fixture(scope="module")
def manifest():
    return json.loads((PACK / "manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def reference_ps():
    rows = json.loads((ROOT / "siraj_research" / "setup" / "reference_data"
                       / "governorates.json").read_text(encoding="utf-8"))
    return {r["code"]: r for r in rows if r.get("country") == "PS"}


def _level1(features):
    return {f["properties"]["pcode"]: shape(f["geometry"])
            for f in features if f["properties"]["lvl"] == 1}


def _km2(geom):
    """Area in km² for the latitude band of the Levant (equirectangular)."""
    lat0 = math.radians(31.9)
    k = math.radians(1) * 6371008.8
    return geom.area * (k * math.cos(lat0)) * k / 1e6


# -- completeness ------------------------------------------------------------

def test_palestine_has_all_sixteen_governorates(features, reference_ps):
    have = {code for code in _level1(features) if code.startswith("PS-")}
    assert len(reference_ps) == 16
    assert have == set(reference_ps), sorted(set(reference_ps) - have)


def test_the_two_former_gaps_are_polygons_now(features, manifest):
    units = _level1(features)
    assert "PS-BTH" in units and "PS-JEM" in units
    gaps = manifest["gaps"]
    assert not [g for g in gaps if g.startswith("PS-")], gaps
    # IQ-HLB (Halabja, Law 7/2025) was added to the reference data later; it has no polygon here.
    assert sorted(g.split(":")[0] for g in gaps) == ["IQ-HLB", "IQ-KR", "NL-BQ1", "NL-BQ2"]


def test_feature_count_matches_the_manifest(features, manifest):
    assert len(features) == manifest["feature_count"] == 97
    assert manifest["counts"] == {"level_0": 6, "level_1": 91}


# -- coherence ---------------------------------------------------------------

def test_the_governorates_do_not_overlap_each_other(features):
    """One source for the whole country: no double assignment, no slivers."""
    units = {c: g for c, g in _level1(features).items() if c.startswith("PS-")}
    codes = sorted(units)
    overlaps = []
    for i, a in enumerate(codes):
        for b in codes[i + 1:]:
            inter = units[a].intersection(units[b])
            if not inter.is_empty and _km2(inter) > 0.01:
                overlaps.append((a, b, round(_km2(inter), 2)))
    assert overlaps == []


def test_the_union_is_the_size_of_palestine(features):
    units = [g for c, g in _level1(features).items() if c.startswith("PS-")]
    total = _km2(unary_union(units))
    # Known figure for the occupied Palestinian territory: ~6 020 km².
    assert 5_900 < total < 6_150, total


def test_each_governorate_keeps_a_believable_area(features):
    units = {c: g for c, g in _level1(features).items() if c.startswith("PS-")}
    known = {"PS-BTH": 654, "PS-JEM": 349, "PS-HBN": 996, "PS-RBH": 839,
             "PS-NBS": 600, "PS-JEN": 587, "PS-JRH": 594, "PS-TKM": 248,
             "PS-QQA": 166, "PS-SLT": 205, "PS-TBS": 411, "PS-GZA": 74,
             "PS-NGZ": 61, "PS-DEB": 57, "PS-KYS": 109, "PS-RFH": 63}
    for code, expected in known.items():
        assert abs(_km2(units[code]) - expected) < expected * 0.12, code


# -- naming and provenance ---------------------------------------------------

def test_names_come_from_the_reference_rows(features, reference_ps):
    units = {f["properties"]["pcode"]: f["properties"] for f in features
             if f["properties"]["lvl"] == 1}
    for code, row in reference_ps.items():
        assert units[code]["name_en"] == row["label_en"], code
        assert units[code]["name_ar"] == row["label_ar"], code
        assert ARABIC.search(units[code]["name_ar"]), code


def test_the_supplement_is_declared_with_its_licence(features, manifest):
    ps_units = [f["properties"] for f in features
                if f["properties"]["lvl"] == 1 and f["properties"]["parent"] == "PS"]
    assert {p["src"] for p in ps_units} == {"geoboundaries:gbOpen-ADM2"}
    source = manifest["sources"]["geoboundaries:gbOpen-ADM2"]
    assert "CC-BY-4.0" in source["license"]
    assert "geoBoundaries" in source["attribution"]
    assert manifest["supplements"]["PS"]["still_missing"] == []
    assert len(manifest["supplements"]["PS"]["replaced_units"]) == 16


def test_every_other_country_still_comes_from_osm(features):
    others = [f["properties"] for f in features
              if f["properties"]["lvl"] == 1 and f["properties"]["parent"] != "PS"]
    assert {p["src"] for p in others} == {"osm-country-levels:medium"}


# -- clickability ------------------------------------------------------------

@pytest.mark.parametrize("code,lat,lon", [
    ("PS-RBH", 31.9038, 35.2034),   # Ramallah
    ("PS-BTH", 31.7054, 35.2024),   # Bethlehem
    ("PS-JRH", 31.8667, 35.4500),   # Jericho
    ("PS-NBS", 32.2211, 35.2544),   # Nablus
    ("PS-HBN", 31.5326, 35.0998),   # Hebron
    ("PS-GZA", 31.5017, 34.4668),   # Gaza City
    ("PS-JEN", 32.4615, 35.3000),   # Jenin
    ("PS-TKM", 32.3104, 35.0286),   # Tulkarm
    ("PS-QQA", 32.1896, 34.9706),   # Qalqilya
    ("PS-SLT", 32.0833, 35.1833),   # Salfit
    ("PS-TBS", 32.3211, 35.3689),   # Tubas
    ("PS-KYS", 31.3400, 34.3000),   # Khan Yunis
    ("PS-RFH", 31.2870, 34.2560),   # Rafah
    ("PS-DEB", 31.4180, 34.3500),   # Deir al-Balah
    ("PS-NGZ", 31.5500, 34.5000),   # North Gaza
    ("PS-JEM", 31.8000, 35.2340),   # Al-Ram, Jerusalem governorate
])
def test_a_click_inside_a_governorate_finds_it(features, code, lat, lon):
    units = _level1(features)
    assert units[code].contains(Point(lon, lat)), code


def test_east_jerusalem_is_a_dual_claim_not_a_hole(features):
    """The P-coded Jerusalem polygon excludes the annexed municipal area.

    That is the OCHA convention, not a defect, and SIRAJ reports it honestly:
    the Old City is inside the Israeli Jerusalem district only, while Al-Ram is
    inside both. Both facts are asserted so a future re-import cannot quietly
    erase or duplicate a claim.
    """
    units = _level1(features)
    old_city = Point(35.2137, 31.7683)
    assert units["IL-JM"].contains(old_city)
    assert not units["PS-JEM"].contains(old_city)

    al_ram = Point(35.2340, 31.8000)
    assert units["IL-JM"].contains(al_ram) and units["PS-JEM"].contains(al_ram)
