"""Guard against stale DocType actions and browser-trusted relationship direction."""

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from typing import ClassVar
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]


class FormIntegrityTest(unittest.TestCase):
	def test_no_stale_siraj_api_actions(self):
		for path in (ROOT / "siraj_research/siraj_research/doctype").glob("*/*.json"):
			data = json.loads(path.read_text(encoding="utf-8"))
			for action in data.get("actions", []):
				with self.subTest(doctype=data["name"], action=action.get("label")):
					self.assertFalse(action.get("action", "").startswith("siraj.api."))
					if action.get("action_type") == "Route" and action.get("action") == "siraj-explorer":
						self.assertTrue(
							(
								ROOT / "siraj_research/siraj_research/page/siraj_explorer/siraj_explorer.json"
							).exists()
						)

	def test_server_actions_are_importable_method_paths(self):
		"""A ``Server Action`` must be a dotted method path, never a bare name.

		``decompose_full_name`` was declared as ``action_type: "Server Action"``
		while it was really a client handler in ``person.js``. Frappe POSTs
		``/api/method/<action>``, and a bare name has no module path to import,
		so the menu item answered
		``417 Failed to get method for command decompose_full_name``.
		Client handlers belong in ``frm.add_custom_button``, not in the JSON.
		"""
		for path in (ROOT / "siraj_research/siraj_research/doctype").glob("*/*.json"):
			data = json.loads(path.read_text(encoding="utf-8"))
			for action in data.get("actions", []):
				if action.get("action_type") != "Server Action":
					continue
				with self.subTest(doctype=data["name"], action=action.get("action")):
					target = str(action.get("action") or "")
					self.assertIn(".", target, (
						"A Server Action must be a dotted path such as "
						"'siraj_research.api.x.y'; a bare name 417s."
					))

	def test_relationship_direction_is_server_derived(self):
		document_module = types.ModuleType("frappe.model.document")
		document_module.Document = type(
			"Document", (), {"name": None, "get": lambda self, field: getattr(self, field, None),
			                 "get_doc_before_save": lambda self: None})
		frappe = types.ModuleType("frappe")
		def _get_type_row(*args, **kwargs):
			if isinstance(args[1], dict):
				return None  # no duplicate
			# A-20: one fetch of both flags (list field + as_dict=True).
			if kwargs.get("as_dict") or isinstance(args[2] if len(args) > 2 else None, list):
				is_symmetric = args[2] if len(args) > 2 and not isinstance(args[2], list) else 1
				return types.SimpleNamespace(is_symmetric=is_symmetric, is_hierarchical=0)
			return args[2] if len(args) > 2 else 1

		frappe.db = types.SimpleNamespace(get_value=_get_type_row)
		frappe.qb = MagicMock()
		allowed = [types.SimpleNamespace(subject_doctype="Person", object_doctype="Person")]
		frappe.get_all = lambda *args, **kwargs: allowed  # the type's endpoint policy
		frappe._ = lambda text: text

		class _ValidationError(Exception):
			pass

		def _throw(message, exc=_ValidationError, title=None):
			raise exc(message)

		frappe.ValidationError = _ValidationError
		frappe.throw = _throw
		path = ROOT / "siraj_research/siraj_research/doctype/relationship/relationship.py"
		spec = importlib.util.spec_from_file_location("relationship_controller_test", path)
		module = importlib.util.module_from_spec(spec)
		with patch.dict(
			sys.modules,
			{
				"frappe": frappe,
				"frappe.model": types.ModuleType("frappe.model"),
				"frappe.model.document": document_module,
			},
		):
			spec.loader.exec_module(module)
		record = module.Relationship()
		record.relationship_type = "Colleague"
		record.direction = "Directed"  # A client-supplied value must not win.
		record.subject_type = "Person"
		record.object_type = "Person"
		record.subject = "p1"
		record.object = "p2"
		record.validate()
		self.assertEqual(record.direction, "Symmetric")

		def _get_type_row_zero(*args, **kwargs):
			if isinstance(args[1], dict):
				return None
			if kwargs.get("as_dict") or isinstance(args[2] if len(args) > 2 else None, list):
				return types.SimpleNamespace(is_symmetric=0, is_hierarchical=0)
			return 0

		frappe.db.get_value = _get_type_row_zero
		record.validate()
		self.assertEqual(record.direction, "Directed")

		# Fail closed: a type with no endpoint policy refuses the link.
		frappe.get_all = lambda *args, **kwargs: []
		with self.assertRaises(_ValidationError):
			record.validate()


