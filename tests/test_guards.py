# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""A checkout older than the database must not be allowed to migrate it.

The guard is small on purpose: it compares the columns each DocType JSON defines
with the columns the site actually has, and refuses *before* Frappe's schema sync
runs. These tests pin the three cases that matter — a healthy site passes, a
stale checkout is stopped with a message that says what to do, and the refusal
has a documented way out.
"""

from __future__ import annotations

import importlib
import json
import sys
import types

import pytest


class _ValidationError(Exception):
    pass


class _Db:
    def __init__(self, columns: dict[str, list[str]], rows: dict[str, int] | None = None,
                 custom: dict[str, list[str]] | None = None):
        self.columns = columns
        self.rows = rows or {}
        self.custom = custom or {}

    def sql(self, query, values=None, as_list=False):
        if "tabCustom Field" in query:
            return [(field,) for field in self.custom.get((values or ("",))[0], [])]
        raise AssertionError(query)

    def table_exists(self, doctype):
        return doctype in self.columns

    def get_table_columns(self, doctype):
        return list(self.columns[doctype])

    def count(self, doctype, filters=None):
        return self.rows.get(doctype, 0)


def _install(monkeypatch, tmp_path, columns, rows=None, conf=None, custom=None):
    frappe = types.ModuleType("frappe")
    frappe.ValidationError = _ValidationError
    frappe.db = _Db(columns, rows, custom)
    frappe.conf = conf if conf is not None else {}
    # like frappe.get_app_path: the first argument names the app, the rest is
    # a sub-path inside it.
    frappe.get_app_path = lambda app_name, *parts: str(tmp_path.joinpath(*parts))

    def _throw(message, exception=_ValidationError):
        raise exception(message)

    frappe.throw = _throw
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    for name in ("siraj_research.guards",):
        sys.modules.pop(name, None)
    guards = importlib.import_module("siraj_research.guards")
    monkeypatch.setattr(guards, "frappe", frappe, raising=False)
    return guards, frappe


def _write_doctype(tmp_path, doctype, fields):
    slug = doctype.lower().replace(" ", "_")
    folder = tmp_path / "siraj_research" / "doctype" / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{slug}.json").write_text(
        json.dumps({"name": doctype, "fields": [{"fieldname": f} for f in fields]}), "utf-8")


def _seed_app(tmp_path, fields=("pcode", "parent_pcode", "label_en", "source_kind")):
    for doctype in ("Governorate", "District", "Admin Boundary", "Country",
                    "Municipality", "Village", "Community"):
        _write_doctype(tmp_path, doctype, fields)


def test_a_site_that_matches_the_checkout_migrates(monkeypatch, tmp_path):
    _seed_app(tmp_path)
    guards, _ = _install(
        monkeypatch, tmp_path,
        {"Governorate": ["name", "pcode", "parent_pcode", "label_en", "source_kind"]},
        rows={"Governorate": 3192})
    assert guards.stale_columns() == []
    guards.before_migrate()  # must not raise


def test_an_older_checkout_is_stopped_before_any_schema_sync(monkeypatch, tmp_path):
    """The 2.2.0 checkout against a 2.9.1 database: columns the data is in."""
    _seed_app(tmp_path, fields=("pcode",))
    guards, _ = _install(
        monkeypatch, tmp_path,
        {"Governorate": ["name", "pcode", "parent_pcode", "label_en",
                         "source_kind", "source_feature_id"]},
        rows={"Governorate": 3192})

    stale = dict(guards.stale_columns())
    assert set(stale["Governorate"]) == {"parent_pcode", "label_en", "source_kind",
                                         "source_feature_id"}
    with pytest.raises(_ValidationError) as caught:
        guards.before_migrate()
    message = str(caught.value)
    assert "older than the database" in message
    assert "source_feature_id" in message
    assert "allow_siraj_downgrade" in message
    assert "git reset --hard" in message
    # A-18: the recovery command must not name a stale session branch —
    # following it could leave the checkout older than the database again.
    assert "arena/" not in message


def test_a_column_a_site_added_itself_is_not_a_downgrade(monkeypatch, tmp_path):
    """Custom fields are somebody's work, and Frappe keeps them on every migrate."""
    _seed_app(tmp_path, fields=("pcode",))
    guards, _ = _install(
        monkeypatch, tmp_path,
        {"Governorate": ["name", "pcode", "parent_pcode", "label_en", "custom_code",
                         "custom_note", "custom_rank"]},
        rows={"Governorate": 3192},
        custom={"Governorate": ["custom_code", "custom_note", "custom_rank"]})
    assert guards.stale_columns() == []


def test_one_removed_field_is_not_a_downgrade(monkeypatch, tmp_path):
    _seed_app(tmp_path, fields=("pcode", "parent_pcode", "label_en"))
    guards, _ = _install(
        monkeypatch, tmp_path,
        {"Governorate": ["name", "pcode", "parent_pcode", "label_en", "source_kind"]},
        rows={"Governorate": 3192})
    assert guards.stale_columns() == []


def test_an_empty_table_never_blocks_a_migration(monkeypatch, tmp_path):
    _seed_app(tmp_path, fields=("pcode",))
    guards, _ = _install(
        monkeypatch, tmp_path,
        {"Governorate": ["name", "pcode", "parent_pcode", "label_en", "source_kind"]},
        rows={"Governorate": 0})
    assert guards.stale_columns() == []


def test_the_refusal_has_a_documented_way_out(monkeypatch, tmp_path):
    _seed_app(tmp_path, fields=("pcode",))
    guards, _ = _install(
        monkeypatch, tmp_path,
        {"Governorate": ["name", "pcode", "parent_pcode", "label_en", "source_kind"]},
        rows={"Governorate": 3192},
        conf={"allow_siraj_downgrade": 1})
    assert guards.stale_columns(), "the evidence is still there"
    guards.before_migrate()  # the operator asked for it


def test_a_missing_doctype_json_never_blocks_a_migration(monkeypatch, tmp_path):
    """Cannot tell is not the same as stale."""
    guards, _ = _install(
        monkeypatch, tmp_path,
        {"Governorate": ["name", "pcode", "parent_pcode", "label_en", "source_kind"]},
        rows={"Governorate": 3192})
    assert guards.stale_columns() == []
    guards.before_migrate()


def test_the_hook_is_wired_before_the_schema_sync():
    """Frappe runs `before_migrate` in pre_schema_updates, before any DocType sync."""
    import ast
    from pathlib import Path

    hooks = Path("siraj_research/hooks.py").read_text("utf-8")
    tree = ast.parse(hooks)
    assigned = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name):
                try:
                    assigned[target.id] = ast.literal_eval(node.value)
                except ValueError:
                    continue
    assert assigned["before_migrate"] == "siraj_research.guards.before_migrate"
    module, _, function = assigned["before_migrate"].rpartition(".")
    assert callable(getattr(importlib.import_module(module), function))
