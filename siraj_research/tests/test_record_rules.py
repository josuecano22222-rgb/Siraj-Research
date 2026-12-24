"""Rules that only a real database can prove: dates, naming, indexes, unset points.

Every case here once failed on a site although the stubbed unit tests passed,
because the stubs handed the controllers text where MariaDB returns dates, or
None where it returns 0.
"""

import frappe
from frappe.tests.utils import FrappeTestCase
from frappe.utils import getdate

from siraj_research.countries import country_by_code
from siraj_research.setup.install import INDEXES
from siraj_research.tests._database import indexes


class TestRecordRules(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.group = frappe.get_doc({"doctype": "Data Group", "group_name": frappe.generate_hash(length=8)}).insert().name

	def make(self, doctype, **values):
		return frappe.get_doc({"doctype": doctype, "data_group": self.group, **values}).insert()

	def person(self, name="Rule Probe", **values):
		return self.make("Person", name_en=name, category="Military", **values)

	def unit(self):
		return self.make("Military Unit", unit_name="Rule Probe Unit", echelon="Battalion")

	# -- installation ---------------------------------------------------
	def test_multi_column_indexes_exist(self):
		for doctype, columns in INDEXES:
			self.assertIn(columns, indexes(doctype), f"{doctype} lacks an index on {columns}")

	def test_a_record_can_be_saved_without_choosing_a_group(self):
		self.assertTrue(frappe.db.get_value("Data Group", {"is_default": 1}))
		doc = frappe.get_doc({"doctype": "Person", "name_en": "No Group Chosen"}).insert()
		self.assertTrue(doc.data_group)

	def test_administrator_may_assign_a_group_to_a_blank_row_only(self):
		person = self.person()
		frappe.db.set_value("Person", person.name, "data_group", None)
		person = frappe.get_doc("Person", person.name)
		person.data_group = self.group
		person.save()
		person.data_group = frappe.get_doc({"doctype": "Data Group", "group_name": "Elsewhere"}).insert().name
		with self.assertRaises(frappe.PermissionError):
			person.save()

	# -- administrative chain -------------------------------------------
	def place(self, **values):
		values.setdefault("place_type", frappe.db.get_value("Place Type", {}))
		return self.make("Place", name_ar="مكان", name_en="Chain Probe", **values)

	def level(self, doctype, code, **parents):
		# A first-order Governorate needs its depth; other hierarchy levels do not have the field.
		depth = {"admin_level": 1} if doctype == "Governorate" else {}
		return frappe.get_doc({"doctype": doctype, "code": code, "label_en": code, "label_ar": code, **depth, **parents}).insert().name

	def test_municipality_directly_under_a_governorate(self):
		"""The Netherlands has no districts; Iraq has, so there one is required."""
		country = {code: country_by_code(code) for code in ("NL", "IQ")}
		upper = {code: self.level("Governorate", f"{code}-RULE", country=name) for code, name in country.items()}
		town = {code: self.level("Municipality", f"{code}-RULE-T", governorate=name) for code, name in upper.items()}

		place = self.place(country=country["NL"], governorate=upper["NL"], municipality=town["NL"])
		self.assertEqual((place.municipality, place.district), (town["NL"], None))
		with self.assertRaisesRegex(frappe.ValidationError, "has no district"):
			self.place(country=country["IQ"], governorate=upper["IQ"], municipality=town["IQ"])
		with self.assertRaisesRegex(frappe.ValidationError, "belongs to"):
			self.place(governorate=upper["IQ"], municipality=town["NL"])

	def test_parents_are_filled_from_the_deepest_level(self):
		country = country_by_code("IQ")
		governorate = self.level("Governorate", "IQ-FILL", country=country)
		district = self.level("District", "IQ-FILL-D", governorate=governorate)
		town = self.level("Municipality", "IQ-FILL-D-T", district=district)
		place = self.place(municipality=town)
		self.assertEqual((place.district, place.governorate, place.country), (district, governorate, country))

	# -- dates and naming -----------------------------------------------
	def test_successor_in_a_command_role(self):
		unit, first, second = self.unit(), self.person("First"), self.person("Second")
		role = {"unit": unit.name, "role": "Commanding Officer"}
		held = self.make("Command Appointment", commander=first.name, assigned_date="2025-01-01", relieved_date="2025-12-31", **role)
		with self.assertRaisesRegex(frappe.ValidationError, "Commanding Officer"):
			self.make("Command Appointment", commander=second.name, assigned_date="2025-12-31", **role)
		self.make("Command Appointment", commander=second.name, assigned_date="2026-01-01", **role)
		# A stored record mixes date objects with the one value a form changed.
		held.reload()
		held.relieved_date = "2025-06-30"
		held.save()
		held.relieved_date = "2024-12-31"
		with self.assertRaises(frappe.exceptions.InvalidDates):
			held.save()

	def test_period_order_is_checked_on_every_scoped_doctype(self):
		with self.assertRaises(frappe.exceptions.InvalidDates):
			self.person(birth_date="1950-01-01", death_date="1949-12-31")
		person = self.person(birth_date="1950-01-01")
		person.reload()
		person.death_date = "2001-05-05"
		person.save()

	def test_year_series_contains_the_year(self):
		kinds = frappe.get_meta("Operational Deployment").get_field("deployment_type").options.split("\n")
		deployment = self.make(
			"Operational Deployment", unit=self.unit().name, deployment_name="Probe",
			deployment_type=next(filter(None, kinds)), status="Active", start_date="2026-01-01",
		)
		self.assertRegex(deployment.name, rf"^MIL-DEP-{getdate().year}-\d{{4}}$")

	# -- unset coordinates ----------------------------------------------
	def test_record_without_a_location_is_not_mapped_at_zero(self):
		from siraj_research.api.map_relations import get_entity_network

		place = self.make(
			"Place", name_ar="مكان", name_en="Probe Place", latitude=36.34, longitude=43.13,
			place_type=frappe.db.get_value("Place Type", {}),
		)
		placed, unplaced = self.person("Placed", birthplace=place.name), self.person("Unplaced")
		self.assertEqual(frappe.db.get_value("Person", unplaced.name, ["latitude", "longitude"]), (0, 0))
		node = get_entity_network("Person", placed.name)["nodes"][0]
		self.assertEqual((node["latitude"], node["location_source"]), (36.34, "inferred:Place"))
		network = get_entity_network("Person", unplaced.name)
		self.assertIsNone(network["nodes"][0]["latitude"])
		self.assertEqual([row["name"] for row in network["unmapped"]], [unplaced.name])
