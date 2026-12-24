"""Shared reference records must not name the records of one section.

Every section reads Armament, Unit Classification, Admin Boundary and the like. A
link from there to a scoped record needs a permission level that only the SIRAJ
Official role has, because Frappe sends the title of a linked record with the form.
"""

import ast
import json
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "siraj_research"


def _scoped() -> set[str]:
	tree = ast.parse((APP / "hooks.py").read_text(encoding="utf-8"))
	return next(set(ast.literal_eval(node.value)) for node in tree.body
	            if isinstance(node, ast.Assign) and node.targets[0].id == "SCOPED_DOCTYPES")


def test_links_from_shared_to_scoped_records_are_for_officials_only():
	doctypes = {}
	for path in (APP / "siraj_research" / "doctype").glob("*/*.json"):
		doctype = json.loads(path.read_text(encoding="utf-8"))
		doctypes[doctype["name"]] = doctype
	scoped = _scoped()

	def leads_to_a_section(field) -> bool:
		if field["fieldtype"] in ("Table", "Table MultiSelect"):
			return any(map(leads_to_a_section, doctypes.get(field["options"], {}).get("fields", [])))
		return field["fieldtype"] == "Link" and field.get("options") in scoped

	links = [(doctype, field) for name, doctype in doctypes.items() if name not in scoped and not doctype.get("istable")
	         for field in doctype["fields"] if leads_to_a_section(field)]
	assert links, "the rule still has something to protect"
	for doctype, field in links:
		level = field.get("permlevel", 0)
		readers = {rule["role"] for rule in doctype["permissions"] if rule.get("permlevel", 0) == level}
		assert readers == {"SIRAJ Official"}, (doctype["name"], field["fieldname"], readers)
