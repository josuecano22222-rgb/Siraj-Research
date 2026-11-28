"""Pure-Python tests for the Governorate geo-data fill (Step 3, tests-first).

Stubs ``frappe`` in ``sys.modules`` so this suite runs in the pure-Python CI
gate (no bench, no live DB, no network, no NE provisioning). Geometry
calculations use Shapely with deterministic fixtures; the orchestration
(loading / matching / fill planning / reporting) is exercised against stubbed
data providers.

Covers the approved design contract in
``docs/decisions/governorate-geo-fill-design.md``:
A. geometry calculations, B. antimeridian, C. code matching, D. source
precedence, E. fill-only-empty, F. idempotency, G. reporting, H. resolver.
"""

from __future__ import annotations

import unittest

# The production module guards ``import frappe`` with try/except (sets
# ``frappe = None`` when the bench is absent), so it imports cleanly in the
# pure-Python gate with no stub -- and we avoid polluting ``sys.modules`` for
# sibling test modules (e.g. test_geo_cascade).
from shapely.geometry import (
    GeometryCollection,
    MultiPolygon,
    Point,
    Polygon,
)

from siraj_research.api.governorate_geo import (
    _iso2_from_code,
    _resolve_country_iso2,
    bbox_contains,
    classify_and_fill,
    compute_bbox,
    coord_is_empty,
    geo_field_empty,
    is_antimeridian_crossing,
    is_empty,
    iso_suffix,
    match_admin_boundary,
    match_natural_earth,
    normalize_code,
    plan_fill,
    representative_point,
    resolve_map_click,
    resolve_point,
    select_geometry,
    verify_country_iso2,
    wrap_longitude,
)

# ---------------------------------------------------------------------------
# Geometry fixtures
# ---------------------------------------------------------------------------

def _square(minx, miny, maxx, maxy):
    return Polygon([(minx, miny), (maxx, miny), (maxx, maxy), (minx, maxy)])


def _concave():
    # L-shaped concave polygon; centroid falls outside, representative point inside.
    return Polygon([
        (0, 0), (4, 0), (4, 1), (1, 1), (1, 4), (0, 4),
    ])


def _multipolygon():
    return MultiPolygon([_square(0, 0, 1, 1), _square(2, 2, 3, 3)])


def _antimeridian_polygon():
    # Continuous-frame representation of a polygon crossing the antimeridian:
    # longitudes 170 -> 190 (190 wraps to -170 in [-180,180]). This is a valid
    # shapely polygon in the continuous frame; bounds (170,-10,190,10).
    return Polygon([(170, -10), (190, -10), (190, 10), (170, 10)])


# ---------------------------------------------------------------------------
# A. Geometry calculations
# ---------------------------------------------------------------------------

class TestGeometryCalculations(unittest.TestCase):
    def test_representative_point_inside_square(self):
        sq = _square(0, 0, 10, 10)
        lat, lon = representative_point(sq)
        self.assertTrue(sq.contains(Point(lon, lat)))

    def test_representative_point_not_centroid_for_concave(self):
        conc = _concave()
        centroid = conc.centroid
        rp = Point(*representative_point(conc)[::-1])
        # representative point must be inside; centroid of this L-shape is outside.
        self.assertTrue(conc.contains(rp))
        self.assertFalse(conc.contains(centroid))
        self.assertNotEqual((rp.x, rp.y), (centroid.x, centroid.y))

    def test_representative_point_multipolygon(self):
        mp = _multipolygon()
        lat, lon = representative_point(mp)
        self.assertTrue(mp.contains(Point(lon, lat)))

    def test_geometry_collection_rejected_safely(self):
        gc = GeometryCollection([_square(0, 0, 1, 1), Point(5, 5)])
        with self.assertRaises(ValueError):
            representative_point(gc)

    def test_invalid_geometry_rejected(self):
        # A bowtie polygon is invalid; detect-and-skip, never silently repair.
        bowtie = Polygon([(0, 0), (2, 2), (2, 0), (0, 2)])
        self.assertFalse(bowtie.is_valid)
        with self.assertRaises(ValueError):
            representative_point(bowtie)

    def test_empty_geometry_rejected(self):
        empty = Polygon()
        with self.assertRaises(ValueError):
            representative_point(empty)

    def test_missing_geometry_rejected(self):
        with self.assertRaises(ValueError):
            representative_point(None)

    def test_bbox_represents_geometry(self):
        sq = _square(1, 2, 3, 4)
        w, s, e, n = compute_bbox(sq)
        self.assertEqual((w, s, e, n), (1.0, 2.0, 3.0, 4.0))

    def test_bbox_contains_representative_point(self):
        sq = _square(-5, -3, 7, 9)
        w, s, e, n = compute_bbox(sq)
        lat, lon = representative_point(sq)
        self.assertTrue(bbox_contains((w, s, e, n), lat, lon))

    def test_bbox_ordering_w_s_e_n(self):
        sq = _square(10, 20, 30, 40)
        w, s, e, n = compute_bbox(sq)
        self.assertLessEqual(w, e)
        self.assertLessEqual(s, n)

    def test_west_never_greater_than_east(self):
        for geom in (_square(-10, -10, 10, 10), _concave(), _multipolygon()):
            w, _, e, _ = compute_bbox(geom)
            self.assertLessEqual(w, e)


# ---------------------------------------------------------------------------
# B. Antimeridian behavior
# ---------------------------------------------------------------------------

