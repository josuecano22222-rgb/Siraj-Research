# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The world pack: every country, every first-level unit, offline.

The detail pack covers six countries. The goal is global, so a second artifact
answers "where in the world is this click?" for the whole planet: 239 countries
and 4 476 first-level units from Natural Earth 1:10m (public domain).

These tests hold the *artifact* to that standard — every unit keeps its ISO
3166-2 code, Arabic names stay Arabic or empty, no code is duplicated, and a
click anywhere lands in the right country and unit. They also pin the size,
because this file ships inside the app and a regression from 6 MB to 60 MB would
be invisible until a deploy.
"""

import gzip
import hashlib
import json
import re
import unicodedata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACK_DIR = ROOT / "siraj_research" / "offline_data" / "world_pack_v1"
ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")

shapely = pytest.importorskip("shapely")
from shapely.geometry import Point, shape


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads((PACK_DIR / "manifest.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def features():
    raw = gzip.decompress((PACK_DIR / "pack.geojson.gz").read_bytes()).decode("utf-8")
    return json.loads(raw)["features"]


@pytest.fixture(scope="module")
def levels(features):
    return ({f["properties"]["pcode"]: shape(f["geometry"])
             for f in features if f["properties"]["lvl"] == 0},
            {f["properties"]["pcode"]: shape(f["geometry"])
             for f in features if f["properties"]["lvl"] == 1})


# -- the artifact ------------------------------------------------------------

def test_the_manifest_describes_the_file_it_ships_with(manifest):
    raw = (PACK_DIR / "pack.geojson.gz").read_bytes()
    assert manifest["sha256"] == hashlib.sha256(raw).hexdigest()
    assert manifest["bytes"] == len(raw)
    assert manifest["pack"] == "siraj-offline-world-1"


def test_the_pack_stays_small_enough_to_ship(manifest):
    """It travels inside the app; 8 MB is the budget for the whole world."""
    assert manifest["bytes"] < 8_000_000, manifest["bytes"]
    assert manifest["counts"]["level_0"] >= 230
    assert manifest["counts"]["level_1"] >= 4_400


def test_every_country_and_unit_has_a_usable_code(features):
    country_codes = {f["properties"]["pcode"] for f in features
                     if f["properties"]["lvl"] == 0}
    for feature in features:
        props = feature["properties"]
        assert props["lvl"] in (0, 1)
        assert props["name_en"], props["pcode"]
        code = props["pcode"]
        assert re.fullmatch(r"[A-Z]{2}(-[A-Z0-9]{1,3})?", code), code
        if props["lvl"] == 0:
            assert props["parent"] is None
        else:
            assert props["parent"] == code.split("-")[0]
            assert props["parent"] in country_codes, code


def test_no_code_is_duplicated(features):
    codes = [f["properties"]["pcode"] for f in features]
    assert len(codes) == len(set(codes))


def test_arabic_names_are_arabic_or_empty(features):
    offenders = [(f["properties"]["pcode"], f["properties"]["name_ar"])
                 for f in features
                 if (f["properties"].get("name_ar") or "").strip()
                 and not ARABIC.search(f["properties"]["name_ar"])]
    assert offenders == []
    units = [f for f in features if f["properties"]["lvl"] == 1]
    arabic_units = sum(1 for f in units if f["properties"].get("name_ar"))
    assert arabic_units / len(units) > 0.99, (arabic_units, len(units))


def test_the_known_gaps_are_documented(manifest):
    assert manifest["countries_without_units"] == ["MA", "PR", "SX"]
    gaps = " ".join(manifest["gaps"])
    assert "PR: no first-level polygon" in gaps
    assert "SX: no first-level polygon" in gaps


def test_sources_are_public_domain_and_attributed(manifest):
    for key in ("natural-earth:10m", "natural-earth:10m:admin1"):
        source = manifest["sources"][key]
        assert "Public domain" in source["license"]
        assert "naturalearthdata.com" in source["attribution"]


# -- does it actually locate a click? ----------------------------------------

@pytest.mark.parametrize("label,lat,lon,country,unit", [
    ("Tokyo", 35.6762, 139.6503, "JP", "JP-13"),
    ("Paris", 48.8566, 2.3522, "FR", "FR-75"),
    ("Lagos", 6.5244, 3.3792, "NG", "NG-LA"),
    ("Sao Paulo", -23.5505, -46.6333, "BR", "BR-SP"),
    ("Sydney", -33.8688, 151.2093, "AU", "AU-NSW"),
    ("Delhi", 28.6139, 77.2090, "IN", "IN-DL"),
    ("New York", 40.7128, -74.0060, "US", "US-NY"),
    ("Cairo", 30.0444, 31.2357, "EG", "EG-C"),
    ("Moscow", 55.7558, 37.6173, "RU", "RU-MOS"),
    ("Beijing", 39.9042, 116.4074, "CN", "CN-BJ"),
    ("Cape Town", -33.9249, 18.4241, "ZA", "ZA-WC"),
    ("Mexico City", 19.4326, -99.1332, "MX", "MX-DIF"),
    ("Jakarta", -6.2088, 106.8456, "ID", "ID-JK"),
    ("Reykjavik", 64.1466, -21.9426, "IS", "IS-0"),
    ("Ulaanbaatar", 47.8864, 106.9057, "MN", "MN-1"),
    ("Tel Aviv", 32.0853, 34.7818, "IL", "IL-TA"),
    ("Ramallah", 31.9038, 35.2034, "PS", "PS-WBK"),
])
def test_a_click_anywhere_finds_a_country_and_a_unit(levels, label, lat, lon, country, unit):
    countries, units = levels
    pt = Point(lon, lat)
    assert countries[country].contains(pt), label
    assert units[unit].contains(pt), label


@pytest.mark.parametrize("label,lat,lon,unit", [
    ("Tehran", 35.6892, 51.3890, "IR-23"),
    ("Karaj, Alborz", 35.83, 50.99, "IR-30"),
    ("Mashhad", 36.2972, 59.6067, "IR-09"),
    ("Shiraz, Fars", 29.5918, 52.5837, "IR-07"),
    ("Arak, Markazi", 34.0954, 49.7013, "IR-00"),
    ("Sharana, Paktika", 33.1757, 68.7304, "AF-PKA"),
    ("Gardez, Paktia", 33.5974, 69.2259, "AF-PIA"),
    ("Bazarak, Panjshir", 35.3129, 69.5152, "AF-PAN"),
    ("Banja Luka, Republika Srpska", 44.7722, 17.1910, "BA-SRP"),
    ("Mostar, Federation", 43.3438, 17.8078, "BA-BIH"),
    ("Zalingei, Central Darfur", 12.9096, 23.4706, "SD-DC"),
    ("Ed Daein, East Darfur", 11.4618, 26.1258, "SD-DE"),
    ("Casablanca: a country is right, an abolished region is not", 33.5731, -7.5898, None),
])
def test_a_point_gets_the_code_that_the_registry_uses(levels, label, lat, lon, unit):
    _countries, units = levels
    found = {code for code, geometry in units.items() if geometry.contains(Point(lon, lat))}
    assert found == ({unit} if unit else set()), label


def test_a_code_never_names_two_places(features):
    """Records are linked by code: "IR-23" was Tehran here and Hormozgan there."""
    def fold(name):
        return "".join(c for c in unicodedata.normalize("NFKD", name) if c.isalnum()).casefold()

    path = ROOT / "siraj_research" / "setup" / "reference_data" / "governorates.json"
    names, owners = {}, {}
    for row in json.loads(path.read_text(encoding="utf-8")):
        names[row["code"]] = {fold(name) for name in (row["label_en"], *row["aliases"])}
        for name in names[row["code"]]:
            owners.setdefault((row["country"], name), set()).add(row["code"])
    conflicts = [
        (code, unit["name_en"], owners[unit["parent"], name])
        for unit in (feature["properties"] for feature in features)
        if (code := unit["pcode"]) in names and (name := fold(unit["name_en"])) not in names[code]
        and (unit["parent"], name) in owners
    ]
    assert conflicts == []


def test_the_world_layer_is_coarser_than_the_detail_pack(levels):
    """Precedence exists for a reason: PS-RBH is fine, PS-WBK is not.

    The world pack knows Palestine as two areas (West Bank, Gaza); the detail
    pack knows all 16 governorates. If the world layer ever contained PS-RBH,
    the detail pack's advantage would be gone.
    """
    _countries, units = levels
    assert "PS-WBK" in units
    assert "PS-RBH" not in units


def test_open_water_is_not_a_country(levels):
    countries, _units = levels
    for lat, lon in [(0.0, 0.0), (-45.0, -120.0), (35.0, 18.5)]:  # Atlantic, Pacific, Med
        assert not any(g.contains(Point(lon, lat)) for g in countries.values()), (lat, lon)
