"""Add P-Code and boundary-link Custom Fields to the admin hierarchy.

The field changes are transactional DML and are committed by Frappe's patch
runner. Index creation runs in the later post-model-sync patch
``v1_2.add_admin_geography_indexes`` after the relevant tables and columns
have been synchronized.
"""

from __future__ import annotations

import frappe


def _has_field(doctype: str, fieldname: str) -> bool:
	return frappe.db.exists("Custom Field", {"dt": doctype, "fieldname": fieldname}) or (
		frappe.get_meta(doctype).get_field(fieldname) is not None
	)


def _add_custom_field(doctype: str, fieldname: str, **props) -> None:
	if _has_field(doctype, fieldname):
		return
	cf = frappe.new_doc("Custom Field")
	cf.dt = doctype
	cf.fieldname = fieldname
	for key, value in props.items():
		setattr(cf, key, value)
	cf.insert(ignore_permissions=True)


def execute():
	pcode_field = {
		"fieldtype": "Data",
		"label": "P-Code",
		"length": 64,
		"in_list_view": 1,
		"in_standard_filter": 1,
		"search_index": 1,
		"after": "code",
		"description": (
			"Stable place code (e.g. IRQ019 for Baghdad Governorate). Used to link "
			"records to admin boundaries and to resolve parent chains from imported datasets."
		),
	}
	admin_boundary_field = {
		"fieldtype": "Link",
		"options": "Admin Boundary",
		"label": "Admin boundary",
		"in_list_view": 0,
		"after": "pcode",
		"description": "The Admin Boundary polygon for this record, from the active Boundary Dataset.",
	}

	for doctype in ("Governorate", "District", "Municipality", "Village", "Community"):
		if not frappe.db.exists("DocType", doctype):
			continue
		_add_custom_field(doctype, "pcode", **pcode_field)
		_add_custom_field(doctype, "admin_boundary", **admin_boundary_field)