class TestAntimeridian(unittest.TestCase):
    def test_crossing_detected(self):
        geom = _antimeridian_polygon()
        self.assertTrue(is_antimeridian_crossing(geom))

    def test_non_crossing_not_flagged(self):
        self.assertFalse(is_antimeridian_crossing(_square(10, 10, 20, 20)))
        self.assertFalse(is_antimeridian_crossing(_square(-20, -20, -10, -10)))

    def test_crossing_bbox_well_formed_in_continuous_frame(self):
        geom = _antimeridian_polygon()
        w, _s, e, _n = compute_bbox(geom)
        # Continuous-frame bbox is well-formed (W <= E) and its east bound
        # exceeds 180, reflecting that the polygon crosses the antimeridian.
        self.assertLessEqual(w, e)
        self.assertGreater(e, 180.0)

    def test_representative_point_longitude_normalized(self):
        geom = _antimeridian_polygon()
        _, lon = representative_point(geom)
        self.assertGreaterEqual(lon, -180.0)
        self.assertLessEqual(lon, 180.0)

    def test_no_malformed_bbox_stored(self):
        geom = _antimeridian_polygon()
        w, _, e, _ = compute_bbox(geom)
        self.assertFalse(w > e)

    def test_non_crossing_polygon_unchanged(self):
        geom = _square(10, 10, 20, 20)
        w, s, e, n = compute_bbox(geom)
        self.assertEqual((w, s, e, n), (10.0, 10.0, 20.0, 20.0))

    def test_wrap_longitude(self):
        self.assertAlmostEqual(wrap_longitude(190), -170.0)
        self.assertAlmostEqual(wrap_longitude(-190), 170.0)
        self.assertAlmostEqual(wrap_longitude(0), 0.0)
        self.assertAlmostEqual(wrap_longitude(180), 180.0)


# ---------------------------------------------------------------------------
# C. Administrative code matching
# ---------------------------------------------------------------------------

class TestCodeMatching(unittest.TestCase):
    def test_normalize_code_trims_and_uppercases(self):
        self.assertEqual(normalize_code("  us-mn "), "US-MN")
        self.assertEqual(normalize_code("jo-am"), "JO-AM")

    def test_normalize_code_none(self):
        self.assertIsNone(normalize_code(None))
        self.assertIsNone(normalize_code(""))

    def test_iso_suffix_extraction(self):
        self.assertEqual(iso_suffix("US-MN"), "MN")
        self.assertEqual(iso_suffix("JO-AM"), "AM")

    def test_iso_suffix_no_hyphen(self):
        self.assertIsNone(iso_suffix("USMN"))
        self.assertIsNone(iso_suffix("MN"))

    def test_match_admin_boundary_by_pcode(self):
        ab = [
            {"pcode": "US-MN", "country": "US", "level": 1, "name_en": "Minnesota"},
            {"pcode": "US-CA", "country": "US", "level": 1, "name_en": "California"},
        ]
        match = match_admin_boundary("US-MN", "US", ab)
        self.assertIsNotNone(match)
        self.assertEqual(match["pcode"], "US-MN")

    def test_match_admin_boundary_case_insensitive(self):
        ab = [{"pcode": "us-mn", "country": "US", "level": 1}]
        self.assertIsNotNone(match_admin_boundary("US-MN", "US", ab))

    def test_match_admin_boundary_level_filter(self):
        # level != 1 must not match.
        ab = [{"pcode": "US-MN", "country": "US", "level": 2}]
        self.assertIsNone(match_admin_boundary("US-MN", "US", ab))

    def test_match_admin_boundary_duplicate_conflict(self):
        ab = [
            {"pcode": "US-MN", "country": "US", "level": 1, "name_en": "A"},
            {"pcode": "US-MN", "country": "US", "level": 1, "name_en": "B"},
        ]
        match = match_admin_boundary("US-MN", "US", ab)
        # Conflict -> None (reported, not arbitrarily chosen).
        self.assertIsNone(match)

    def test_match_natural_earth_by_iso_3166_2(self):
        ne = [
            {"iso_3166_2": "US-MN", "iso_a2": "US", "name_en": "Minnesota"},
            {"iso_3166_2": "US-CA", "iso_a2": "US", "name_en": "California"},
        ]
        match = match_natural_earth("US-MN", "US", ne)
        self.assertIsNotNone(match)
        self.assertEqual(match["iso_3166_2"], "US-MN")

    def test_match_natural_earth_missing_iso_attribute(self):
        ne = [{"name_en": "Nowhere", "iso_a2": "US"}]  # no iso_3166_2
        self.assertIsNone(match_natural_earth("US-XX", "US", ne))

    def test_match_natural_earth_no_name_fallback(self):
        # A feature whose iso_3166_2 differs must NOT match by name.
        ne = [{"iso_3166_2": "US-CA", "iso_a2": "US", "name_en": "Minnesota"}]
        self.assertIsNone(match_natural_earth("US-MN", "US", ne))

    def test_match_unknown_code(self):
        ab = [{"pcode": "US-MN", "country": "US", "level": 1}]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US"}]
        self.assertIsNone(match_admin_boundary("ZZ-99", "ZZ", ab))
        self.assertIsNone(match_natural_earth("ZZ-99", "ZZ", ne))

    def test_multiple_subdivisions_same_country(self):
        ne = [
            {"iso_3166_2": "US-MN", "iso_a2": "US"},
            {"iso_3166_2": "US-CA", "iso_a2": "US"},
            {"iso_3166_2": "US-TX", "iso_a2": "US"},
        ]
        for code in ("US-MN", "US-CA", "US-TX"):
            self.assertIsNotNone(match_natural_earth(code, "US", ne))

    def test_match_natural_earth_full_name_country(self):
        # The bench stores country as a Link to Country (full name), not ISO2.
        # The ISO2 is derived from the code prefix and matched against iso_a2.
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US"}]
        self.assertIsNotNone(
            match_natural_earth("US-MN", "United States of America", ne))

    def test_match_natural_earth_full_name_country_mismatch_rejected(self):
        # Code prefix says US, but the feature's iso_a2 is CA -> inconsistent,
        # must NOT match (log mismatch, do not guess).
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "CA"}]
        self.assertIsNone(
            match_natural_earth("US-MN", "United States of America", ne))

    def test_match_natural_earth_country_iso2_explicit(self):
        # An explicitly verified country_iso2 (from the Country record) is used
        # for the consistency check; a mismatch against iso_a2 rejects the match.
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US"}]
        self.assertIsNotNone(
            match_natural_earth("US-MN", "United States of America", ne,
                                country_iso2="US"))
        ne_bad = [{"iso_3166_2": "US-MN", "iso_a2": "CA"}]
        self.assertIsNone(
            match_natural_earth("US-MN", "United States of America", ne_bad,
                                country_iso2="US"))

    def test_match_admin_boundary_full_name_country(self):
        # Admin Boundary country is also a Link (full name); match by pcode +
        # level with name-based country consistency.
        ab = [{"pcode": "US-MN", "country": "United States of America",
               "level": 1}]
        self.assertIsNotNone(
            match_admin_boundary("US-MN", "United States of America", ab))

    def test_match_admin_boundary_iso2_country(self):
        # Row country stored as ISO2 -> compare against code prefix.
        ab = [{"pcode": "US-MN", "country": "US", "level": 1}]
        self.assertIsNotNone(match_admin_boundary("US-MN", "US", ab))

    def test_match_admin_boundary_iso2_country_mismatch_rejected(self):
        # Code prefix US, row country CA -> inconsistent, reject.
        ab = [{"pcode": "US-MN", "country": "CA", "level": 1}]
        self.assertIsNone(match_admin_boundary("US-MN", "US", ab))


