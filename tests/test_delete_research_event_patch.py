"""Data-loss and patch-boundary guards for the Research Event cleanup."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / "siraj_research" / "patches"


class _PatchHarness:
	def __init__(self, *, parent_rows=0, evidence_rows=0, database_type="mariadb"):
		self.state = {
			"parent_rows": parent_rows,
			"evidence_rows": evidence_rows,
			"parent_table": True,
			"evidence_table": True,
			"database_type": database_type,
			"events": [],
			"transaction_writes": 0,
		}

		class FakeDB:
			def table_exists(inner, doctype, cached=True):
				self.state["events"].append(("table_exists", doctype))
				return self.state["parent_table"] if doctype == "Research Event" else self.state["evidence_table"]

			def exists(inner, doctype, filters):
				self.state["events"].append(("exists", doctype, filters))
				return doctype in {"Number Card", "Workspace Number Card", "DocType"}

			def sql(inner, query, values=None, *args, **kwargs):
				query = query.strip()
				self.state["events"].append(("sql", query, values))
				if query.startswith("SELECT COUNT(*) FROM `tabResearch Event`"):
					return [[self.state["parent_rows"]]]
				if query.startswith("SELECT COUNT(*) FROM `tabEvidence`"):
					return [[self.state["evidence_rows"]]]
				if query.startswith("DROP TABLE IF EXISTS `tabResearch Event`"):
					self.state["parent_table"] = False
					return []
				raise AssertionError(f"unexpected SQL: {query}")

			def delete(inner, doctype, filters):
				self.state["events"].append(("delete", doctype, filters))

		self.db = FakeDB()
		self.db.db_type = database_type
		self.db.transaction_writes = self.state["transaction_writes"]
		self.db.commit = lambda: self.state["events"].append(("commit",))
		self.db.sql_ddl = lambda query: (_ for _ in ()).throw(
			AssertionError("cleanup patches must not call sql_ddl")
		)
		self.fake_frappe = types.ModuleType("frappe")
		self.fake_frappe.db = self.db
		self.fake_frappe.delete_doc = lambda doctype, name, **kwargs: self.state["events"].append(
			("delete_doc", doctype, name)
		)

	def load(self, relative_path, module_name):
		path = PATCHES / relative_path
		spec = importlib.util.spec_from_file_location(module_name, path)
		module = importlib.util.module_from_spec(spec)
		with patch.dict(sys.modules, {"frappe": self.fake_frappe}):
			spec.loader.exec_module(module)
		return module


class DeleteResearchEventPatchTest(unittest.TestCase):
	def test_metadata_patch_refuses_parent_rows_before_any_deletion(self):
		harness = _PatchHarness(parent_rows=2)
		module = harness.load("v2_1/delete_research_event.py", "delete_research_event_guard_test")
		with self.assertRaisesRegex(RuntimeError, r"2 row\(s\)"):
			module.execute()
		events = harness.state["events"]
		self.assertFalse(any(event[0] in {"delete", "delete_doc"} for event in events))
		self.assertFalse(any(event[0] == "commit" for event in events))

	def test_metadata_patch_also_refuses_orphaned_evidence_rows(self):
		harness = _PatchHarness(evidence_rows=1)
		module = harness.load("v2_1/delete_research_event.py", "delete_research_event_child_guard_test")
		with self.assertRaisesRegex(RuntimeError, r"1 child row\(s\)"):
			module.execute()
		self.assertFalse(any(event[0] in {"delete", "delete_doc"} for event in harness.state["events"]))

	def test_metadata_patch_leaves_table_drop_to_the_following_patch(self):
		harness = _PatchHarness()
		module = harness.load("v2_1/delete_research_event.py", "delete_research_event_metadata_test")
		module.execute()
		events = harness.state["events"]
		self.assertTrue(any(event[:3] == ("delete_doc", "Number Card", "Total Research Events") for event in events))
		self.assertTrue(any(event[:3] == ("delete_doc", "DocType", "Research Event") for event in events))
		self.assertFalse(any(event[0] == "sql" and "DROP TABLE" in event[1] for event in events))
		self.assertFalse(any(event[0] in {"commit", "sql_ddl"} for event in events))

	def test_drop_patch_refuses_any_remaining_parent_or_child_rows(self):
		for kwargs, expected in (({"parent_rows": 1}, "1 parent row"), ({"evidence_rows": 1}, "1 child row")):
			with self.subTest(kwargs=kwargs):
				harness = _PatchHarness(**kwargs)
				module = harness.load("v2_2/drop_research_event_table.py", "drop_research_event_guard_test")
				with self.assertRaisesRegex(RuntimeError, expected):
					module.execute()
				self.assertTrue(harness.state["parent_table"])
				self.assertFalse(any(event[0] == "sql" and "DROP TABLE" in event[1] for event in harness.state["events"]))

	def test_drop_patch_uses_plain_ddl_without_manual_commit_or_counter_reset(self):
		harness = _PatchHarness()
		module = harness.load("v2_2/drop_research_event_table.py", "drop_research_event_safe_test")
		module.execute()
		self.assertFalse(harness.state["parent_table"])
		self.assertEqual(harness.db.transaction_writes, 0)
		self.assertTrue(
			any(event[0] == "sql" and event[1] == "DROP TABLE IF EXISTS `tabResearch Event`" for event in harness.state["events"])
		)
		self.assertFalse(any(event[0] in {"commit", "sql_ddl"} for event in harness.state["events"]))

	def test_drop_patch_works_on_postgresql(self):
		harness = _PatchHarness(database_type="postgres")
		harness.load("v2_2/drop_research_event_table.py", "drop_research_event_postgres_test").execute()
		self.assertFalse(harness.state["parent_table"])

	def test_drop_patch_fails_closed_for_unverified_database_dialect(self):
		harness = _PatchHarness(database_type="sqlite")
		module = harness.load("v2_2/drop_research_event_table.py", "drop_research_event_dialect_test")
		with self.assertRaisesRegex(RuntimeError, "validated only for MariaDB"):
			module.execute()
		self.assertTrue(harness.state["parent_table"])
		self.assertFalse(any(event[0] == "sql" and "DROP TABLE" in event[1] for event in harness.state["events"]))


if __name__ == "__main__":
	unittest.main()
