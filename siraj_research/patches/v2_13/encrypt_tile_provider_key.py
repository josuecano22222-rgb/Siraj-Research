# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Encrypt the Stadia Maps key. It was a plain field that every SIRAJ role could read.

The change history of the settings showed it too, so the key is masked there as
well. Anyone may have copied it: replace the key at Stadia Maps after the upgrade.
"""

import frappe
from frappe.utils.password import set_encrypted_password


def execute():
	key = frappe.db.get_single_value("Geo Settings", "stadia_api_key")
	if not key or set(key) == {"*"}:
		return
	mask = "*" * len(key)
	set_encrypted_password("Geo Settings", "Geo Settings", key, "stadia_api_key")
	frappe.db.set_single_value("Geo Settings", "stadia_api_key", mask, update_modified=False)
	history = frappe.get_all(
		"Version",
		filters={"ref_doctype": "Geo Settings", "data": ["like", "%stadia_api_key%"]},
		fields=["name", "data"],
		limit_page_length=0,
	)
	for version in history:
		frappe.db.set_value("Version", version.name, "data", version.data.replace(key, mask), update_modified=False)