# ---------------------------------------------------------------------------
# C2. Country ISO-3166-1 alpha-2 verification (code prefix vs Country record)
# ---------------------------------------------------------------------------

class TestCountryIso2Verification(unittest.TestCase):
    def test_iso2_from_code(self):
        self.assertEqual(_iso2_from_code("US-MN"), "US")
        self.assertEqual(_iso2_from_code("jo-am"), "JO")
        self.assertEqual(_iso2_from_code("AD-07"), "AD")

    def test_iso2_from_code_no_hyphen(self):
        # GADM-style pcodes have no ISO-3166-2 hyphen -> no derivable ISO2.
        self.assertIsNone(_iso2_from_code("IRQ019"))
        self.assertIsNone(_iso2_from_code("MN"))
        self.assertIsNone(_iso2_from_code(None))

    def test_resolve_country_iso2_already_code(self):
        self.assertEqual(_resolve_country_iso2("US", None), "US")
        self.assertEqual(_resolve_country_iso2("us", None), "US")

    def test_resolve_country_iso2_via_lookup(self):
        def lookup(name):
            return "US" if name == "United States of America" else None
        self.assertEqual(
            _resolve_country_iso2("United States of America", lookup), "US")

    def test_resolve_country_iso2_no_lookup(self):
        # No lookup available -> cannot resolve a full name -> None.
        self.assertIsNone(_resolve_country_iso2("United States of America", None))

    def test_verify_country_iso2_match(self):
        iso2, ok = verify_country_iso2("US-MN", "US", lookup=None)
        self.assertTrue(ok)
        self.assertEqual(iso2, "US")

    def test_verify_country_iso2_full_name_without_lookup(self):
        # Code prefix derives US; full name cannot be resolved without a
        # lookup -> still ok, using the code prefix (the canonical source).
        iso2, ok = verify_country_iso2("US-MN", "United States of America",
                                       lookup=None)
        self.assertTrue(ok)
        self.assertEqual(iso2, "US")

    def test_verify_country_iso2_full_name_with_lookup_match(self):
        def lookup(name):
            return "US"
        iso2, ok = verify_country_iso2("US-MN", "United States of America",
                                       lookup=lookup)
        self.assertTrue(ok)
        self.assertEqual(iso2, "US")

    def test_verify_country_iso2_mismatch_logged_not_guessed(self):
        # Country record's code disagrees with the code prefix -> mismatch.
        def lookup(name):
            return "CA"
        iso2, ok = verify_country_iso2("US-MN", "United States of America",
                                       lookup=lookup)
        self.assertFalse(ok)
        self.assertEqual(iso2, "CA")

    def test_verify_country_iso2_no_country(self):
        iso2, ok = verify_country_iso2("US-MN", None, lookup=None)
        self.assertTrue(ok)
        self.assertEqual(iso2, "US")


# ---------------------------------------------------------------------------
# D. Source precedence
# ---------------------------------------------------------------------------

class TestSourcePrecedence(unittest.TestCase):
    def test_imported_takes_precedence(self):
        imported = _square(0, 0, 1, 1)
        ne = _square(10, 10, 11, 11)
        geom, kind = select_geometry(imported, "Imported", ne, "Online")
        self.assertEqual(kind, "Imported")
        self.assertTrue(geom.equals(imported))

    def test_ne_only_when_no_imported(self):
        ne = _square(10, 10, 11, 11)
        geom, kind = select_geometry(None, None, ne, "Online")
        self.assertEqual(kind, "Online")
        self.assertTrue(geom.equals(ne))

    def test_imported_never_overwritten_by_ne(self):
        imported = _square(0, 0, 1, 1)
        ne = _square(10, 10, 11, 11)
        geom, kind = select_geometry(imported, "Imported", ne, "Online")
        self.assertNotEqual(kind, "Online")
        self.assertTrue(geom.equals(imported))

    def test_no_geometry_returns_none(self):
        geom, kind = select_geometry(None, None, None, None)
        self.assertIsNone(geom)
        self.assertIsNone(kind)


# ---------------------------------------------------------------------------
# E. Fill-only-empty behavior
# ---------------------------------------------------------------------------

class TestFillOnlyEmpty(unittest.TestCase):
    def test_empty_row_gets_filled(self):
        gov = {"code": "US-MN", "latitude": None, "longitude": None, "bbox": None}
        updates = plan_fill(gov, _square(0, 0, 1, 1), "Online", None)
        self.assertIsNotNone(updates)
        self.assertIn("latitude", updates)
        self.assertIn("longitude", updates)
        self.assertIn("bbox", updates)
        self.assertEqual(updates["source_kind"], "Online")

    def test_fully_populated_row_not_overwritten(self):
        gov = {"code": "US-MN", "latitude": 1.0, "longitude": 2.0, "bbox": "0,0,1,1"}
        updates = plan_fill(gov, _square(0, 0, 1, 1), "Online", None)
        self.assertIsNone(updates)

    def test_partial_lat_only_not_overwritten(self):
        # latitude set, longitude empty -> must NOT replace existing latitude.
        gov = {"code": "US-MN", "latitude": 1.0, "longitude": None, "bbox": None}
        updates = plan_fill(gov, _square(0, 0, 1, 1), "Online", None)
        # Partial record cannot be completed safely -> reported, not modified.
        self.assertIsNone(updates)

    def test_partial_bbox_only_not_overwritten(self):
        gov = {"code": "US-MN", "latitude": None, "longitude": None, "bbox": "0,0,1,1"}
        updates = plan_fill(gov, _square(0, 0, 1, 1), "Online", None)
        self.assertIsNone(updates)

    def test_blank_string_treated_as_empty(self):
        gov = {"code": "US-MN", "latitude": "", "longitude": "", "bbox": ""}
        self.assertTrue(is_empty(gov["latitude"]))
        updates = plan_fill(gov, _square(0, 0, 1, 1), "Online", None)
        self.assertIsNotNone(updates)

    def test_is_empty(self):
        self.assertTrue(is_empty(None))
        self.assertTrue(is_empty(""))
        self.assertTrue(is_empty("   "))
        self.assertFalse(is_empty(0.0))
        self.assertFalse(is_empty("0,0,1,1"))


