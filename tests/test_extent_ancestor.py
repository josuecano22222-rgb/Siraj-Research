# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Selecting a unit below the geometry depth must not be a dead end.

v2.7 answered ``found: false`` for a village — true, and useless: the form went
blank and the operator learned nothing. v2.8 answers with the nearest ancestor
that *does* have a polygon, names it, draws it dashed, and states how deep the
boundary data reaches. These tests pin that behaviour and, just as importantly,
that the answer still refuses to invent a boundary for the unit asked about.
"""

from __future__ import annotations

import sys
import types
from types import SimpleNamespace

import pytest

from siraj_research.api import geo_extent as ge


class _Db:
    """Just enough site: boundary rows by pcode, catalogued records by pcode."""

    def __init__(self, boundaries, records):
        self.boundaries = boundaries      # pcode → level
        self.records = records            # (doctype, pcode) → row
        self.reads = []

    def get_value(self, doctype, filters, fields=None, as_dict=False, **kwargs):
        if isinstance(filters, dict):
            code = filters.get("pcode")
            row = self.records.get((doctype, code))
        else:
            row = None
        self.reads.append((doctype, code if isinstance(filters, dict) else filters))
        return row

    def exists(self, doctype, filters=None, **kwargs):
        if isinstance(filters, dict) and "pcode" in filters:
            spec = filters["pcode"]
            level = filters.get("level")
            if isinstance(spec, list) and spec and spec[0] == "like":
                prefix = spec[1].rstrip("%")
                return any(p.startswith(prefix) and self.boundaries[p] == level
                           for p in self.boundaries)
            return spec in self.boundaries
        return False


def _install(monkeypatch, boundaries, records, active="SIRAJ-OFFLINE-ADMIN"):
    db = _Db(boundaries, records)
    frappe = types.ModuleType("frappe")
    frappe.db = db
    frappe.local = SimpleNamespace(site="test.site")
    frappe.get_single = lambda doctype: SimpleNamespace(active_boundary_dataset=active)
    frappe.has_permission = lambda *a, **k: True
    frappe.whitelist = lambda *a, **k: (lambda fn: fn)
    frappe.throw = lambda *a, **k: None

    def get_all(doctype, filters=None, fields=None, **kwargs):
        filters = filters or {}
        if doctype == "Admin Boundary":
            code = filters.get("pcode")
            if isinstance(code, str) and code in boundaries:
                return [{"name": code, "pcode": code, "level": boundaries[code],
                         "dataset": active, "name_en": code, "name_ar": None,
                         "country": None, "bbox": None,
                         "bbox_min_lon": 35.0, "bbox_min_lat": 31.0,
                         "bbox_max_lon": 36.0, "bbox_max_lat": 32.0}]
            return []
        if doctype == "Governorate":
            return []
        return []

    frappe.get_all = get_all
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    monkeypatch.setattr(ge, "frappe", frappe, raising=False)
    return db


def _district(pcode="PS-RBH-X", governorate="PS-RBH"):
    return {"name": pcode, "pcode": pcode, "label_en": "Somewhere",
            "label_ar": "مكان", "governorate": governorate}


def _governorate(pcode="PS-RBH"):
    return {"name": pcode, "pcode": pcode, "label_en": "Ramallah",
            "label_ar": "رام الله", "country": "Palestine"}


def test_a_village_falls_back_to_its_governorate_and_says_so(monkeypatch):
    _install(monkeypatch,
             boundaries={"PS-RBH": 1},
             records={("District", "PS-RBH-X"): _district(),
                      ("Governorate", "PS-RBH"): _governorate()})
    payload = ge.resolve_extent("PS-RBH-X")
    assert payload["found"] is False
    assert payload["reason"] == "no_geometry_for_code"
    assert payload["geometry"] is False
    assert payload["record"]["doctype"] == "District"
    assert payload["record"]["pcode"] == "PS-RBH-X"
    # The map still has something true to show, and names the step up.
    assert payload["fallback"]["found"] is True
    assert payload["fallback"]["pcode"] == "PS-RBH"
    assert payload["fallback"]["via"] == "ancestor"
    assert payload["fallback"]["levels_up"] == 1
    assert payload["fallback"]["requested"] == "PS-RBH-X"
    assert len(payload["fallback"]["bbox"]) == 4
    # …and it still refuses to pretend the unit itself has a boundary.
    assert payload["bbox"] is None and payload["center"] is None


def test_a_unit_with_no_ancestor_geometry_is_still_an_honest_dead_end(monkeypatch):
    _install(monkeypatch, boundaries={}, records={("District", "ZZ-1"): _district("ZZ-1", "")})
    payload = ge.resolve_extent("ZZ-1")
    assert payload["found"] is False
    assert "fallback" not in payload
    assert payload["record"]["pcode"] == "ZZ-1"


def test_an_unknown_code_stays_unknown(monkeypatch):
    _install(monkeypatch, boundaries={}, records={})
    payload = ge.resolve_extent("ZZ-99")
    assert payload["found"] is False
    assert payload["reason"] == "no_geometry_for_code"
    assert "record" not in payload


def test_the_fallback_reports_the_depth_frontier(monkeypatch):
    """The note that turns 'empty field' into 'explained field'."""
    from siraj_research import geo_depth

    geo_depth.clear_cache()  # geometry levels are cached per process
    _install(monkeypatch,
             boundaries={"PS-RBH": 1},
             records={("District", "PS-RBH-X"): _district(),
                      ("Governorate", "PS-RBH"): _governorate()})
    depth = ge.resolve_extent("PS-RBH-X")["depth"]
    assert depth["proof_depth"] == 1
    assert depth["frontier"]["level"] == 3
    assert depth["frontier"]["catalogued"] >= 0
    assert depth["declared"] == [0, 1, 3, 4]
    assert depth["configured"] is True


def test_the_walk_prefers_the_link_and_falls_back_to_the_code(monkeypatch):
    """A record without a parent Link still climbs through its own P-code."""
    record = {"name": "PS-RBH-X-Y", "pcode": "PS-RBH-X-Y", "label_en": "Deep",
              "label_ar": None, "governorate": None}
    _install(monkeypatch, boundaries={"PS-RBH": 1},
             records={("Village", "PS-RBH-X-Y"): record})
    payload = ge.resolve_extent("PS-RBH-X-Y")
    assert payload["record"]["doctype"] == "Village"
    assert payload["fallback"]["pcode"] == "PS-RBH"


@pytest.mark.parametrize("code", ["PS-RBH-X"])
def test_the_fallback_is_bounded(monkeypatch, code):
    """No infinite climb: the walk is capped and returns None when exhausted."""
    chain = {("District", code): _district(code, "PS-RBH")}
    _install(monkeypatch, boundaries={}, records=chain)
    assert ge._ancestor_with_geometry(code) is None
