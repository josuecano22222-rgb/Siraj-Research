# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The world pack answers clicks the detail pack cannot, and never before it.

The artifact test (``test_world_pack.py``) proves the file is right. This one
proves the *resolver* uses it correctly: a click in Tokyo must come back as
Japan + Tokyo Metropolis, offline, with no active-dataset polygon involved —
and a click in Ramallah must still be answered by the detail pack's 16
Palestinian governorates, because ``PS-RBH`` is finer than the world layer's
``PS-WBK``.

The database is a stub that serves the real artifact's geometry as if it had
been imported, so the test exercises the same STRtree code path the bench runs.
"""

from __future__ import annotations

import gzip
import importlib
import json
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

shapely = pytest.importorskip("shapely")
from shapely import wkb
from shapely.geometry import shape

PACK_DIR = Path(__file__).resolve().parents[1] / "siraj_research" / "offline_data" / "world_pack_v1"


def _rows():
    features = json.loads(
        gzip.decompress((PACK_DIR / "pack.geojson.gz").read_bytes()).decode("utf-8")
    )["features"]
    rows = []
    for feature in features:
        props = feature["properties"]
        rows.append({
            "pcode": props["pcode"],
            "level": props["lvl"],
            "parent": props["parent"],
            "name_en": props["name_en"],
            "name_ar": props.get("name_ar"),
            "geom_wkb_hex": wkb.dumps(shape(feature["geometry"])).hex(),
        })
    return rows


class _D(dict):
    """``frappe._dict``: rows are read as attributes *and* as keys."""

    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc


class _FakeDB:
    def __init__(self, rows, status="Complete", version=3):
        self.rows = rows
        self.status = status
        self.version = version
        self.queries = []

    def sql(self, query, params=None, **kwargs):
        self.queries.append((query, params))
        params = params or ()
        if "ab.level = 0" in query:
            return [_D(r) for r in self.rows if r["level"] == 0]
        if "ab.level = 1" in query:
            return [_D(r) for r in self.rows
                    if r["level"] == 1 and r["parent"] == params[-1]]
        return []

    def exists(self, doctype, name=None, *args, **kwargs):
        return name or True

    def get_value(self, doctype, name=None, fields=None, **kwargs):
        if isinstance(fields, (list, tuple)) and "import_status" in fields:
            return {"import_status": self.status, "index_version": self.version}
        if fields == "index_version":
            return self.version
        return None


def _install(monkeypatch, db):
    frappe = types.ModuleType("frappe")
    frappe.db = db
    frappe.session = SimpleNamespace(user="admin@example.com")
    frappe.local = SimpleNamespace(site="test.site")
    frappe._dict = _D
    frappe.get_roles = lambda *a, **k: ["System Manager"]
    frappe.has_permission = lambda *a, **k: True
    frappe.log_error = lambda *a, **k: None
    frappe.get_single = lambda doctype: SimpleNamespace(
        active_boundary_dataset="SIRAJ-OFFLINE-ADMIN",
        active_gazetteer_dataset=None,
        border_tolerance_m=50,
        reverse_max_distance_m=5000,
        reverse_ambiguity_threshold_m=250,
        default_country_code=None,
        sea_gap_warning_distance_km=5,
    )
    frappe.get_meta = lambda *a, **k: None
    frappe.whitelist = lambda *a, **k: (lambda fn: fn)
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    import siraj_research.api.geo_resolve as geo_resolve
    geo_resolve = importlib.reload(geo_resolve)
    geo_resolve._WORLD_CACHE.clear()
    return geo_resolve


@pytest.fixture(scope="module")
def rows():
    return _rows()


def test_a_click_in_tokyo_resolves_offline(monkeypatch, rows):
    geo_resolve = _install(monkeypatch, _FakeDB(rows))
    world = geo_resolve._world_fallback(35.6762, 139.6503,
                                       {"active_dataset": "SIRAJ-OFFLINE-ADMIN"})
    assert world is not None
    assert world["chain"]["country"]["pcode"] == "JP"
    assert world["chain"]["country"]["name_en"]
    assert world["chain"]["governorate"]["pcode"] == "JP-13"
    assert world["approximate"] is False


def test_only_the_clicked_countrys_units_are_loaded(monkeypatch, rows):
    """One country's units cost kilobytes; 4 488 of them would cost hundreds of MB."""
    db = _FakeDB(rows)
    geo_resolve = _install(monkeypatch, db)
    geo_resolve._world_fallback(35.6762, 139.6503, {"active_dataset": "SIRAJ-OFFLINE-ADMIN"})
    unit_queries = [q for q in db.queries if "ab.level = 1" in q[0]]
    assert unit_queries, "no unit query issued"
    assert [q[1][-1] for q in unit_queries] == ["JP"]
    cached = geo_resolve._WORLD_CACHE
    assert any(key[0] == "units" and "SIRAJ-OFFLINE-WORLD" in key for key in cached)