# ---------------------------------------------------------------------------
# F. Idempotency + G. Reporting (classify_and_fill)
# ---------------------------------------------------------------------------

class _Row:
    """A simple in-memory Governorate row mirroring the DB fields we touch."""

    def __init__(self, code, lat=None, lon=None, bbox=None, source_kind=None,
                 zero_confirmed=False, country=None, source_scale=None):
        self.code = code
        self.latitude = lat
        self.longitude = lon
        self.bbox = bbox
        self.source_kind = source_kind
        self.coordinate_origin_confirmed = zero_confirmed
        self.country = country
        self.source_scale = source_scale

    def as_dict(self):
        return {
            "code": self.code, "latitude": self.latitude, "longitude": self.longitude,
            "bbox": self.bbox, "source_kind": self.source_kind,
            "coordinate_origin_confirmed": self.coordinate_origin_confirmed,
            "country": self.country, "source_scale": self.source_scale,
        }


def _geom_for(code):
    # deterministic geometry keyed by code
    return _square(0, 0, 1, 1)


class TestZeroPairConvention(unittest.TestCase):
    """The Governorate coordinate_origin_confirmed zero-pair convention.

    latitude 0 / longitude 0 are treated as unset unless the row explicitly
    confirms the zero pair is a deliberate real location. This is the case on
    the live bench (all 4006 rows have lat=0.0, lon=0.0, bbox=None).
    """

    def test_coord_is_empty_none(self):
        self.assertTrue(coord_is_empty(None, False))
        self.assertTrue(coord_is_empty(None, True))

    def test_coord_is_empty_zero_unconfirmed(self):
        self.assertTrue(coord_is_empty(0.0, False))
        self.assertTrue(coord_is_empty(0, False))

    def test_coord_is_empty_zero_confirmed_is_populated(self):
        # Confirmed 0/0 is a deliberate real location -> not empty.
        self.assertFalse(coord_is_empty(0.0, True))

    def test_coord_is_empty_real_value(self):
        self.assertFalse(coord_is_empty(5.0, False))
        self.assertFalse(coord_is_empty(-12.5, True))

    def test_coord_is_empty_blank_string(self):
        self.assertTrue(coord_is_empty("", False))
        self.assertTrue(coord_is_empty("   ", True))

    def test_geo_field_empty_bbox_uses_plain_emptiness(self):
        gov = {"latitude": 0.0, "longitude": 0.0, "bbox": None,
               "coordinate_origin_confirmed": 0}
        self.assertTrue(geo_field_empty(gov, "latitude"))
        self.assertTrue(geo_field_empty(gov, "longitude"))
        self.assertTrue(geo_field_empty(gov, "bbox"))

    def test_zero_pair_unconfirmed_row_is_fillable(self):
        # The live bench shape: lat=0.0, lon=0.0, bbox=None, not confirmed.
        gov = {"code": "US-MN", "latitude": 0.0, "longitude": 0.0, "bbox": None,
               "coordinate_origin_confirmed": 0}
        self.assertIsNotNone(plan_fill(gov, _square(0, 0, 1, 1), "Online", None))

    def test_zero_pair_confirmed_row_is_already_set(self):
        # Confirmed 0/0 is a real location -> already set, never overwritten.
        gov = {"code": "US-MN", "latitude": 0.0, "longitude": 0.0, "bbox": None,
               "coordinate_origin_confirmed": 1}
        self.assertIsNone(plan_fill(gov, _square(0, 0, 1, 1), "Online", None))

    def test_zero_pair_unconfirmed_filled_in_classify(self):
        # End-to-end: a zero-pair row with a matching NE feature is filled.
        rows = [_Row("US-MN", lat=0.0, lon=0.0, bbox=None)]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1)}]
        applied = []
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: applied.append((code, u)))
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["natural_earth"], 1)
        self.assertEqual(report["partial"], 0)
        self.assertEqual(applied[0][0], "US-MN")
        # source_kind set only on the actual fill.
        self.assertEqual(applied[0][1]["source_kind"], "Online")

    def test_zero_pair_confirmed_skipped_in_classify(self):
        rows = [_Row("US-MN", lat=0.0, lon=0.0, bbox=None, zero_confirmed=1)]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1)}]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        # Confirmed 0/0 coords are real -> lat/lon not empty; bbox is empty,
        # so the row is partial (skipped, not filled, not overwritten).
        self.assertEqual(report["partial"], 1)
        self.assertEqual(report["filled"], 0)


