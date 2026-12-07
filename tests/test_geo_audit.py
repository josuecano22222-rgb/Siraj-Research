# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The Country-link audit: classify, never repair.

A polygon whose country cannot be resolved is not an error to fix silently —
it is a fact to report. These tests pin the four classifications the audit
must keep apart (valid link, missing link, orphan link, code mismatch) and the
read-only contract: the audit must not write, create or commit anything, because
creating a Country record is a data-governance decision.
"""

from __future__ import annotations

import sys
import types

import pytest

from siraj_research import geo_audit


class _DB:
    def __init__(self):
        self.writes = []

    def set_value(self, *args, **kwargs):  # pragma: no cover - must never run
        self.writes.append(args)

    def commit(self):  # pragma: no cover - must never run
        self.writes.append("commit")

    def rollback(self):  # pragma: no cover - must never run
        self.writes.append("rollback")


class _Row(dict):
    """`frappe._dict`: rows answer as attributes and as keys."""

    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc


def _install(monkeypatch, boundaries, countries):
    db = _DB()
    frappe = types.ModuleType("frappe")
    frappe.db = db

    def get_all(doctype, filters=None, fields=None, limit_page_length=None, **kwargs):
        if doctype == "Country":
            return [_Row(row) for row in countries]
        if doctype == "Admin Boundary":
            dataset = (filters or {}).get("dataset")
            return [_Row(row) for row in boundaries
                    if row.get("dataset", "SIRAJ-OFFLINE-WORLD") == dataset]
        return []

    frappe.get_all = get_all
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    monkeypatch.setattr(geo_audit, "frappe", frappe, raising=False)
    return db


def _row(pcode, level, country, name="x"):
    return {"pcode": pcode, "level": level, "country": country, "name_en": name}


def test_a_fully_linked_dataset_is_clean(monkeypatch):
    db = _install(monkeypatch,
                  [_row("JP", 0, "Japan"), _row("JP-13", 1, "Japan")],
                  [{"name": "Japan", "code": "JP"}])
    report = geo_audit.audit()
    assert report["available"] is True
    assert report["total"] == 2
    assert report["with_country"] == report["matched_country"] == 2
    assert report["missing_country"] == 0
    assert report["clean"] is True
    assert report["table"] == []
    assert db.writes == [], "the audit wrote to the database"


def test_a_missing_link_is_reported_with_its_iso_code(monkeypatch):
    db = _install(monkeypatch,
                  [_row("JP", 0, "Japan"), _row("XK", 0, None, "Kosovo"),
                   _row("XK-01", 1, None, "Pristina")],
                  [{"name": "Japan", "code": "JP"}])
    report = geo_audit.audit()
    assert report["missing_country"] == 2
    assert report["orphan_country"] == 0
    assert report["clean"] is False
    assert [entry["code"] for entry in report["unmatched_codes"]] == ["XK"]
    entry = report["unmatched_codes"][0]
    assert entry["polygons"] == 2
    assert entry["levels"] == [0, 1]
    assert set(entry["samples"]) == {"XK", "XK-01"}
    assert any(row["link_status"] == "unmatched_code" for row in report["table"])
    assert db.writes == []


def test_an_orphan_link_is_distinct_from_a_missing_one(monkeypatch):
    """`country = "Yugoslavia"` is a reference, not a gap — and equally broken."""
    _install(monkeypatch,
             [_row("RS", 0, "Yugoslavia"), _row("RS-00", 1, None)],
             [{"name": "Serbia", "code": "RS"}])
    report = geo_audit.audit()
    assert report["orphan_country"] == 1
    assert report["missing_country"] == 1
    assert report["with_country"] == 1
    assert report["matched_country"] == 0
    statuses = {row["link_status"] for row in report["table"]}
    assert "orphan" in statuses


def test_a_link_that_names_a_different_country_is_a_mismatch(monkeypatch):
    """The dangerous case: the link resolves, so nothing looks empty, but wrong."""
    _install(monkeypatch,
             [_row("CD", 0, "Congo"), _row("CD-KN", 1, "Congo")],
             [{"name": "Congo", "code": "CG"}])
    report = geo_audit.audit()
    assert report["clean"] is False
    assert report["missing_country"] == 0
    assert len(report["mismatched"]) == 2
    assert report["mismatched"][0]["country_code"] == "CG"
    assert report["mismatched"][0]["pcode_code"] == "CD"
    assert any(row["link_status"] == "mismatch" for row in report["table"])


def test_country_codes_are_compared_case_insensitively(monkeypatch):
    _install(monkeypatch,
             [_row("jp", 0, "Japan"), _row("jp-13", 1, "Japan")],
             [{"name": "Japan", "code": " jp "}])
    report = geo_audit.audit()
    assert report["mismatched"] == []
    assert report["clean"] is True


def test_an_empty_dataset_says_so_instead_of_reporting_zero_defects(monkeypatch):
    _install(monkeypatch, [], [{"name": "Japan", "code": "JP"}])
    report = geo_audit.audit()
    assert report["available"] is False
    assert "install-world-pack" in report["reason"]


def test_the_audit_is_independent_of_dataset_name(monkeypatch):
    rows = [dict(_row("PS-RBH", 1, "Palestine"), dataset="SIRAJ-OFFLINE-ADMIN")]
    _install(monkeypatch, rows, [{"name": "Palestine", "code": "PS"}])
    report = geo_audit.audit("SIRAJ-OFFLINE-ADMIN")
    assert report["total"] == 1
    assert report["clean"] is True
    assert geo_audit.audit("SIRAJ-OFFLINE-WORLD")["available"] is False


def test_pcode_prefix_parsing_handles_both_separators():
    assert geo_audit._iso2("PS-RBH") == "PS"
    assert geo_audit._iso2("PS:RBH") == "PS"
    assert geo_audit._iso2("PS") == "PS"
    assert geo_audit._iso2("") is None
    assert geo_audit._iso2(None) is None


@pytest.mark.parametrize("pcode", ["-99-X01", "12-AB"])
def test_a_pcode_without_an_iso_prefix_is_not_guessed(pcode):
    assert geo_audit._iso2(pcode) is None
