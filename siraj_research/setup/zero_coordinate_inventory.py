"""Read-only inventory of coordinate sentinels across Siraj doctypes.

Run with ``bench execute siraj_research.setup.zero_coordinate_inventory.run``.
Performs SELECT statements only. Output contains counts and record names for
zero-pair rows, never coordinate values for non-zero rows.

Classification of a (latitude, longitude) pair:
- ``null``: NULL in the column (not produced by Frappe Float columns, reported if found)
- ``zero_pair``: both exactly 0; the sentinel ``map_point`` treats as unset
- ``one_zero``: exactly one is 0 (a real equator or meridian value)
- ``out_of_range``: |lat| > 90 or |lon| > 180
- ``valid_nonzero``: anything else

Zero-pair rows are split by whether the record is a Governorate, Country or
District (reference-tier records whose coordinate is not required by the
map code) or a location-bearing record (Place, Person, Institution, etc.).
"""

import frappe

DOCTYPES_WITH_GEO = None  # discovered at run time


def _geo_doctypes():
	"""Every non-table, non-single DocType whose metadata carries both coordinate fields.

	Metadata only: no engine-specific catalogue query, so the database-rule tests stay green.
	"""
	names = frappe.get_all(
		"DocType", filters={"istable": 0, "issingle": 0}, pluck="name", limit_page_length=0
	)
	found = []
	for name in names:
		meta = frappe.get_meta(name)
		if meta.has_field("latitude") and meta.has_field("longitude") and frappe.db.table_exists(name):
			found.append(name)
	return sorted(found)


from siraj_research.utils.coordinate_sentinel import classify_record as _classify_record
from siraj_research.utils.coordinate_sentinel import pair_kind as _pair_kind


def _classify(lat, lon):
	return _pair_kind(lat, lon)


def run(limit_examples: int = 5):
	report = {"doctypes": {}, "totals": {}}
	totals = {}
	for doctype in _geo_doctypes():
		table = "tab" + doctype
		rows = frappe.db.sql(f"SELECT name, latitude, longitude FROM `{table}`", as_dict=True)
		counts = {}
		examples = []
		by_prefix = {}
		nonzero = []
		for row in rows:
			cls = _classify(row.latitude, row.longitude)
			counts[cls] = counts.get(cls, 0) + 1
			if cls == "zero_pair":
				prefix = row.name.split("-")[0]
				by_prefix[prefix] = by_prefix.get(prefix, 0) + 1
				if len(examples) < limit_examples:
					examples.append(row.name)
			elif cls == "valid_nonzero":
				nonzero.append(row.name)
		if rows:
			report["doctypes"][doctype] = {
				"rows": len(rows),
				**counts,
				"zero_pair_examples": examples,
				"zero_pair_by_prefix": dict(sorted(by_prefix.items())),
				"valid_nonzero_names": nonzero,
			}
			for k, v in counts.items():
				totals[k] = totals.get(k, 0) + v
	report["totals"] = totals
	return report


def classify_record(doctype, name, admin_level, latitude, longitude):
	"""Category for one record. ``name`` is not used by the rule; kept for call-site clarity."""
	return _classify_record(doctype, admin_level, latitude, longitude)


def records():
	"""Per-record rows: doctype, name, admin_level, category. Coordinate values are never returned."""
	out = []
	for doctype in _geo_doctypes():
		has_level = frappe.get_meta(doctype).has_field("admin_level")
		fields = ["name", "latitude", "longitude"] + (["admin_level"] if has_level else [])
		for row in frappe.get_all(doctype, fields=fields, limit_page_length=0):
			out.append(
				(
					doctype,
					row.name,
					row.get("admin_level") if has_level else "",
					classify_record(doctype, row.name, row.get("admin_level"), row.latitude, row.longitude),
				)
			)
	return out


def write_records_csv(path: str):
	"""Write the per-record classification (no coordinate values) to ``path``."""
	import csv

	rows = records()
	with open(path, "w", newline="", encoding="utf-8") as handle:
		writer = csv.writer(handle, lineterminator="\n")
		writer.writerow(["doctype", "name", "admin_level", "category"])
		writer.writerows(rows)
	counts = {}
	for row in rows:
		counts[row[3]] = counts.get(row[3], 0) + 1
	return {"rows": len(rows), "categories": counts}