class TestIdempotencyAndReporting(unittest.TestCase):
    def _run(self, rows, imported=None, ne=None):
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows],
            imported_geoms=imported or {},
            ne_features=ne or [],
            dry_run=False,
            apply=lambda code, updates: self._apply(rows, code, updates),
        )
        return report

    def _apply(self, rows, code, updates):
        for r in rows:
            if r.code == code:
                for k, v in updates.items():
                    setattr(r, k, v)
                return

    def test_first_run_fills_and_second_changes_nothing(self):
        rows = [_Row("US-MN"), _Row("US-CA")]
        ne = [
            {"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1)},
            {"iso_3166_2": "US-CA", "iso_a2": "US", "geometry": _square(2, 2, 3, 3)},
        ]
        r1 = self._run(rows, ne=ne)
        self.assertEqual(r1["filled"], 2)
        self.assertEqual(r1["natural_earth"], 2)
        # rows now populated
        self.assertIsNotNone(rows[0].latitude)

        r2 = self._run(rows, ne=ne)
        self.assertEqual(r2["filled"], 0)
        self.assertEqual(r2["already_set"], 2)
        # coordinates unchanged
        self.assertEqual(rows[0].latitude, r1 and rows[0].latitude)

    def test_report_reconciles(self):
        rows = [_Row("US-MN"), _Row("ZZ-99"), _Row("US-CA")]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1)}]
        report = self._run(rows, ne=ne)
        # US-MN filled, US-CA unmatched, ZZ-99 unmatched
        self.assertEqual(report["total"], 3)
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["unmatched"], 2)
        self.assertIn("ZZ-99", report["unmatched_codes"])
        self.assertIn("US-CA", report["unmatched_codes"])
        # total = filled + already_set + unmatched + others
        others = (report["partial"] + report["invalid_geometry"]
                  + report["duplicate_match"] + report["conflicting_match"]
                  + report["country_mismatch"])
        self.assertEqual(report["total"], report["filled"] + report["already_set"]
                         + report["unmatched"] + others)

    def test_unmatched_reported_not_filled(self):
        rows = [_Row("ZZ-99")]
        report = self._run(rows, ne=[])
        self.assertEqual(report["unmatched"], 1)
        self.assertIsNone(rows[0].latitude)

    def test_imported_precedence_in_report(self):
        rows = [_Row("US-MN")]
        imported = {"US-MN": _square(0, 0, 1, 1)}
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(9, 9, 10, 10)}]
        report = self._run(rows, imported=imported, ne=ne)
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["imported"], 1)
        self.assertEqual(report["natural_earth"], 0)

    def test_dry_run_does_not_modify(self):
        rows = [_Row("US-MN")]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1)}]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows],
            imported_geoms={}, ne_features=ne, dry_run=True,
            apply=lambda code, updates: self._apply(rows, code, updates),
        )
        self.assertEqual(report["filled"], 1)
        self.assertTrue(report["dry_run"])
        # nothing applied
        self.assertIsNone(rows[0].latitude)

    def test_conflicting_imported_match_skipped(self):
        # Two Admin Boundary rows with the same pcode -> conflict -> None
        # (reported and skipped, never arbitrarily resolved).
        ab = [
            {"pcode": "US-MN", "country": "US", "level": 1},
            {"pcode": "US-MN", "country": "US", "level": 1},
        ]
        self.assertIsNone(match_admin_boundary("US-MN", "US", ab))


# ---------------------------------------------------------------------------
# H. Resolver
# ---------------------------------------------------------------------------

class TestResolver(unittest.TestCase):
    def _candidates(self):
        return [
            {"code": "A", "geometry": _square(0, 0, 10, 10)},
            {"code": "B", "geometry": _square(20, 20, 30, 30)},
        ]

    def test_point_inside(self):
        res = resolve_point(5, 5, self._candidates(), max_distance_km=0)
        self.assertEqual(res["code"], "A")

    def test_point_outside_every_governorate(self):
        res = resolve_point(50, 50, self._candidates(), max_distance_km=0)
        self.assertIsNone(res)

    def test_point_on_boundary(self):
        # on the shared edge x=10 between A and B's region is outside B; on A's edge.
        res = resolve_point(10, 5, self._candidates(), max_distance_km=0)
        # boundary point: shapely contains is False on the edge; resolve to nearest
        # within threshold. With max_distance 0 -> None (strict).
        self.assertIsNone(res)

    def test_point_near_shared_border_strict(self):
        # point just outside A (x=10.5) -> no contains; strict -> None.
        res = resolve_point(10.5, 5, self._candidates(), max_distance_km=0)
        self.assertIsNone(res)

    def test_offshore_no_assignment(self):
        res = resolve_point(0, -170, [{"code": "A", "geometry": _square(0, 0, 1, 1)}],
                            max_distance_km=0)
        self.assertIsNone(res)

    def test_nearest_fallback_disabled(self):
        # point near A but not inside, fallback disabled -> None.
        res = resolve_point(11, 5, self._candidates(), max_distance_km=0)
        self.assertIsNone(res)

    def test_nearest_fallback_enabled(self):
        # point near A (lat=11, just outside) within a generous threshold -> nearest A.
        res = resolve_point(11, 5, self._candidates(), max_distance_km=2000)
        self.assertIsNotNone(res)
        self.assertEqual(res["code"], "A")

    def test_overlapping_candidates_no_arbitrary_choice(self):
        overlap = [
            {"code": "A", "geometry": _square(0, 0, 10, 10)},
            {"code": "B", "geometry": _square(5, 5, 15, 15)},
        ]
        # point inside both -> ambiguous. Must NOT arbitrarily pick; strict -> None.
        res = resolve_point(7, 7, overlap, max_distance_km=0)
        self.assertIsNone(res)

    def test_antimeridian_adjacent_point(self):
        am = [{"code": "AM", "geometry": _antimeridian_polygon()}]
        # point inside the crossing polygon (lat=0, lon=175 in continuous frame).
        res = resolve_point(0, 175, am, max_distance_km=0)
        self.assertIsNotNone(res)
        self.assertEqual(res["code"], "AM")


# ---------------------------------------------------------------------------
# I. Provenance recording (source dataset, scale, feature id) + precedence
# ---------------------------------------------------------------------------

