"""An unset coordinate must fall through to the linked Place, not to 0, 0."""

import importlib.util
import sys
import types
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "siraj_research/api/map_relations.py"
RECORDS = {
    ("Person", "PER-1"): {"display_name": "Born in Mosul", "latitude": 0.0, "longitude": 0.0,
                          "birthplace": "PLC-MOSUL"},
    ("Person", "PER-2"): {"display_name": "No location at all", "latitude": 0.0, "longitude": 0.0,
                          "birthplace": "PLC-BLANK"},
    ("Person", "PER-3"): {"display_name": "Own location", "latitude": 51.48, "longitude": 0.0,
                          "birthplace": "PLC-MOSUL"},
    ("Place", "PLC-MOSUL"): {"latitude": 36.34, "longitude": 43.13},
    ("Place", "PLC-BLANK"): {"latitude": 0.0, "longitude": 0.0},
}


@pytest.fixture
def map_relations(monkeypatch):
    frappe = types.ModuleType("frappe")
    frappe._ = lambda text: text
    frappe.whitelist = lambda *args, **kwargs: lambda fn: fn
    frappe.has_permission = lambda *args, **kwargs: True
    frappe.get_meta = lambda doctype: types.SimpleNamespace(fields=[
        types.SimpleNamespace(fieldname=field)
        for field in ("display_name", "latitude", "longitude", "birthplace")])
    row = type("Row", (dict,), {"__getattr__": dict.get})
    frappe.get_cached_value = lambda doctype, name, fields, as_dict=False: row(RECORDS[doctype, name])
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    spec = importlib.util.spec_from_file_location("map_relations_locations_under_test", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name, point, source, unmapped", [
    ("PER-1", (36.34, 43.13), "inferred:Place", 0),
    ("PER-2", (None, None), None, 1),
    ("PER-3", (51.48, 0.0), "direct", 0),
])
def test_node_location(map_relations, name, point, source, unmapped):
    missing = []
    node = map_relations._node_record("Person", name, missing, hops=0)
    assert (node["latitude"], node["longitude"]) == point
    assert node["location_source"] == source
    assert len(missing) == unmapped
