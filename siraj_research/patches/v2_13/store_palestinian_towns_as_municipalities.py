# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Move the 61 Palestinian towns from District to Municipality.

They were installed as districts, but Palestine has no such tier and its forms do
not show the field. Nobody could choose a municipality there. A district that a
record of the site still uses is kept.
"""

import frappe

from siraj_research.record_icons import COORDINATE_DOCS
from siraj_research.setup.master_data import _load

COPIED = ("label_en", "label_ar", "sort_order", "disabled", "pcode", "source_kind", "source_dataset")
GAZA_DISTRICT, GAZA = "PS-GZA-GZ", "PS-GZA-GZ-GZ"


def execute():
	towns = [row["code"] for row in _load("admin_units.json") if row["code"].startswith("PS-") and row["level"] == "municipality"]
	for code in towns:
		old = GAZA_DISTRICT if code == GAZA else code
		if not frappe.db.exists("District", old):
			continue
		if not frappe.db.exists("Municipality", code):
			district = frappe.get_doc("District", old)
			values = {field: district.get(field) for field in COPIED}
			municipality = frappe.get_doc(
				{"doctype": "Municipality", "code": code, "governorate": district.governorate, **values}
			)
			municipality.insert(ignore_permissions=True)
		_move_links(old, code)
		try:
			frappe.delete_doc("District", old, ignore_permissions=True)
		except frappe.LinkExistsError:
			pass


def _move_links(district: str, municipality: str):
	governorate = frappe.db.get_value("District", district, "governorate")
	for doctype in ("Municipality", "Village", "Community"):
		frappe.db.set_value(
			doctype, {"district": district}, {"district": None, "governorate": governorate}, update_modified=False
		)
	for doctype in COORDINATE_DOCS:
		meta = frappe.get_meta(doctype)
		if not (meta.has_field("district") and meta.has_field("municipality")):
			continue
		blank = {"district": district, "municipality": ["is", "not set"]}
		frappe.db.set_value(doctype, blank, "municipality", municipality, update_modified=False)
		frappe.db.set_value(doctype, {"district": district}, "district", None, update_modified=False)
