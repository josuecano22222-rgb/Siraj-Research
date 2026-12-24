"""Remove restricted coordinates that older releases copied into shared rows.

Until v2.13 the map resolver wrote the *queried* point into blank Governorate,
District, Municipality, Village and Community rows. Those DocTypes are readable
by every Data Group, so saving a restricted record could publish its exact
location to the other section.

A shared row is corrected only when its point is exactly the point of a
group-scoped record. It then takes the centre of its own linked polygon, or
goes back to "unset" when no polygon is linked. Every other coordinate is left alone.
A plain map click left the same kind of stamp without a record to match it to,
so rows whose point is not their polygon's centre are counted for a person to
review. Only counts are printed: the matched records are restricted.
"""

from __future__ import annotations

import frappe

from siraj_research.geo_hierarchy import LEVELS, _reference_point
from siraj_research.hooks import SCOPED_DOCTYPES

SHARED_DOCTYPES = tuple(spec["doctype"] for spec in LEVELS if spec["doctype"] != "Country")


def _located_rows(doctype: str, *extra: str) -> list[dict]:
	"""Rows with a usable point; a zero in only one half is still a location."""
	return frappe.get_all(
		doctype,
		or_filters={"latitude": ["!=", 0], "longitude": ["!=", 0]},
		fields=["name", "latitude", "longitude", *extra],
		limit_page_length=0,
	)


def _restricted_points() -> set[tuple[float, float]]:
	points = set()
	for doctype in SCOPED_DOCTYPES:
		if all(frappe.db.has_column(doctype, field) for field in ("latitude", "longitude")):
			points.update(
				(float(row.latitude or 0), float(row.longitude or 0)) for row in _located_rows(doctype)
			)
	return points


def _polygon_centres(rows: list[dict]) -> dict[str, tuple[float | None, float | None]]:
	"""Centre of every linked polygon, in one query."""
	linked = sorted({row.boundary for row in rows if row.boundary})
	if not linked:
		return {}
	return {
		row.name: _reference_point((row.centroid_lat, row.centroid_lon))
		for row in frappe.get_all(
			"Admin Boundary",
			filters={"name": ["in", linked]},
			fields=["name", "centroid_lat", "centroid_lon"],
			limit_page_length=0,
		)
	}


def execute() -> dict[str, int]:
	restricted = _restricted_points()
	corrected = {}
	to_review = 0
	for doctype in SHARED_DOCTYPES:
		if not frappe.db.has_column(doctype, "boundary"):
			continue
		rows = _located_rows(doctype, "boundary")
		centres = _polygon_centres(rows)
		for row in rows:
			point = (float(row.latitude or 0), float(row.longitude or 0))
			latitude, longitude = centres.get(row.boundary, (None, None))
			if (latitude, longitude) == point:
				continue
			if point not in restricted:
				to_review += row.boundary in centres
				continue
			values = {"latitude": latitude or 0, "longitude": longitude or 0}
			if frappe.db.has_column(doctype, "coordinate_origin_confirmed"):
				# A cleared pair must stay the unset sentinel, never a confirmed origin.
				values["coordinate_origin_confirmed"] = 0
			frappe.db.set_value(
				doctype,
				row.name,
				values,
				update_modified=False,
			)
			corrected[doctype] = corrected.get(doctype, 0) + 1
	print("SIRAJ shared geography: restricted points removed:", corrected or "none found")
	if to_review:
		print(
			f"SIRAJ shared geography: {to_review} row(s) have a point that is not the centre of their "
			"linked boundary. Check them if an older release resolved map clicks on this site."
		)
	return corrected
