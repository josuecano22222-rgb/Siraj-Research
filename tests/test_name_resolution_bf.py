"""Name resolution after the Burkina Faso reorganisation (Décret 2025-1012 / 2025-1003).

Exercises the real matcher (``civil_catalogue._exact_match``) over an index built the way
the importer builds it from the shipped reference data. No database.
"""

import json
from collections import defaultdict
from pathlib import Path

import pytest

from siraj_research import civil_catalogue as cc

REF = Path(__file__).resolve().parents[1] / "siraj_research" / "setup" / "reference_data" / "governorates.json"

#: Same-level duplicate names in the shipped data (two codes, one name, one level). The
#: matcher must answer "no match" for these, never pick one. Pinned: a new collision fails.
KNOWN_SAME_LEVEL_COLLISIONS = {
    ("AZ", "l nk ran"), ("AZ", "s ki"), ("AZ", "yevlax"), ("HU", "veszprem"),
    ("MZ", "maputo"), ("RU", "leningrad"), ("TW", "chiayi"), ("TW", "hsinchu"),
    ("UA", "kyiv"), ("US", "washington"), ("UZ", "toshkent"), ("YE", "sanaa"),
}  # fmt: skip


@pytest.fixture(scope="module")
def rows():
    return json.loads(REF.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def bf_index(rows):
    """by_name for Burkina Faso, filed exactly as the importer files existing rows."""
    historic = cc.reference_alias_only()
    by_name = defaultdict(list)
    for row in rows:
        if row["country"] != "BF":
            continue
        level = row.get("admin_level")
        record = {
            "name": row["code"], "pcode": row["code"], "doctype": "Governorate",
            "level": level, "parent_pcode": row.get("parent_pcode"),
        }
        cc.index_names(by_name, record, [row.get("label_en"), row.get("label_ar")],
                       historic.get(row["code"], ()))
    return by_name


def _resolve(by_name, name, level, parent=None):
    match = cc._exact_match([cc.norm_name(name)], by_name, level, parent)
    return match["pcode"] if match else None


# 1. Exact stable-code lookup: every shipped code is unique and carries its decree identity.
def test_codes_are_unique_and_stable(rows):
    codes = [r["code"] for r in rows]
    assert len(codes) == len(set(codes))
    for renamed in ("BF-01", "BF-KOS", "BF-TAP", "BF-SOM", "BF-OUB", "BF-SMT"):
        assert renamed in codes, f"renamed unit lost its stable code: {renamed}"


# 2. Current official names resolve when unique at their level.
@pytest.mark.parametrize(
    "name, level, parent, code",
    [
        ("Bankui", 1, "BF", "BF-01"),
        ("Sirba", 1, "BF", "BF-RSRB"),
        ("Soum", 1, "BF", "BF-RSUM"),
        ("Tapoa", 1, "BF", "BF-RTPA"),
        ("Dyamongou", 2, "BF-RTPA", "BF-PDMG"),
        ("Karo Peli", 2, "BF-RSUM", "BF-PKPL"),
        ("Koosin", 2, "BF-RSRU", "BF-KOS"),
        ("Gobnangou", 2, "BF-RTPA", "BF-TAP"),
        ("Djelgodji", 2, "BF-RSUM", "BF-SOM"),
    ],
)
def test_current_names_resolve(bf_index, name, level, parent, code):
    assert _resolve(bf_index, name, level, parent) == code


# 3. Historical aliases resolve only under their own parent.
def test_historical_alias_resolves_under_its_own_parent(bf_index):
    # "Soum" was the province now called Djelgodji, under the region Soum.
    assert _resolve(bf_index, "Soum", 2, "BF-RSUM") == "BF-SOM"


def test_historical_alias_refused_under_another_parent(bf_index):
    # The same old name under a different region is not the same unit.
    assert _resolve(bf_index, "Soum", 2, "BF-01") is None
    assert _resolve(bf_index, "Soum", 2, None) is None


def test_historical_alias_refused_across_regions_after_transfer(bf_index):
    # Tapoa province (BF-TAP) moved from the old Tapoa region to Tapoa (RTPA); under the old
    # parent BF-RTPA's former neighbour it must not resolve.
    assert _resolve(bf_index, "Tapoa", 2, "BF-RSRB") is None


# 4. Ambiguous names never select the first matching record.
def test_ambiguous_same_level_names_return_nothing():
    by_name = defaultdict(list)
    for code in ("UA-30", "UA-32"):
        cc.index_names(by_name, {"name": code, "pcode": code, "doctype": "Governorate",
                                 "level": 1, "parent_pcode": None}, ["Kyiv"], ())
    assert cc._exact_match([cc.norm_name("Kyiv")], by_name, 1, "UA") is None


def test_shipped_same_level_collisions_are_exactly_the_pinned_ones(rows):
    by_key = defaultdict(lambda: defaultdict(set))
    historic = cc.reference_alias_only()
    for row in rows:
        level = row.get("admin_level")
        if level is None:
            continue
        names = [row.get("label_en"), row.get("label_ar"), *historic.get(row["code"], ())]
        for name in names:
            key = cc.norm_name(name)
            if key:
                by_key[(row["country"], key)][level].add(row["code"])
    found = {
        (country, key)
        for (country, key), levels in by_key.items()
        for codes in levels.values()
        if len(codes) > 1
    }
    assert found == KNOWN_SAME_LEVEL_COLLISIONS


# 5. A province's historical name cannot override a current region with the same name.
@pytest.mark.parametrize(
    "name, expected",
    [("Soum", "BF-RSUM"), ("Tapoa", "BF-RTPA"), ("Sourou", "BF-RSRU"), ("Kadiogo", "BF-03")],
)
def test_region_wins_over_same_named_province(bf_index, name, expected):
    assert _resolve(bf_index, name, 1, "BF") == expected


# 6. Normalisation collapses only spelling, never distinct units.
def test_normalisation_folds_accents_and_case_only():
    assert cc.norm_name("Koulpélogo") == cc.norm_name("Koulpelogo") == "koulpelogo"
    assert cc.norm_name("Centre-Est") == cc.norm_name("centre est")
    # Distinct units stay distinct.
    assert cc.norm_name("Sourou") != cc.norm_name("Sourou region")
    assert cc.norm_name("Nord") != cc.norm_name("Nord-Ouest")


def test_alias_loader_contains_only_historic_names():
    historic = cc.reference_alias_only()
    assert "Soum" in historic["BF-SOM"]
    assert "Sanmatenga" in historic["BF-SMT"]
    # Current labels are never reported as aliases.
    assert "Djelgodji" not in historic.get("BF-SOM", ())


# 7. Historical pack records are not current boundaries: covered in test_pack_reference_compat.py.
