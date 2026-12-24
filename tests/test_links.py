# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""A Link that points at nothing is a fact about the data, and it is fixable.

The desk showed "Governorate: IL-D did not match any results." on a real site: a
Place carried a code from a dataset that was no longer imported. These tests pin
the three behaviours that matter — the audit finds it, a provable value is
re-pointed at the row that carries it, and a value that answers to nothing is
only unset when somebody asks for that in so many words.
"""

from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

import pytest


class _ValidationError(Exception):
    pass


class _Db:
    def __init__(self, tables: dict[str, list[dict]], committed: list | None = None):
        self.tables = tables
        self.commits = 0

    def set_value(self, doctype, name, values, update_modified=True):
        for row in self.tables.get(doctype, []):
            if row["name"] == name:
                row.update(values)
                return
        raise AssertionError(f"{doctype} {name} not found")

    def commit(self):
        self.commits += 1

    def has_column(self, doctype, column):
        return any(column in row for row in self.tables.get(doctype, []))


def _install(monkeypatch, tables, app_path):
    frappe = types.ModuleType("frappe")
    frappe.ValidationError = _ValidationError
    frappe.db = _Db(tables)
    frappe.get_app_path = lambda app_name, *parts: str(app_path.joinpath(*parts))

    def _get_all(doctype, filters=None, fields=None, pluck=None, limit_page_length=0, **kwargs):
        rows = list(tables.get(doctype, []))
        for field, condition in (filters or {}).items():
            if isinstance(condition, list) and len(condition) == 2 and condition[0] == "in":
                allowed = set(condition[1])
                rows = [row for row in rows if row.get(field) in allowed]
            else:
                rows = [row for row in rows if row.get(field) == condition]
        if pluck:
            return [row.get(pluck) for row in rows]
        return [{field: row.get(field) for field in (fields or ["name"])} for row in rows]

    frappe.get_all = _get_all
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    sys.modules.pop("siraj_research.links", None)
    module = importlib.import_module("siraj_research.links")
    monkeypatch.setattr(module, "frappe", frappe, raising=False)
    return module


@pytest.fixture()
def app_path():
    """The app's real DocType JSONs, so link_fields() is the app's own list.

    ``frappe.get_app_path("siraj_research")`` is the package directory, so the
    fixture returns that and the fake appends the sub-path like Frappe does.
    """
    return Path(__file__).resolve().parents[1] / "siraj_research"


def _tables():
    return {
        "Country": [{"name": "Israel", "pcode": "IL", "code": "IL"}],
        "Governorate": [{"name": "GOV-SOUTH", "pcode": "IL-D", "code": "IL-D"}],
        "District": [],
        "Municipality": [],
        "Village": [],
        "Community": [],
        "Place": [
            {"name": "PL-1", "governorate": "IL-D", "district": None},
            {"name": "PL-2", "governorate": "M-IL-D-RAMAT-NEGEV-REGIONAL-COUNCIL"},
            {"name": "PL-3", "governorate": "GOV-SOUTH"},
            {"name": "PL-4", "governorate": None},
        ],
    }


def test_the_audit_finds_links_that_point_at_nothing(monkeypatch, app_path):
    links = _install(monkeypatch, _tables(), app_path)
    report = links.audit(["Place"])
    finding = next(item for item in report["findings"] if item["doctype"] == "Place")
    assert finding["field"] == "governorate"
    assert finding["target"] == "Governorate"
    assert finding["rows"] == 2, "PL-3 is valid, PL-4 is empty"
    assert finding["values"] == 2
    assert finding["repointable"] == 1, "IL-D is the pcode of GOV-SOUTH"
    assert finding["dangling"] == 1
    assert report["rows_affected"] == 2


def test_a_provable_value_is_repointed_at_the_row_that_carries_it(monkeypatch, app_path):
    tables = _tables()
    links = _install(monkeypatch, tables, app_path)

    rehearsal = links.repair(["Place"])
    assert rehearsal["apply"] is False
    assert rehearsal["would_repoint"] == 1
    assert tables["Place"][0]["governorate"] == "IL-D", "a rehearsal writes nothing"

    applied = links.repair(["Place"], apply=True)
    assert applied["repointed"] == 1
    assert tables["Place"][0]["governorate"] == "GOV-SOUTH"
    assert tables["Place"][1]["governorate"] == "M-IL-D-RAMAT-NEGEV-REGIONAL-COUNCIL", \
        "--apply never invents a value it cannot prove"


def test_clearing_what_answers_to_nothing_has_to_be_asked_for(monkeypatch, app_path):
    tables = _tables()
    links = _install(monkeypatch, tables, app_path)

    cleared = links.repair(["Place"], clear=True)
    assert cleared["cleared"] == 1
    assert tables["Place"][1]["governorate"] is None
    assert tables["Place"][0]["governorate"] == "GOV-SOUTH", "the provable one was re-pointed"


def test_a_clean_site_has_no_findings(monkeypatch, app_path):
    tables = _tables()
    tables["Place"] = [{"name": "PL-3", "governorate": "GOV-SOUTH"}]
    links = _install(monkeypatch, tables, app_path)
    report = links.audit(["Place"])
    assert report["findings"] == []
    assert report["rows_affected"] == 0


def test_the_fields_come_from_the_apps_own_doctype_files(monkeypatch, app_path):
    """A new administrative field is covered without editing a list here."""
    links = _install(monkeypatch, _tables(), app_path)
    fields = {(doctype, name, target) for doctype, name, target in links.link_fields()}
    assert ("Place", "governorate", "Governorate") in fields
    assert ("Village", "municipality", "Municipality") in fields
    assert ("Person", "nationality", "Country") in fields
    assert not any(target not in links.HIERARCHY for _, _, target in fields)