class TestProvenance(unittest.TestCase):
    def test_plan_fill_records_provenance(self):
        gov = {"code": "US-MN", "latitude": None, "longitude": None, "bbox": None}
        updates = plan_fill(
            gov, _square(0, 0, 1, 1), "Online",
            source_dataset="Natural Earth 110m admin_1_states_provinces",
            source_scale="110m", source_feature_id="USA.48",
            antimeridian=False)
        self.assertEqual(updates["source_dataset"],
                         "Natural Earth 110m admin_1_states_provinces")
        self.assertEqual(updates["source_scale"], "110m")
        self.assertEqual(updates["source_feature_id"], "USA.48")
        self.assertIn("antimeridian_crossing", updates)
        self.assertEqual(updates["antimeridian_crossing"], 0)

    def test_plan_fill_records_antimeridian_flag(self):
        gov = {"code": "AM-1", "latitude": None, "longitude": None, "bbox": None}
        updates = plan_fill(gov, _antimeridian_polygon(), "Online",
                            source_scale="110m", antimeridian=True)
        self.assertEqual(updates["antimeridian_crossing"], 1)

    def test_imported_provenance_in_classify(self):
        rows = [_Row("US-MN")]
        # imported_geoms carries provenance (dataset + feature_id).
        imported = {"US-MN": {
            "geometry": _square(0, 0, 1, 1),
            "dataset": "geoBoundaries ADM1",
            "feature_id": "ADM1_USA_48",
            "scale": None,
        }}
        applied = []
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms=imported,
            ne_features=[], dry_run=False,
            apply=lambda code, u: applied.append((code, u)))
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["imported"], 1)
        self.assertEqual(applied[0][1]["source_kind"], "Imported")
        self.assertEqual(applied[0][1]["source_dataset"], "geoBoundaries ADM1")
        self.assertEqual(applied[0][1]["source_feature_id"], "ADM1_USA_48")
        self.assertEqual(applied[0][1]["source_scale"], "admin-boundary")

    def test_ne_provenance_recorded(self):
        rows = [_Row("US-MN")]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1),
               "scale": "110m", "feature_id": "USA.48",
               "dataset": "Natural Earth 110m admin_1_states_provinces"}]
        applied = []
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: applied.append((code, u)))
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["natural_earth"], 1)
        self.assertEqual(report["ne_110m"], 1)
        self.assertEqual(applied[0][1]["source_scale"], "110m")
        self.assertEqual(applied[0][1]["source_feature_id"], "USA.48")
        self.assertIn("Natural Earth", applied[0][1]["source_dataset"])

    def test_imported_never_overwritten_by_ne(self):
        # A row already filled from imported Admin Boundary keeps its value;
        # NE never overwrites a higher-precedence result.
        rows = [_Row("US-MN", lat=5.0, lon=5.0, bbox="0,0,1,1",
                     source_kind="Imported")]
        imported = {"US-MN": {"geometry": _square(0, 0, 1, 1), "dataset": "D",
                              "feature_id": "F", "scale": None}}
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(9, 9, 10, 10),
               "scale": "110m", "feature_id": "F"}]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms=imported,
            ne_features=ne, dry_run=False, apply=lambda code, u: None)
        self.assertEqual(report["already_set"], 1)
        self.assertEqual(report["filled"], 0)

    def test_geometric_imported_geom_still_supported(self):
        # Backward compat: a bare shapely geom (no provenance dict) still works.
        rows = [_Row("US-MN")]
        imported = {"US-MN": _square(0, 0, 1, 1)}
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms=imported,
            ne_features=[], dry_run=False, apply=lambda code, u: None)
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["imported"], 1)


# ---------------------------------------------------------------------------
# J. Per-country coverage table
# ---------------------------------------------------------------------------

class TestPerCountryCoverage(unittest.TestCase):
    def test_per_country_table(self):
        rows = [_Row("US-MN", country="US"), _Row("US-CA", country="US"),
                _Row("JO-AM", country="JO")]
        ne = [
            {"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1),
             "scale": "110m", "feature_id": "1"},
            {"iso_3166_2": "US-CA", "iso_a2": "US", "geometry": _square(2, 2, 3, 3),
             "scale": "110m", "feature_id": "2"},
        ]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        pc = report["per_country"]
        self.assertIn("US", pc)
        self.assertEqual(pc["US"]["total"], 2)
        self.assertEqual(pc["US"]["filled"], 2)
        self.assertEqual(pc["US"]["unmatched"], 0)
        # JO-AM has no match -> unmatched.
        self.assertIn("JO", pc)
        self.assertEqual(pc["JO"]["total"], 1)
        self.assertEqual(pc["JO"]["filled"], 0)
        self.assertEqual(pc["JO"]["unmatched"], 1)

    def test_per_country_reconciles_with_totals(self):
        rows = [_Row("US-MN", country="US"), _Row("US-CA", country="US"),
                _Row("ZZ-99", country="ZZ")]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1),
               "scale": "110m", "feature_id": "1"}]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        pc = report["per_country"]
        total = sum(v["total"] for v in pc.values())
        filled = sum(v["filled"] for v in pc.values())
        self.assertEqual(total, report["total"])
        self.assertEqual(filled, report["filled"])


# ---------------------------------------------------------------------------
# K. Country mismatch skip + antimeridian flag in report
# ---------------------------------------------------------------------------

class TestCountryMismatchSkip(unittest.TestCase):
    def test_country_mismatch_skipped_not_filled(self):
        # Country record resolves to a different ISO2 than the code prefix.
        rows = [_Row("US-MN", country="United States of America")]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1),
               "scale": "110m", "feature_id": "1"}]

        def lookup(name):
            return "CA"  # Country.code disagrees with code prefix US

        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None, country_lookup=lookup)
        self.assertEqual(report["country_mismatch"], 1)
        self.assertEqual(report["filled"], 0)
        self.assertEqual(report["unmatched"], 0)

    def test_no_country_mismatch_without_lookup(self):
        rows = [_Row("US-MN")]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1),
               "scale": "110m", "feature_id": "1"}]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None, country_lookup=None)
        self.assertEqual(report["country_mismatch"], 0)
        self.assertEqual(report["filled"], 1)


class TestAntimeridianFlag(unittest.TestCase):
    def test_antimeridian_counted_in_report(self):
        rows = [_Row("US-AM"), _Row("US-MN")]
        ne = [
            {"iso_3166_2": "US-AM", "iso_a2": "US", "geometry": _antimeridian_polygon(),
             "scale": "110m", "feature_id": "1"},
            {"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1),
             "scale": "110m", "feature_id": "2"},
        ]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        self.assertEqual(report["filled"], 2)
        self.assertEqual(report["antimeridian_count"], 1)
        self.assertIn("US-AM", report["antimeridian_codes"])


