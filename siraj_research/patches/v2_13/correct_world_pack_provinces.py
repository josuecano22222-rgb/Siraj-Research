# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Replace world-pack polygons that carried the code of another province.

The pack had the numbers that ISO 3166-2 withdrew for Iran in 2020, and a few
other wrong codes. Records are linked by code, so a point in Tehran was filed
under Fars. This imports the corrected pack and then corrects the records whose
province came from a wrong polygon. A province that someone chose is not touched.
"""

import frappe

from siraj_research import world_pack
from siraj_research.api.geo_resolve import _world_fallback
from siraj_research.hooks import SCOPED_DOCTYPES


def execute():
	if not frappe.db.exists("Boundary Dataset", world_pack.DATASET_CODE):
		return
	if world_pack._dataset_up_to_date(world_pack.manifest()):
		return
	before = {
		(doctype, row.name): (row, code)
		for doctype, row in _records_with_province()
		if (code := _province_at(row)) and code == row.governorate
	}
	try:
		world_pack.import_world_pack()
	except Exception:
		# The old layer is marked as failed, so it no longer answers.
		frappe.log_error(title="SIRAJ: the corrected world pack was not imported")
		print("Run `bench --site <site> siraj-research install-world-pack` to import the corrected world pack.")
		return
	for (doctype, name), (row, old) in before.items():
		new = _province_at(row)
		if new == old:
			continue
		province = frappe.db.get_value("Governorate", {"pcode": new}) if new else None
		frappe.db.set_value(doctype, name, "governorate", province, update_modified=False)
		frappe.get_doc(doctype, name).add_comment(
			"Info", f"Province corrected from {old} to {province or 'none'}: the map data had a wrong code."
		)


def _records_with_province():
	for doctype in SCOPED_DOCTYPES:
		meta = frappe.get_meta(doctype)
		if not all(meta.has_field(field) for field in ("governorate", "latitude", "longitude")):
			continue
		filters = {"governorate": ["is", "set"], "latitude": ["!=", 0]}
		if meta.has_field("district"):
			filters["district"] = ["is", "not set"]  # the pack has no districts, so someone chose this one
		fields = ["name", "governorate", "latitude", "longitude"]
		for row in frappe.get_all(doctype, filters=filters, fields=fields, limit_page_length=0):
			yield doctype, row


def _province_at(row):
	try:
		point = float(row.latitude), float(row.longitude)
	except (TypeError, ValueError):
		return None
	unit = (_world_fallback(*point, {}) or {}).get("unit")
	return unit["pcode"] if unit else None
