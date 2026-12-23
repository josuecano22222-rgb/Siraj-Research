# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Governorate admin_level: validation, reference-data consistency and backfill.

Static tests read the shipped reference file and need no database. The rest run
against the installed site.
"""

import json
from pathlib import Path

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research.patches.v2_13.backfill_governorate_admin_level import execute as backfill

REF = Path(__file__).resolve().parents[1] / "setup/reference_data/governorates.json"

# Rows that ISO 3166-2 does not resolve, and which must stay unresolved until
# reviewed (see docs/hierarchy/gate-levels-0-1.md).
UNRESOLVED = {"IQ-AR", "IQ-DA", "IQ-SU"}
# Constituent countries of the Kingdom (Statute Art. 1): country-level, not a tier of NL.
CONSTITUENT_COUNTRIES = {"NL-AW", "NL-CW", "NL-SX"}
# ISO 'Geographical unit' groupings: non-administrative, deliberately without a level.
GEOGRAPHICAL_GROUPINGS = {"ID-JW", "ID-KA", "ID-NU", "ID-ML", "ID-SL", "ID-SM", "ID-PP"}
NULL_LEVEL_REVIEWED = UNRESOLVED | CONSTITUENT_COUNTRIES | GEOGRAPHICAL_GROUPINGS


class TestGovernorateReferenceData(FrappeTestCase):
	def setUp(self):
		self.rows = json.loads(REF.read_text(encoding="utf-8"))
		self.by_code = {r["code"]: r for r in self.rows}

	def test_every_row_has_admin_level_key(self):
		self.assertTrue(all("admin_level" in r for r in self.rows))

	def test_unresolved_rows_are_exactly_the_reviewed_set(self):
		unresolved = {r["code"] for r in self.rows if r["admin_level"] is None}
		self.assertEqual(unresolved, NULL_LEVEL_REVIEWED)

	def test_indonesian_provinces_are_first_tier_with_no_parent(self):
		provinces = [
			r
			for r in self.rows
			if r["country"] == "ID" and r["type"] in ("Province", "Capital district", "Special region")
		]
		self.assertEqual(len(provinces), 38)
		for r in provinces:
			self.assertEqual((r["admin_level"], r.get("parent_pcode")), (1, None), r["code"])

	def test_indonesian_groupings_are_non_administrative(self):
		for code in GEOGRAPHICAL_GROUPINGS:
			row = self.by_code[code]
			self.assertEqual(row["type"], "Geographical unit", code)
			self.assertIsNone(row["admin_level"], code)
			self.assertIn("Non-administrative", row["level_note"], code)
		children = [r["code"] for r in self.rows if r.get("parent_pcode") in GEOGRAPHICAL_GROUPINGS]
		self.assertEqual(children, [], "no row may use a grouping as its parent")

	def test_constituent_countries_are_not_a_subdivision_tier(self):
		for code in CONSTITUENT_COUNTRIES:
			row = self.by_code[code]
			self.assertEqual(row["type"], "Constituent country of the Kingdom", code)
			self.assertIsNone(row["admin_level"], code)

	def test_national_district_is_first_tier(self):
		self.assertEqual(
			(self.by_code["DO-01"]["admin_level"], self.by_code["DO-01"].get("parent_pcode")), (1, None)
		)

	def test_spanish_provinces_missing_before_are_present_under_their_community(self):
		expected = {"ES-LO": "ES-RI", "ES-MU": "ES-MC", "ES-O": "ES-AS", "ES-S": "ES-CB"}
		for code, parent in expected.items():
			self.assertEqual(
				(self.by_code[code]["admin_level"], self.by_code[code]["parent_pcode"]), (2, parent), code
			)
		self.assertEqual(len([r for r in self.rows if r["country"] == "ES" and r["admin_level"] == 2]), 50)

	def test_morocco_has_75_second_tier_units_with_prefecture_designation(self):
		ma2 = [r for r in self.rows if r["country"] == "MA" and r["admin_level"] == 2]
		self.assertEqual(len(ma2), 75)
		self.assertEqual(len([r for r in ma2 if r["type"] == "Prefecture"]), 13)
		self.assertEqual(len([r for r in ma2 if r["type"] == "Province"]), 62)

	def test_italian_metropolitan_cities_are_second_tier(self):
		metro = [r for r in self.rows if r["type"] == "Metropolitan city" and r["country"] == "IT"]
		self.assertEqual(len(metro), 14)
		for r in metro:
			self.assertEqual(r["admin_level"], 2, r["code"])
			self.assertTrue(r["parent_pcode"].startswith("IT-"), r["code"])

	def test_level_two_rows_point_at_a_level_one_parent_in_the_same_country(self):
		for r in self.rows:
			if r["admin_level"] == 2:
				parent = self.by_code.get(r["parent_pcode"])
				self.assertIsNotNone(parent, r["code"])
				self.assertEqual(parent["admin_level"], 1, r["code"])
				self.assertEqual(parent["country"], r["country"], r["code"])

	def test_level_one_rows_have_no_parent(self):
		self.assertFalse([r["code"] for r in self.rows if r["admin_level"] == 1 and r.get("parent_pcode")])

	def test_es_nc_is_a_first_level_community(self):
		row = self.by_code["ES-NC"]
		self.assertEqual((row["admin_level"], row["type"], row["country"]), (1, "Autonomous community", "ES"))

	def test_es_ri_is_typed_as_a_community(self):
		self.assertEqual(self.by_code["ES-RI"]["type"], "Autonomous community")

	def test_unresolved_rows_carry_a_note(self):
		for code in NULL_LEVEL_REVIEWED:
			self.assertTrue(self.by_code[code].get("level_note"), code)


class TestGovernorateValidation(FrappeTestCase):
	"""Runs against the installed site. Test codes are not in the reference data."""

	def setUp(self):
		self.created = []
		self.country = frappe.db.get_value("Country", {"code": "es"}, "name")
		self.assertIsNotNone(self.country, "the test site must have the Spain Country record")

	def tearDown(self):
		for name in reversed(self.created):
			frappe.delete_doc("Governorate", name, force=True, ignore_permissions=True)
		frappe.db.commit()

	def _new(self, code, **values):
		doc = frappe.get_doc(
			{
				"doctype": "Governorate",
				"code": code,
				"country": self.country,
				"label_en": code,
				"label_ar": code,
				"pcode": code,
				"source_kind": "Manual",
				**values,
			}
		)
		doc.insert(ignore_permissions=True)
		self.created.append(doc.name)
		return doc

	def test_new_record_without_level_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self._new("TST-NOLVL")

	def test_zero_level_is_treated_as_unset(self):
		with self.assertRaises(frappe.ValidationError):
			self._new("TST-ZERO", admin_level=0)

	def test_negative_level_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self._new("TST-NEG", admin_level=-1)

	def test_first_level_with_parent_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self._new("TST-P1", admin_level=1, parent_pcode="ES-NC")

	def test_second_level_without_parent_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self._new("TST-P2", admin_level=2)

	def test_second_level_must_have_a_level_one_parent(self):
		with self.assertRaises(frappe.ValidationError):
			self._new("TST-PX", admin_level=2, parent_pcode="ES-RI-MISSING")

	def test_valid_second_level_under_a_first_level_parent(self):
		doc = self._new("TST-OK2", admin_level=2, parent_pcode="ES-NC")
		self.assertEqual(frappe.db.get_value("Governorate", doc.name, "admin_level"), 2)

	def test_level_conflicting_with_reference_data_is_refused(self):
		frappe.db.exists("Governorate", "ES-NC") or self.skipTest("ES-NC not installed")
		doc = frappe.get_doc("Governorate", "ES-NC")
		doc.admin_level = 2
		doc.parent_pcode = "ES-RI"
		with self.assertRaises(frappe.ValidationError):
			doc.save()


class TestGovernorateBackfill(FrappeTestCase):
	def test_backfill_is_idempotent(self):
		backfill()  # brings any not-yet-backfilled site into line
		report = backfill()
		self.assertEqual(report["filled"], 0)
		self.assertEqual(report["conflicts"], [])

	def test_unresolved_installed_rows_are_exactly_the_reviewed_set(self):
		backfill()
		# Raw SQL: a Frappe "in [None, 0]" filter fails on PostgreSQL integer columns.
		installed = {
			row[0]
			for row in frappe.db.sql(
				"select name from `tabGovernorate` where admin_level is null or admin_level = 0"
			)
		}
		# Rows that the reference data does not contain (for example GB-WSM,
		# which a demo Place at London coordinates materialises through
		# coordinate auto-fill) are not the backfill's input and depend on what
		# else ran on the site before this module. Only reference rows are
		# checked here; those must be exactly the reviewed set.
		reference = {row["code"] for row in json.loads(REF.read_text(encoding="utf-8"))}
		self.assertEqual(installed & reference, NULL_LEVEL_REVIEWED)

	def test_no_installed_level_two_row_has_an_invalid_parent(self):
		backfill()
		bad = frappe.db.sql(
			"""select c.name from `tabGovernorate` c
			left join `tabGovernorate` p on p.name = c.parent_pcode
			where c.admin_level = 2 and (p.name is null or p.admin_level != 1 or p.country != c.country)""",
		)
		self.assertEqual(bad, ())

	def test_districts_keep_their_governorate(self):
		before = frappe.db.sql("select name, governorate from `tabDistrict`")
		backfill()
		after = frappe.db.sql("select name, governorate from `tabDistrict`")
		self.assertEqual(sorted(before), sorted(after))


class TestCoordinateAutoFillDepth(FrappeTestCase):
	"""Coordinate auto-fill must never write a Governorate at a guessed depth."""

	def _entry(self, pcode, level, label):
		return {
			"doctype": "Governorate",
			"pcode": pcode,
			"code": pcode,
			"label_en": label,
			"level": level,
			"parent_field": "country",
		}

	def test_unverified_code_is_refused_not_created(self):
		from siraj_research.geo_hierarchy import upsert_level

		# Creation path only: a row left by an earlier run would short-circuit
		# as "existing". The test's transaction is rolled back afterwards.
		frappe.db.sql("delete from `tabGovernorate` where name='GB-WSM'")
		result = upsert_level(self._entry("GB-WSM", 1, "Westminster"), "United Kingdom", create_missing=True)
		self.assertIsNone(result.get("name"))
		self.assertEqual(result.get("reason"), "level_not_verified")
		self.assertFalse(frappe.db.exists("Governorate", "GB-WSM"))

	def test_verified_code_takes_reference_level_not_entry_slot(self):
		from siraj_research.geo_hierarchy import _reference_governorate_levels

		levels = _reference_governorate_levels()
		self.assertNotIn("GB-WSM", levels)
		self.assertNotIn("IQ-AR", levels)  # unresolved codes are absent, never guessed
		self.assertEqual(levels["ES-NC"], 1)
