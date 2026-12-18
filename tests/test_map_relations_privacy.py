"""Regression test for opaque references to unreadable relationship endpoints."""

import importlib.util
import json
import sys
import types
from pathlib import Path


def _field(fieldname, options=""):
    return types.SimpleNamespace(fieldname=fieldname, options=options)


def test_unreadable_endpoint_ids_are_redacted_from_nodes_and_edges(monkeypatch):
    """A readable Relationship must not disclose a foreign target's name."""
    source = Path(__file__).resolve().parents[1] / "siraj_research/api/map_relations.py"
    relationship = {
        "name": "REL-GD",
        "subject_type": "Person",
        "subject": "PER-GD",
        "object_type": "Institution",
        "object": "INST-GC-SECRET",
        "relationship_type": "AFFILIATED",
        "direction": "Directed",
        "start_date": None,
        "end_date": None,
        "description": "Details about INST-GC-SECRET",
        "display_name": "PER-GD → AFFILIATED → INST-GC-SECRET",
    }
    meta_fields = {
        "Relationship": [
            _field("subject_type", "Person\nInstitution"),
            _field("object_type", "Person\nInstitution"),
        ],
        "Person": [
            _field("display_name"), _field("latitude"), _field("longitude"),
            _field("geo_precision"), _field("geocoding_method"),
            _field("geo_uncertainty_m"),
        ],
        "Institution": [
            _field("display_name"), _field("latitude"), _field("longitude"),
            _field("geo_precision"), _field("geocoding_method"),
            _field("geo_uncertainty_m"),
        ],
    }

    def has_permission(doctype, ptype="read", doc=None, throw=False, **kwargs):
        name = getattr(doc, "name", doc)
        return not (doctype == "Institution" and name == "INST-GC-SECRET")

    def get_list(doctype, filters=None, **kwargs):
        if doctype != "Relationship":
            return []
        if filters.get("subject") == ("in", ["PER-GD"]):
            return [relationship]
        return []

    frappe = types.ModuleType("frappe")
    frappe._ = lambda text: text
    frappe.whitelist = lambda *args, **kwargs: lambda fn: fn
    frappe.has_permission = has_permission
    frappe.get_meta = lambda doctype: types.SimpleNamespace(
        fields=meta_fields.get(doctype, []),
        get_field=lambda fieldname: next(
            (field for field in meta_fields.get(doctype, []) if field.fieldname == fieldname),
            None,
        ),
    )
    frappe.get_list = get_list
    frappe.get_cached_value = lambda doctype, name, fields, as_dict=False: {
        "name": name,
        "display_name": "GD Commander",
        "latitude": 31.5,
        "longitude": 34.4,
        "geo_precision": "Exact",
        "geocoding_method": "manual",
        "geo_uncertainty_m": 0,
    } if (doctype, name) == ("Person", "PER-GD") else None
    frappe.log_error = lambda *args, **kwargs: None
    frappe.get_traceback = lambda: ""

    def db_exists(doctype, name):
        if doctype == "DocType":
            return True
        return (doctype, name) == ("Person", "PER-GD") or doctype == "Relationship Type"

    frappe.db = types.SimpleNamespace(
        exists=db_exists,
        get_value=lambda *args, **kwargs: None,
    )
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    spec = importlib.util.spec_from_file_location("map_relations_privacy_under_test", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    payload = module.get_entity_network("Person", "PER-GD", depth=1)
    encoded = json.dumps(payload)
    assert "INST-GC-SECRET" not in encoded

    restricted = next(node for node in payload["nodes"] if node.get("restricted"))
    assert "name" not in restricted
    assert restricted["label"] == "Restricted"
    edge = next(edge for edge in payload["edges"] if edge["name"] == "REL-GD")
    assert edge["target"] == ["Institution", restricted["id"]]
    assert "display_name" not in edge
    assert "description" not in edge
    assert restricted["id"].startswith("restricted:")
