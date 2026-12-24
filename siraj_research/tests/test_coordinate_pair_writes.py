# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Writers and fills honour the one pair contract (see utils.coordinates.pair_state).

Each case is a defect found in the sentinel audit: a stored zero filled per field,
a confirmed origin overwritten, a half pair completed, a zero written as a
location, and a copied centroid replaced with a zero that stays confirmed.
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research import geo_hierarchy, world_pack
from siraj_research.api import geo_package
from siraj_research.api.governorate_geo import geo_field_empty, geo_pair_state


def _gov(code, **values):
	frappe.db.delete("Governorate", {"name": code})
	return frappe.get_doc({
		"doctype": "Governorate", "code": code, "label_en": code, "label_ar": code,
		"country": "Jordan", "admin_level": 1, **values,
	}).insert()


class TestCoordinatePairWrites(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.db.rollback()

	def test_confirmed_origin_is_never_overwritten_by_a_fill(self):
		doc = _gov("ZZ-ORIGIN", latitude=0, longitude=0, coordinate_origin_confirmed=1)
		self.assertTrue(geo_hierarchy._write_spatial_fields(doc, {"bbox": "1,2,3,4"}, 33.0, 44.0, None))
		doc.reload()
		self.assertEqual((doc.latitude, doc.longitude), (0, 0))
		self.assertEqual(doc.bbox, "1,2,3,4")

	def test_stored_pair_with_one_zero_is_not_completed_with_an_incoming_point(self):
		# Float columns store "blank" as 0, so a half-known pair reads back as (10.5, 0.0).
		# That is a usable single-zero location and must not be completed from elsewhere.
		doc = _gov("ZZ-HALF", latitude=10.5, longitude=None)
		self.assertEqual(geo_pair_state(doc.as_dict()), "usable")
		geo_hierarchy._write_spatial_fields(doc, {}, 33.0, 44.0, None)
		doc.reload()
		self.assertEqual((doc.latitude, doc.longitude), (10.5, 0.0))

	def test_unset_pair_is_filled_as_a_whole_pair(self):
		doc = _gov("ZZ-UNSET", latitude=None, longitude=None)
		geo_hierarchy._write_spatial_fields(doc, {}, 33.0, 44.0, None)
		doc.reload()
		self.assertEqual((doc.latitude, doc.longitude), (33.0, 44.0))

	def test_unconfirmed_zero_incoming_is_not_written_as_a_location(self):
		doc = _gov("ZZ-ZIN", latitude=None, longitude=None)
		geo_hierarchy._write_spatial_fields(doc, {"bbox": "1,2,3,4"}, 0, 0, None)
		doc.reload()
		self.assertEqual(geo_pair_state(doc.as_dict()), "unset")  # no location written
		self.assertEqual(doc.bbox, "1,2,3,4")

	def test_single_zero_on_a_usable_pair_counts_as_a_location(self):
		doc = _gov("ZZ-EQ", latitude=None, longitude=None)
		geo_hierarchy._write_spatial_fields(doc, {}, 0.0, 12.5, None)
		doc.reload()
		self.assertEqual((doc.latitude, doc.longitude), (0.0, 12.5))

	def test_governorate_fill_predicates_follow_the_pair(self):
		self.assertTrue(geo_field_empty({"latitude": 0, "longitude": 0}, "latitude"))
		self.assertFalse(geo_field_empty({"latitude": 0, "longitude": 12.5}, "latitude"))
		self.assertEqual(geo_pair_state({"latitude": 10, "longitude": None}), "partial")

	def test_copied_centre_is_cleared_without_a_confirmed_zero(self):
		old = {"pcode": "ZZ-P1", "bbox": "0,0,1,1", "centroid_lat": 33.5, "centroid_lon": 44.5}
		gov = _gov("ZZ-COPY", latitude=33.5, longitude=44.5, bbox="0,0,1,1", pcode="ZZ-P1")
		world_pack._correct_copies(old, {"pcode": "ZZ-P1", "bbox": "2,2,3,3", "centroid_lat": 0, "centroid_lon": 0})
		gov.reload()
		self.assertEqual((gov.latitude, gov.longitude, gov.coordinate_origin_confirmed), (0, 0, 0))
		self.assertEqual(gov.bbox, "2,2,3,3")

	def test_copied_centre_moves_to_the_new_usable_centre(self):
		old = {"pcode": "ZZ-P2", "bbox": "0,0,1,1", "centroid_lat": 33.5, "centroid_lon": 44.5}
		gov = _gov("ZZ-MOVE", latitude=33.5, longitude=44.5, bbox="0,0,1,1", pcode="ZZ-P2")
		world_pack._correct_copies(old, {"pcode": "ZZ-P2", "bbox": "2,2,3,3", "centroid_lat": 35.0, "centroid_lon": 36.0})
		gov.reload()
		self.assertEqual((gov.latitude, gov.longitude), (35.0, 36.0))

	def test_a_centre_that_is_not_the_copy_is_left_alone(self):
		old = {"pcode": "ZZ-P3", "bbox": "0,0,1,1", "centroid_lat": 33.5, "centroid_lon": 44.5}
		gov = _gov("ZZ-OWN", latitude=10.0, longitude=20.0, bbox="0,0,1,1", pcode="ZZ-P3")
		world_pack._correct_copies(old, {"pcode": "ZZ-P3", "bbox": "2,2,3,3", "centroid_lat": 35.0, "centroid_lon": 36.0})
		gov.reload()
		self.assertEqual((gov.latitude, gov.longitude), (10.0, 20.0))


class TestGazetteerPackFilter(FrappeTestCase):
	"""The client package carries exactly the usable Gazetteer pairs."""

	dataset = "ZZ-PACKPAIRS"

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.delete("Gazetteer Place", {"dataset": self.dataset})

	def tearDown(self):
		frappe.db.rollback()

	def _place(self, key, latitude, longitude, origin=0):
		frappe.get_doc({
			"doctype": "Gazetteer Place", "name": f"ZZ-PP-{key}", "dataset": self.dataset,
			"name_en": key, "feature_code": "PPL", "pcode": f"PP-{key}",
			"latitude": latitude, "longitude": longitude, "coordinate_origin_confirmed": origin,
		}).db_insert()

	def test_only_usable_pairs_are_packed(self):
		self._place("ORDINARY", 33.3, 44.4)
		self._place("SINGLEZERO", 0.0, 12.5)           # a real meridian point
		self._place("CONFIRMED", 0.0, 0.0, origin=1)   # confirmed origin is a location
		self._place("UNSET", 0.0, 0.0)                 # unconfirmed sentinel: not a place
		self._place("INVALID", 95.0, 10.0)             # out of range: not a place
		packed = {row[2]: (row[0], row[1]) for row in geo_package._pack_places(self.dataset)}
		self.assertEqual(packed, {
			"PP-ORDINARY": (33.3, 44.4),
			"PP-SINGLEZERO": (0.0, 12.5),
			"PP-CONFIRMED": (0.0, 0.0),
		})

	def test_no_dataset_packs_nothing(self):
		self._place("ORDINARY", 33.3, 44.4)
		self.assertEqual(geo_package._pack_places(None), [])
