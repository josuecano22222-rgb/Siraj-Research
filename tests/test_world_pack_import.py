# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Importing the world pack must never touch what the site already trusts.

It writes its own dataset (``SIRAJ-OFFLINE-WORLD``), marks it complete, and
stops. The active dataset, the browser package and its etag belong to the detail
pack; a coarse worldwide layer taking them over is the one failure mode that
would be invisible until a user clicked Ramallah and got "West Bank".
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest

pytest.importorskip("shapely")

from siraj_research import world_pack


class _D(dict):
    __getattr__ = dict.__getitem__


class _Doc:
    def __init__(self, store, name):
        self._store = store
        self.name = name
        self.calls = []
        self.status = None
        self.index_version = 0
        self.feature_count = 0
        self.flags = SimpleNamespace(ignore_permissions=False)

    def db_set(self, field, value=None, update_modified=False):
        if isinstance(field, dict):
            self._store.update(field)
            self.calls.extend(field)
        else:
            self._store[field] = value
            self.calls.append(field)

    def reload(self):
        pass

    def save(self, ignore_permissions=False):
        self._store["saved"] = self.name


class _DB:
    def __init__(self, store):
        self.store = store
        self.rows: list = []
        self.commits = 0
        self.rolled_back = 0

    def exists(self, doctype, name=None, *args, **kwargs):
        return None

    def get_value(self, *args, **kwargs):
        return None

    def set_value(self, doctype, name, values):
        self.store.update(values)

    def get_all(self, doctype, filters=None, pluck=None, limit_page_length=None, **kwargs):
        dataset = (filters or {}).get("dataset")
        return [row[2] for row in self.rows if row[0] == dataset]

    def count(self, doctype, filters=None, **kwargs):
        dataset = (filters or {}).get("dataset")
        return len([row for row in self.rows if row[0] == dataset])

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rolled_back += 1


@pytest.fixture()
def bench(monkeypatch):
    store: dict = {}
    written: list = []

    frappe = types.ModuleType("frappe")
    frappe._dict = _D
    frappe.db = _DB(store)
    frappe.get_single = lambda doctype: SimpleNamespace(
        active_boundary_dataset="SIRAJ-OFFLINE-ADMIN")
    frappe.throw = lambda msg, exc=None, **kw: (_ for _ in ()).throw((exc or Exception)(msg))
    frappe.utils = SimpleNamespace(now=lambda: "2026-12-03 00:00:00")
    frappe.new_doc = lambda doctype: _Doc(store, doctype)
    frappe.get_doc = lambda doctype, name=None: _Doc(store, name or doctype)
    frappe.log_error = lambda *a, **k: None
    frappe.whitelist = lambda *a, **k: (lambda fn: fn)
    frappe.get_all = frappe.db.get_all
    frappe.local = SimpleNamespace(site="test.site")
    frappe.session = SimpleNamespace(user="admin@example.com")
    frappe.get_roles = lambda *a, **k: ["System Manager"]
    frappe.has_permission = lambda *a, **k: True
    frappe.get_meta = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    monkeypatch.setattr(world_pack, "frappe", frappe, raising=False)

    from siraj_research import geo_import

    def _fake_upsert(dataset, level, record, store_geojson=True):
        written.append((dataset, level, record["pcode"], record.get("country")))
        frappe.db.rows.append((dataset, level, record["pcode"], record.get("country")))
        assert store_geojson is False, "a DB-only fallback must not write geojson blobs"
        return True

    monkeypatch.setattr(geo_import, "_upsert_admin_boundary", _fake_upsert)
    monkeypatch.setattr(world_pack, "_country_names", lambda: {"JP": "Japan", "IL": "Israel"})
    real_iter = world_pack.iter_features
    monkeypatch.setattr(world_pack, "iter_features",
                        lambda levels=None: _head(real_iter(levels), 24))
    return SimpleNamespace(store=store, written=written, frappe=frappe, db=frappe.db)


def _head(iterator, count):
    for index, item in enumerate(iterator):
        if index >= count:
            return
        yield item


