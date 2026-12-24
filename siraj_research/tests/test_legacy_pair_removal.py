# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Removal of the 14 legacy relationship pair DocTypes.

Covers: the DocTypes and tables are gone, the API cannot reach them, no code
requires them, no patch copies rows into Relationship, the guard refuses while
legacy rows exist, and Relationship still works. Fresh-install and upgrade are
verified by migrating real sites (see the removal report), not by these tests.
"""

import ast
import re
from pathlib import Path

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research.patches.v2_13 import drop_legacy_pair_tables, retire_legacy_pair_doctypes
from siraj_research.patches.v2_13.legacy_pair_guard import (
	LEGACY_PAIR_DOCTYPES,
	assert_no_legacy_rows,
	legacy_row_report,
)
from siraj_research.tests._isolation_fixtures import _ensure_vocab

APP = Path(__file__).resolve().parents[1]
PATCH_DIR = APP / "patches" / "v2_13"
RETIRE_MODULE = "retire_legacy_pair_doctypes"
DROP_MODULE = "drop_legacy_pair_tables"
GUARD_MODULE = "legacy_pair_guard"
ALLOWED_LEGACY_REFERENCES = {
	APP / "patches" / "v1_0" / "fix_doctype_cleanup.py",
	PATCH_DIR / f"{GUARD_MODULE}.py",
	PATCH_DIR / f"{RETIRE_MODULE}.py",
	PATCH_DIR / f"{DROP_MODULE}.py",
	Path(__file__).resolve(),
}


def _literals(path: Path) -> set[str]:
	tree = ast.parse(path.read_text(encoding="utf-8"))
	return {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}


PROBE_TABLE = "tabPerson Event"
PROBE_PREFIX = "LEGACY-PROBE-%"


def _probe_table_exists() -> bool:
	return frappe.db.table_exists("Person Event", cached=False)


def _drop_probe_table() -> None:
	"""Remove the probe table, but only when it holds nothing except probe rows.

	Runs on a clean transaction (an earlier failed statement aborts a PostgreSQL
	transaction, and a DROP inside it would silently not happen), commits the
	DROP, and verifies that the table is gone. Foreign rows are never dropped.
	"""
	frappe.db.rollback()
	if not _probe_table_exists():
		return
	foreign = frappe.db.sql(
		f"SELECT COUNT(*) FROM `{PROBE_TABLE}` WHERE `name` NOT LIKE %s", (PROBE_PREFIX,)
	)[0][0]
	if foreign:
		raise AssertionError(f"{PROBE_TABLE} holds {foreign} non-probe row(s); refusing to drop it")
	frappe.db.sql_ddl(f"DROP TABLE IF EXISTS `{PROBE_TABLE}`")
	frappe.db.commit()
	if _probe_table_exists():
		raise AssertionError(f"{PROBE_TABLE} still exists after DROP")


class TestLegacyPairRemoval(FrappeTestCase):
	def setUp(self):
		super().setUp()
		# A probe table left by an interrupted run must not decide the absence tests.
		_drop_probe_table()

	def tearDown(self):
		frappe.db.rollback()

	def test_legacy_doctypes_are_absent(self):
		for doctype in LEGACY_PAIR_DOCTYPES:
			self.assertFalse(frappe.db.exists("DocType", doctype), doctype)
			self.assertFalse(frappe.db.exists("Custom Field", {"dt": doctype}), doctype)
			self.assertFalse(frappe.db.exists("Property Setter", {"doc_type": doctype}), doctype)

	def test_legacy_tables_are_absent(self):
		for doctype in LEGACY_PAIR_DOCTYPES:
			self.assertFalse(frappe.db.table_exists(doctype, cached=False), doctype)

	def test_legacy_api_is_unreachable(self):
		# Same path as the REST API (frappe.client.*), so DocType resolution is the gate.
		for doctype in LEGACY_PAIR_DOCTYPES:
			with self.assertRaises(Exception):
				frappe.call("frappe.client.get_list", doctype=doctype, fields=["name"])
			with self.assertRaises(Exception):
				frappe.get_meta(doctype)

	def test_no_code_requires_a_removed_table_or_doctype(self):
		offenders = []
		for path in APP.rglob("*.py"):
			if path in ALLOWED_LEGACY_REFERENCES or "__pycache__" in path.parts:
				continue
			hits = _literals(path) & set(LEGACY_PAIR_DOCTYPES)
			hits |= {f"tab{d}" for d in LEGACY_PAIR_DOCTYPES} & _literals(path)
			if hits:
				offenders.append((str(path.relative_to(APP)), sorted(hits)))
		self.assertEqual(offenders, [])

	def test_no_doctype_metadata_references_a_removed_doctype(self):
		offenders = []
		for path in (APP / "siraj_research").rglob("*.json"):
			text = path.read_text(encoding="utf-8")
			for doctype in LEGACY_PAIR_DOCTYPES:
				if f'"{doctype}"' in text:
					offenders.append((str(path.relative_to(APP)), doctype))
		self.assertEqual(offenders, [])

	def test_patches_never_copy_or_insert_rows(self):
		for module in (RETIRE_MODULE, DROP_MODULE, GUARD_MODULE):
			path = PATCH_DIR / f"{module}.py"
			literals = _literals(path)
			for text in literals:
				self.assertNotRegex(text.upper(), r"\bINSERT\b|\bREPLACE\b|\bUPDATE\b", module)
			self.assertNotIn("Relationship", literals, f"{module} must not write Relationship")
			self.assertFalse(any(text == "Relationship" for text in literals))
		source = (PATCH_DIR / f"{RETIRE_MODULE}.py").read_text(encoding="utf-8")
		self.assertNotIn("insert(", source)
		self.assertNotIn("frappe.new_doc", source)

	def test_patch_order_is_guard_before_metadata_before_drop(self):
		lines = [ln.strip() for ln in (APP / "patches.txt").read_text(encoding="utf-8").splitlines()]
		retire = lines.index(f"siraj_research.patches.v2_13.{RETIRE_MODULE}")
		drop = lines.index(f"siraj_research.patches.v2_13.{DROP_MODULE}")
		self.assertLess(retire, drop)
		self.assertLess(lines.index("siraj_research.patches.v2_13.complete_hierarchy_ancestors"), retire)

	def test_guard_reports_clean_on_removed_schema(self):
		self.assertEqual(legacy_row_report(), {})
		assert_no_legacy_rows("test")

	def test_guard_refuses_and_changes_nothing_when_legacy_rows_exist(self):
		table = PROBE_TABLE
		frappe.db.sql_ddl(f"CREATE TABLE IF NOT EXISTS `{table}` (`name` VARCHAR(140) PRIMARY KEY, `parenttype` VARCHAR(140))")
		try:
			# Count from the site's own state: the expected number is what this test adds,
			# never an absolute count that a pre-existing probe row would change.
			before = frappe.db.sql(f"SELECT COUNT(*) FROM `{table}`")[0][0]
			probe = f"LEGACY-PROBE-{frappe.generate_hash(length=8)}"
			frappe.db.sql(f"INSERT INTO `{table}` (`name`) VALUES (%s)", (probe,))
			relationships_before = frappe.db.count("Relationship")
			with self.assertRaises(RuntimeError) as ctx:
				retire_legacy_pair_doctypes.execute()
			self.assertIn(f"Person Event={before + 1}", str(ctx.exception))
			with self.assertRaises(RuntimeError):
				drop_legacy_pair_tables.execute()
			self.assertEqual(frappe.db.count("Relationship"), relationships_before)
			still_there = frappe.db.sql(f"SELECT COUNT(*) FROM `{table}`")[0][0]
			self.assertEqual(still_there, before + 1)
		finally:
			# On PostgreSQL an earlier failed statement aborts the transaction: roll back
			# first, or the DROP below silently does nothing. _drop_probe_table commits it.
			_drop_probe_table()

	def test_child_rows_block_the_guard_too(self):
		# Child rows (Evidence / External Identifier) carry parenttype and must block as well.
		if not frappe.db.table_exists("Evidence", cached=False):
			self.skipTest("Evidence table absent")
		probe = frappe.generate_hash(length=10)
		frappe.db.sql(
			"INSERT INTO `tabEvidence` (`name`, `parent`, `parenttype`, `parentfield`) "
			"VALUES (%s, %s, %s, %s)",
			(f"LEGACY-EV-{probe}", "LEGACY-PARENT", "Person Event", "evidence"),
		)
		self.assertEqual(legacy_row_report().get("Evidence:Person Event"), 1)
		with self.assertRaises(RuntimeError):
			assert_no_legacy_rows("test")

	def test_relationship_still_works(self):
		rel_type = _ensure_vocab("Relationship Type", "ISO_LEGACY_REMOVAL_PROBE", {"is_symmetric": 1})
		# The probe type needs an explicit endpoint policy (fail-closed registry).
		_probe_type = frappe.get_doc("Relationship Type", rel_type)
		if not _probe_type.get("allowed_pairs"):
			for _s, _o in (("Person", "Institution"), ("Institution", "Person")):
				_probe_type.append("allowed_pairs", {"subject_doctype": _s, "object_doctype": _o})
			_probe_type.save(ignore_permissions=True)
		group = frappe.get_doc({"doctype": "Data Group", "group_name": f"GRP-{frappe.generate_hash(length=8)}"})
		group.insert(ignore_permissions=True)
		person = frappe.get_doc({
			"doctype": "Person", "name_en": f"Removal Probe {frappe.generate_hash(length=6)}",
			"name_ar": "اختبار", "data_group": group.name,
		}).insert(ignore_permissions=True)
		inst = frappe.get_doc({
			"doctype": "Institution", "name_en": f"Removal Probe Inst {frappe.generate_hash(length=6)}",
			"name_ar": "اختبار مؤسسة", "data_group": group.name,
			"institution_type": _ensure_vocab("Institution Type", "ISO_ORG"),
		}).insert(ignore_permissions=True)
		rel = frappe.get_doc({
			"doctype": "Relationship", "relationship_type": rel_type,
			"subject_type": "Person", "subject": person.name,
			"object_type": "Institution", "object": inst.name, "data_group": group.name,
		}).insert(ignore_permissions=True)
		self.assertTrue(frappe.db.exists("Relationship", rel.name))
		frappe.delete_doc("Relationship", rel.name, force=True, ignore_permissions=True)
		self.assertFalse(frappe.db.exists("Relationship", rel.name))
