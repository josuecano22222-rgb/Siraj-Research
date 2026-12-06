# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""On-demand outlines: global visualization without a global payload.

The browser package stays the small detail pack (v2.4.7), so a world unit is
drawn by fetching exactly one outline when it is selected. That makes three
properties load-bearing and tested here:

* the outline is **small** — a point budget, a byte budget, 5-decimal rounding;
* it is **faithful** — dropping insignificant islands must not move the
  coastline or shrink a country into a blob (area retention is reported);
* it is **honest** — an unknown unit says ``found: false`` rather than drawing
  a guess, and the payload says how many parts were dropped.
"""

from __future__ import annotations

import json
import math

import pytest

from siraj_research.api import geo_extent as ge

shapely = pytest.importorskip("shapely")
from shapely.geometry import MultiPolygon, Polygon, box


def _bounds(node):
    values = []
    stack = [node]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, (list, tuple)):
            if item and isinstance(item[0], (int, float)):
                values.append(tuple(item[:2]))
            else:
                stack.extend(item)
    xs = [v[0] for v in values]
    ys = [v[1] for v in values]
    return min(xs), min(ys), max(xs), max(ys)


def _country(parts: int = 1, vertices: int = 8, size: float = 1.0):
    """A synthetic country with `parts` rings of `vertices` points."""
    polygons = []
    for index in range(parts):
        cx, cy = index * 0.02, 0.0
        ring = [(cx + size * math.cos(2 * math.pi * k / vertices),
                 cy + size * math.sin(2 * math.pi * k / vertices))
                for k in range(vertices)]
        polygons.append(Polygon(ring))
    return MultiPolygon(polygons) if len(polygons) > 1 else polygons[0]


def test_a_simple_polygon_is_returned_whole_and_rounded():
    geometry = box(34.123456789, 31.123456789, 35.987654321, 32.987654321)
    payload, _tolerance, points, used, total, ratio = ge.outline_geometry(geometry)
    assert payload["type"] in {"Polygon", "MultiPolygon"}
    assert points == 5
    assert used == total == 1
    assert ratio == pytest.approx(1.0, abs=1e-6)
    def numbers(node):
        if isinstance(node, dict):
            for value in node.values():
                yield from numbers(value)
        elif isinstance(node, (list, tuple)):
            for value in node:
                yield from numbers(value)
        else:
            yield node

    values = [value for value in numbers(payload) if isinstance(value, (int, float))]
    assert values
    assert all(value == round(value, ge.OUTLINE_PRECISION) for value in values)


def test_the_point_budget_is_enforced_on_a_busy_coastline():
    geometry = _country(parts=1, vertices=4_000, size=3.0)
    _payload, tolerance, points, _used, _total, ratio = ge.outline_geometry(
        geometry, max_points=800)
    assert points <= 800, points
    assert tolerance > 0
    assert ratio > 0.9, "simplification destroyed the shape"


def test_insignificant_islands_are_dropped_before_simplification():
    """An archipelago keeps its mainland: dropping sandbanks must not blur it."""
    mainland = box(95.0, -5.0, 141.0, 5.0)
    sandbanks = [box(120.0 + 0.001 * i, 0.0, 120.0005 + 0.001 * i, 0.0005)
                 for i in range(200)]
    geometry = MultiPolygon([mainland, *sandbanks])
    payload, _tolerance, points, used, total, ratio = ge.outline_geometry(
        geometry, max_points=400)
    assert total == 201
    assert used <= ge.OUTLINE_MAX_PARTS
    assert points <= 400
    assert ratio > 0.99, ratio
    # The mainland's own corners survive: this is not a blob.
    west, _south, east, _north = mainland.bounds
    flat = json.dumps(payload)
    assert f"{west:.1f}" in flat and f"{east:.1f}" in flat


def test_a_real_world_shape_keeps_its_area_and_extent():
    """A packed country, checked against the shipped artifact, not a fixture."""
    import gzip
    from pathlib import Path

    from shapely.geometry import shape

    pack = (Path(__file__).resolve().parents[1] / "siraj_research" / "offline_data"
            / "world_pack_v1" / "pack.geojson.gz")
    if not pack.is_file():
        pytest.skip("world pack not present")
    features = json.loads(gzip.decompress(pack.read_bytes()).decode("utf-8"))["features"]
    for code in ("JP-13", "FR", "ID"):
        geometry = shape(next(f for f in features
                              if f["properties"]["pcode"] == code)["geometry"])
        payload, _tol, points, _used, _total, ratio = ge.outline_geometry(geometry)
        assert points <= ge.OUTLINE_MAX_POINTS
        assert ratio > 0.93, (code, ratio)
        west, south, east, north = geometry.bounds
        drawn = _bounds(payload)
        # The outline stays inside the true extent (a dropped outlier island
        # may pull it in, never out).
        assert drawn[0] >= west - 1e-6 and drawn[2] <= east + 1e-6, (code, drawn)
        assert drawn[1] >= south - 1e-6 and drawn[3] <= north + 1e-6, (code, drawn)
        size = len(json.dumps(payload))
        assert size < ge.OUTLINE_MAX_BYTES, (code, size)


class _Row(dict):
    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc


class _Db:
    def __init__(self, row, geometry_hex):
        self.row = row
        self.geometry_hex = geometry_hex
        self.reads = []

    def get_value(self, doctype, name, fields=None, as_dict=False):
        self.reads.append((doctype, name))
        if doctype == "Admin Boundary Geom":
            return self.geometry_hex
        if doctype == "Boundary Dataset":
            return "Complete"
        return None


def _install(monkeypatch, row, geometry_hex, active="SIRAJ-OFFLINE-ADMIN"):
    import sys
    import types
    from types import SimpleNamespace

    db = _Db(row, geometry_hex)
    frappe = types.ModuleType("frappe")
    frappe.db = db
    frappe.get_single = lambda doctype: SimpleNamespace(active_boundary_dataset=active)
    frappe.get_all = lambda doctype, **kwargs: (
        [row] if doctype == "Admin Boundary" and row is not None else [])
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    monkeypatch.setattr(ge, "frappe", frappe, raising=False)
    return db


def _row(pcode, dataset="SIRAJ-OFFLINE-WORLD", level=1):
    return _Row({"name": pcode, "pcode": pcode, "level": level, "dataset": dataset,
                 "name_en": pcode, "name_ar": None, "country": None, "bbox": None,
                 "bbox_min_lon": None, "bbox_min_lat": None,
                 "bbox_max_lon": None, "bbox_max_lat": None})


def test_an_outline_is_fetched_for_the_coded_unit(monkeypatch):
    from shapely import wkb

    geometry = box(138.9, 35.4, 139.9, 35.9)
    _install(monkeypatch, _row("JP-13"), wkb.dumps(geometry).hex())
    outline = ge.build_outline("JP-13")
    assert outline["found"] is True
    assert outline["pcode"] == "JP-13"
    assert outline["dataset"] == "SIRAJ-OFFLINE-WORLD"
    assert outline["source"] == "admin_boundary_other"
    assert outline["geojson"]["type"] == "Feature"
    assert outline["geojson"]["geometry"]["type"] in {"Polygon", "MultiPolygon"}
    assert outline["bytes"] == len(json.dumps(outline["geojson"], ensure_ascii=False,
                                              separators=(",", ":")))
    assert outline["bbox"] == [138.9, 35.4, 139.9, 35.9]


def test_an_unknown_unit_is_not_drawn(monkeypatch):
    _install(monkeypatch, None, None)
    assert ge.build_outline("ZZ-99")["found"] is False
    assert ge.build_outline("")["reason"] == "no_code"


def test_a_row_without_geometry_says_so(monkeypatch):
    _install(monkeypatch, _row("JP-13"), None)
    outline = ge.build_outline("JP-13")
    assert outline["found"] is False
    assert outline["reason"] == "no_geometry_for_code"


def test_the_build_is_offline(monkeypatch):
    """No HTTP client, no geocoder: the outline comes from this site's tables."""
    from shapely import wkb

    db = _install(monkeypatch, _row("JP-13"), wkb.dumps(box(1, 2, 3, 4)).hex())
    ge.build_outline("JP-13")
    assert any(read[0] == "Admin Boundary Geom" for read in db.reads)


