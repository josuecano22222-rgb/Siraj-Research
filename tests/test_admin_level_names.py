# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The administrative-level vocabulary must be true, credited and bounded.

A wrong label is worse than a generic one: "Tokyo — Governorate" is a false
statement about Japanese government, and it was what the deployed v2.7.0 map
printed. These tests pin the resolution order (registered → reference →
neutral), the attribution the CC BY 4.0 licence requires, and the fact that the
file carries vocabulary only — no identifiers, no coordinates.
"""

from __future__ import annotations

import json
from pathlib import Path

from siraj_research import admin_level_names as aln


def _table() -> dict:
    return json.loads(aln.DATA_FILE.read_text(encoding="utf-8"))


def test_the_table_ships_with_the_app_and_covers_the_world():
    data = _table()
    assert data["meta"]["source"] == "https://openadmindata.org"
    assert data["meta"]["licence"] == "CC BY 4.0"
    assert "openadmindata.org" in data["meta"]["attribution"]
    assert len(data["countries"]) >= 190


def test_it_carries_vocabulary_and_nothing_else():
    """No codes, no coordinates: this is a dictionary, not a dataset."""
    for code, entry in _table()["countries"].items():
        assert set(entry) == {"name_en", "name_local", "levels", "counts"}, code
        assert entry["levels"] and all(isinstance(lv, str) and lv.strip()
                                       for lv in entry["levels"]), code
        assert len(entry["levels"]) == len(entry["counts"]), code
        for label in entry["levels"]:
            assert len(label) <= 40, (code, label)
            assert label == label.strip()


def test_the_names_are_the_countries_own():
    """Spot checks against the source, chosen to be hard to get right."""
    assert aln.reference_label("JP", 1) == "Prefecture"
    assert aln.reference_label("JP", 2) == "Municipality"
    assert aln.reference_label("DZ", 1) == "Wilaya"
    assert aln.reference_label("UA", 1) == "Oblast"
    assert aln.reference_label("KR", 1) == "Province/City"
    assert aln.reference_label("KE", 2) == "Sub-county"
    assert aln.reference_label("fr", 1) == "Region"  # case-insensitive
    assert aln.reference_label("JP", 9) is None      # Japan has two levels
    assert aln.reference_label("ZZ", 1) is None      # not in the table


def test_a_registered_level_beats_the_reference():
    """Palestine's maintained hierarchy is the authority inside Palestine.

    The reference lists Palestine as Region → Governorate; SIRAJ's P-codes put
    Governorate at level 1 because that is what the operator maintains. The
    registered configuration must win, or the map would rename the operator's
    own records.
    """
    assert aln.reference_label("PS", 1) == "Region"
    label, source = aln.level_label("PS", 1)
    assert source == "registered"
    assert label == "Governorate"
    assert aln.level_label("PS", 0) == ("Country", "registered")


def test_an_unknown_country_gets_a_neutral_name_never_a_false_one():
    label, source = aln.level_label("ZZ", 1)
    assert (label, source) == ("Admin level 1", "generic")
    assert aln.level_label(None, 2) == ("Admin level 2", "generic")
    assert aln.level_label("JP", None) == ("Country", "generic")


def test_a_missing_file_degrades_instead_of_breaking_a_click(monkeypatch, tmp_path):
    monkeypatch.setattr(aln, "DATA_FILE", tmp_path / "gone.json")
    aln._data.cache_clear()
    try:
        assert aln.entry("JP") is None
        assert aln.level_label("JP", 1) == ("Admin level 1", "generic")
        assert aln.attribution() == ""
    finally:
        aln._data.cache_clear()


def test_the_runtime_path_reads_a_file_and_nothing_else():
    """Reading the vocabulary must never imply a network call."""
    import ast

    tree = ast.parse(aln.DATA_FILE.parents[0].parents[0].joinpath(
        "admin_level_names.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {"__future__", "json", "functools", "pathlib", "typing",
                        "siraj_research"}, imported


def test_the_builder_is_a_development_tool():
    root = Path(__file__).resolve().parents[1]
    builder = root / "tools" / "build_admin_level_names.py"
    assert builder.is_file()
    assert "gh" in builder.read_text(encoding="utf-8")
    assert not list((root / "siraj_research").rglob("build_admin_level_names.py"))