def test_the_world_layer_is_never_its_own_fallback(monkeypatch, rows):
    """If the world pack is the active dataset, the detail path already answers."""
    geo_resolve = _install(monkeypatch, _FakeDB(rows))
    assert geo_resolve._world_fallback(
        35.6762, 139.6503, {"active_dataset": geo_resolve.WORLD_DATASET}) is None


def test_an_incomplete_import_is_not_used(monkeypatch, rows):
    geo_resolve = _install(monkeypatch, _FakeDB(rows, status="Failed"))
    assert geo_resolve._world_fallback(
        35.6762, 139.6503, {"active_dataset": "SIRAJ-OFFLINE-ADMIN"}) is None


@pytest.mark.parametrize(("lat", "lon", "country"), [
    (31.6, 33.8, None),       # Mediterranean, 50 km from Gaza and from the coast of Sinai
    (-40.0, -30.0, None),     # South Atlantic
    (32.08, 34.74, "IL"),     # two kilometres off Tel Aviv: the coastline is simplified
    (52.4, 4.55, "NL"),       # the beach near Zandvoort
])
def test_a_point_at_sea_belongs_to_a_country_only_at_its_coast(monkeypatch, rows, lat, lon, country):
    geo_resolve = _install(monkeypatch, _FakeDB(rows))
    world = geo_resolve._world_fallback(lat, lon, {"active_dataset": "SIRAJ-OFFLINE-ADMIN"})
    assert (world and world["chain"]["country"]["pcode"]) == country


def test_the_miss_branch_reports_the_world_pack(monkeypatch, rows):
    """End to end through ``_resolve_one``: provenance says where the answer came from."""
    geo_resolve = _install(monkeypatch, _FakeDB(rows))
    monkeypatch.setattr(geo_resolve, "_fill_chain_gaps",
                        lambda lat, lon, chain, result, cfg: [])
    # The active layer holds one polygon that does not contain Tokyo (Israel):
    # the detail path misses, which is exactly when the world pack must answer.
    israel = next(r for r in rows if r["pcode"] == "IL")
    geom = wkb.loads(bytes.fromhex(israel["geom_wkb_hex"]))
    record = {"pcode": "IL-TA", "level": 1, "name_en": "Tel Aviv", "name_ar": None,
              "parent_pcode": "IL", "country": "Israel", "bbox": None, "area_km2": 1.0}
    monkeypatch.setattr(geo_resolve, "_load_trees", lambda dataset: {
        "records": [record], "tree": shapely.strtree.STRtree([geom]),
        "geom_for": {id(record): geom}, "by_pcode": {"IL-TA": record},
        "geoms": [geom],
    })
    result = geo_resolve._resolve_one(35.6762, 139.6503)
    assert result["admin_chain"]["country"]["pcode"] == "JP"
    assert result["fallback_dataset"] == geo_resolve.WORLD_DATASET
    assert result["warnings"] == ["world_pack_fallback"]
    assert "world_pack" in result["provenance"]


def test_an_active_polygon_always_wins(monkeypatch, rows):
    """A point the active dataset contains must never consult the world pack."""
    db = _FakeDB(rows)
    geo_resolve = _install(monkeypatch, db)
    called = []
    monkeypatch.setattr(geo_resolve, "_world_fallback",
                        lambda *a, **k: called.append(1) or None)
    monkeypatch.setattr(geo_resolve, "_fill_chain_gaps",
                        lambda lat, lon, chain, result, cfg: [])
    # A short-circuit: give the active layer one polygon that contains Tokyo.
    contains = next(r for r in rows if r["pcode"] == "JP")
    geom = wkb.loads(bytes.fromhex(contains["geom_wkb_hex"]))
    record = {"pcode": "ACTIVE-TOKYO", "level": 1, "name_en": "Active Tokyo",
              "name_ar": None, "parent_pcode": None, "country": None,
              "bbox": None, "area_km2": 1.0}
    monkeypatch.setattr(geo_resolve, "_load_trees", lambda dataset: {
        "records": [record],
        "tree": shapely.strtree.STRtree([geom]),
        "geom_for": {id(record): geom},
        "by_pcode": {"ACTIVE-TOKYO": record},
        "geoms": [geom],
    })
    result = geo_resolve._resolve_one(35.6762, 139.6503)
    assert called == [], "the world pack was consulted although the active layer covers the point"
    assert "world_pack" not in result["provenance"]


