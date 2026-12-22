"""A site with no imported boundary dataset must still resolve a country.

This pins the failure seen on `site1.local`: ``Geo Settings.active_boundary_dataset``
was empty (the shipped default), so ``geo_resolve._resolve_one`` returned an
empty ``admin_chain`` with ``no_active_dataset`` — *successfully*. Downstream,
``link_resolved_chain`` produced only gaps and the client only writes Link
fields for rows with ``status == "linked"``, so the country and governorate
fields stayed blank on every form, from every map click, with no error shown.
The empty setting also produced an empty browser package, which is why the map
worker logged ``0 polygons, 0 places, version 0``.

Two fallbacks that need no dataset at all were unreachable behind that early
return: the nearest gazetteer place and the Governorate bbox registry. Those are
exercised here too (they return nothing in the stub, which is the point: the
bundled country geometry must still answer).
"""

from __future__ import annotations

import importlib
import re
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from siraj_research.geo_country_fallback import chain_entry, country_at


class _FakeDB:
    """No rows anywhere: this site has imported nothing."""

    def sql(self, *args, **kwargs):
        return []

    def get_value(self, *args, **kwargs):
        return None

    def exists(self, *args, **kwargs):
        return None


def _build_frappe_stub(active_dataset=None):
    frappe = types.ModuleType("frappe")
    frappe.session = SimpleNamespace(user="admin@example.com")
    frappe.local = SimpleNamespace(site="test.site")
    frappe.db = _FakeDB()
    frappe.get_roles = lambda *a, **k: ["System Manager"]
    frappe.has_permission = lambda *a, **k: True
    frappe.get_single = lambda dt: SimpleNamespace(
        active_boundary_dataset=active_dataset,
        active_gazetteer_dataset=None,
        border_tolerance_m=50,
        reverse_max_distance_m=5000,
        reverse_ambiguity_threshold_m=250,
        default_country_code="PS",
        sea_gap_warning_distance_km=5,
    )
    frappe._dict = lambda *a, **k: dict(*a, **k)
    frappe.get_meta = lambda *a, **k: None
    frappe.throw = lambda msg, exc=None, **kw: (_ for _ in ()).throw((exc or Exception)(msg))
    frappe.PermissionError = type("PermissionError", (Exception,), {})
    frappe.ValidationError = type("ValidationError", (Exception,), {})

    def _whitelist(*a, **kw):
        def wrap(fn):
            fn._whitelisted = True
            return fn

        return wrap(a[0]) if a and callable(a[0]) else wrap

    frappe.whitelist = _whitelist
    frappe.__path__ = []
    utils = types.ModuleType("frappe.utils")
    utils.cint = lambda v: int(v or 0)
    utils.flt = lambda v, p=None: float(v or 0)
    return frappe, utils


@pytest.fixture
def resolver(monkeypatch):
    """Import geo_resolve against a bench-less frappe stub.

    The module object is never swapped out of ``sys.modules``: other suites keep
    a reference to it and monkeypatch its globals, so replacing it silently
    disables their patches. Only attributes are patched here, and monkeypatch
    puts ``sys.modules["frappe"]`` back exactly as it was.
    """
    stub, utils = _build_frappe_stub()
    monkeypatch.setitem(sys.modules, "frappe", stub)
    monkeypatch.setitem(sys.modules, "frappe.utils", utils)
    module = importlib.import_module("siraj_research.api.geo_resolve")
    monkeypatch.setattr(module, "frappe", stub, raising=False)
    monkeypatch.setattr(module, "_settings", lambda: {
        "active_dataset": None,
        "gazetteer_dataset": None,
        "border_tolerance_m": 50,
        "reverse_max_m": 5000,
        "ambiguity_m": 250,
        "country_code": "PS",
        "sea_gap_m": 5000,
    })
    module._CACHE.clear()
    return module


# ---------------------------------------------------------------- pure lookups

def test_bundled_geometry_places_a_point_in_israel():
    country = country_at(32.0853, 34.7818)  # Tel Aviv
    assert country is not None
    assert country["pcode"] == "IL"
    assert country["name_en"] == "Israel"
    assert country["name_ar"]
    assert country["source"] == "natural-earth-110m"
    assert country["confidence"] == "low"


def test_bundled_geometry_places_a_point_in_palestine():
    country = country_at(31.9038, 35.2034)  # Ramallah
    assert country is not None
    assert country["pcode"] == "PS"
    assert country["name_en"] == "Palestine"
    assert country["name_ar"] == "فلسطين"


def test_the_fallback_never_guesses_a_neighbouring_country():
    """Open sea must stay unresolved rather than snap to the nearest coast."""
    assert country_at(33.0, 33.0) is None  # eastern Mediterranean
    assert country_at(0, 0) is None  # unset Frappe Float pair
    assert country_at(-45.0, -120.0) is None  # South Pacific


