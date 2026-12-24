# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Replace nicknames that earlier versions installed as names of provinces.

Minnesota was called "000 Lakes" and England "Albion". Only a row that still has
the installed name is changed, so a correction made on the site stays.
"""

import frappe

from siraj_research.setup.master_data import _load


def execute():
	installed = {
		row.code: row
		for row in frappe.get_all(
			"Governorate", fields=["name", "code", "label_en", "label_ar"], limit_page_length=0
		)
	}
	for unit in _load("governorates.json"):
		row = installed.get(unit["code"])
		old_en, old_ar = unit.get("replaces") or (None, None)
		if not row or not old_en or row.label_en != old_en:
			continue
		values = {"label_en": unit["label_en"]}
		if row.label_ar == old_ar:
			values["label_ar"] = unit["label_ar"]
		frappe.db.set_value("Governorate", row.name, values, update_modified=False)
