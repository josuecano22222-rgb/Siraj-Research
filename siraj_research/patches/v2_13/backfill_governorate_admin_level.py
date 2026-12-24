# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Backfill the machine-readable admin level and parent code of governorates.

Source: ``setup/reference_data/governorates.json`` (derived from ISO 3166-2 by
``tools/derive_governorate_levels.py``).

Safety rules:
* Nothing is deleted and no district or other link is changed.
* An empty field is filled; a non-empty value that differs from the reference
  is reported and left as it is.
* A reference row with no level (unresolved) is never given one. It receives a
  ``level_note`` only.
* Idempotent: a second run changes nothing.
"""

import frappe

from siraj_research.setup.master_data import _load

# Corrections of a stored admin_level_type that the reference data has superseded.
# Applied only when the stored value still equals the old one.
TYPE_CORRECTIONS = {"ES-RI": ("Province", "Autonomous community")}


def execute():
	reference = {row["code"]: row for row in _load("governorates.json")}
	installed = {
		row.code: row
		for row in frappe.get_all(
			"Governorate",
			fields=["name", "code", "country", "admin_level", "parent_pcode", "admin_level_type", "level_note"],
			limit_page_length=0,
		)
	}
	report = {"filled": 0, "conflicts": [], "unresolved": [], "inserted": [], "type_fixed": []}

	for code, row in reference.items():
		ref_level = row.get("admin_level")
		if code not in installed:
			if ref_level is not None and _insert_missing(row):
				report["inserted"].append(code)
			continue
		doc = installed[code]
		values = {}
		# Frappe stores an unset Int as 0; 0 is not a valid level, so it means "unset".
		unset = doc.admin_level in (None, "", 0)
		if unset and ref_level is not None:
			values["admin_level"] = ref_level
		elif not unset and ref_level is not None and doc.admin_level != ref_level:
			report["conflicts"].append((code, doc.admin_level, ref_level))
		if row.get("parent_pcode") and not doc.parent_pcode:
			values["parent_pcode"] = row["parent_pcode"]
		if row.get("level_note") and not doc.level_note:
			values["level_note"] = row["level_note"]
		if ref_level is None and unset:
			report["unresolved"].append(code)
		if code in TYPE_CORRECTIONS and doc.admin_level_type == TYPE_CORRECTIONS[code][0]:
			values["admin_level_type"] = TYPE_CORRECTIONS[code][1]
			report["type_fixed"].append(code)
		if values:
			frappe.db.set_value("Governorate", doc.name, values, update_modified=False)
			report["filled"] += 1

	# Installed rows the reference data does not know (for example GB-WSM).
	for code, doc in installed.items():
		if code not in reference and doc.admin_level in (None, "", 0):
			report["unresolved"].append(code)

	print(
		"governorate admin_level backfill:",
		{k: (len(v) if isinstance(v, list) else v) for k, v in report.items()},
	)
	for item in report["conflicts"]:
		print("  conflict (kept as installed):", item)
	return report


def _insert_missing(row):
	"""Insert a reference row that the site lacks. A missing parent is skipped, not guessed."""
	country = frappe.db.get_value("Country", {"code": row["country"].lower()}, "name")
	if not country:
		return False
	if row.get("parent_pcode") and not frappe.db.exists("Governorate", row["parent_pcode"]):
		return False
	doc = frappe.get_doc(
		{
			"doctype": "Governorate",
			"code": row["code"],
			"country": country,
			"label_en": row["label_en"],
			"label_ar": row["label_ar"],
			"sort_order": int(row.get("sort") or 100),
			"disabled": 0,
			"is_system": 0,
			"pcode": row["code"],
			"admin_level": row.get("admin_level"),
			"parent_pcode": row.get("parent_pcode"),
			"admin_level_type": row.get("type"),
			"level_note": row.get("level_note"),
			"source_kind": "Imported",
		}
	)
	doc.insert(ignore_permissions=True)
	return True