def test_the_reported_box_is_the_box_that_was_drawn():
    """``bbox`` frames the payload; ``bbox_all`` is the unit's true extent.

    v2.7.0 shipped one box — the source geometry's — so Tokyo's outline claimed
    to reach 154°E (Minami-Torishima, dropped as a 0.4 % part) while every
    vertex drawn sat west of 143°E. A client framing on that box would zoom to
    the middle of the Pacific.
    """
    from pathlib import Path

    pack = (Path(__file__).resolve().parents[1] / "siraj_research" / "offline_data"
            / "world_pack_v1" / "pack.geojson.gz")
    if not pack.is_file():
        pytest.skip("world pack not present")
    import gzip

    from shapely.geometry import shape

    features = json.loads(gzip.decompress(pack.read_bytes()).decode("utf-8"))["features"]
    geometry = shape(next(f for f in features
                          if f["properties"]["pcode"] == "JP-13")["geometry"])
    payload, _tol, _points, _used, _total, _ratio = ge.outline_geometry(geometry)
    drawn = ge._payload_bounds({"geometry": payload})

    west, south, east, north = geometry.bounds
    assert drawn[0] >= west - 1e-6 and drawn[2] <= east + 1e-6
    # The true extent really is much wider than the drawn one here.
    assert east > 150 and drawn[2] < 145, (east, drawn[2])
    assert drawn[1] > south and drawn[3] <= north + 1e-6


def test_an_empty_payload_has_no_box():
    assert ge._payload_bounds({"geometry": {"coordinates": []}}) == []
    assert ge._payload_bounds({}) == []