def test_bad_input_is_not_an_exception():
    assert country_at("north", "east") is None
    assert country_at(None, None) is None
    assert country_at(91.0, 0.0) is None


def test_chain_entry_has_the_shape_the_linker_expects():
    entry = chain_entry(31.9038, 35.2034)
    assert entry["pcode"] == "PS"
    assert entry["name_en"] == "Palestine"
    assert entry["source"] == "natural-earth-110m"
    assert entry["confidence"] == "low"
    # A Country Link needs a two-letter code or a name; 1:110m carries both.
    assert len(entry["pcode"]) == 2 and entry["pcode"].isalpha()


# ------------------------------------------------------- the resolver on a bare site

def test_no_active_dataset_still_resolves_a_country(resolver):
    result = resolver._resolve_one(31.9038, 35.2034)  # Ramallah
    assert result["admin_chain"].get("country"), (
        "a site with no imported dataset resolved nothing at all — this is the "
        "bug: country and governorate stayed blank with no error"
    )
    country = result["admin_chain"]["country"]
    assert country["pcode"] == "PS"
    assert country["name_en"] == "Palestine"
    assert "no_active_dataset" in result["warnings"]
    assert "country_from_natural_earth" in result["warnings"]
    assert "natural-earth-110m" in result["provenance"]
    assert result["on_land"] is True
    assert not result.get("error"), "an empty setting is a degradation, not an error"


def test_no_active_dataset_leaves_the_sea_unresolved(resolver):
    result = resolver._resolve_one(33.0, 33.0)
    assert not result["admin_chain"].get("country")
    assert result["on_land"] is False
    assert "no_active_dataset" in result["warnings"]


def test_no_active_dataset_still_answers_for_a_second_country(resolver):
    """The fallback is world-wide, not an IL/PS special case."""
    result = resolver._resolve_one(30.0444, 31.2357)  # Cairo
    assert result["admin_chain"]["country"]["pcode"] == "EG"
    assert result["admin_chain"]["country"]["name_en"] == "Egypt"


def test_country_fallback_does_not_override_a_dataset_country(resolver):
    """Imported boundary data always wins; the fallback only fills a hole."""
    result = {
        "admin_chain": {"country": {"pcode": "IL", "name_en": "Israel"},
                        "governorate": {"pcode": "IL-JM", "name_en": "Jerusalem"}},
        "warnings": [],
        "provenance": [],
    }
    assert resolver._apply_country_fallback(result, 31.9038, 35.2034) is False
    assert result["admin_chain"]["country"]["pcode"] == "IL"
    assert "country_from_natural_earth" not in result["warnings"]


def test_empty_dataset_takes_the_same_degraded_path(resolver, monkeypatch):
    """An imported-but-empty dataset must behave like no dataset at all."""
    resolver._settings = lambda: {
        "active_dataset": "OSM-IL-PS",
        "gazetteer_dataset": None,
        "border_tolerance_m": 50,
        "reverse_max_m": 5000,
        "ambiguity_m": 250,
        "country_code": "PS",
        "sea_gap_m": 5000,
    }
    monkeypatch.setattr(resolver, "geometry_ok", lambda: (True, []))
    monkeypatch.setattr(resolver, "_load_trees", lambda dataset: {"tree": None, "records": [], "geoms": [], "geom_for": {}, "by_pcode": {}})
    result = resolver._resolve_one(32.0853, 34.7818)  # Tel Aviv
    assert "empty_dataset" in result["warnings"]
    assert result["admin_chain"]["country"]["pcode"] == "IL"
    assert "country_from_natural_earth" in result["warnings"]


def test_missing_geospatial_libraries_still_answer_the_country(resolver, monkeypatch):
    """shapely is optional; the bundled country pack and the configured
    bounding boxes are not.

    The read paths ask ``geometry_ok`` (shapely only) — pyproj and pyogrio
    belong to uploads. When even shapely is absent the answer degrades to the
    bounding boxes instead of returning nothing, and says so.
    """
    monkeypatch.setattr(resolver, "geometry_ok", lambda: (False, ["shapely"]))
    resolver._settings = lambda: {
        "active_dataset": "OSM-IL-PS",
        "gazetteer_dataset": None,
        "border_tolerance_m": 50,
        "reverse_max_m": 5000,
        "ambiguity_m": 250,
        "country_code": "PS",
        "sea_gap_m": 5000,
    }
    result = resolver._resolve_one(31.9038, 35.2034)
    assert result.get("error"), "the operator must still be told the libs are missing"
    assert "shapely" in result["error"]
    assert "missing_geometry_lib" in result["warnings"]
    assert result["admin_chain"]["country"]["pcode"] == "PS"


