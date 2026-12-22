# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Bench-side behaviour of the Person Family tab (needs a real site).

Run with:
    bench --site frappe.com run-tests --module siraj_research.tests.test_person_family

The pure JSON/helper contracts live in the repo-root tests/test_person_family.py;
this module covers what only a live controller can: hidden-value preservation,
validation throws, sibling autofill and the stored family_summary.
"""

from __future__ import annotations

from unittest.mock import patch

import frappe
from frappe import _
from frappe.tests.utils import FrappeTestCase

from siraj_research.utils.family import build_family_summary


class TestPersonFamily(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("Data Group", "GD"):
			frappe.get_doc({"doctype": "Data Group", "group_name": "GD"}).insert(
				ignore_permissions=True
			)

	def make_person(self, **kwargs) -> frappe.Document:
		payload = {
			"doctype": "Person",
			"name_ar": "اختبار بيانات العائلة",
			"birth_date": "1950-01-01",
			"marital_status": "Single",
			"data_group": "GD",
		}
		payload.update(kwargs)
		doc = frappe.get_doc(payload)
		doc.insert()
		return doc

	def test_profile_is_saveable_without_optional_person_details(self):
		doc = frappe.get_doc({"doctype": "Person", "data_group": "GD"})
		doc.insert()
		doc.reload()
		self.assertFalse(doc.name_ar)
		self.assertFalse(doc.birth_date_as_stated)
		self.assertFalse(doc.birthplace)
		self.assertFalse(doc.birthplace_as_stated)
		self.assertFalse(doc.current_residence)
		self.assertFalse(doc.nationality)
		self.assertFalse(doc.gender)
		self.assertFalse(doc.personal_id_number)
		self.assertFalse(doc.phone_table)

	def test_custom_fields_allow_labelled_rows_without_values(self):
		doc = self.make_person(
			additional_fields=[
				{"field_label": "Preferred alias", "field_value": "Alias A"},
				{"field_label": "Unknown custom value"},
			]
		)
		doc.reload()
		self.assertEqual(doc.additional_fields[0].field_label, "Preferred alias")
		self.assertEqual(doc.additional_fields[0].field_value, "Alias A")
		self.assertEqual(doc.additional_fields[1].field_label, "Unknown custom value")
		self.assertFalse(doc.additional_fields[1].field_value)

	def test_duplicate_custom_field_labels_are_rejected_case_insensitively(self):
		with self.assertRaises(frappe.ValidationError):
			self.make_person(
				additional_fields=[
					{"field_label": "Reference"},
					{"field_label": " reference "},
				]
			)

	# -- marital status gates the UI, never the data ----------------------

	def test_single_status_keeps_hidden_family_data(self):
		"""Switching to Single must hide sections but never clear values."""
		doc = self.make_person(
			marital_status="Married",
			spouse_name="أمينة الحاج",
			marriage_date="1972-06-01",
			children=[{"child_name": "أحمد", "birth_date": "1973-05-05"}],
			siblings=[{"sibling_name": "فاطمة", "relation": "Sister"}],
		)
		doc.reload()
		self.assertEqual(doc.spouse_name, "أمينة الحاج")
		self.assertEqual(len(doc.children), 1)

		doc.marital_status = "Single"
		doc.save()
		doc.reload()
		# Hidden, not cleared.
		self.assertEqual(doc.marital_status, "Single")
		self.assertEqual(doc.spouse_name, "أمينة الحاج")
		self.assertEqual(len(doc.children), 1)
		self.assertEqual(len(doc.siblings), 1)

		doc.marital_status = "Married"
		doc.save()
		doc.reload()
		self.assertEqual(doc.spouse_name, "أمينة الحاج")
		self.assertEqual(doc.children[0].child_name, "أحمد")

	# -- validation throws -------------------------------------------------

	def test_future_marriage_date_throws(self):
		future = frappe.utils.add_years(frappe.utils.today(), 3)
		with self.assertRaises(frappe.ValidationError):
			self.make_person(
				marital_status="Married",
				spouse_name="X",
				marriage_date=future,
			)

	def test_child_birth_before_person_throws(self):
		with self.assertRaises(frappe.ValidationError):
			self.make_person(
				marital_status="Married",
				spouse_name="X",
				children=[{"child_name": "أحمد", "birth_date": "1940-01-01"}],
			)

	def test_grandchild_through_child_must_be_recorded(self):
		with self.assertRaises(frappe.ValidationError):
			self.make_person(
				marital_status="Married",
				spouse_name="X",
				children=[{"child_name": "أحمد", "birth_date": "1973-05-05"}],
				grandchildren=[
					{"grandchild_name": "سامي", "through_child": "غير موجود"}
				],
			)

	def test_sibling_cannot_link_self(self):
		doc = self.make_person()
		doc.append("siblings", {"sibling_name": "شقيق", "person": doc.name})
		with self.assertRaises(frappe.ValidationError):
			doc.save()

	# -- derived fields ----------------------------------------------------

	def test_is_grandparent_and_summary_recomputed_on_save(self):
		doc = self.make_person(
			marital_status="Married",
			spouse_name="أمينة الحاج",
			children=[
				{"child_name": "أحمد", "birth_date": "1973-05-05", "number_of_children": 2},
				{"child_name": "سعاد", "birth_date": "1975-02-02", "number_of_children": 0},
			],
			grandchildren=[
				{"grandchild_name": "سامي", "through_child": "أحمد", "birth_date": "2000-01-01"},
				{"grandchild_name": "ليلى", "through_child": "أحمد", "birth_date": "2003-01-01"},
			],
			siblings=[{"sibling_name": "فاطمة", "relation": "Sister"}],
		)
		doc.reload()
		self.assertEqual(doc.is_grandparent, 1)
		expected = build_family_summary(
			{
				"marital_status": doc.marital_status,
				"spouse_name": doc.spouse_name,
				"children_count": 2,
				"grandchildren_count": 2,
				"siblings_count": 1,
			},
			translate=_,
		)
		self.assertEqual(doc.family_summary, expected)
		self.assertIn(" · ", doc.family_summary)

	def test_single_person_summary_is_bare(self):
		doc = self.make_person(siblings=[{"sibling_name": "فاطمة"}])
		doc.reload()
		self.assertEqual(doc.is_grandparent, 0)
		expected = build_family_summary(
			{
				"marital_status": "Single",
				"spouse_name": None,
				"children_count": 0,
				"grandchildren_count": 0,
				"siblings_count": 1,
			},
			translate=_,
		)
		self.assertEqual(doc.family_summary, expected)

	# -- sibling convenience link ------------------------------------------

	def test_sibling_name_autofills_from_linked_person(self):
		brother = self.make_person(name_ar="الشقيق المرتبط")
		doc = self.make_person()
		doc.append("siblings", {"relation": "Brother", "person": brother.name})
		doc.save()
		doc.reload()
		self.assertEqual(doc.siblings[0].sibling_name, brother.display_name)

	def test_sibling_autofill_does_not_overwrite_stated_name(self):
		brother = self.make_person(name_ar="الشقيق المرتبط")
		doc = self.make_person()
		doc.append(
			"siblings",
			{"sibling_name": "الاسم كما ورد", "relation": "Brother", "person": brother.name},
		)
		doc.save()
		doc.reload()
		self.assertEqual(doc.siblings[0].sibling_name, "الاسم كما ورد")

	# -- search integration -------------------------------------------------

	def test_family_summary_reaches_desk_search(self):
		"""The stored summary is part of search_fields — filter on it."""
		spouse_name = "زوجة الاختبار الفريدة"
		doc = self.make_person(
			marital_status="Married",
			spouse_name=spouse_name,
		)
		doc.reload()
		self.assertIn(spouse_name, doc.family_summary)
		hits = frappe.get_all(
			"Person",
			filters={"name": doc.name, "family_summary": ["like", f"%{spouse_name}%"]},
			pluck="name",
		)
		self.assertEqual(hits, [doc.name])


class TestMarriages(FrappeTestCase):
	"""One union, two dossiers (v2.10.0).

	The flat `spouse_name` block cannot hold a second wife or a former husband, so
	a marriage is a row. These tests run where a real site does: the derived
	marital status, the derived current spouse, and the reciprocal row that makes
	the same union visible from the spouse's own record.
	"""

	def make_person(self, label: str, **kwargs):
		payload = {
			"doctype": "Person",
			"name_en": label,
			"data_group": "GD" if frappe.db.exists("Data Group", "GD") else None,
		}
		payload.update(kwargs)
		doc = frappe.get_doc(payload)
		doc.insert()
		return doc

	def test_two_wives_two_rows_one_marital_status(self):
		husband = self.make_person("Yusuf Karim")
		first = self.make_person("Amina Saleh")
		second = self.make_person("Huda Nasser")
		husband.append("marriages", {"person": first.name, "status": "Married",
									 "marriage_date": "1998-04-02"})
		husband.append("marriages", {"person": second.name, "status": "Married",
									 "marriage_date": "2007-09-10"})
		husband.save()
		husband.reload()

		self.assertEqual(husband.marital_status, "Married")
		self.assertEqual(len(husband.marriages), 2)
		self.assertEqual(sum(row.is_current for row in husband.marriages), 2,
						 "polygamy: two ongoing unions, both current")
		self.assertIn(husband.current_spouse, {first.name, second.name})

	def test_a_divorce_derives_a_divorced_status_and_keeps_the_row(self):
		person = self.make_person("Salma Odeh")
		former = self.make_person("Nabil Odeh")
		person.append("marriages", {"person": former.name, "status": "Divorced",
									"marriage_date": "1990-01-01", "end_date": "1999-06-30"})
		person.save()
		person.reload()

		self.assertEqual(person.marital_status, "Divorced")
		self.assertEqual(len(person.marriages), 1, "history is never deleted")
		self.assertFalse(person.marriages[0].is_current)
		self.assertFalse(person.current_spouse)

	def test_the_union_appears_on_the_spouses_record(self):
		one = self.make_person("Khalid Haddad")
		two = self.make_person("Rana Haddad")
		one.append("marriages", {"person": two.name, "status": "Married",
								 "marriage_date": "2011-03-03"})
		one.save()
		two.reload()

		self.assertEqual(len(two.marriages), 1, "the reciprocal row was written")
		self.assertEqual(two.marriages[0].person, one.name)
		# one's row is still the value just set (a string); two's came back from the
		# database (a date). Compare the text, not the Python types.
		self.assertEqual(str(two.marriages[0].marriage_date),
						 str(one.marriages[0].marriage_date))

	def test_saving_the_same_union_twice_does_not_duplicate_the_mirror(self):
		one = self.make_person("Omar Said")
		two = self.make_person("Lina Said")
		one.append("marriages", {"person": two.name, "status": "Married",
								 "marriage_date": "2015-07-07"})
		one.save()
		one.reload()
		one.marriages[0].notes = "confirmed by the family file"
		one.save()
		two.reload()
		self.assertEqual(len(two.marriages), 1)
		self.assertEqual(two.marriages[0].notes, "confirmed by the family file")

	def test_removing_the_row_removes_the_mirror(self):
		one = self.make_person("Tariq Zuabi")
		two = self.make_person("Maha Zuabi")
		one.append("marriages", {"person": two.name, "status": "Married",
								 "marriage_date": "2001-01-01"})
		one.save()
		two.reload()
		self.assertEqual(len(two.marriages), 1)

		one.reload()
		one.marriages = []
		one.save()
		two.reload()
		self.assertEqual(len(two.marriages), 0, "no ghost union on the other record")

	def test_a_person_cannot_marry_themselves(self):
		person = self.make_person("Self Married")
		person.append("marriages", {"person": person.name, "status": "Married"})
		with self.assertRaises(frappe.ValidationError):
			person.save()

	def test_an_ended_union_cannot_still_be_marked_married(self):
		person = self.make_person("Bad Dates")
		other = self.make_person("Other Party")
		person.append("marriages", {"person": other.name, "status": "Married",
									"marriage_date": "2000-01-01", "end_date": "2005-01-01"})
		with self.assertRaises(frappe.ValidationError):
			person.save()

	def test_the_summary_describes_the_rows_on_the_first_save(self):
		person = self.make_person("Karim Aziz", marital_status="Single")
		person.append("marriages", {"spouse_name": "Dina Aziz", "status": "Married",
									"marriage_date": "2011-03-03"})
		person.save()
		self.assertIn("Dina Aziz", person.family_summary)
		self.assertNotIn(frappe._("Single"), person.family_summary)

	def test_a_spouse_whose_save_fails_is_left_as_it_was(self):
		one = self.make_person("Hadi Fares")
		two = self.make_person("Nour Fares")
		one.append("marriages", {"person": two.name, "status": "Married", "marriage_date": "2016-05-05"})
		person_class = type(two)

		def refuse_the_spouse(doc):
			if doc.name == two.name:  # its rows are in the database at this point
				frappe.throw("A rule of this site refuses it")

		messages = len(frappe.message_log)
		with patch.object(person_class, "on_change", refuse_the_spouse, create=True):
			one.save()
		two.reload()
		self.assertEqual(len(two.marriages), 0, "half of a refused save was kept")
		self.assertEqual(frappe.db.count("Person Marriage", {"parent": one.name}), 1)
		shown = frappe.message_log[messages:]
		self.assertEqual([bool(message.get("raise_exception")) for message in shown], [False])
