"""The units that a form offers after a choice in the Location section."""

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research.geo_cascade import MAX_OPTIONS, cascade


class TestHierarchyCascade(FrappeTestCase):
	def test_a_country_offers_its_own_governorates(self):
		answer = cascade("country", "Iraq")
		self.assertEqual(answer["next_field"], "governorate")
		self.assertEqual(answer["total"], frappe.db.count("Governorate", {"country": "Iraq"}))
		self.assertGreater(answer["total"], 0)
		for option in answer["options"]:
			self.assertEqual(frappe.db.get_value("Governorate", option["value"], "country"), "Iraq")

	def test_every_option_is_accepted_by_its_link_field(self):
		governorate = frappe.db.get_value("District", {"country": "Iraq"}, "governorate")
		answer = cascade("governorate", governorate, country="Iraq")
		self.assertEqual(answer["next_field"], "district")
		for option in answer["options"]:
			self.assertTrue(frappe.db.exists("District", {
				"name": option["value"], "governorate": governorate, "country": "Iraq"}))

	def test_a_level_that_the_country_lacks_is_skipped(self):
		self.assertEqual(cascade("governorate", "NL-FL", country="Netherlands")["next_field"], "municipality")

	def test_the_answer_stays_small(self):
		country = max(frappe.get_all("Governorate", fields=["country", {"COUNT": "*", "as": "units"}], group_by="country"),
		              key=lambda row: row.units)
		answer = cascade("country", country.country)
		self.assertGreater(answer["total"], MAX_OPTIONS)
		self.assertEqual(len(answer["options"]), MAX_OPTIONS)

	def test_an_unknown_value_breaks_nothing(self):
		answer = cascade("district", "No such district", country="Iraq")
		self.assertEqual(answer["chain"]["country"]["value"], "Iraq")
		self.assertEqual(answer["options"], [])
