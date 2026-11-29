# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Bench-side behaviour of name decomposition (needs a real site).

Run with:
    bench --site frappe.com run-tests --module siraj_research.tests.test_person_name_decompose

The pure decompose/compose contract lives in tests/test_name_parts.py;
this module covers what only a live controller can: the
``decompose_name_components`` whitelisted method writing the four
name-component fields, the non-destructive default, the overwrite path,
the lang/strategy guards, and the compose <-> decompose round-trip on a
real Person record.
"""

from __future__ import annotations

import frappe
from frappe import _
from frappe.tests.utils import FrappeTestCase

from siraj_research.utils.name_parts import compose_full_name


class TestPersonNameDecompose(FrappeTestCase):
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

	def test_decompose_fills_four_component_fields(self):
		doc = self.make_person(name_en="Ahmed Kamil Riad Nasser")
		doc.reload()
		result = doc.decompose_name_components(
			full_name="Ahmed Kamil Riad Nasser", lang="en", overwrite=True
		)
		doc.reload()
		self.assertEqual(doc.first_name_en, "Ahmed")
		self.assertEqual(doc.second_name_en, "Kamil")
		self.assertEqual(doc.third_name_en, "Riad")
		self.assertEqual(doc.last_name_en, "Nasser")
		# The method returns what it wrote.
		self.assertEqual(result["first_name"], "Ahmed")
		self.assertEqual(result["last_name"], "Nasser")

	def test_decompose_two_tokens(self):
		doc = self.make_person(name_en="Ahmed Nasser")
		doc.reload()
		doc.decompose_name_components(
			full_name="Ahmed Nasser", lang="en", overwrite=True
		)
		doc.reload()
		self.assertEqual(doc.first_name_en, "Ahmed")
		self.assertEqual(doc.last_name_en, "Nasser")
		self.assertFalse(doc.second_name_en)
		self.assertFalse(doc.third_name_en)

	def test_decompose_sources_from_name_field_when_omitted(self):
		doc = self.make_person(name_en="Ahmed Nasser")
		doc.reload()
		# No full_name arg -> reads name_en.
		doc.decompose_name_components(lang="en", overwrite=True)
		doc.reload()
		self.assertEqual(doc.first_name_en, "Ahmed")
		self.assertEqual(doc.last_name_en, "Nasser")

	def test_non_destructive_default_preserves_manual_edits(self):
		doc = self.make_person(
			name_en="Ahmed Kamil Nasser",
			first_name_en="ManualFirst",
		)
		doc.reload()
		doc.decompose_name_components(
			full_name="Ahmed Kamil Nasser", lang="en"
		)  # overwrite defaults to False
		doc.reload()
		# The manually-set first name is preserved.
		self.assertEqual(doc.first_name_en, "ManualFirst")
		# Blank fields were filled from the decomposition.
		self.assertEqual(doc.second_name_en, "Kamil")
		self.assertEqual(doc.last_name_en, "Nasser")

	def test_overwrite_true_replaces_all_fields(self):
		doc = self.make_person(
			name_en="Ahmed Nasser",
			first_name_en="ManualFirst",
			last_name_en="ManualLast",
		)
		doc.reload()
		doc.decompose_name_components(
			full_name="Ahmed Nasser", lang="en", overwrite=True
		)
		doc.reload()
		self.assertEqual(doc.first_name_en, "Ahmed")
		self.assertEqual(doc.last_name_en, "Nasser")

	def test_decompose_arabic(self):
		doc = self.make_person(name_ar="أحمد كاميل ناصر")
		doc.reload()
		doc.decompose_name_components(
			full_name="أحمد كاميل ناصر", lang="ar", overwrite=True
		)
		doc.reload()
		self.assertEqual(doc.first_name_ar, "أحمد")
		self.assertEqual(doc.second_name_ar, "كاميل")
		self.assertEqual(doc.last_name_ar, "ناصر")

	def test_decompose_arabic_patronymic(self):
		doc = self.make_person(name_ar="أحمد بن علي القرشي")
		doc.reload()
		doc.decompose_name_components(
			full_name="أحمد بن علي القرشي", lang="ar", overwrite=True
		)
		doc.reload()
		self.assertEqual(doc.first_name_ar, "أحمد")
		self.assertEqual(doc.second_name_ar, "بن علي")
		self.assertEqual(doc.last_name_ar, "القرشي")

	def test_decompose_sequential_strategy(self):
		doc = self.make_person(name_en="A B C D E")
		doc.reload()
		doc.decompose_name_components(
			full_name="A B C D E", lang="en", strategy="sequential", overwrite=True
		)
		doc.reload()
		self.assertEqual(doc.first_name_en, "A")
		self.assertEqual(doc.second_name_en, "B")
		self.assertEqual(doc.third_name_en, "C")
		self.assertEqual(doc.last_name_en, "D E")

	def test_decompose_invalid_lang_throws(self):
		doc = self.make_person(name_en="Ahmed Nasser")
		doc.reload()
		with self.assertRaises(frappe.ValidationError):
			doc.decompose_name_components(full_name="Ahmed Nasser", lang="fr")

	def test_decompose_invalid_strategy_throws(self):
		doc = self.make_person(name_en="Ahmed Nasser")
		doc.reload()
		with self.assertRaises(frappe.ValidationError):
			doc.decompose_name_components(
				full_name="Ahmed Nasser", lang="en", strategy="bogus"
			)

	def test_compose_decompose_round_trip_on_record(self):
		# After decomposing, build_full_names must reproduce the input.
		full = "Ahmed Kamil Riad Nasser"
		doc = self.make_person(name_en=full)
		doc.reload()
		doc.decompose_name_components(full_name=full, lang="en", overwrite=True)
		doc.reload()
		recomposed = compose_full_name(
			doc.first_name_en, doc.second_name_en,
			doc.third_name_en, doc.last_name_en,
		)
		self.assertEqual(recomposed, full)

	def test_decompose_honorific_stripped_on_record(self):
		doc = self.make_person(name_en="Dr. Ahmed Nasser")
		doc.reload()
		doc.decompose_name_components(
			full_name="Dr. Ahmed Nasser", lang="en", overwrite=True
		)
		doc.reload()
		self.assertEqual(doc.first_name_en, "Ahmed")
		self.assertEqual(doc.last_name_en, "Nasser")
