"""Declared administrative levels follow the reference data, end to end.

A country whose bundled records populate a level must offer that level in the
cascade, the Place chain check and the browser boot payload. These tests run
against the real reference data on the site, not against fixtures.
"""

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research import record_icons
from siraj_research.country_admin_config import configured_country_codes, get_country_config
from siraj_research.geo_cascade import cascade
from siraj_research.tests._isolation_fixtures import _ensure_vocab


class TestDeclaredLevels(FrappeTestCase):
	def test_every_country_with_districts_declares_a_district_level(self):
		countries = set(frappe.get_all("District", pluck="country", distinct=True) or [])
		countries.discard(None)
		self.assertGreater(len(countries), 10)
		for code in countries:
			ids = [level["id"] for level in get_country_config(code)["levels"]]
			self.assertIn("district", ids, code)

	def test_jordan_offers_its_districts_below_a_governorate(self):
		row = frappe.db.get_value("District", {"country": "Jordan"}, ["governorate"], as_dict=True)
		answer = cascade("governorate", row.governorate, country="Jordan")
		self.assertEqual(answer["next_field"], "district")
		self.assertGreater(answer["total"], 0)
		for option in answer["options"]:
			self.assertEqual(frappe.db.get_value("District", option["value"], "governorate"), row.governorate)

	def test_a_country_without_reference_data_declares_no_levels(self):
		config = get_country_config("Antarctica")
		self.assertFalse(config["configured"])
		self.assertEqual([level["id"] for level in config["levels"]], ["country"])

	def test_the_browser_receives_every_declared_country(self):
		bootinfo = frappe._dict()
		record_icons.boot_session(bootinfo)
		countries = bootinfo.siraj_record_meta["country_admin_config"]["countries"]
		self.assertEqual(set(countries), set(configured_country_codes()))
		self.assertIn("district", [level["id"] for level in countries["JO"]["levels"]])
		self.assertIn("EG", countries)
		self.assertNotIn("AQ", countries)

	def test_a_jordanian_place_keeps_its_district_chain(self):
		district = frappe.db.get_value("District", {"country": "Jordan"}, ["name", "governorate"], as_dict=True)
		place_type = _ensure_vocab("Place Type", "declared_levels_test")
		data_group = frappe.db.get_value("Data Group", {}, "name")
		place = frappe.get_doc({
			"doctype": "Place", "place_type": place_type, "name_ar": "chain", "name_en": "chain",
			"country": "Jordan", "district": district.name, "data_group": data_group,
		}).insert(ignore_permissions=True)
		# The governorate follows the district, so the saved chain is the reference chain.
		self.assertEqual(place.governorate, district.governorate)
		self.assertEqual(frappe.db.get_value("District", place.district, "governorate"), place.governorate)
