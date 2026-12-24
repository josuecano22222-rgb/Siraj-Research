# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""How deep the geography goes must be a fact, not an impression.

A country's configuration names up to six levels. That is a promise about the
form. What a bundled boundary can *prove*, and what the reference catalogue
merely *names*, are two further numbers — and before v2.8.0 nothing stated them,
so "recognised to Governorate" and "the country has four levels" were told apart
only by looking at an empty field.

These tests pin the four facts apart, on the data that ships in the repository.
"""

from __future__ import annotations

from siraj_research import geo_depth as gd


def test_the_catalogue_is_the_data_that_ships_here():
    """Counts come from the reference files, not from an assumption."""
    cat = gd.catalogued()
    assert len(cat) == 200, "governorates.json covers 200 countries"
    assert cat["PS"][1] == 16  # sixteen governorates
    assert cat["PS"][3] == 61 and 2 not in cat["PS"]  # municipalities, no districts
    assert cat["EG"][1] == 27 and cat["EG"][2] == 219
    assert cat["JP"][1] == 47  # prefectures
    # Level 3+ exists only where admin_units.json says so.
    assert cat["JP"].get(3, 0) == 0


def test_declared_levels_come_from_the_country_configuration():
    palestine = gd.declared_levels("PS")
    assert [lv["level"] for lv in palestine] == [0, 1, 3, 4]  # it has no districts
    assert [lv["label"] for lv in palestine] == ["Country", "Governorate",
                                                 "Municipality", "Village"]
    netherlands = gd.declared_levels("NL")
    assert [lv["label"] for lv in netherlands] == ["Country", "Province",
                                                   "Municipality"]


def test_proof_and_catalogue_are_kept_apart():
    """Two boundaries, four declared levels, 61 municipalities named below."""
    row = gd.depth_row("PS", geometry_levels=[0, 1])
    assert row["proof_depth"] == 1
    assert row["geometry_levels"] == [0, 1]
    assert row["declared"] == [0, 1, 3, 4]
    assert row["frontier"] == {
        "level": 3, "label": "Municipality", "catalogued": 61,
        "declared": True, "geometry": False, "reason": "no_geometry",
    }
    assert row["beyond_frontier_total"] == 70  # 61 + 7 + 2


def test_a_country_with_nothing_below_level_one_says_so():
    """Israel declares six levels; below level 1 nothing is catalogued here."""
    row = gd.depth_row("IL", geometry_levels=[0, 1])
    assert row["frontier"]["catalogued"] == 0
    assert row["frontier"]["reason"] == "no_geometry"  # declared, but not built
    assert row["beyond_frontier_total"] == 0

    empty = gd.depth_row("ZZ", geometry_levels=[])
    assert empty["configured"] is False
    assert empty["proof_depth"] == 0
    assert empty["frontier"] == {
        "level": 1, "label": None, "catalogued": 0, "declared": False,
        "geometry": False, "reason": "no_geometry_and_no_records",
    }


def test_the_frontier_moves_with_the_data_not_with_the_form():
    """Import a second level and the same country reports a deeper proof."""
    shallow = gd.depth_row("EG", geometry_levels=[0, 1])
    deep = gd.depth_row("EG", geometry_levels=[0, 1, 2])
    assert shallow["proof_depth"] == 1 and shallow["frontier"]["level"] == 2
    assert deep["proof_depth"] == 2 and deep["frontier"]["level"] == 3
    assert deep["frontier"]["label"] == "City"  # Egypt's level 3 label
    assert deep["beyond_frontier_total"] == 0


def test_the_matrix_puts_configured_countries_first():
    table = gd.matrix(geometry={"PS": [0, 1], "JP": [0, 1]})
    assert table["totals"]["countries_in_catalogue"] == 200
    assert table["totals"]["max_catalogued_level"] == 5
    assert table["totals"]["max_geometry_level"] == 1
    configured = [r["country"] for r in table["rows"] if r["configured"]]
    # The six explicit entries, plus every country the reference data declares.
    assert {"EG", "IL", "IQ", "LB", "NL", "PS", "JO"} <= set(configured)
    assert len(configured) == 200
    codes = [r["country"] for r in table["rows"]]
    assert codes == configured + sorted(c for c in codes if c not in configured)


def test_depth_is_safe_without_a_database():
    """Pure data path: no frappe, no network, no exception."""
    gd.clear_cache()
    assert gd.geometry_levels_for("PS") == []
    assert gd.geometry_map() == {}
    row = gd.depth_row("PS", geometry_levels=gd.geometry_levels_for("PS"))
    assert row["proof_depth"] == 0


def test_the_matrix_is_json_serialisable():
    """It is printed by a bench command; it must survive `_emit`."""
    import json

    payload = gd.matrix(countries=["PS", "JP"], geometry={"PS": [0, 1]})
    text = json.dumps(payload, ensure_ascii=False)
    assert '"proof_depth": 1' in text
    assert "boundary" in text