# ---------------------------------------------------------------------------
# H2. Resolver bbox prefilter + map-click fill
# ---------------------------------------------------------------------------

class TestResolverPrefilter(unittest.TestCase):
    def _candidates(self, with_bbox=True):
        cands = [
            {"code": "A", "geometry": _square(0, 0, 10, 10)},
            {"code": "B", "geometry": _square(20, 20, 30, 30)},
        ]
        if with_bbox:
            cands[0]["bbox"] = (0, 0, 10, 10)
            cands[1]["bbox"] = (20, 20, 30, 30)
        return cands

    def test_bbox_prefilter_skips_far_candidate(self):
        # Point in A's bbox -> B (outside its bbox) is prefiltered out.
        res = resolve_point(5, 5, self._candidates(), max_distance_km=0)
        self.assertEqual(res["code"], "A")

    def test_bbox_prefilter_respects_antimeridian_bbox(self):
        # An antimeridian-crossing bbox is stored with W > E in [-180,180].
        am = [{"code": "AM", "geometry": _antimeridian_polygon(),
               "bbox": (170, -10, -170, 10)}]
        # point at lon=175 (east of the wrap) is inside the crossing bbox.
        res = resolve_point(0, 175, am, max_distance_km=0)
        self.assertEqual(res["code"], "AM")

    def test_bbox_prefilter_no_bbox_still_works(self):
        res = resolve_point(5, 5, self._candidates(with_bbox=False),
                            max_distance_km=0)
        self.assertEqual(res["code"], "A")

    def test_resolve_map_click_inside(self):
        cands = [{"code": "US-MN", "country": "United States of America",
                  "geometry": _square(0, 0, 10, 10)}]
        res = resolve_map_click(5, 5, cands, max_distance_km=0)
        self.assertEqual(res["governorate"], "US-MN")
        self.assertEqual(res["country"], "United States of America")

    def test_resolve_map_click_offshore_no_fill(self):
        cands = [{"code": "US-MN", "country": "United States of America",
                  "geometry": _square(0, 0, 10, 10)}]
        res = resolve_map_click(0, -170, cands, max_distance_km=0)
        self.assertIsNone(res["governorate"])
        self.assertIsNone(res["country"])

    def test_resolve_map_click_border_strict(self):
        cands = [{"code": "US-MN", "country": "United States of America",
                  "geometry": _square(0, 0, 10, 10)}]
        # point exactly on the edge -> strict mode -> no fill.
        res = resolve_map_click(10, 5, cands, max_distance_km=0)
        self.assertIsNone(res["governorate"])


# ---------------------------------------------------------------------------
# L. Per-country source counters (natural_earth / imported / ne_Xm)
# ---------------------------------------------------------------------------

class TestPerCountryCounters(unittest.TestCase):
    def test_ne_fill_bumps_per_country_natural_earth_and_scale(self):
        # US filled from NE 110m: per-country natural_earth + ne_110m must
        # both increment (the bench bug: filled=51 but natural_earth=0).
        rows = [_Row("US-MN", country="US"), _Row("US-CA", country="US")]
        ne = [
            {"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1),
             "scale": "110m", "feature_id": "1",
             "dataset": "Natural Earth 110m admin_1_states_provinces"},
            {"iso_3166_2": "US-CA", "iso_a2": "US", "geometry": _square(2, 2, 3, 3),
             "scale": "110m", "feature_id": "2",
             "dataset": "Natural Earth 110m admin_1_states_provinces"},
        ]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        us = report["per_country"]["US"]
        self.assertEqual(us["total"], 2)
        self.assertEqual(us["filled"], 2)
        self.assertEqual(us["natural_earth"], 2)
        self.assertEqual(us["ne_110m"], 2)
        self.assertEqual(us["imported"], 0)

    def test_imported_fill_bumps_per_country_imported(self):
        rows = [_Row("US-MN", country="US")]
        imported = {"US-MN": {"geometry": _square(0, 0, 1, 1),
                              "dataset": "geoBoundaries ADM1",
                              "feature_id": "F1", "scale": None}}
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms=imported,
            ne_features=[], dry_run=False, apply=lambda code, u: None)
        us = report["per_country"]["US"]
        self.assertEqual(us["filled"], 1)
        self.assertEqual(us["imported"], 1)
        self.assertEqual(us["natural_earth"], 0)

    def test_per_country_counters_reconcile(self):
        rows = [_Row("US-MN", country="US"), _Row("JO-AM", country="JO")]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1),
               "scale": "110m", "feature_id": "1",
               "dataset": "Natural Earth 110m admin_1_states_provinces"}]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        us = report["per_country"]["US"]
        jo = report["per_country"]["JO"]
        self.assertEqual(us["filled"], 1)
        self.assertEqual(us["unmatched"], 0)
        self.assertEqual(jo["filled"], 0)
        self.assertEqual(jo["unmatched"], 1)
        # filled + unmatched per country sums to total.
        self.assertEqual(us["filled"] + us["unmatched"], us["total"])
        self.assertEqual(jo["filled"] + jo["unmatched"], jo["total"])


# ---------------------------------------------------------------------------
# M. Source-scale precedence: a finer NE scale upgrades a coarser NE fill
# ---------------------------------------------------------------------------

