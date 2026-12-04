"""`promote_parent_group` keeps tree children visible after a form-based create.

The tree only descends into nodes whose `is_group` is set, and SIRAJ creates
children through the real form rather than Frappe's add-node dialog. Without the
promotion on save, an "Add child" from the tree would write a row that never
renders. These are pure hook tests against a stubbed `frappe`.
"""

import importlib.util
import sys
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "siraj_research" / "utils" / "tree_group.py"


class FakeDoc(dict):
    def __init__(self, *, doctype, **fields):
        super().__init__(fields)
        self.doctype = doctype


class TreeGroupTest(unittest.TestCase):
    def setUp(self):
        self.rows = {}  # name -> {"is_group": 0/1}
        self.writes = []

        fake = types.ModuleType("frappe")

        def exists(doctype, name):
            return name in self.rows

        def get_value(doctype, name, field):
            row = self.rows.get(name)
            return None if row is None else row.get(field)

        def set_value(doctype, name, field, value):
            self.writes.append((doctype, name, field, value))
            if name in self.rows:
                self.rows[name][field] = value

        fake.db = types.SimpleNamespace(exists=exists, get_value=get_value, set_value=set_value)
        self.fake = fake

        spec = importlib.util.spec_from_file_location("tree_group_under_test", MODULE_PATH)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        previous = sys.modules.get("frappe")
        sys.modules["frappe"] = fake
        try:
            spec.loader.exec_module(module)
        finally:
            if previous is not None:
                sys.modules["frappe"] = previous
            else:
                sys.modules.pop("frappe", None)
        self.module = module
        self.patch_frappe = lambda: sys.modules.__setitem__("frappe", fake)

    def test_parent_without_group_flag_is_promoted(self):
        self.rows["PARENT-1"] = {"is_group": 0}
        doc = FakeDoc(doctype="Place", name="CHILD-1", parent_place="PARENT-1")
        self.patch_frappe()
        try:
            self.assertTrue(self.module.promote_parent_group(doc, "parent_place"))
        finally:
            sys.modules.pop("frappe", None)
        self.assertEqual(self.writes, [("Place", "PARENT-1", "is_group", 1)])
        self.assertEqual(self.rows["PARENT-1"]["is_group"], 1)

    def test_existing_group_is_not_written_again(self):
        self.rows["PARENT-1"] = {"is_group": 1}
        doc = FakeDoc(doctype="Place", name="CHILD-1", parent_place="PARENT-1")
        self.patch_frappe()
        try:
            self.assertFalse(self.module.promote_parent_group(doc, "parent_place"))
        finally:
            sys.modules.pop("frappe", None)
        self.assertEqual(self.writes, [])

    def test_root_rows_and_self_parents_are_ignored(self):
        self.rows["SELF"] = {"is_group": 0}
        self.patch_frappe()
        try:
            self.assertFalse(
                self.module.promote_parent_group(FakeDoc(doctype="Place", name="ROOT"), "parent_place")
            )
            self.assertFalse(
                self.module.promote_parent_group(
                    FakeDoc(doctype="Place", name="SELF", parent_place="SELF"), "parent_place"
                )
            )
        finally:
            sys.modules.pop("frappe", None)
        self.assertEqual(self.writes, [])

    def test_missing_parent_is_not_written(self):
        doc = FakeDoc(doctype="Military Unit", name="UNIT-1", parent_unit="GONE")
        self.patch_frappe()
        try:
            self.assertFalse(self.module.promote_parent_group(doc, "parent_unit"))
        finally:
            sys.modules.pop("frappe", None)
        self.assertEqual(self.writes, [])

    def test_controllers_call_the_helper_on_save(self):
        for doctype, fieldname in (("place", "parent_place"), ("military_unit", "parent_unit")):
            source = (ROOT / "siraj_research" / "siraj_research" / "doctype" / doctype / f"{doctype}.py").read_text(
                encoding="utf-8"
            )
            self.assertIn("from siraj_research.utils.tree_group import promote_parent_group", source)
            self.assertIn(f'promote_parent_group(self, "{fieldname}")', source)
            # the helper has to run from validate, so it rolls back with a rejected save
            validate = source.split("def validate(self):", 1)[1].split("\ndef ", 1)[0]
            self.assertIn("self.promote_parent_group()", validate)


if __name__ == "__main__":
    unittest.main()
