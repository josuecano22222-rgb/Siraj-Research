# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""country_by_name falls back to an unambiguous ISO alias and never invents a country."""

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research.countries import country_by_name


class TestCountryAliasLookup(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.andorra = frappe.db.get_value("Country", {"code": "ad"}, "name")

	def tearDown(self):
		frappe.db.rollback()

	def test_iso_name_finds_the_existing_document(self):
		if not self.andorra:
			self.skipTest("no Country with code ad on this site")
		self.assertEqual(country_by_name("Principality of Andorra"), self.andorra)

	def test_document_name_still_wins(self):
		if not self.andorra:
			self.skipTest("no Country with code ad on this site")
		self.assertEqual(country_by_name(self.andorra), self.andorra)

	def test_no_alias_invents_a_country(self):
		self.assertIsNone(country_by_name("Atlantis"))
		self.assertIsNone(country_by_name(""))

	def test_kosovo_keeps_its_existing_representation(self):
		# The approved representation: the Country document named "Kosovo" with code "xk",
		# created by the civil catalogue. No alias or new record is added for it.
		self.assertIsNone(country_by_name("Republic of Kosovo"))
		existing = frappe.db.get_value("Country", {"code": "xk"}, "name")
		if existing:
			self.assertEqual(existing, "Kosovo")
			self.assertEqual(country_by_name("Kosovo"), "Kosovo")

	def test_there_is_never_more_than_one_xk_country(self):
		self.assertLessEqual(frappe.db.count("Country", {"code": "xk"}), 1)
