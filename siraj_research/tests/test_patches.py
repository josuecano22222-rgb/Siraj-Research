# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""What an update to 2.13 does with the records that an older version has stored.

Each case recreates such records, runs the patch twice (an interrupted ``migrate``
starts again) and looks at the result. The cases of the other patches are in
test_database.py, test_framework_isolation.py, test_siraj_event.py and test_village.py.
"""

import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipUnless
from unittest.mock import patch

import frappe
from frappe.core.doctype.doctype.test_doctype import new_doctype
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.tests.utils import FrappeTestCase
from frappe.utils.password import get_decrypted_password

from siraj_research import world_pack
from siraj_research.api.geo_resolve import _WORLD_CACHE, shapely
from siraj_research.patches.v2_0 import backfill_family_derived
from siraj_research.patches.v2_3 import ensure_default_data_group
from siraj_research.patches.v2_13 import (
	clear_private_points_from_hierarchy,
	correct_province_names,
	correct_toner_layer_name,
	correct_world_pack_provinces,
	encrypt_tile_provider_key,
	fix_year_naming_series,
	remove_public_map_package,
	store_boundary_area_as_whole_number,
	store_palestinian_towns_as_municipalities,
)
from siraj_research.setup.master_data import _load


def make(doctype: str, **values):
	return frappe.get_doc({"doctype": doctype, **values}).insert()


def run_twice(module) -> str:
	with redirect_stdout(StringIO()) as output:
		module.execute()
		said = output.getvalue()
		module.execute()
	return said


class TestPatches(FrappeTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.group = make("Data Group", group_name=frappe.generate_hash(length=8)).name

	def tearDown(self):
		frappe.db.rollback()
		frappe.clear_document_cache("Geo Settings", "Geo Settings")
		_WORLD_CACHE.clear()

	def person(self, **values):
		return make("Person", name_en="Patch Probe", category="Military", data_group=self.group, **values)

	def place(self, **values):
		place_type = frappe.db.get_value("Place Type", {})
		return make("Place", name_ar="مكان", place_type=place_type, data_group=self.group, **values)

	def polygon(self, dataset, pcode, level=1, box=None, **values):
		geometry = [{"precision": "full", "geom_wkb_hex": shapely.geometry.box(*box).wkb_hex}] if box else []
		return make(
			"Admin Boundary", dataset=dataset, level=level, pcode=pcode, name_en=pcode, geometries=geometry, **values
		)

	def dataset(self, code):
		return make(
			"Boundary Dataset", code=code, label_en=code, source="custom", license_id="CC-BY-4.0", level=1,
			import_status="Complete",
		).name

	# -- sections -------------------------------------------------------
	def test_private_points_leave_the_geography_that_everyone_reads(self):
		private = {"latitude": 33.123456, "longitude": 44.654321}
		self.place().db_set(private)
		polygon = self.polygon(self.dataset("ZZ-PATCH"), "ZZ", centroid_lat=33.5, centroid_lon=44.5).name
		rows = {"ZZ-1": private, "ZZ-2": {**private, "boundary": polygon}, "ZZ-3": {"latitude": 1.5, "longitude": 2.5}}
		for code, values in rows.items():
			make("Governorate", code=code, label_en=code, label_ar=code, country="Jordan", admin_level=1).db_set(values)
		self.assertIn("'Governorate': 2", run_twice(clear_private_points_from_hierarchy))
		points = {code: frappe.db.get_value("Governorate", code, ["latitude", "longitude"]) for code in rows}
		self.assertEqual(points, {"ZZ-1": (0, 0), "ZZ-2": (33.5, 44.5), "ZZ-3": (1.5, 2.5)})

	def test_clearing_a_private_point_also_clears_the_origin_confirmation(self):
		"""A cleared row must not keep a confirmed origin: (0, 0) with the flag would be a real location."""
		private = {"latitude": 33.123456, "longitude": 44.654321}
		self.place().db_set(private)
		make("Governorate", code="ZZ-ORIG", label_en="ZZ-ORIG", label_ar="ZZ-ORIG",
		     country="Jordan", admin_level=1).db_set({**private, "coordinate_origin_confirmed": 1})
		self.assertIn("'Governorate': 1", run_twice(clear_private_points_from_hierarchy))
		latitude, longitude, origin = frappe.db.get_value(
			"Governorate", "ZZ-ORIG", ["latitude", "longitude", "coordinate_origin_confirmed"])
		self.assertEqual((latitude, longitude, origin), (0, 0, 0))

	def test_records_without_a_section_go_to_the_only_one(self):
		person = self.person()
		person.db_set("data_group", None)
		self.assertIn("1 Person rows have no Data Group", run_twice(ensure_default_data_group))
		self.assertFalse(frappe.db.get_value("Person", person.name, "data_group"), "with several, Administrator decides")

		frappe.db.delete("Data Group", {"name": ["!=", self.group]})
		run_twice(ensure_default_data_group)
		self.assertEqual(frappe.db.get_value("Person", person.name, "data_group"), self.group)

	def test_the_tile_key_is_encrypted_and_gone_from_the_history(self):
		key = "stadia-key-123"
		frappe.db.set_single_value("Geo Settings", "stadia_api_key", key)
		change = json.dumps({"changed": [["stadia_api_key", None, key]]})
		version = make("Version", ref_doctype="Geo Settings", docname="Geo Settings", data=change)
		run_twice(encrypt_tile_provider_key)
		self.assertEqual(get_decrypted_password("Geo Settings", "Geo Settings", "stadia_api_key"), key)
		self.assertEqual(frappe.db.get_single_value("Geo Settings", "stadia_api_key", cache=False), "*" * len(key))
		self.assertNotIn(key, frappe.db.get_value("Version", version.name, "data"))

	def test_the_map_package_that_anybody_could_download_is_deleted(self):
		with TemporaryDirectory() as folder, patch.object(frappe, "get_app_path", lambda *parts: str(Path(folder, *parts[1:]))):
			package = Path(folder, "public", "data", "geo-package.json")
			package.parent.mkdir(parents=True)
			package.write_text("{}")
			run_twice(remove_public_map_package)
			self.assertFalse(package.exists())

	# -- names ------------------------------------------------------------
	def test_new_numbers_show_the_year(self):
		old, new = "MIL-DEP-.YYYY-.####", "MIL-DEP-.YYYY.-.####"
		unit = make("Military Unit", unit_name="Probe", echelon="Battalion", data_group=self.group).name
		deployment = make(
			"Operational Deployment", unit=unit, deployment_name="Probe", start_date="2025-01-01", data_group=self.group
		)
		deployment.db_set("naming_series", old)
		make_property_setter(
			"Operational Deployment", "naming_series", "options", old, "Text", validate_fields_for_doctype=False
		)
		run_twice(fix_year_naming_series)
		self.assertEqual(frappe.get_meta("Operational Deployment").get_field("naming_series").options, new)
		copy = frappe.copy_doc(frappe.get_doc("Operational Deployment", deployment.name)).insert()
		self.assertRegex(copy.name, r"^MIL-DEP-20\d\d-\d{4}$")

	def test_only_installed_nicknames_of_provinces_are_replaced(self):
		first, second = [unit for unit in _load("governorates.json") if unit.get("replaces")][:2]
		for unit, name in ((first, first["replaces"][0]), (second, "Named by the site")):
			frappe.db.set_value("Governorate", unit["code"], {"label_en": name, "label_ar": unit["replaces"][1]})
		run_twice(correct_province_names)
		names = [frappe.db.get_value("Governorate", unit["code"], ["label_en", "label_ar"]) for unit in (first, second)]
		self.assertEqual(names[0], (first["label_en"], first["label_ar"]))
		self.assertEqual(names[1], ("Named by the site", second["replaces"][1]))

	def test_the_misspelt_map_layer_is_corrected(self):
		frappe.db.set_single_value("Geo Settings", "default_tile_layer", "tonter")
		run_twice(correct_toner_layer_name)
		self.assertEqual(frappe.db.get_single_value("Geo Settings", "default_tile_layer", cache=False), "toner")

	# -- geography ----------------------------------------------------------
	def test_a_palestinian_town_becomes_a_municipality(self):
		code, governorate = "PS-JEN-JN", "PS-JEN"
		frappe.db.delete("Municipality", {"name": code})
		make("District", code=code, label_en="Jenin", label_ar="جنين", governorate=governorate)
		place = self.place()
		place.db_set({"governorate": governorate, "district": code})
		run_twice(store_palestinian_towns_as_municipalities)
		self.assertEqual(frappe.db.get_value("Place", place.name, ["district", "municipality"]), (None, code))
		self.assertEqual(frappe.db.get_value("Municipality", code, "governorate"), governorate)
		self.assertFalse(frappe.db.exists("District", code))

	@skipUnless(shapely, "needs shapely")
	def test_a_record_leaves_the_province_of_a_wrong_polygon(self):
		"""Only the province that the map had filled in: one that a person chose stays."""
		world = world_pack.DATASET_CODE
		frappe.db.delete("Admin Boundary", {"dataset": world})
		frappe.db.delete("Boundary Dataset", {"name": world})
		self.dataset(world)
		self.polygon(world, "IR", level=0, box=(44, 25, 63, 40))
		tehran = self.polygon(world, "IR-07", box=(50, 35, 53, 37), parent_pcode="IR")
		codes = frappe.get_all("Governorate", {"country": "Iran", "pcode": ["is", "set"]}, pluck="pcode", order_by="pcode")
		wrong, right, chosen = codes[:3]
		tehran.db_set("pcode", wrong)
		point = {"latitude": 35.7, "longitude": 51.4}
		filled, picked = self.place(), self.place()
		filled.db_set({**point, "governorate": wrong, "district": None})
		picked.db_set({**point, "governorate": chosen, "district": None})

		def import_corrected_pack(*_args, **_options):
			tehran.db_set("pcode", right)
			_WORLD_CACHE.clear()

		with (
			patch.object(world_pack, "_dataset_up_to_date", side_effect=[False, True]),
			patch.object(world_pack, "import_world_pack", side_effect=import_corrected_pack) as imported,
		):
			run_twice(correct_world_pack_provinces)
		self.assertEqual(imported.call_count, 1)
		self.assertEqual(frappe.db.get_value("Place", filled.name, "governorate"), right)
		self.assertEqual(frappe.db.get_value("Place", picked.name, "governorate"), chosen)
		notes = frappe.get_all("Comment", {"reference_name": filled.name, "comment_type": "Info"}, pluck="content")
		self.assertTrue(any(wrong in note and right in note for note in notes), "the timeline says why")

	@skipUnless(shapely, "needs shapely")
	def test_the_update_goes_on_if_the_world_pack_cannot_be_imported(self):
		"""After a failed statement PostgreSQL refuses the note in the Error Log too, unless it is rolled back."""
		if not frappe.db.exists("Boundary Dataset", world_pack.DATASET_CODE):
			self.dataset(world_pack.DATASET_CODE)
		frappe.db.set_value("Boundary Dataset", world_pack.DATASET_CODE, "version_tag", "older")

		def broken_features():
			yield frappe.db.sql("SELECT no_such_column FROM `tabDocType`")

		with (
			patch.object(frappe.db, "commit"),
			patch.object(world_pack, "iter_features", side_effect=broken_features),
			redirect_stdout(StringIO()) as output,
		):
			correct_world_pack_provinces.execute()
		self.assertIn("install-world-pack", output.getvalue())
		self.assertTrue(frappe.db.exists("Error Log", {"method": "SIRAJ: the corrected world pack was not imported"}))

	# -- people ---------------------------------------------------------------
	def test_the_family_of_an_older_person_is_summed_up(self):
		person = self.person(marital_status="Married", children=[{"child_name": "Child", "number_of_children": 2}])
		summary = person.family_summary
		self.assertTrue(summary)
		person.db_set({"family_summary": "", "is_grandparent": 0})
		run_twice(backfill_family_derived)
		self.assertEqual(frappe.db.get_value("Person", person.name, ["family_summary", "is_grandparent"]), (summary, 1))


class TestColumnType(FrappeTestCase):
	"""A change of a column commits, so this case cleans up by itself."""

	def test_an_area_may_become_a_whole_number(self):
		"""Without the patch PostgreSQL stops the update when Frappe changes the table."""
		doctype = new_doctype(fields=[{"fieldname": "area_m2", "fieldtype": "Float"}]).insert()
		self.addCleanup(self.drop, doctype)
		record = make(doctype.name, area_m2=5000000000.6)
		frappe.db.commit()
		with patch.object(store_boundary_area_as_whole_number, "DOCTYPE", doctype.name):
			run_twice(store_boundary_area_as_whole_number)
		doctype.fields[0].db_set("fieldtype", "Long Int")
		frappe.clear_cache(doctype=doctype.name)
		frappe.db.commit()
		frappe.db.updatedb(doctype.name)
		self.assertEqual(frappe.db.get_value(doctype.name, record.name, "area_m2"), 5000000001)
		empty = make(doctype.name, area_m2=None)
		self.assertIsNone(frappe.db.get_value(doctype.name, empty.name, "area_m2"))

	def drop(self, doctype):
		frappe.db.rollback()
		doctype.delete(force=True)
		frappe.db.sql_ddl(f"DROP TABLE IF EXISTS `tab{doctype.name}`")
		frappe.db.commit()