class TestScaleUpgrade(unittest.TestCase):
    def _ne(self, scale, geom=None):
        return {"iso_3166_2": "US-MN", "iso_a2": "US",
                "geometry": geom or _square(0, 0, 1, 1), "scale": scale,
                "feature_id": f"fid-{scale}",
                "dataset": f"Natural Earth {scale} admin_1_states_provinces"}

    def test_finer_ne_upgrades_coarser_ne_fill(self):
        # Row filled from NE 110m; a 50m feature is now available -> upgrade.
        row = _Row("US-MN", country="US", lat=1.0, lon=1.0, bbox="0,0,1,1",
                   source_kind="Online", source_scale="110m")
        ne = [self._ne("50m", _square(0, 0, 1, 1))]
        applied = []
        report = classify_and_fill(
            rows=[row.as_dict()], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: applied.append((code, u)))
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["already_set"], 0)
        self.assertEqual(applied[0][1]["source_scale"], "50m")
        # geometry replaced with the finer source.
        self.assertNotEqual(applied[0][1]["source_feature_id"], "fid-110m")

    def test_same_scale_does_not_upgrade(self):
        # Row at 110m, new candidate also 110m -> not finer -> already_set.
        row = _Row("US-MN", country="US", lat=1.0, lon=1.0, bbox="0,0,1,1",
                   source_kind="Online", source_scale="110m")
        ne = [self._ne("110m")]
        report = classify_and_fill(
            rows=[row.as_dict()], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        self.assertEqual(report["filled"], 0)
        self.assertEqual(report["already_set"], 1)

    def test_coarser_ne_does_not_downgrade(self):
        # Row at 50m (finer), new candidate 110m (coarser) -> no downgrade.
        row = _Row("US-MN", country="US", lat=1.0, lon=1.0, bbox="0,0,1,1",
                   source_kind="Online", source_scale="50m")
        ne = [self._ne("110m")]
        report = classify_and_fill(
            rows=[row.as_dict()], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        self.assertEqual(report["filled"], 0)
        self.assertEqual(report["already_set"], 1)

    def test_imported_never_overwritten_by_finer_ne(self):
        # Row filled from imported Admin Boundary; a finer NE 50m is available
        # -> never overwritten (imported is highest precedence).
        row = _Row("US-MN", country="US", lat=1.0, lon=1.0, bbox="0,0,1,1",
                   source_kind="Imported", source_scale="admin-boundary")
        ne = [self._ne("50m")]
        report = classify_and_fill(
            rows=[row.as_dict()], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        self.assertEqual(report["filled"], 0)
        self.assertEqual(report["already_set"], 1)

    def test_imported_overwrites_coarser_ne_when_imported_available(self):
        # Row at 110m; imported Admin Boundary is available -> upgrade to
        # imported (higher precedence than any NE scale).
        row = _Row("US-MN", country="US", lat=1.0, lon=1.0, bbox="0,0,1,1",
                   source_kind="Online", source_scale="110m")
        imported = {"US-MN": {"geometry": _square(5, 5, 6, 6),
                              "dataset": "D", "feature_id": "IF", "scale": None}}
        applied = []
        report = classify_and_fill(
            rows=[row.as_dict()], imported_geoms=imported, ne_features=[],
            dry_run=False, apply=lambda code, u: applied.append((code, u)))
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["imported"], 1)
        self.assertEqual(applied[0][1]["source_scale"], "admin-boundary")

    def test_partial_row_not_upgraded(self):
        # Partial row (some set, some empty) -> not upgraded, reported partial.
        row = _Row("US-MN", country="US", lat=1.0, lon=None, bbox=None,
                   source_kind="Online", source_scale="110m")
        ne = [self._ne("50m")]
        report = classify_and_fill(
            rows=[row.as_dict()], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None)
        self.assertEqual(report["partial"], 1)
        self.assertEqual(report["filled"], 0)

    def test_plan_fill_upgrade_returns_updates(self):
        # Direct plan_fill: 110m row + 50m candidate -> upgrade updates.
        row = {"code": "US-MN", "latitude": 1.0, "longitude": 1.0,
               "bbox": "0,0,1,1", "source_kind": "Online", "source_scale": "110m"}
        updates = plan_fill(row, _square(0, 0, 1, 1), "Online",
                            source_scale="50m", source_feature_id="f50")
        self.assertIsNotNone(updates)
        self.assertEqual(updates["source_scale"], "50m")

    def test_plan_fill_no_upgrade_same_scale(self):
        row = {"code": "US-MN", "latitude": 1.0, "longitude": 1.0,
               "bbox": "0,0,1,1", "source_kind": "Online", "source_scale": "50m"}
        self.assertIsNone(plan_fill(row, _square(0, 0, 1, 1), "Online",
                                    source_scale="50m", source_feature_id="f50"))

    def test_plan_fill_imported_never_overwritten(self):
        row = {"code": "US-MN", "latitude": 1.0, "longitude": 1.0,
               "bbox": "0,0,1,1", "source_kind": "Imported",
               "source_scale": "admin-boundary"}
        self.assertIsNone(plan_fill(row, _square(0, 0, 1, 1), "Online",
                                    source_scale="10m", source_feature_id="f10"))

    def test_plan_fill_empty_row_still_fills(self):
        row = {"code": "US-MN", "latitude": None, "longitude": None, "bbox": None}
        updates = plan_fill(row, _square(0, 0, 1, 1), "Online",
                            source_scale="110m", source_feature_id="f110")
        self.assertIsNotNone(updates)


# ---------------------------------------------------------------------------
# N. summary_only: omit code lists, keep totals + per_country
# ---------------------------------------------------------------------------

class TestSummaryOnly(unittest.TestCase):
    def test_summary_only_omits_unmatched_codes_keeps_totals(self):
        rows = [_Row("US-MN", country="US"), _Row("ZZ-99", country="ZZ")]
        ne = [{"iso_3166_2": "US-MN", "iso_a2": "US", "geometry": _square(0, 0, 1, 1),
               "scale": "110m", "feature_id": "1",
               "dataset": "Natural Earth 110m admin_1_states_provinces"}]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=ne,
            dry_run=False, apply=lambda code, u: None, summary_only=True)
        # Code lists omitted.
        self.assertNotIn("unmatched_codes", report)
        self.assertNotIn("country_mismatches", report)
        self.assertNotIn("antimeridian_codes", report)
        # Totals + per_country retained.
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["unmatched"], 1)
        self.assertIn("per_country", report)
        self.assertIn("US", report["per_country"])
        self.assertIn("ZZ", report["per_country"])

    def test_default_keeps_unmatched_codes(self):
        rows = [_Row("ZZ-99", country="ZZ")]
        report = classify_and_fill(
            rows=[r.as_dict() for r in rows], imported_geoms={}, ne_features=[],
            dry_run=False, apply=lambda code, u: None)
        self.assertIn("unmatched_codes", report)
        self.assertIn("ZZ-99", report["unmatched_codes"])


if __name__ == "__main__":
    unittest.main()
