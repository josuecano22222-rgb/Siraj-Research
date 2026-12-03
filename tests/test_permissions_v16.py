"""Pure hook regressions for Frappe v16's falsey controller-permission semantics."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PERMISSIONS_PATH = ROOT / "siraj_research" / "permissions.py"


class ScopedDocument:
	def __init__(self, *, data_group=None, new=False):
		self.data_group = data_group
		self.new = new

	def is_new(self):
		return self.new

	def get(self, field):
		return getattr(self, field, None)

	def set(self, field, value):
		setattr(self, field, value)


class PermissionHookV16Test(unittest.TestCase):
	def setUp(self):
		self.groups = {"member@gd": "GD"}
		self.roles = {"official": ["SIRAJ Official"]}
		fake = types.ModuleType("frappe")
		fake._ = lambda text: text
		fake.session = types.SimpleNamespace(user="Guest")
		fake.PermissionError = PermissionError
		fake.get_roles = lambda user: self.roles.get(user, [])
		fake.db = types.SimpleNamespace(
			get_value=lambda doctype, filters, fieldname: self.groups.get(filters["user"]),
			escape=lambda value: "'" + str(value).replace("'", "\\'") + "'",
		)
		self.fake = fake
		spec = importlib.util.spec_from_file_location("permissions_hook_v16_test", PERMISSIONS_PATH)
		self.permissions = importlib.util.module_from_spec(spec)
		with patch.dict(sys.modules, {"frappe": fake}):
			spec.loader.exec_module(self.permissions)

	def test_admin_and_official_scope_decisions(self):
		self.assertTrue(self.permissions.has_permission(ScopedDocument(), user="Administrator", ptype="read"))
		self.assertTrue(
			self.permissions.has_permission(ScopedDocument(data_group="GC"), user="official", ptype="write")
		)
		self.assertTrue(
			self.permissions.has_permission(
				ScopedDocument(data_group="GD", new=True), user="official", ptype="create"
			)
		)
		self.assertFalse(
			self.permissions.has_permission(
				ScopedDocument(data_group=None, new=True), user="official", ptype="create"
			),
			"Officials must assign a group rather than creating an Administrator-only row",
		)
		self.assertFalse(
			self.permissions.has_permission(ScopedDocument(data_group=None), user="official", ptype="read")
		)

	def test_member_create_is_stamped_and_same_group_access_is_explicitly_true(self):
		new_doc = ScopedDocument(data_group="GC", new=True)
		self.assertTrue(self.permissions.has_permission(new_doc, user="member@gd", ptype="create"))
		self.assertEqual(new_doc.data_group, "GD", "client-supplied groups must be overwritten")
		self.assertTrue(
			self.permissions.has_permission(ScopedDocument(data_group="GD"), user="member@gd", ptype="read")
		)
		self.assertTrue(
			self.permissions.has_permission(ScopedDocument(data_group="GD"), user="member@gd", ptype="write")
		)
		self.assertFalse(
			self.permissions.has_permission(ScopedDocument(data_group="GC"), user="member@gd", ptype="read")
		)
		self.assertFalse(
			self.permissions.has_permission(ScopedDocument(data_group=None), user="member@gd", ptype="read")
		)

	def test_unassigned_user_is_denied_and_query_scope_fails_closed(self):
		self.assertFalse(
			self.permissions.has_permission(ScopedDocument(data_group="GD"), user="unassigned", ptype="read")
		)
		self.assertFalse(
			self.permissions.has_permission(ScopedDocument(new=True), user="unassigned", ptype="create")
		)
		self.assertEqual(self.permissions.get_permission_query_conditions("unassigned"), "1=0")
		self.assertEqual(self.permissions.get_permission_query_conditions("member@gd"), "`data_group` = 'GD'")
		self.assertEqual(
			self.permissions.get_permission_query_conditions("official"),
			"COALESCE(`data_group`, '') != ''",
		)
		self.assertEqual(self.permissions.get_permission_query_conditions("Administrator"), "")


if __name__ == "__main__":
	unittest.main()
