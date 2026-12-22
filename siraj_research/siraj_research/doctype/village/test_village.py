# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research.geo_hierarchy import link_resolved_chain
from siraj_research.patches.v2_13 import complete_hierarchy_ancestors


class TestVillage(FrappeTestCase):
	def setUp(self):
		"""A district, and a municipality and a village that name only their parent."""
		self.district = frappe.get_all("District", filters={"country": "Iraq"}, limit=1,
		                               fields=["name", "governorate", "country"])[0]
		self.municipality = self.unit("Municipality", "TEST-MUN", district=self.district.name)
		self.village = self.unit("Village", "TEST-VIL", municipality=self.municipality.name)

	def unit(self, doctype, name, **parent):
		code = f"{name}-{frappe.generate_hash(length=8)}"
		return frappe.get_doc(doctype=doctype, code=code, label_en=code, label_ar="اختبار", **parent).insert()

	def assert_complete(self, doc):
		self.assertEqual((doc.district, doc.governorate, doc.country),
		                 (self.district.name, self.district.governorate, "Iraq"))

	def test_a_new_unit_names_every_unit_above_it(self):
		self.assert_complete(self.municipality)
		self.assert_complete(self.village)
		self.assert_complete(self.unit("Community", "TEST-COM", village=self.village.name))

	def test_a_unit_that_moves_takes_the_units_above_with_it(self):
		other = frappe.get_all("District", filters={"country": "Lebanon"}, limit=1, fields=["name", "governorate"])[0]
		self.municipality.district = other.name
		self.municipality.save()
		self.assertEqual((self.municipality.governorate, self.municipality.country), (other.governorate, "Lebanon"))

	def test_a_resolved_point_gives_units_that_the_forms_accept(self):
		"""The Link fields filter by country, governorate and district."""
		result = link_resolved_chain({"admin_chain": {
			"country": {"name_en": "Iraq", "pcode": "IQ"},
			"governorate": {"name_en": "Baghdad", "pcode": "IQ-BG"},
			"district": {"name_en": "Test district"}, "municipality": {"name_en": "Test town"},
			"village": {"name_en": "Test village"}}})
		names = {row["field"]: row["name"] for row in result["hierarchy"]}
		self.assertTrue(frappe.db.exists("Village", {
			"name": names["village"], "country": "Iraq", "governorate": names["governorate"],
			"district": names["district"], "municipality": names["municipality"]}))

	def test_older_units_are_completed(self):
		for doc in (self.municipality, self.village):
			doc.db_set({"country": None, "governorate": None})
		complete_hierarchy_ancestors.execute()
		self.assert_complete(self.municipality.reload())
		self.assert_complete(self.village.reload())
