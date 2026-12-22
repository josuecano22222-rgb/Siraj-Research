"""Coordinate-quality reporting.

Whitelisted helpers that surface records whose coordinates are suspect so
analysts can triage them (null island, swapped lat/lon, out-of-range, records
that have no location but should, etc.). Read-only; never modifies data.
"""
from __future__ import annotations

import itertools

import frappe

from siraj_research.report_access import readable_rows
from siraj_research.utils.coordinates import map_point, parse_coordinate

# Research records with coordinates of their own. The administrative registry
# has them too, but its points come from map data.
LOCATED_DOCTYPES: tuple[str, ...] = (
	"Person",
	"Institution",
	"Place",
	"Siraj Event",
	"Military Unit",
	"Operational Deployment",
)

MAX_QUALITY_ROWS = 5000


def _query_fields_for(doctype: str) -> tuple[list[str], str]:
	meta = frappe.get_meta(doctype)
	title_field = meta.get_title_field() or "name"
	fields: list[str] = []
	for candidate in (
		title_field,
		"display_name",
		"label",
		"title",
		"latitude",
		"longitude",
		"coordinate_origin_confirmed",
		"geo_precision",
	):
		if candidate != "name" and meta.has_field(candidate) and candidate not in fields:
			fields.append(candidate)
	return fields, title_field


@frappe.whitelist(methods=["GET", "POST"])
def quality_report(doctype: str | None = None) -> dict:
	"""Return counts and a bounded sample of suspect coordinates.

	Categories:
	* missing          -- no location. Frappe stores an unset pair as 0, 0
	* null_island      -- the record confirms 0, 0, a point in the open Atlantic
	* out_of_range     -- not a number, lat outside [-90,90] or lon outside [-180,180]
	* swapped          -- abs(lat) <= 90 AND abs(lon) <= 180 BUT lon is outside
	                      typical latitude band while lat is within the band
	                      (heuristic; never auto-fixes, only flags)
	* no_precision     -- located but no geo_precision set

	Returned dicts are plain lists of {name, label, latitude, longitude, reasons};
	respects DocType and per-document Data Group read permissions via ``readable_rows``.
	A maximum of 5,000 readable rows is analyzed per DocType. ``analyzed`` reports
	that scan size, ``truncated`` reports whether another readable row exists, and
	``total`` is ``None`` when truncated rather than presenting a partial count as exact.
	"""
	if doctype:
		if doctype not in LOCATED_DOCTYPES:
			return {"totals": {}, "samples": {}}
		doctypes: tuple[str, ...] = (doctype,)
	else:
		doctypes = LOCATED_DOCTYPES

	totals: dict[str, dict] = {}
	samples: dict[str, list[dict]] = {}

	for dt in doctypes:
		does_not_exist = getattr(getattr(frappe, "exceptions", None), "DoesNotExistError", ())
		try:
			can_read = bool(frappe.has_permission(dt, "read"))
		except does_not_exist:
			continue
		if not can_read:
			continue

		fields, title_field = _query_fields_for(dt)
		# Read one extra permission-filtered row so an exact 5,000-row result can
		# be distinguished from a truncated scan without an unbounded query.
		probe = list(itertools.islice(readable_rows(dt, fields), MAX_QUALITY_ROWS + 1))
		truncated = len(probe) > MAX_QUALITY_ROWS
		visible_records = probe[:MAX_QUALITY_ROWS]
		total = len(visible_records)
		cats = {k: 0 for k in ("missing", "null_island", "out_of_range", "swapped", "no_precision")}
		bad: list[dict] = []

		for r in visible_records:
			lat = r.get("latitude")
			lon = r.get("longitude")
			label = (
				r.get(title_field)
				or r.get("display_name")
				or r.get("label")
				or r.get("title")
				or r.get("name")
			)
			reasons = []
			confirmed = bool(r.get("coordinate_origin_confirmed"))
			point = map_point(lat, lon, origin_confirmed=confirmed)
			if point is None:
				unset = map_point(lat, lon, origin_confirmed=True) or "blank" in (
					parse_coordinate(lat)[0],
					parse_coordinate(lon)[0],
				)
				reasons.append("missing" if unset else "out_of_range")
			else:
				lat_f, lon_f = point
				if point == (0, 0):
					reasons.append("null_island")
				# Heuristic swap: latitude in (±90) but value looks like a longitude
				# (|lat| > 60 AND |lon| < 60 for Iraq/Syria data is impossible since
				# lat there is ~30-38). Flag for review; never auto-fix.
				if abs(lat_f) > 55 and abs(lon_f) <= 55 and not (55 <= abs(lat_f) <= 70 and 8 <= abs(lon_f) <= 30):
					reasons.append("swapped")
				if not r.get("geo_precision"):
					reasons.append("no_precision")

			if reasons:
				for x in set(reasons):
					cats[x] += 1
				if len(bad) < 50:
					bad.append({
						"name": r["name"], "label": label,
						"latitude": lat, "longitude": lon,
						"reasons": sorted(set(reasons)),
					})

		totals[dt] = {
			"total": None if truncated else total,
			"analyzed": total,
			"truncated": truncated,
			**cats,
		}
		samples[dt] = bad

	return {"totals": totals, "samples": samples}
