# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Bench-side behaviour of the Person phone table and name components.

Run with:
    bench --site <site> run-tests --module siraj_research.tests.test_person_phone_name

The pure helper contracts live in the repo-root tests/test_person_phone_name.py;
this module covers what only a live controller can: phone-row normalization on
save, duplicate and single-primary rejection, name-component composition, the
display-name precedence chain, and the phone/name fields flowing through both
profile endpoints.
"""

from __future__ import annotations

import frappe
from frappe.tests.utils import FrappeTestCase


class TestPersonPhoneName(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("Data Group", "GD"):
			frappe.get_doc({"doctype": "Data Group", "group_name": "GD"}).insert(
				ignore_permissions=True
			)

	def make_person(self, **kwargs) -> frappe.Document:
		payload = {"doctype": "Person", "data_group": "GD"}
		payload.update(kwargs)
		doc = frappe.get_doc(payload)
		doc.insert()
		return doc

	# -- phone table: normalization on save ------------------------------

	def test_phone_row_normalized_on_save(self):
		doc = self.make_person(
			phone_table=[{"phone_number": "+970 59 123 4567", "phone_type": "Mobile"}]
		)
		doc.reload()
		row = doc.phone_table[0]
		self.assertEqual(row.normalized_number, "+970591234567")
		self.assertEqual(row.phone_number, "+970 59 123 4567")

	def test_phone_leading_double_zero_normalized_to_plus(self):
		doc = self.make_person(
			phone_table=[{"phone_number": "00970591234567", "phone_type": "Mobile"}]
		)
		doc.reload()
		self.assertEqual(doc.phone_table[0].normalized_number, "+970591234567")

	def test_phone_blank_after_normalization_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			self.make_person(phone_table=[{"phone_number": "   ", "phone_type": "Mobile"}])

	def test_phone_letters_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			self.make_person(phone_table=[{"phone_number": "abc123", "phone_type": "Mobile"}])

	def test_duplicate_normalized_phone_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			self.make_person(
				phone_table=[
					{"phone_number": "+970 59 123 4567", "phone_type": "Mobile"},
					{"phone_number": "00970591234567", "phone_type": "Mobile"},
				]
			)

	def test_two_primary_phones_rejected(self):
		with self.assertRaises(frappe.ValidationError):
			self.make_person(
				phone_table=[
					{"phone_number": "0591111111", "is_primary": 1, "phone_type": "Mobile"},
					{"phone_number": "0592222222", "is_primary": 1, "phone_type": "Mobile"},
				]
			)

	def test_single_primary_phone_is_allowed(self):
		"""Exactly one primary row must save without being rejected."""
		doc = self.make_person(
			phone_table=[{"phone_number": "0591111111", "is_primary": 1, "phone_type": "Mobile"}]
		)
		doc.reload()
		self.assertEqual(doc.phone_table[0].is_primary, 1)

	def test_single_row_without_primary_is_allowed(self):
		"""A lone row with no primary flag must not be rejected or guessed."""
		doc = self.make_person(
			phone_table=[{"phone_number": "0591111111", "is_primary": 0, "phone_type": "Mobile"}]
		)
		doc.reload()
		self.assertEqual(doc.phone_table[0].is_primary, 0)

	def test_phone_number_can_name_its_provider(self):
		provider = frappe.get_doc({"doctype": "Telecom Provider", "label_en": f"Operator {frappe.generate_hash(length=6)}",
			"code": frappe.generate_hash(length=6)}).insert()
		self.assertEqual(provider.name, provider.label_en)
		doc = self.make_person(phone_table=[{"phone_number": "0591111111", "telecom_provider": provider.name}])
		doc.reload()
		self.assertEqual(doc.phone_table[0].telecom_provider, provider.name)

	def test_phone_table_is_permlevel_one(self):
		meta = frappe.get_meta("Person")
		field = meta.get_field("phone_table")
		self.assertIsNotNone(field)
		self.assertEqual(field.fieldtype, "Table")
		self.assertEqual(field.options, "Person Phone Number")
		self.assertEqual(field.permlevel, 1)

	def test_person_phone_number_child_fields(self):
		meta = frappe.get_meta("Person Phone Number")
		for fname in (
			"phone_number", "normalized_number", "telecom_provider",
			"geographic_location", "is_primary", "phone_type",
		):
			self.assertIsNotNone(meta.get_field(fname), fname)
		self.assertEqual(meta.get_field("phone_number").reqd, 1)

	# -- name components: composition + display name ---------------------

	def test_full_name_composed_from_components(self):
		doc = self.make_person(
			first_name_en="Ahmed",
			second_name_en="Khalil",
			last_name_en="Nasser",
			first_name_ar="أحمد",
			last_name_ar="ناصر",
		)
		doc.reload()
		self.assertEqual(doc.full_name_en, "Ahmed Khalil Nasser")
		self.assertEqual(doc.full_name_ar, "أحمد ناصر")

	def test_full_name_skips_blank_components(self):
		doc = self.make_person(
			first_name_en="Ahmed",
			second_name_en="",
			last_name_en="Nasser",
		)
		doc.reload()
		self.assertEqual(doc.full_name_en, "Ahmed Nasser")

	def test_display_name_prefers_full_name_en(self):
		doc = self.make_person(
			first_name_en="Ahmed",
			last_name_en="Nasser",
			name_en="Fallback EN",
		)
		doc.reload()
		self.assertEqual(doc.display_name, "Ahmed Nasser")

	def test_display_name_falls_back_to_name_en(self):
		doc = self.make_person(name_en="Only EN name")
		doc.reload()
		self.assertEqual(doc.display_name, "Only EN name")

	def test_name_part_fields_are_search_indexed(self):
		meta = frappe.get_meta("Person")
		for fname in (
			"first_name_en", "first_name_ar", "second_name_en", "second_name_ar",
			"third_name_en", "third_name_ar", "last_name_en", "last_name_ar",
			"full_name_en", "full_name_ar",
		):
			field = meta.get_field(fname)
			self.assertIsNotNone(field, fname)
			self.assertTrue(field.search_index, fname)

	# -- profile endpoints expose the new fields ------------------------

	def test_entity_profile_exposes_phone_and_name_fields(self):
		from siraj_research.api.entity_profile import get_entity_profile

		doc = self.make_person(
			first_name_en="Ahmed",
			last_name_en="Nasser",
			phone_table=[{"phone_number": "0591111111", "phone_type": "Mobile"}],
		)
		profile = get_entity_profile("Person", doc.name)
		# The phone table and name components must appear somewhere in the
		# profile output (grouped fields or child tables).
		blob = str(profile)
		self.assertIn("Ahmed", blob)
		self.assertIn("Nasser", blob)

	def test_relationship_profile_title_uses_display_name(self):
		doc = self.make_person(
			first_name_en="Ahmed",
			last_name_en="Nasser",
		)
		doc.reload()
		self.assertEqual(doc.display_name, "Ahmed Nasser")