def test_a_land_hole_answers_the_nearest_country_and_says_so(monkeypatch, rows):
    """Hargeisa sits in a polygon Natural Earth leaves uncoded (Somaliland).

    Returning nothing there would be a blank form for a city of half a million;
    returning "Somalia" silently would be a claim. So: answer, flag, measure.
    """
    geo_resolve = _install(monkeypatch, _FakeDB(rows))
    monkeypatch.setattr(geo_resolve, "_fill_chain_gaps",
                        lambda lat, lon, chain, result, cfg: [])
    israel = next(r for r in rows if r["pcode"] == "IL")
    geom = wkb.loads(bytes.fromhex(israel["geom_wkb_hex"]))
    record = {"pcode": "IL-TA", "level": 1, "name_en": "Tel Aviv", "name_ar": None,
              "parent_pcode": "IL", "country": "Israel", "bbox": None, "area_km2": 1.0}
    monkeypatch.setattr(geo_resolve, "_load_trees", lambda dataset: {
        "records": [record], "tree": shapely.strtree.STRtree([geom]),
        "geom_for": {id(record): geom}, "by_pcode": {"IL-TA": record},
        "geoms": [geom],
    })
    result = geo_resolve._resolve_one(9.56, 44.07)
    # Which neighbour is nearest is a property of the source, not a fixture to
    # pin: what matters is that the click answers *something*, that the answer
    # is flagged approximate, and that its distance is reported honestly.
    assert result["admin_chain"]["country"]["pcode"] in {"ET", "SO"}
    assert result["on_land"] is False
    assert "nearest_country" in result["warnings"]
    assert result["country_distance_m"] > 0


def test_a_world_answer_reports_what_was_detected_not_registered(monkeypatch, rows):
    """Option C: the detection is data, not an invented Governorate record.

    The world layer answers the click, but nothing in the site's hierarchy
    exists for JP-13, so the response says what was detected — name, code,
    level, dataset — and lets the form present it without a Link write.
    """
    geo_resolve = _install(monkeypatch, _FakeDB(rows))
    monkeypatch.setattr(geo_resolve, "_fill_chain_gaps",
                        lambda lat, lon, chain, result, cfg: [])
    israel = next(r for r in rows if r["pcode"] == "IL")
    geom = wkb.loads(bytes.fromhex(israel["geom_wkb_hex"]))
    record = {"pcode": "IL-TA", "level": 1, "name_en": "Tel Aviv", "name_ar": None,
              "parent_pcode": "IL", "country": "Israel", "bbox": None, "area_km2": 1.0}
    monkeypatch.setattr(geo_resolve, "_load_trees", lambda dataset: {
        "records": [record], "tree": shapely.strtree.STRtree([geom]),
        "geom_for": {id(record): geom}, "by_pcode": {"IL-TA": record},
        "geoms": [geom],
    })
    result = geo_resolve._resolve_one(35.6762, 139.6503)
    detected = result["detected"]
    assert [entry["level"] for entry in detected] == [0, 1]
    # Tokyo is a Prefecture, not a Governorate: the detection carries the
    # country's own vocabulary, not the app's Palestinian taxonomy.
    assert [entry["level_label"] for entry in detected] == ["Country", "Prefecture"]
    assert [entry["label_source"] for entry in detected] == ["registered", "reference"]
    assert [entry["code"] for entry in detected] == ["JP", "JP-13"]
    assert {entry["dataset"] for entry in detected} == {"SIRAJ-OFFLINE-WORLD"}
    assert {entry["status"] for entry in detected} == {"detected"}
    assert all(entry["name_en"] for entry in detected)


