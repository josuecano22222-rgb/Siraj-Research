"""Unit checks for the idempotent post-model-sync geography index patch."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

PATCH_PATH = (
	Path(__file__).resolve().parents[1]
	/ "siraj_research"
	/ "patches"
	/ "v1_2"
	/ "add_admin_geography_indexes.py"
)


class AdminGeographyIndexPatchTest(unittest.TestCase):
	def _load_patch(self, existing_tables):
		state = {"indexes": [], "index_keys": set(), "commits": 0, "helper_commits": 0}
		fake = types.ModuleType("frappe")

		def commit():
			state["commits"] += 1

		def add_index(doctype, fields, index_name=None):
			key = (doctype, tuple(fields), index_name)
			if key not in state["index_keys"]:
				# Frappe v16.62.2 MariaDB commits before creating a missing index.
				commit()
				state["helper_commits"] += 1
				state["index_keys"].add(key)
				state["indexes"].append(key)

		fake.db = types.SimpleNamespace(
			table_exists=lambda doctype, cached=True: doctype in existing_tables,
			add_index=add_index,
			commit=commit,
		)
		spec = importlib.util.spec_from_file_location("admin_geography_index_patch_test", PATCH_PATH)
		module = importlib.util.module_from_spec(spec)
		with patch.dict(sys.modules, {"frappe": fake}):
			spec.loader.exec_module(module)
		# The indexes that only PostgreSQL lacks: siraj_research/tests/test_database.py.
		fake.get_all = lambda *_args, **_kwargs: []
		module.execute.__globals__["index_like_mariadb"] = lambda _doctypes: []
		return module, state

	def test_indexes_use_frappe_database_api_after_schema_sync(self):
		module, state = self._load_patch({"Admin Boundary", "Gazetteer Place"})
		result = module.execute()
		self.assertEqual(len(state["indexes"]), 4)
		self.assertIn(("Admin Boundary", ("dataset", "level", "pcode"), "i_dataset_level_pcode"), state["indexes"])
		self.assertIn(("Admin Boundary", ("dataset", "parent_pcode"), "i_dataset_parentpcode"), state["indexes"])
		self.assertIn(("Gazetteer Place", ("dataset", "feature_code"), "i_dataset_featurecode"), state["indexes"])
		self.assertIn(("Gazetteer Place", ("latitude", "longitude"), "i_latitude_longitude"), state["indexes"])
		self.assertEqual(len(result), 4)
		self.assertEqual(state["helper_commits"], 4, "the MariaDB helper commits before each new index")
		self.assertEqual(state["commits"], state["helper_commits"], "the app patch adds no separate commit")
		self.assertEqual(len(module.execute()), 4)
		self.assertEqual(len(state["indexes"]), 4, "re-running the patch helper is idempotent")
		self.assertEqual(state["helper_commits"], 4, "existing indexes do not trigger another helper commit")
		self.assertEqual(state["commits"], 4)

	def test_missing_tables_are_skipped_without_suppressing_other_indexes(self):
		module, state = self._load_patch({"Gazetteer Place"})
		result = module.execute()
		self.assertEqual(len(state["indexes"]), 2)
		self.assertTrue(all(doctype == "Gazetteer Place" for doctype, *_ in state["indexes"]))
		self.assertEqual(len(result), 2)
		self.assertEqual(state["commits"], 2)
		self.assertEqual(state["helper_commits"], 2)


if __name__ == "__main__":
	unittest.main()
