# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""MariaDB and PostgreSQL must give the same results.

Every case here once differed. The tests ask for what the app promises, not for how an
engine does it, so the same file runs on both. ``docs/databases.md`` has the reasons.
"""

import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import date, datetime
from io import StringIO

import frappe
from frappe.desk import reportview
from frappe.model.naming import getseries
from frappe.tests.utils import FrappeTestCase
from frappe.utils import get_test_client, now
from frappe.utils.background_jobs import execute_job

from siraj_research import local_map, offline_admin
from siraj_research.countries import country_by_code, country_by_name, stored_code
from siraj_research.database import all_or_nothing, index_like_mariadb, insert_rows, read_latest_in_job
from siraj_research.doc_validation import lock_for_rule_check
from siraj_research.patches.v2_2 import drop_research_event_table
from siraj_research.patches.v2_13 import merge_duplicate_countries
from siraj_research.setup.master_data import _load, seed_geography
from siraj_research.tests._database import indexes, isolation_level
from siraj_research.tests._isolation_fixtures import _ensure_user


def make(doctype: str, **values):
	return frappe.get_doc({"doctype": doctype, **values}).insert()


def status(name: str, code: str):
	return make("Person Status", label_en=name, label_ar="حالة", code=code)


#: The name of a lookup is also a unique field; which index complains first is up to the engine.
TAKEN = (frappe.DuplicateEntryError, frappe.UniqueValidationError)


class TestSameOnBothEngines(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.db.rollback()  # PostgreSQL refuses every statement after a failed one until then
		frappe.clear_document_cache("Geo Settings", "Geo Settings")

	# -- upper and lower case -------------------------------------------
	def test_a_country_is_found_in_any_spelling(self):
		self.assertEqual({country_by_code(code) for code in ("JO", "jo", " Jo ")}, {"Jordan"})
		self.assertEqual(country_by_name("trinidad AND tobago"), "Trinidad and Tobago")
		self.assertIsNone(country_by_name("Jorda_"), "an underscore is a letter here, not a wildcard")

	def test_the_registry_has_every_division_and_no_country_twice(self):
		codes = [stored_code(code) for code in frappe.get_all("Country", pluck="code", limit_page_length=0) if code]
		self.assertEqual(len(codes), len(set(codes)))
		self.assertFalse(any(seed_geography()["created"].values()), "the installation left divisions out")

	def test_countries_that_an_old_version_added_twice_are_merged(self):
		added = {row["label_en"]: row["code"] for row in _load("countries.json")}
		twin, code = next((name, code) for name, code in added.items() if country_by_code(code) not in (None, name))
		original = country_by_code(code)
		make("Country", country_name=twin, code=code.upper())
		place = make("Place", name_ar="مكان", place_type=frappe.db.get_value("Place Type", {}), country=twin)
		with redirect_stdout(StringIO()):
			merge_duplicate_countries.execute()
		self.assertFalse(frappe.db.exists("Country", twin))
		self.assertEqual(frappe.db.get_value("Place", place.name, "country"), original)

	def test_a_name_that_differs_only_in_case_is_taken(self):
		status("Zz Probe", "ZZPROBE")
		with self.assertRaises(TAKEN), all_or_nothing():
			status("zz probe", "ZZOTHER")
		with self.assertRaises(frappe.UniqueValidationError), all_or_nothing():
			status("Zz Other", "zzprobe")

	def test_records_that_already_differ_only_in_case_do_not_stop_a_migration(self):
		if frappe.db.db_type != "postgres":
			self.skipTest("MariaDB never stored such records")
		for column in ("name_pkey", "label_en_key"):
			frappe.db.sql_ddl(f'DROP INDEX "tabPerson Status_lower_{column}"')
		try:
			twins = [status("Zz Twin", "ZZTWIN1").name, status("zz twin", "ZZTWIN2").name]
			with redirect_stdout(StringIO()) as output:
				self.assertEqual(index_like_mariadb(["Person Status"]), [])
			self.assertRegex(output.getvalue(), "(?i)zz twin, zz twin")
		finally:
			frappe.db.delete("Person Status", {"name": ["in", twins]})
			restored = index_like_mariadb(["Person Status"])
			frappe.db.commit()  # as a migration does; the index would go with the transaction
		self.assertEqual(len(restored), 2, "the next migration adds what was left out")

	# -- schema -----------------------------------------------------------
	def test_every_indexed_field_has_its_index(self):
		for doctype in frappe.get_all("DocType", {"module": "Siraj Research", "issingle": 0}, pluck="name"):
			meta = frappe.get_meta(doctype)
			wanted = {field.fieldname for field in meta.fields if field.search_index or field.unique}
			wanted.add("parent" if meta.istable else "creation")
			with self.subTest(doctype):
				self.assertLessEqual(wanted, {columns[0] for columns in indexes(doctype)})

	def test_the_largest_country_fits_the_area_column(self):
		self.assertGreater(offline_admin._area_capacity(), 17_098_242 * 10**6)

	def test_the_table_of_a_removed_doctype_is_dropped_once_it_is_empty(self):
		frappe.db.sql_ddl("CREATE TABLE `tabResearch Event` (`name` varchar(140) PRIMARY KEY)")
		frappe.db.commit()
		self.addCleanup(frappe.db.commit)
		self.addCleanup(frappe.db.sql_ddl, "DROP TABLE IF EXISTS `tabResearch Event`")
		frappe.db.sql("INSERT INTO `tabResearch Event` (`name`) VALUES ('old')")
		with self.assertRaisesRegex(RuntimeError, "1 parent row"):
			drop_research_event_table.execute()
		frappe.db.rollback()
		drop_research_event_table.execute()
		self.assertFalse(frappe.db.table_exists("Research Event", cached=False))

	# -- errors -----------------------------------------------------------
	def test_a_row_that_cannot_be_stored_costs_only_itself(self):
		columns = ["name", "creation", "modified", "dataset", "feature_code", "name_en", "latitude", "longitude", "population", "idx"]

		def row(key, name, population=1):
			return [key, now(), now(), "PROBE", "PPL", name, 1.5, 2.5, population, None]

		key, *others = (frappe.generate_hash(length=10) for _ in range(4))
		rows = [row(key, "First"), row(others[0], "x" * 201), row(others[1], "Crowd", 3 * 10**9), row(others[2], "Last")]
		stored, problems = insert_rows("Gazetteer Place", columns, rows, commit=False)
		self.assertEqual((stored, len(problems)), (2, 2))
		self.assertRegex(problems[0], "name_en has more than 200 characters")
		self.assertRegex(problems[1], f"(?i){others[1]}: .*out of range")
		self.assertEqual(self.probes(), [("First", 0), ("Last", 0)])
		self.assertEqual(insert_rows("Gazetteer Place", columns, [row(key, "Changed")] * 2, commit=False), (2, []))
		self.assertEqual(self.probes(), [("First", 0), ("Last", 0)], "a stored row stays as it is")

	def probes(self):
		return [tuple(row) for row in frappe.get_all(
			"Gazetteer Place", filters={"dataset": "PROBE"}, fields=["name_en", "idx"], order_by="name_en", as_list=True
		)]

	def test_what_was_stored_before_an_error_stays(self):
		kept = status("Zz Kept", "ZZKEPT").name
		with self.assertRaises(TAKEN), all_or_nothing():
			status("Zz Undone", "ZZUNDONE")
			status("Zz Kept", "ZZAGAIN")
		self.assertEqual(frappe.get_all("Person Status", {"code": ["like", "ZZ%"]}, pluck="name"), [kept])

	# -- order --------------------------------------------------------------
	def test_a_unit_without_a_known_area_is_labelled_last(self):
		dataset = make(
			"Boundary Dataset", code="ZZ-AREA", label_en="Probe", source="custom", license_id="CC-BY-4.0", level=1,
			import_status="Complete",
		).name
		for name, area in (("Unknown", None), ("Small", 5), ("Large", 900)):
			make("Admin Boundary", dataset=dataset, level=1, pcode=name, name_en=name, area_m2=area, centroid_lat=-41.5, centroid_lon=-81.5)
		frappe.db.set_single_value("Geo Settings", "active_boundary_dataset", dataset)
		labels = local_map.labels(-82, -42, -81, -41, 7)
		self.assertEqual([row["name_en"] for row in labels if row.get("level") == 1], ["Large", "Small", "Unknown"])
		self.assertNotIn("area", labels[0])

	def test_the_pages_of_a_list_show_every_record_once(self):
		"""Thousands of governorates share a sort order; siraj-list-order.js adds the name."""
		order = "`tabGovernorate`.`sort_order` asc, `tabGovernorate`.`name` asc"
		names, total = [], frappe.db.count("Governorate")
		for start in range(0, total, 500):
			frappe.local.form_dict = frappe._dict(
				doctype="Governorate", fields='["`tabGovernorate`.`name`"]', order_by=order, start=start, page_length=500
			)
			names += [row[0] for row in reportview.get()["values"]]
		self.assertEqual((len(names), len(set(names))), (total, total))

	# -- values ---------------------------------------------------------------
	def test_a_chart_starts_with_the_largest_group(self):
		endpoint = frappe.override_whitelisted_method("frappe.desk.doctype.dashboard_chart.dashboard_chart.get")
		answer = frappe.call(endpoint, chart_name="Governorates by Country", refresh=1)
		groups = list(zip(answer["labels"], answer["datasets"][0]["values"], strict=True))
		self.assertGreater(len(groups), 100)
		self.assertEqual(groups, sorted(groups, key=lambda group: (-group[1], group[0])))

	def test_a_sidebar_count_starts_with_the_largest_group(self):
		"""Frappe keeps the first 50 of 1,000 groups; on PostgreSQL that is not the largest 50."""
		endpoint = frappe.override_whitelisted_method("frappe.desk.listview.get_group_by_count")
		groups = frappe.call(endpoint, doctype="Governorate", current_filters="[]", field="country")
		counts = [group.count for group in groups]
		self.assertEqual(len(groups), 50)
		self.assertEqual(counts, sorted(counts, reverse=True))
		self.assertEqual(groups[0].name, frappe.db.sql(
			"SELECT country FROM \"tabGovernorate\" GROUP BY country ORDER BY COUNT(*) DESC, country LIMIT 1"
			if frappe.db.db_type == "postgres" else
			"SELECT country FROM `tabGovernorate` GROUP BY country ORDER BY COUNT(*) DESC, country LIMIT 1")[0][0])

	def test_values_come_back_as_they_were_stored(self):
		group = make("Data Group", group_name=frappe.generate_hash(length=8)).name
		text = "بَغْدَاد \\ 100% 'quoted' \"مزدوج\" 🕌\n" * 900
		cases = [
			("Place", {
				"name_ar": "بَغْدَاد 🕌", "place_type": frappe.db.get_value("Place Type", {}), "data_group": group,
				"latitude": 33.312345678, "longitude": -44.366666667, "researcher_notes": text, "country": None, "is_group": 1,
			}),
			("Siraj Event", {
				"event_type": frappe.db.get_value("Event Type", {}), "title_ar": "حدث", "data_group": group,
				"start_date": datetime(1258, 2, 10, 23, 59, 59, 123456),
			}),
			("Person", {"name_en": "Zoë O'Néill", "category": "Civilian", "data_group": group, "birth_date": date(1901, 12, 31)}),
			("Admin Boundary", {
				"dataset": "PROBE", "level": 1, "pcode": "ZZ", "name_en": "Largest", "area_m2": 17_098_242 * 10**6,
				"geometries": [{"precision": "full", "geom_wkb_hex": "00ff" * 500_000}],
			}),
		]
		for doctype, values in cases:
			doc = frappe.get_doc({"doctype": doctype, **values})
			doc.flags.ignore_links = True
			name = doc.insert().name
			stored = frappe.get_doc(doctype, name)
			for field, value in values.items():
				with self.subTest(f"{doctype}.{field}"):
					if field == "geometries":
						self.assertEqual(stored.geometries[0].geom_wkb_hex, value[0]["geom_wkb_hex"])
					else:
						self.assertEqual(stored.get(field), value)
						self.assertIs(type(stored.get(field)), type(value))

	# -- background jobs ------------------------------------------------------
	def test_a_job_of_the_app_sees_the_latest_data(self):
		method = "siraj_research.tests._database.isolation_level"
		with self.secondary_connection():  # a job has a connection of its own
			read_latest_in_job("frappe.utils.now", {})
			self.assertEqual(isolation_level(), "REPEATABLE READ", "jobs of other apps stay as Frappe runs them")
			self.assertEqual(execute_job(frappe.local.site, method, "", method, {}, is_async=False), "READ COMMITTED")


class TestSavesAtTheSameMoment(FrappeTestCase):
	"""Two researchers save while each has already read the data that the other one changes."""

	USER = "same-moment@example.com"

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		cls.group = make("Data Group", group_name=frappe.generate_hash(length=8)).name
		cls.addClassCleanup(cls.remove)
		_ensure_user(cls.USER, "Same Moment", ("Group Member", "SIRAJ Researcher"), cls.group)
		user = frappe.get_doc("User", cls.USER)
		user.update({"api_key": frappe.generate_hash(length=15), "api_secret": frappe.generate_hash(length=15)})
		cls.token = f"token {user.api_key}:{user.api_secret}"
		user.save()
		cls.people = [make("Person", name_en=f"Probe {n}", category="Military", data_group=cls.group).name for n in range(2)]
		cls.unit = make("Military Unit", unit_name="Probe", echelon="Battalion", data_group=cls.group).name
		cls.link = make(
			"Relationship Type", label_en=cls.group, label_ar="صلة", code=cls.group, is_symmetric=1,
			allowed_pairs=[{"subject_doctype": "Person", "object_doctype": "Person"}],
		).name
		for series in ("REL-", "MIL-ASG-"):
			getseries(series, 4)  # on PostgreSQL Frappe fails when two records open a series together
		frappe.db.commit()

	@classmethod
	def remove(cls):
		frappe.db.rollback()
		for doctype in ("Relationship", "Command Appointment", "Military Unit", "Person"):
			for name in frappe.get_all(doctype, {"data_group": cls.group}, pluck="name"):
				frappe.delete_doc(doctype, name, force=True, delete_permanently=True)
		for doctype, name in (("User", cls.USER), ("Relationship Type", cls.group), ("Data Group", cls.group)):
			frappe.delete_doc(doctype, name, force=True, delete_permanently=True, ignore_missing=True)
		frappe.db.commit()

	def _post(self, path, document, headers):
		with get_test_client(use_cookies=False).post(path, json=document, headers=headers) as response:
			return response.status_code, response.get_data(as_text=True)

	def save_together(self, lock, doctype, *documents):
		"""The answers to requests that all wait for ``lock`` before the first one stores anything."""
		headers = {"Authorization": self.token, "X-Frappe-Site-Name": frappe.local.site}
		frappe.db.rollback()
		lock()
		with ThreadPoolExecutor(len(documents)) as pool:
			answers = [pool.submit(self._post, f"/api/resource/{doctype}", document, headers) for document in documents]
			time.sleep(2)
			frappe.db.rollback()
			return sorted(answer.result() for answer in answers)

	def test_a_unit_gets_one_commander(self):
		post = {"unit": self.unit, "role": "Commanding Officer", "assigned_date": "2026-01-01", "data_group": self.group}
		first, second = self.save_together(
			lambda: lock_for_rule_check("Military Unit", self.unit),
			"Command Appointment", *({**post, "commander": person} for person in self.people),
		)
		self.assertEqual((first[0], second[0]), (200, 417), second[1])
		self.assertIn("Commanding Officer", second[1], "the second researcher learns the reason")

	def test_a_symmetric_link_is_stored_once(self):
		pair = {"relationship_type": self.link, "subject_type": "Person", "object_type": "Person", "data_group": self.group}
		one, other = self.people
		first, second = self.save_together(
			lambda: lock_for_rule_check("Relationship Type", self.link),
			"Relationship", {**pair, "subject": one, "object": other}, {**pair, "subject": other, "object": one},
		)
		self.assertEqual((first[0], second[0]), (200, 417), second[1])

	def test_two_new_records_of_one_series_are_both_stored(self):
		person = {"category": "Civilian", "data_group": self.group}
		answers = self.save_together(
			lambda: frappe.db.sql("SELECT `current` FROM `tabSeries` WHERE `name` = 'PER-' FOR UPDATE"),
			"Person", {**person, "name_en": "One"}, {**person, "name_en": "Other"},
		)
		self.assertEqual([code for code, _ in answers], [200, 200], answers)