def test_a_detail_answer_reports_nothing_detected(monkeypatch, rows):
    """Inside the registered hierarchy the Link fields do the talking."""
    geo_resolve = _install(monkeypatch, _FakeDB(rows))
    assert geo_resolve._detected_entries({}, "X") == []
    assert geo_resolve._detected_entries({"country": {"pcode": "PS"}}, None) == [
        {"level": 0, "level_label": "Country", "label_source": "registered",
         "code": "PS", "name_en": None, "name_ar": None, "dataset": None,
         "status": "detected"},
    ]


def test_a_click_says_how_deep_it_reached_and_why_it_stopped(monkeypatch, rows):
    """The depth block: proof, approximation and the frontier are separate."""
    from siraj_research import geo_depth

    geo_resolve = _install(monkeypatch, _FakeDB(rows))

    monkeypatch.setattr(geo_depth, "geometry_levels_for",
                        lambda code, fresh=False: [0, 1])
    result = {"admin_chain": {"country": {"pcode": "PS", "name_en": "Palestine"},
                              "governorate": {"pcode": "PS-RBH"}},
              "provenance": []}
    geo_resolve._attach_depth(result)
    depth = result["depth"]
    assert depth["configured"] is True
    assert depth["declared"] == [0, 1, 3, 4]
    assert depth["proof_depth"] == 1
    assert depth["reached"] == 1
    assert depth["approximate"] == []
    assert depth["frontier"]["level"] == 3
    assert depth["frontier"]["label"] == "Municipality"
    assert depth["frontier"]["reason"] == "no_geometry"


def test_a_nearest_record_fill_is_not_counted_as_proof(monkeypatch, rows):
    """A guessed municipality advances the answer, never the proof depth."""
    from siraj_research import geo_depth

    geo_resolve = _install(monkeypatch, _FakeDB(rows))

    monkeypatch.setattr(geo_depth, "geometry_levels_for",
                        lambda code, fresh=False: [0, 1])
    result = {"admin_chain": {
        "country": {"pcode": "PS"},
        "governorate": {"pcode": "PS-RBH"},
        "municipality": {"pcode": "PS-RBH-X", "source": "nearest_record",
                         "confidence": "low"},
    }, "provenance": ["record_fallback"]}
    geo_resolve._attach_depth(result)
    depth = result["depth"]
    assert depth["reached"] == 1
    assert depth["proof_depth"] == 1
    assert depth["approximate"] == [3]


def test_a_click_with_no_country_reports_no_depth(monkeypatch, rows):
    geo_resolve = _install(monkeypatch, _FakeDB(rows))
    result = {"admin_chain": {}, "provenance": []}
    geo_resolve._attach_depth(result)
    assert result["depth"] == {}


def test_a_cached_point_does_not_outlive_its_data_or_leave_its_site(monkeypatch, rows):
    """Workers answered an imported area with "nothing here" until they were restarted."""
    db = _FakeDB(rows)
    geo_resolve = _install(monkeypatch, db)
    frappe = sys.modules["frappe"]
    datasets = [["SIRAJ-OFFLINE-ADMIN", 1, "Complete"]]
    frappe.get_all = lambda *a, **k: datasets
    calls = []
    monkeypatch.setattr(geo_resolve, "_resolve_one", lambda lat, lon, country_code=None: calls.append(1) or {"n": len(calls)})

    assert [geo_resolve.resolve_point(33.3, 44.4)["n"] for _ in range(2)] == [1, 1]
    datasets[0][1] = 2  # an import in another process
    assert geo_resolve.resolve_point(33.3, 44.4)["n"] == 2
    frappe.local.site = "other.site"
    assert geo_resolve.resolve_point(33.3, 44.4)["n"] == 3


def test_polygons_are_cached_per_site_and_only_in_the_latest_version(monkeypatch, rows):
    db = _FakeDB(rows)
    geo_resolve = _install(monkeypatch, db)
    sites = sys.modules["frappe"].local
    for site, version in (("a", 1), ("b", 1), ("a", 2), ("a", 2)):
        sites.site, db.version = site, version
        geo_resolve._world_countries("SIRAJ-OFFLINE-WORLD")
    assert set(geo_resolve._WORLD_CACHE) == {
        ("world", "a", "SIRAJ-OFFLINE-WORLD", 2), ("world", "b", "SIRAJ-OFFLINE-WORLD", 1)}
    assert len(db.queries) == 3
