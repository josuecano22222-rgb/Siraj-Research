# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Tests for the coverage-hole resolver fallback + centroid derivation.

Two production bugs these guard against:

* ``geo_resolve._resolve_one`` only built ``admin_chain`` from Admin Boundary
  polygon containment. For coverage holes (no polygon -- e.g. Gaza, whose
  governorates Natural Earth does not ship), the chain was empty, so selecting
  a location did not auto-populate country + governorate and the point was
  reported as "over water". The fallback now pins country + governorate from
  the nearest gazetteer place or the Governorate bbox registry.

* ``map_search`` returned the historic 0.0/0.0 unset pair as a region centroid,
  so selecting an unmatched governorate flew the map to null island (0,0) --
  out at sea. Centroids now treat the zero pair as absent and derive an
  on-land anchor from the gazetteer.
"""

import sys
import types

import pytest


@pytest.fixture()
def geo_resolve(monkeypatch):
    class _PermissionError(Exception):
        pass

    class _ValidationError(Exception):
        pass

    stub = types.ModuleType("frappe")
    stub.PermissionError = _PermissionError
    stub.ValidationError = _ValidationError
    stub.whitelist = lambda *a, **k: (lambda fn: fn)
    stub.has_permission = lambda doctype, ptype="read": True

    def _throw(msg, exc=_ValidationError):
        raise exc(msg)

    stub.throw = _throw
    # A fake db the tests configure per-case.
    stub.db = types.SimpleNamespace(sql=lambda *a, **k: [],
                                    get_value=lambda *a, **k: None,
                                    exists=lambda *a, **k: False)
    monkeypatch.setitem(sys.modules, "frappe", stub)
    import importlib

    from siraj_research.api import geo_resolve as mod
    importlib.reload(mod)
    mod._CACHE.clear()
    return mod


@pytest.fixture()
def map_search(monkeypatch):
    stub = types.ModuleType("frappe")
    stub.whitelist = lambda *a, **k: (lambda fn: fn)
    stub.has_permission = lambda doctype, ptype="read": True
    stub._ = lambda s, *a: s  # translation function used by visualization
    stub.db = types.SimpleNamespace(sql=lambda *a, **k: [])
    monkeypatch.setitem(sys.modules, "frappe", stub)
    import importlib

    from siraj_research.api import map_search as mod
    importlib.reload(mod)
    return mod


def test_governorate_centroid_uses_permission_filtered_gazetteer_rows(map_search, monkeypatch):
    calls = []

    def get_list(doctype, **kwargs):
        calls.append((doctype, kwargs))
        return [{"name": "visible-place", "latitude": 31.5, "longitude": 34.5}]

    monkeypatch.setattr(map_search.frappe, "get_list", get_list, raising=False)
    monkeypatch.setattr(
        map_search, "_settings", lambda: {"gazetteer": "active-gazetteer"}
    )

    assert map_search._governorate_centroid({"pcode": "PS-GZA"}) == ["31.5", "34.5"]
    assert len(calls) == 1
    doctype, query = calls[0]
    assert doctype == "Gazetteer Place"
    # No coordinate filter: a single-zero or confirmed-origin place is a location
    # and must not be dropped by a per-value "!= 0" query (see TestCentroidPair).
    assert query["filters"] == {
        "admin1_pcode": "PS-GZA",
        "dataset": "active-gazetteer",
    }
    assert query["order_by"] == "population desc, name asc"
    assert query["limit_page_length"] == 50


class TestIsoPrefix:
    def test_two_letter_prefix(self, geo_resolve):
        assert geo_resolve._iso_prefix("PS-GZA") == "PS"
        assert geo_resolve._iso_prefix("US-CA") == "US"

    def test_colon_and_dot_separators(self, geo_resolve):
        assert geo_resolve._iso_prefix("PS:GZA") == "PS"
        assert geo_resolve._iso_prefix("PS.GZA") == "PS"

    def test_no_separator_two_letters(self, geo_resolve):
        assert geo_resolve._iso_prefix("PSGZA") == "PS"

    def test_none_or_empty(self, geo_resolve):
        assert geo_resolve._iso_prefix(None) is None
        assert geo_resolve._iso_prefix("") is None
        assert geo_resolve._iso_prefix("X") is None


class TestParseBbox:
    def test_valid_box(self, geo_resolve):
        g = geo_resolve._parse_bbox("1.0,2.0,3.0,4.0")
        assert g is not None
        assert g.bounds == (1.0, 2.0, 3.0, 4.0)

    def test_zero_pair_is_none(self, geo_resolve):
        assert geo_resolve._parse_bbox("0,0,0,0") is None

    def test_malformed_is_none(self, geo_resolve):
        assert geo_resolve._parse_bbox("") is None
        assert geo_resolve._parse_bbox("1,2,3") is None
        assert geo_resolve._parse_bbox("a,b,c,d") is None

    def test_inverted_is_none(self, geo_resolve):
        # W > E is invalid.
        assert geo_resolve._parse_bbox("5,0,1,10") is None


class TestChainBuilders:
    def test_chain_from_governorate(self, geo_resolve):
        gov = {"pcode": "PS-GZA", "name_en": "Gaza City Governorate",
               "name_ar": "غزة", "country": "Palestine"}
        chain = geo_resolve._chain_from_governorate(gov)
        assert chain["country"]["pcode"] == "PS"
        assert chain["country"]["name_en"] == "Palestine"
        assert chain["governorate"]["pcode"] == "PS-GZA"
        assert chain["governorate"]["name_en"] == "Gaza City Governorate"

    def test_chain_from_governorate_without_country_code(self, geo_resolve):
        # A pcode with no clean ISO2 prefix falls back to the country name.
        gov = {"pcode": "123-GZA", "name_en": "Gaza", "name_ar": None,
               "country": "Palestine"}
        chain = geo_resolve._chain_from_governorate(gov)
        assert chain["country"]["pcode"] is None
        assert chain["country"]["name_en"] == "Palestine"

    def test_chain_from_gazetteer(self, geo_resolve):
        geo_resolve.frappe.db.get_value = lambda *a, **k: {
            "label_en": "Gaza City Governorate", "label_ar": "غزة"}
        place = {"admin1_pcode": "PS-GZA", "country": "Palestine"}
        chain = geo_resolve._chain_from_gazetteer(place)
        assert chain["country"]["pcode"] == "PS"
        assert chain["governorate"]["pcode"] == "PS-GZA"
        assert chain["governorate"]["name_en"] == "Gaza City Governorate"

    def test_chain_from_gazetteer_without_admin1(self, geo_resolve):
        assert geo_resolve._chain_from_gazetteer({"country": "X"}) is None


class TestGovernorateBboxTree:
    def test_tree_hit_returns_smallest_containing(self, geo_resolve):
        rows = [
            {"name": "G1", "pcode": "PS-GZA", "label_en": "Gaza",
             "label_ar": None, "country": "Palestine",
             "bbox": "34.0,31.0,35.0,32.0"},
            {"name": "G2", "pcode": "PS-NGZ", "label_en": "North Gaza",
             "label_ar": None, "country": "Palestine",
             "bbox": "34.2,31.2,34.6,31.6"},
        ]
        geo_resolve.frappe.db.sql = lambda *a, **k: rows
        entry = geo_resolve._governorate_bbox_tree()
        assert entry is not None and entry["tree"] is not None
        # A point inside both boxes -> the smaller (North Gaza) wins.
        pt = geo_resolve.shapely.geometry.Point(34.4, 31.4)
        assert geo_resolve._governorate_bbox_hit(pt)["pcode"] == "PS-NGZ"
        # A point only in the larger box -> Gaza.
        pt2 = geo_resolve.shapely.geometry.Point(34.1, 31.1)
        assert geo_resolve._governorate_bbox_hit(pt2)["pcode"] == "PS-GZA"
        # A point outside all boxes -> None.
        pt3 = geo_resolve.shapely.geometry.Point(10.0, 10.0)
        assert geo_resolve._governorate_bbox_hit(pt3) is None


class TestCoverageHoleChain:
    def test_gazetteer_fallback_wins(self, geo_resolve):
        # No governorate bbox matches, but a gazetteer place carries admin1.
        geo_resolve.frappe.db.sql = lambda *a, **k: []  # no governorate rows
        geo_resolve._nearest_gazetteer = lambda *a, **k: {
            "admin1_pcode": "PS-GZA", "country": "Palestine",
            "name_en": "Gaza", "name_ar": None}
        geo_resolve.frappe.db.get_value = lambda *a, **k: {
            "label_en": "Gaza City Governorate", "label_ar": "غزة"}
        chain, place, prov = geo_resolve._coverage_hole_chain(31.5, 34.47,
                                                              {"gazetteer_dataset": "G", "reverse_max_m": 5000})
        assert prov == ["gazetteer_chain"]
        assert chain["governorate"]["pcode"] == "PS-GZA"
        assert place is not None

    def test_governorate_bbox_fallback(self, geo_resolve):
        geo_resolve._nearest_gazetteer = lambda *a, **k: None
        geo_resolve.frappe.db.sql = lambda *a, **k: [
            {"name": "G1", "pcode": "PS-GZA", "label_en": "Gaza",
             "label_ar": None, "country": "Palestine",
             "bbox": "34.0,31.0,35.0,32.0"},
        ]
        chain, place, prov = geo_resolve._coverage_hole_chain(31.5, 34.47,
                                                              {"gazetteer_dataset": None, "reverse_max_m": 5000})
        assert prov == ["governorate_bbox"]
        assert chain["governorate"]["pcode"] == "PS-GZA"
        assert place is None

    def test_no_fallback_returns_none(self, geo_resolve):
        geo_resolve._nearest_gazetteer = lambda *a, **k: None
        geo_resolve.frappe.db.sql = lambda *a, **k: []
        chain, place, prov = geo_resolve._coverage_hole_chain(0.0, 0.0,
                                                              {"gazetteer_dataset": None, "reverse_max_m": 5000})
        assert chain is None and place is None and prov == []


class TestCentroidPair:
	"""Centroids are decided on the pair (utils.coordinates.usable_pair)."""

	def test_unset_zero_pair_is_absent(self, map_search):
		assert map_search._centroid_pair(0.0, 0.0) == [None, None]
		assert map_search._centroid_pair("0.0", "0") == [None, None]

	def test_confirmed_origin_is_a_location(self, map_search):
		assert map_search._centroid_pair(0.0, 0.0, origin_confirmed=True) == ["0.0", "0.0"]

	def test_single_zero_is_a_real_location(self, map_search):
		assert map_search._centroid_pair(0.0, 31.5) == ["0.0", "31.5"]
		assert map_search._centroid_pair(31.5, 0.0) == ["31.5", "0.0"]

	def test_empty_and_partial_are_absent(self, map_search):
		assert map_search._centroid_pair(None, None) == [None, None]
		assert map_search._centroid_pair("", 31.5) == [None, None]

	def test_invalid_is_absent(self, map_search):
		assert map_search._centroid_pair(95, 10) == [None, None]
		assert map_search._centroid_pair("abc", 10) == [None, None]

	def test_valid_passes_through_exactly(self, map_search):
		assert map_search._centroid_pair(31.5, "34.47") == ["31.5", "34.47"]


class TestGovernorateCentroid:
    def test_derives_from_gazetteer(self, map_search, monkeypatch):
        monkeypatch.setattr(
            map_search.frappe,
            "get_list",
            lambda *a, **k: [{"latitude": 31.5021, "longitude": 34.4737}],
            raising=False,
        )
        centroid = map_search._governorate_centroid({"pcode": "PS-GZA"})
        assert centroid == ["31.5021", "34.4737"]

    def test_requires_gazetteer_read_permission(self, map_search, monkeypatch):
        queried = []
        map_search.frappe.has_permission = lambda doctype, ptype="read": doctype != "Gazetteer Place"
        monkeypatch.setattr(
            map_search.frappe,
            "get_list",
            lambda *a, **k: queried.append(a) or [],
            raising=False,
        )
        assert map_search._governorate_centroid({"pcode": "PS-GZA"}) is None
        assert queried == []

    def test_none_when_no_pcode(self, map_search):
        assert map_search._governorate_centroid({"pcode": None}) is None

    def test_none_when_no_gazetteer_row(self, map_search, monkeypatch):
        monkeypatch.setattr(map_search.frappe, "get_list", lambda *a, **k: [], raising=False)
        assert map_search._governorate_centroid({"pcode": "PS-GZA"}) is None

    def test_none_when_gazetteer_is_zero(self, map_search, monkeypatch):
        # A gazetteer row with the 0/0 unset pair must not become a centroid.
        monkeypatch.setattr(
            map_search.frappe,
            "get_list",
            lambda *a, **k: [{"latitude": 0.0, "longitude": 0.0}],
            raising=False,
        )
        assert map_search._governorate_centroid({"pcode": "PS-GZA"}) is None