def test_country_only_chain_still_fills_the_country_link(resolver, monkeypatch):
    """The whole point: a Country Link gets a real DocType name, not a label.

    ``applyAdminChain`` only writes a Link field when the row is ``linked``
    with a real name, so the resolution has to end up as
    ``country: {"name": "Palestine", "status": "linked"}``.
    """
    frappe = sys.modules["frappe"]
    frappe.db.get_value = lambda dt, filters=None, *a, **k: (
        "Palestine" if filters == {"code": "ps"} else None  # as Frappe stores it
    )
    frappe.get_all = lambda *a, **k: []
    frappe.get_meta = lambda *a, **k: None
    hierarchy = importlib.import_module("siraj_research.geo_hierarchy")
    # The module is already imported by other suites; patch its global only for
    # this test so their stubs survive.
    monkeypatch.setattr(hierarchy, "frappe", frappe, raising=False)
    monkeypatch.setattr("siraj_research.countries.frappe", frappe)
    resolution = resolver._resolve_one(31.9038, 35.2034)  # Ramallah
    linked = hierarchy.link_resolved_chain(resolution, create_missing=True, country_code="PS")
    assert linked["country"]["name"] == "Palestine"
    assert linked["country"]["code"] == "PS"
    # Nothing deeper is invented: no dataset means no governorate polygon.
    assert linked["hierarchy"] == []
    gaps = [g["field"] for g in linked["gaps"]]
    assert "governorate" in gaps


# ------------------------------------------------------------- client contract

JS = Path("siraj_research/public/js")
APP = JS.parents[1]


def test_client_refuses_to_treat_an_empty_package_as_an_index():
    """The browser half of the same bug.

    ``sync()`` cached whatever the server served and told the worker to load it.
    An empty package (no active dataset) therefore became "index ready: 0
    polygons" and every query answered ``no_index``.
    """
    geo = (JS / "siraj-geo.js").read_text(encoding="utf-8")
    assert "function packageHasIndex(pkg)" in geo
    assert geo.count("packageHasIndex(") >= 3, "the guard must gate the cache and the fetch"
    assert "function explainEmptyIndex(why)" in geo
    assert "workerReady = status_.polyCount > 0 || status_.placeCount > 0" in geo, (
        "an empty index is not a usable index"
    )
    assert "index_reason" in geo, "diagnostics must be able to say why it is missing"


def test_every_warning_of_the_server_has_a_sentence():
    client = (JS / "siraj-hierarchy.js").read_text(encoding="utf-8")
    sent = set()
    for path in (APP / "api" / "geo_resolve.py", APP / "geo_country_fallback.py"):
        sent |= set(re.findall(r'warnings"[^\n]*append\("(\w+)"\)', path.read_text(encoding="utf-8")))
    assert {"no_active_dataset", "world_pack_fallback", "online_fallback_failed", "near_boundary"} <= sent
    sent |= set(re.findall(r"warnings.push\('(\w+)'\)", (JS / "siraj-geo-worker.js").read_text(encoding="utf-8")))
    unexplained = {code for code in sent if f"    {code}: t('" not in client}
    assert not unexplained, "the form would show these codes to a researcher"


def test_a_site_without_a_dataset_uses_the_world_pack(resolver, monkeypatch):
    monkeypatch.setattr(resolver, "_world_fallback", lambda _lat, _lon, _cfg: {
        "dataset": "SIRAJ-OFFLINE-WORLD", "unit": None, "approximate": False,
        "chain": {"country": {"pcode": "EG", "name_en": "Egypt"}, "governorate": {"pcode": "EG-C", "name_en": "Cairo"}}})
    result = resolver._resolve_one(30.0444, 31.2357)
    assert result["admin_chain"]["governorate"]["pcode"] == "EG-C"
    assert {"no_active_dataset", "world_pack_fallback"} <= set(result["warnings"])


def test_hierarchy_note_describes_what_actually_resolved():
    """The form must not claim "only the country" when Admin-1 resolved.

    ``no_active_dataset`` means "no polygon dataset", not "nothing was
    resolved": the server still answers the country from the bundled 1:110m
    pack and the first administrative level from the configured bounding
    boxes (the operator's own bench run returns PS-RBH with
    ``provenance: ["governorate_bbox"]``). The old single sentence told those
    users their governorate had not been resolved.
    """
    coord = (JS / "coordinate_map.js").read_text(encoding="utf-8")
    assert "const countryOnly = resolved <= 1 || !(deepest >= 1);" in coord, (
        "the note must branch on what actually resolved"
    )
    for sentence in (
        "No boundary dataset is active; the country and the top administrative "
        "level come from configured bounding boxes.",
        "The active boundary dataset has no polygons; only the country and "
        "the top administrative level could be resolved.",
    ):
        assert sentence in coord, sentence


