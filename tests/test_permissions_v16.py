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
	"""Minimal stand-in for ``frappe.model.document.Document``.

	A persisted document always has a name; a brand-new one has neither a name
	nor ``__islocal`` until it is saved, which is what v16's ``is_new()`` reads.
	"""

	def __init__(self, *, data_group=None, new=False, name=None):
		self.data_group = data_group
		self.new = new
		self.name = name or (None if new else "DOC-0001")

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

	def test_dict_built_unsaved_doc_is_stamped_like_a_new_form(self):
		# ``frappe.get_doc({...})`` and raw API payloads set neither a name nor
		# ``__islocal``, so v16's ``is_new()`` reports False for them.
		payload_doc = ScopedDocument(data_group="GC")
		payload_doc.name = None
		self.assertTrue(self.permissions.has_permission(payload_doc, user="member@gd", ptype="create"))
		self.assertEqual(payload_doc.data_group, "GD")

	def test_named_document_is_never_stamped(self):
		persisted = ScopedDocument(data_group="GC", name="PERSON-0001")
		self.assertFalse(self.permissions.has_permission(persisted, user="member@gd", ptype="read"))
		self.assertEqual(persisted.data_group, "GC")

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
		self.assertEqual(
			self.permissions.get_permission_query_conditions("member@gd", doctype="Military Unit"),
			"`tabMilitary Unit`.`data_group` = 'GD'",
		)
		self.assertEqual(
			self.permissions.get_permission_query_conditions("official", doctype="Mission"),
			"COALESCE(`tabMission`.`data_group`, '') != ''",
		)
		self.assertEqual(self.permissions.get_permission_query_conditions("Administrator"), "")


if __name__ == "__main__":
	unittest.main()
