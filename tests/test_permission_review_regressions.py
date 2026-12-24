"""Focused stub regressions for authorization gaps found during source review.

These exercise the guards and handler functions, not Frappe's HTTP router,
permission engine, database, or an installed site. Bench-backed counterparts
are added to ``siraj_research/tests`` where appropriate.
"""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


class PermissionDenied(Exception):
    pass


class MissingDocument(Exception):
    pass


def _frappe_stub(*, user="researcher@example.test"):
    frappe = types.ModuleType("frappe")
    frappe.PermissionError = PermissionDenied
    frappe.ValidationError = type("ValidationError", (Exception,), {})
    frappe.exceptions = types.SimpleNamespace(DoesNotExistError=MissingDocument)
    frappe.session = types.SimpleNamespace(user=user)
    frappe.get_hooks = lambda name, default=None: {"*": ["another_app.check"]}
    frappe.request = None
    frappe.form_dict = {}
    frappe._ = lambda text, *args: text
    frappe.whitelist = lambda *args, **kwargs: lambda fn: fn

    def throw(message, exception=None):
        raise (exception or Exception)(message)

    frappe.throw = throw
    return frappe


def _load(path: str, module_name: str, monkeypatch, frappe):
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    # Werkzeug ships with Frappe and is not installed in the pure-Python gate.
    wrappers = types.ModuleType("werkzeug.wrappers")
    wrappers.Response = type("Response", (), {})
    monkeypatch.setitem(sys.modules, "werkzeug", types.ModuleType("werkzeug"))
    monkeypatch.setitem(sys.modules, "werkzeug.wrappers", wrappers)
    spec = importlib.util.spec_from_file_location(module_name, ROOT / path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_natural_earth_provision_requires_pack_write_permission(monkeypatch):
    frappe = _frappe_stub()
    checks = []
    frappe.has_permission = lambda doctype, ptype="read", **kwargs: (
        checks.append((doctype, ptype, kwargs)) or ptype == "read"
    )
    module = _load(
        "siraj_research/api/natural_earth_vector.py",
        "natural_earth_vector_permission_test",
        monkeypatch,
        frappe,
    )
    provision_pack = Mock(side_effect=AssertionError("must not provision"))
    monkeypatch.setattr(module.nev, "provision_pack", provision_pack)

    with pytest.raises(PermissionDenied):
        module.provision()

    assert ("Natural Earth Vector Pack", "write", {}) in checks
    provision_pack.assert_not_called()


def test_natural_earth_legacy_route_rejects_synchronous_work_for_admin(monkeypatch):
    frappe = _frappe_stub(user="Administrator")
    frappe.has_permission = lambda *args, **kwargs: True
    module = _load(
        "siraj_research/api/natural_earth_vector.py",
        "natural_earth_vector_retired_provision_test",
        monkeypatch,
        frappe,
    )
    provision_pack = Mock(side_effect=AssertionError("must not provision"))
    monkeypatch.setattr(module.nev, "provision_pack", provision_pack)

    with pytest.raises(frappe.ValidationError, match="Synchronous provisioning is disabled"):
        module.provision()

    provision_pack.assert_not_called()


def test_location_cascade_checks_the_selected_document_permission(monkeypatch):
    frappe = _frappe_stub()
    target = types.SimpleNamespace(
        doctype="Person",
        get=lambda field: {"latitude": 31.5, "longitude": 34.4}.get(field),
    )
    checks = []

    def has_permission(doctype, ptype="read", doc=None, **kwargs):
        checks.append((doctype, ptype, doc))
        return doc is None and doctype == "Place" and ptype == "read"

    frappe.has_permission = has_permission
    frappe.get_doc = Mock(return_value=target)
    module = _load(
        "siraj_research/api/location_cascade.py",
        "location_cascade_permission_test",
        monkeypatch,
        frappe,
    )
    module.resolve_chain = Mock(side_effect=AssertionError("must not resolve private coords"))

    hidden = module.resolve_location_chain(
        place_doctype="Person", place_name="PERSON-SECRET", create_missing=0
    )
    missing = module.resolve_location_chain(
        place_doctype="Person", place_name="PERSON-MISSING", create_missing=0
    )

    assert hidden == missing == {
        "error": "Place not found",
        "levels": [],
        "by_field": {},
        "gaps": [],
        "warnings": ["place_not_found"],
    }
    assert ("Person", "read", "PERSON-SECRET") in checks
    assert ("Person", "read", "PERSON-MISSING") in checks
    frappe.get_doc.assert_not_called()
    module.resolve_chain.assert_not_called()


def test_geo_extent_hides_unreadable_named_record_as_not_found(monkeypatch):
    frappe = _frappe_stub()
    readable = {"Place": {"PLC-GD"}}

    def has_permission(doctype, ptype="read", doc=None, **kwargs):
        if doc is None:
            return doctype == "Place" and ptype == "read"
        return ptype == "read" and doc in readable.get(doctype, set())

    class FakeDB:
        def exists(self, doctype, name):
            return (doctype, name) == ("Place", "PLC-GD")

        def get_value(self, doctype, name, fields, as_dict=False):
            assert (doctype, name) == ("Place", "PLC-GD")
            return {field: None for field in fields}

    frappe.has_permission = has_permission
    frappe.db = FakeDB()
    module = _load(
        "siraj_research/api/geo_extent.py",
        "geo_extent_permission_test",
        monkeypatch,
        frappe,
    )

    allowed = module.admin_extent(doctype="Place", name="PLC-GD")
    hidden = module.admin_extent(doctype="Place", name="PLC-GC-SECRET")
    missing = module.admin_extent(doctype="Place", name="PLC-NOT-FOUND")

    assert allowed["reason"] == "no_code"
    assert hidden["reason"] == missing["reason"] == "document_not_found"
    assert hidden["found"] is missing["found"] is False


class _HierarchyDoc:
    doctype = "Governorate"

    def __init__(self):
        self.values = {
            "latitude": None,
            "longitude": None,
            "pcode": None,
            "bbox": None,
            "source_dataset": None,
            "boundary": None,
        }
        self.saved = []

    def __getattr__(self, field):
        if field in self.values:
            return self.values[field]
        raise AttributeError(field)

    def get(self, field):
        return self.values.get(field)

    def set(self, field, value):
        self.values[field] = value

    def save(self, *args, **kwargs):
        self.saved.append((args, kwargs))


class _HierarchyDB:
    def exists(self, doctype, name):
        return "GOV-1" if doctype == "Governorate" and name == "GOV-1" else None


def _configure_hierarchy(monkeypatch, allowed):
    from siraj_research import geo_hierarchy

    doc = _HierarchyDoc()
    checks = []
    frappe = types.SimpleNamespace(
        db=_HierarchyDB(),
        get_doc=lambda doctype, name: doc,
        has_permission=lambda doctype, ptype="read", doc=None, **kwargs: (
            checks.append((doctype, ptype, doc)) or allowed
        ),
    )
    monkeypatch.setattr(geo_hierarchy, "frappe", frappe)
    entry = {"doctype": "Governorate", "code": "GOV-1", "pcode": "PS-GZA"}
    return geo_hierarchy, doc, checks, entry


def test_hierarchy_upsert_does_not_mutate_existing_row_without_write(monkeypatch):
    module, doc, checks, entry = _configure_hierarchy(monkeypatch, allowed=False)
    result = module.upsert_level(entry, None, lat=31.5, lon=34.4)

    assert result == {
        "code": "GOV-1",
        "name": "GOV-1",
        "status": "existing",
        "reason": "no_write_permission",
    }
    assert doc.values == {
        "latitude": None,
        "longitude": None,
        "pcode": None,
        "bbox": None,
        "source_dataset": None,
        "boundary": None,
    }
    assert doc.saved == []
    assert checks == [("Governorate", "write", doc)]


def test_hierarchy_upsert_saves_only_after_write_check_without_bypass(monkeypatch):
    module, doc, checks, entry = _configure_hierarchy(monkeypatch, allowed=True)
    result = module.upsert_level(entry, None, lat=31.5, lon=34.4)

    assert result["status"] == "existing"
    assert checks == [("Governorate", "write", doc)]
    assert doc.values["latitude"] == 31.5
    assert doc.values["longitude"] == 34.4
    assert doc.values["pcode"] == "PS-GZA"
    assert doc.saved == [((), {})], "save() must retain Frappe's own permission check"


def test_boundary_link_does_not_bypass_target_write_permission(monkeypatch):
    from siraj_research import geo_hierarchy

    class Boundary:
        linked_hierarchy_doctype = None
        linked_hierarchy = None

        def __init__(self):
            self.saved = []

        def save(self, *args, **kwargs):
            self.saved.append((args, kwargs))

    boundary = Boundary()
    frappe = types.SimpleNamespace(
        db=types.SimpleNamespace(exists=lambda doctype, name: doctype == "Admin Boundary"),
        get_doc=lambda doctype, name: boundary,
        has_permission=lambda doctype, ptype="read", doc=None: False,
    )
    monkeypatch.setattr(geo_hierarchy, "frappe", frappe)

    geo_hierarchy._link_boundary("BND-1", "Governorate", "GOV-1")

    assert boundary.linked_hierarchy_doctype is None
    assert boundary.linked_hierarchy is None
    assert boundary.saved == []


def test_readable_rows_filters_custom_denials_and_caps_visible_results(monkeypatch):
    frappe = _frappe_stub()
    rows = [
        {"name": "A-SECRET", "title": "Denied A"},
        {"name": "B-VISIBLE", "title": "Visible B"},
        {"name": "C-SECRET", "title": "Denied C"},
        {"name": "D-VISIBLE", "title": "Visible D"},
        {"name": "E-VISIBLE", "title": "Visible E"},
    ]
    calls = []

    def has_permission(doctype, ptype="read", doc=None, throw=False, **kwargs):
        return ptype == "read" and (doc is None or "SECRET" not in doc)

    def get_list(doctype, **kwargs):
        calls.append(kwargs)
        start = kwargs["limit_start"]
        size = kwargs["limit_page_length"]
        return rows[start : start + size]

    frappe.has_permission = has_permission
    frappe.get_list = get_list
    module = _load(
        "siraj_research/report_access.py",
        "report_access_permission_test",
        monkeypatch,
        frappe,
    )
    or_filters = [["place", "=", "PLC-GD"]]

    visible = list(
        module.readable_rows(
            "Person",
            ["title"],
            filters={"docstatus": ("<", 2)},
            page_size=2,
            or_filters=or_filters,
            max_rows=2,
        )
    )

    assert [row["name"] for row in visible] == ["B-VISIBLE", "D-VISIBLE"]
    assert [call["limit_start"] for call in calls] == [0, 2]
    assert all(call["or_filters"] == or_filters for call in calls)


def test_entity_profile_inbound_samples_check_each_document(monkeypatch):
    frappe = _frappe_stub()
    frappe.__path__ = []
    checks = []

    def has_permission(doctype, ptype="read", doc=None, **kwargs):
        checks.append((doctype, ptype, doc))
        return doc is None and ptype == "read"

    def get_meta(doctype):
        return types.SimpleNamespace(get_title_field=lambda: "display_name")

    def get_list(doctype, **kwargs):
        if doctype == "Person":
            return [{"name": "PERSON-CUSTOM-HOOK-SECRET", "display_name": "Hook Secret"}]
        return []

    frappe.has_permission = has_permission
    frappe.get_meta = get_meta
    frappe.get_list = get_list
    model = types.ModuleType("frappe.model")
    model.__path__ = []
    meta = types.ModuleType("frappe.model.meta")
    meta.get_meta = get_meta
    model.meta = meta
    frappe.model = model
    monkeypatch.setitem(sys.modules, "frappe.model", model)
    monkeypatch.setitem(sys.modules, "frappe.model.meta", meta)
    modules = types.ModuleType("frappe.modules")
    modules.scrub = lambda text: text
    monkeypatch.setitem(sys.modules, "frappe.modules", modules)

    access = _load(
        "siraj_research/report_access.py",
        "siraj_research.report_access",
        monkeypatch,
        frappe,
    )
    monkeypatch.setitem(sys.modules, "siraj_research.report_access", access)
    relations = types.ModuleType("siraj_research.api.map_relations")
    relations._relatable_doctypes = lambda: []
    monkeypatch.setitem(sys.modules, "siraj_research.api.map_relations", relations)
    profile = _load(
        "siraj_research/api/entity_profile.py",
        "entity_profile_inbound_permission_test",
        monkeypatch,
        frappe,
    )

    inbound = profile._inbound_links("Place", "PLC-GD")
    person_inbound = next(row for row in inbound if row["doctype"] == "Person")

    assert person_inbound["count"] == 0
    assert person_inbound["sample"] == []
    assert "PERSON-CUSTOM-HOOK-SECRET" not in str(inbound)
    assert ("Person", "read", "PERSON-CUSTOM-HOOK-SECRET") in checks


def test_relationship_profile_returns_same_permission_error_for_hidden_and_missing(monkeypatch):
    frappe = _frappe_stub()
    frappe.PermissionError = PermissionDenied
    frappe.DoesNotExistError = MissingDocument
    frappe.has_permission = lambda doctype, ptype="read", doc=None, throw=False, **kwargs: (
        doctype == "Relationship" and ptype == "read" and doc == "REL-GD"
    )
    frappe.get_doc = Mock(side_effect=AssertionError("unreadable records must not be loaded"))
    model = types.ModuleType("frappe.model")
    model.__path__ = []
    meta = types.ModuleType("frappe.model.meta")
    meta.get_meta = Mock()
    model.meta = meta
    monkeypatch.setitem(sys.modules, "frappe.model", model)
    monkeypatch.setitem(sys.modules, "frappe.model.meta", meta)
    profile = _load(
        "siraj_research/api/relationship_profile.py",
        "relationship_profile_permission_test",
        monkeypatch,
        frappe,
    )

    for name in ("REL-FOREIGN-SECRET", "REL-DOES-NOT-EXIST"):
        with pytest.raises(PermissionDenied, match="not found or not readable"):
            profile.get_relationship_profile(name)

    frappe.get_doc.assert_not_called()


def test_entity_profile_and_audit_hide_missing_names_before_loading(monkeypatch):
    frappe = _frappe_stub()
    frappe.DoesNotExistError = MissingDocument
    frappe.has_permission = lambda doctype, ptype="read", doc=None, throw=False, **kwargs: (
        (_ for _ in ()).throw(MissingDocument("missing"))
        if doc == "PERSON-MISSING"
        else doc is None
    )
    frappe.get_doc = Mock(side_effect=AssertionError("denied rows must not be loaded"))
    frappe.db = types.SimpleNamespace(exists=lambda doctype, name: doctype == "DocType")
    model = types.ModuleType("frappe.model")
    model.__path__ = []
    meta = types.ModuleType("frappe.model.meta")
    meta.get_meta = Mock()
    model.meta = meta
    monkeypatch.setitem(sys.modules, "frappe.model", model)
    monkeypatch.setitem(sys.modules, "frappe.model.meta", meta)
    relations = types.ModuleType("siraj_research.api.map_relations")
    relations._relatable_doctypes = lambda: set()
    monkeypatch.setitem(sys.modules, "siraj_research.api.map_relations", relations)
    access = types.ModuleType("siraj_research.report_access")
    access.readable_rows = lambda *args, **kwargs: iter(())
    monkeypatch.setitem(sys.modules, "siraj_research.report_access", access)

    entity = _load(
        "siraj_research/api/entity_profile.py",
        "entity_profile_missing_permission_test",
        monkeypatch,
        frappe,
    )
    audit = _load(
        "siraj_research/api/audit.py",
        "audit_missing_permission_test",
        monkeypatch,
        frappe,
    )

    for name in ("PERSON-FOREIGN-SECRET", "PERSON-MISSING"):
        with pytest.raises(PermissionDenied):
            entity.get_entity_profile("Person", name)
        with pytest.raises(PermissionDenied):
            audit.collect_history("Person", name)

    frappe.get_doc.assert_not_called()


def test_natural_earth_pack_controller_checks_exact_record_write(monkeypatch):
    frappe = _frappe_stub()
    frappe.__path__ = []
    model = types.ModuleType("frappe.model")
    document = types.ModuleType("frappe.model.document")
    document.Document = type("Document", (), {})
    model.document = document
    frappe.model = model
    monkeypatch.setitem(sys.modules, "frappe.model", model)
    monkeypatch.setitem(sys.modules, "frappe.model.document", document)

    calls = []
    frappe.has_permission = lambda doctype, ptype="read", doc=None, **kwargs: (
        calls.append((doctype, ptype, doc))
        or (doc is None and ptype == "write")
        or (doc is not None and ptype == "read")
    )
    pack_doc = types.SimpleNamespace(doctype="Natural Earth Vector Pack")
    frappe.get_doc = Mock(return_value=pack_doc)
    module = _load(
        "siraj_research/siraj_research/doctype/natural_earth_vector_pack/natural_earth_vector_pack.py",
        "natural_earth_pack_controller_permission_test",
        monkeypatch,
        frappe,
    )

    with pytest.raises(PermissionDenied):
        module._get_writable_pack_doc("PACK-ROW")

    assert ("Natural Earth Vector Pack", "read", pack_doc) in calls
    assert ("Natural Earth Vector Pack", "write", pack_doc) in calls
    frappe.get_doc.assert_called_once_with("Natural Earth Vector Pack", "PACK-ROW")