def test_palestine_is_configured_so_its_governorate_is_ever_attempted():
    """Before this, PS had no config entry.

    ``get_applicable_fields("PS", …)`` then returned only ``country``, so the
    governorate field was filtered out *before* resolution on every Palestine
    point — and hidden on the form by the same config.
    """
    from siraj_research.country_admin_config import get_applicable_fields, get_country_levels

    ids = [level["id"] for level in get_country_levels("PS")]
    assert ids == ["country", "governorate", "municipality", "village"]
    applicable = get_applicable_fields("PS", {
        "country": "country", "governorate": "governorate",
        "district": "district", "municipality": "municipality",
    })
    assert applicable == {
        "country": "country", "governorate": "governorate", "municipality": "municipality",
    }


# ----------------------------------------------------- rival claims (Jerusalem)
def _fake_cache(shapes):
    """A ``_load_trees`` cache built from loose polygons, no database."""
    import shapely
    from shapely.strtree import STRtree

    records, geoms, geom_for, by_pcode = [], [], {}, {}
    for pcode, level, name_en, geom in shapes:
        rec = {"name": pcode, "pcode": pcode, "level": level, "name_en": name_en,
               "name_ar": "", "country": pcode.split("-")[0],
               "parent_pcode": pcode.split("-")[0], "centroid": (None, None)}
        records.append(rec)
        geoms.append(geom)
        geom_for[id(rec)] = geom
        by_pcode[pcode] = rec
    return {"tree": STRtree(geoms), "records": records, "geom_for": geom_for,
            "by_pcode": by_pcode, "per_level": {}, "geoms": geoms, "version": 1}


def test_overlapping_claims_keep_the_rival_visible(resolver, monkeypatch):
    """East Jerusalem is inside both IL-JM and PS-JEM: report both, pick one.

    The pack holds a PS Jerusalem governorate (geoBoundaries) that overlaps the
    Israeli Jerusalem district (OSM) by ~60 km². A boolean ``ambiguous`` flag
    would tell the caller *that* there is a dispute but not *whose*, so the
    rival containing polygon must appear in ``candidates`` with
    ``contains: true`` while the smaller (finer) polygon stays primary.
    """
    pytest.importorskip("shapely")
    from shapely.geometry import Polygon

    ps_jem = Polygon([(35.15, 31.70), (35.30, 31.70), (35.30, 31.80), (35.15, 31.80)])
    il_jm = Polygon([(35.10, 31.65), (35.40, 31.65), (35.40, 31.90), (35.10, 31.90)])
    cache = _fake_cache([("IL-JM", 1, "Jerusalem District", il_jm),
                         ("PS-JEM", 1, "Quds Governorate", ps_jem)])
    monkeypatch.setattr(resolver, "geometry_ok", lambda: (True, []))
    monkeypatch.setattr(resolver, "_load_trees", lambda dataset: cache)
    monkeypatch.setattr(resolver, "_settings", lambda: {
        "active_dataset": "SIRAJ-OFFLINE-ADMIN", "gazetteer_dataset": None,
        "border_tolerance_m": 50, "reverse_max_m": 5000, "ambiguity_m": 250,
        "country_code": "PS", "sea_gap_m": 5000,
    })

    result = resolver._resolve_one(31.78, 35.22)  # Old City

    assert result["on_land"] is True
    assert result["ambiguous"] is True
    assert "boundary_ambiguity" in result["warnings"]
    primary = result["admin_chain"].get("governorate") or {}
    assert primary.get("pcode") == "PS-JEM", primary
    rivals = [c for c in result["candidates"] if c.get("contains")]
    assert [c["pcode"] for c in rivals] == ["IL-JM"], result["candidates"]
    assert rivals[0]["distance_m"] == 0.0


def test_a_single_claim_is_not_ambiguous(resolver, monkeypatch):
    pytest.importorskip("shapely")
    from shapely.geometry import Polygon

    only = Polygon([(35.15, 31.70), (35.30, 31.70), (35.30, 31.80), (35.15, 31.80)])
    cache = _fake_cache([("PS-RBH", 1, "Ramallah and al-Bireh", only)])
    monkeypatch.setattr(resolver, "geometry_ok", lambda: (True, []))
    monkeypatch.setattr(resolver, "_load_trees", lambda dataset: cache)
    monkeypatch.setattr(resolver, "_settings", lambda: {
        "active_dataset": "SIRAJ-OFFLINE-ADMIN", "gazetteer_dataset": None,
        "border_tolerance_m": 50, "reverse_max_m": 5000, "ambiguity_m": 250,
        "country_code": "PS", "sea_gap_m": 5000,
    })

    result = resolver._resolve_one(31.75, 35.20)

    assert result["ambiguous"] is False
    assert result["candidates"] == []
    assert "boundary_ambiguity" not in result["warnings"]
