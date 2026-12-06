"""Guard against stale DocType actions and browser-trusted relationship direction."""

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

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
		document_module.Document = type("Document", (), {})
		frappe = types.ModuleType("frappe")
		frappe.db = types.SimpleNamespace(get_value=lambda *args: 1)
		frappe.get_all = lambda *args, **kwargs: []  # no allowed_pairs rows yet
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
		frappe.db.get_value = lambda *args: 0
		record.validate()
		self.assertEqual(record.direction, "Directed")


if __name__ == "__main__":
	unittest.main()