class AdminFieldMappingTest(unittest.TestCase):
	"""Admin field mappings must point at hideable *fields*, never layout.

	The country-visibility layer hides the DocType's administrative fields
	(``record_icons.COORDINATE_DOCS[*]["admin_fields"]``). Hiding a Section,
	Column or Tab Break hides everything underneath it — Frappe's layout
	refresh marks an emptied section ``.empty-section`` and then hides the
	tab — which the user experiences as "the rest of the form vanished".
	Mapping drift (a renamed field, a Custom Field that shadows a break) is
	therefore a form-destroying bug, and it must fail here instead.
	"""

	LAYOUT: ClassVar[set[str]] = {"Section Break", "Column Break", "Tab Break"}

	def _doctype_json(self, name):
		slug = name.lower().replace(" ", "_")
		path = ROOT / "siraj_research" / "siraj_research" / "doctype" / slug / f"{slug}.json"
		if not path.exists():
			return None
		return json.loads(path.read_text(encoding="utf-8"))

	def test_admin_fields_are_not_layout_breaks(self):
		from siraj_research.record_icons import COORDINATE_DOCS

		for doctype, cfg in COORDINATE_DOCS.items():
			data = self._doctype_json(doctype)
			if data is None:
				continue  # not a shipped DocType (custom / renamed on site)
			by_name = {field["fieldname"]: field for field in data.get("fields", [])}
			for chain_key, fieldname in (cfg.get("admin_fields") or {}).items():
				with self.subTest(doctype=doctype, chain=chain_key):
					self.assertTrue(fieldname, "an admin field needs a fieldname")
					field = by_name.get(fieldname)
					if field is None:
						# A site-level Custom Field: nothing to verify here.
						continue
					self.assertNotIn(
						field["fieldtype"],
						self.LAYOUT,
						f"{doctype}.{fieldname} is a {field['fieldtype']}; hiding it "
						"would hide every field below it",
					)

	def test_content_doctypes_carry_every_chain_key(self):
		"""Each chain key a country can produce must exist on the form.

		Otherwise a country declares a level that no field can ever show, or a
		field is hidden for every country because nobody maps it.
		"""
		from siraj_research.country_admin_config import COUNTRY_ADMIN_CONFIG
		from siraj_research.record_icons import COORDINATE_DOCS

		content = ("Person", "Institution", "Place", "Siraj Event", "Military Unit")
		shipped = {}
		for doctype in content:
			data = self._doctype_json(doctype)
			if data:
				shipped[doctype] = {
					field["fieldname"] for field in data.get("fields", [])
					if field["fieldtype"] not in self.LAYOUT
				}
		for code, cfg in COUNTRY_ADMIN_CONFIG.items():
			for level in cfg.get("levels") or []:
				field = level.get("field")
				if not field or field == "country":
					continue
				with self.subTest(country=code, level=level.get("id")):
					self.assertTrue(
						any(field in names for names in shipped.values()),
						f"{code} declares a '{level.get('id')}' level mapped to "
						f"{field!r}, but no content DocType has that field",
					)
		for doctype, cfg in COORDINATE_DOCS.items():
			if doctype not in shipped:
				continue
			for chain_key, fieldname in (cfg.get("admin_fields") or {}).items():
				if chain_key == "country":
					continue
				with self.subTest(doctype=doctype, chain=chain_key):
					self.assertIn(
						fieldname, shipped[doctype],
						f"{doctype} maps {chain_key} to {fieldname!r}, which is not "
						"a field on that DocType",
					)


if __name__ == "__main__":
	unittest.main()