def test_the_import_writes_its_own_dataset_and_leaves_active_alone(bench):
    result = world_pack.import_world_pack(force=True)
    assert result["dataset"] == "SIRAJ-OFFLINE-WORLD"
    assert result["feature_count"] == len(bench.written) == 24
    assert {row[0] for row in bench.written} == {"SIRAJ-OFFLINE-WORLD"}
    assert result["active_dataset"] == "SIRAJ-OFFLINE-ADMIN"
    assert bench.store["import_status"] == "Complete"
    assert bench.store["feature_count"] == 24
    assert bench.store["index_version"] == 1
    assert "natural-earth" in bench.store["import_log"].lower() or \
        "Natural Earth" in bench.store["import_log"]


def test_country_names_are_documents_or_none_never_raw_codes(bench):
    """`country` is a Link: a bare "JP" would fail validation on insert."""
    world_pack.import_world_pack(force=True)
    countries = {row[3] for row in bench.written}
    assert countries <= {"Japan", "Israel", None}
    assert not {c for c in countries if c and len(c) == 2}


def test_the_import_never_exports_or_activates(bench):
    """No package rebuild: the browser payload must stay the detail pack."""
    world_pack.import_world_pack(force=True)
    assert not hasattr(world_pack, "_export_package")
    assert not hasattr(world_pack, "_activate")
    assert "geo_package" not in world_pack.__dict__


def test_a_corrupt_pack_is_refused_before_anything_is_written(bench, monkeypatch):
    monkeypatch.setattr(world_pack, "verify_pack",
                        lambda: {"ok": False, "problems": ["sha mismatch"]})
    with pytest.raises(Exception, match="corrupt"):
        world_pack.import_world_pack(force=True)
    assert bench.written == []
    assert bench.store.get("import_status") is None


def test_a_failed_import_is_marked_failed_and_committed(bench, monkeypatch):
    from siraj_research import geo_import

    def _boom(*args, **kwargs):
        raise RuntimeError("disk full")

    monkeypatch.setattr(geo_import, "_upsert_admin_boundary", _boom)
    with pytest.raises(RuntimeError, match="disk full"):
        world_pack.import_world_pack(force=True)
    assert bench.store["import_status"] == "Failed"
    assert bench.db.rolled_back == 1


def test_a_chunked_import_resumes_instead_of_starting_over(bench):
    """The bench may take minutes per chunk; every chunk must add, not redo."""
    first = world_pack.import_world_pack(force=True, limit=10)
    assert first["status"] == "Running"
    assert first["written"] == 10
    assert bench.store["import_status"] == "Running"

    second = world_pack.import_world_pack(limit=10)
    assert second["written"] == 10, "the second chunk rewrote the first 10 polygons"
    assert second["skipped"] == 10
    # `remaining` is measured against the real pack (4 727), not this 24-row slice.
    assert second["remaining"] == 4_727 - 20, second["remaining"]
    assert len({row[2] for row in bench.db.rows}) == 20

    last = world_pack.import_world_pack()
    assert last["feature_count"] == 24
    assert last["skipped"] == 20
    assert bench.store["import_status"] == "Complete"


@pytest.mark.parametrize("status, expected", [("Running", None), ("Failed", None),
                                              ("Complete", "SIRAJ-OFFLINE-WORLD")])
def test_only_a_complete_world_layer_answers_a_click(bench, status, expected):
    """A half-imported world layer must not answer: mid-import clicks stay on the detail pack."""
    import importlib

    bench.frappe.db.exists = lambda *a, **k: True
    bench.frappe.db.get_value = lambda *a, **k: {"import_status": status,
                                                "index_version": 1}
    geo_resolve = importlib.import_module("siraj_research.api.geo_resolve")
    importlib.reload(geo_resolve)
    assert geo_resolve._world_dataset({"active_dataset": "SIRAJ-OFFLINE-ADMIN"}) == expected
    assert geo_resolve._world_dataset({"active_dataset": "SIRAJ-OFFLINE-WORLD"}) is None
