# siraj_research.api.map_search — advanced map search endpoint.
#
# One query answers four questions at once: is the text a coordinate, does
# it name a region (admin boundary / hierarchy registry), does it name a
# gazetteer place, or does it match a mapped research record. Results are
# ranked deterministically and every coordinate leaves the server as an
# exact string — see utils/map_search.py for the precision contract.

from __future__ import annotations

import frappe

from siraj_research.admin_level_names import level_label
from siraj_research.report_access import readable_rows
from siraj_research.utils.coordinates import map_point, usable_pair
from siraj_research.utils.map_search import (
	HIERARCHY_CHILD_DOCTYPE,
	HIERARCHY_DOCTYPES,
	HIERARCHY_PARENT_FIELD,
	LEVEL_LABELS,
	haversine_m,
	like_patterns,
	missing_chain_levels,
	normalise_name,
	parse_coordinate_query,
	parse_levels,
	parse_types,
	point_in_bbox,
	radial_bboxes,
	radial_lat_range,
	rank_candidates,
)
from siraj_research.visualization import ENTITIES, GEO_TYPES

MAX_LIMIT = 25
MAX_CHILDREN = 1000  # of one unit; the world has about 250 countries
DEFAULT_LIMIT = 8
MIN_QUERY_CHARS = 2

# Hierarchy registry doctypes that carry label_en/label_ar + parent_pcode.
LABEL_FIELDS = ("label_en", "label_ar", "pcode", "parent_pcode", "latitude", "longitude", "country",
                "coordinate_origin_confirmed")
BBOX_FIELDS = ("bbox_min_lat", "bbox_min_lon", "bbox_max_lat", "bbox_max_lon")
BOUNDARY_FIELDS = ("name_en", "name_ar", "local_name", "pcode", "level", "parent_pcode",
                   "centroid_lat", "centroid_lon", *BBOX_FIELDS, "dataset", "country")


def _settings() -> dict:
	"""Active boundary/gazetteer datasets (search prefers them, never requires)."""
	try:
		s = frappe.get_single("Geo Settings")
		return {"boundary": s.active_boundary_dataset,
		        "gazetteer": s.active_gazetteer_dataset}
	except Exception:
		return {"boundary": None, "gazetteer": None}


def _coord_str(value):
	"""Stored coordinate → exact string. Floats use Python's shortest
	round-trip repr (the value as the database returned it); strings pass
	through untouched. Never routed through formatting that rounds."""
	if value is None or value == "":
		return None
	if isinstance(value, float):
		return str(value)
	return str(value).strip() or None

def _centroid_pair(latitude, longitude, origin_confirmed=False):
	"""Centroid as exact ``[lat, lon]`` strings, or ``[None, None]`` when no usable pair.

	Decided on the pair, never per value (utils.coordinates.usable_pair): the
	unset (0, 0) pair is absent unless its origin is confirmed, while a single
	zero such as (0, 31.5) is a real location and keeps both strings.
	"""
	if usable_pair(latitude, longitude, origin_confirmed=origin_confirmed) is None:
		return [None, None]
	return [_coord_str(latitude), _coord_str(longitude)]


def _governorate_centroid(row):
	"""Derive a centroid for a Governorate with no stored coordinates.

	Gaza Governorate (and other Natural-Earth-unmatched governorates) ship no
	geometry and no representative point, so selecting them used to fall back to
	the 0/0 unset pair (null island). The gazetteer carries real populated
	places tagged with ``admin1_pcode`` -- the governorate's own pcode -- so the
	most populous such place is a faithful, on-land anchor for the region.
	When configured, use only the active gazetteer dataset; another imported
	pack may contain a conflicting feature with the same pcode. Read through
	``_rows`` so Frappe's list query applies user and query permissions as well
	as the DocType read gate. Returns ``[lat, lon]`` strings or None.
	"""
	pcode = row.get("pcode")
	if not pcode:
		return None
	try:
		filters = {"admin1_pcode": pcode}
		active_gazetteer = _settings().get("gazetteer")
		if active_gazetteer:
			filters["dataset"] = active_gazetteer
		# Permission-aware list read (role grant plus User Permission filters). No
		# coordinate filter in the query: the first usable pair in population order
		# is chosen below, so a single-zero or confirmed-origin place is not lost.
		rows = _rows(
			"Gazetteer Place",
			("latitude", "longitude", "coordinate_origin_confirmed"),
			page_size=50,
			filters=filters,
			order_by="population desc, name asc",
		)
	except Exception:
		return None
	for g in rows or []:
		centroid = _centroid_pair(g.get("latitude"), g.get("longitude"),
		                          bool(g.get("coordinate_origin_confirmed")))
		if centroid[0] is not None:
			return centroid
	return None


def _rows(doctype, fields, page_size=20000, filters=None, or_filters=None, order_by="name asc"):
	"""One role-permitted list read of a shared reference table."""
	if not frappe.has_permission(doctype, "read"):
		return []
	fields = list(dict.fromkeys(["name", *fields]))
	return frappe.get_list(
		doctype,
		fields=fields,
		filters=filters or {},
		or_filters=or_filters,
		limit_page_length=page_size,
		order_by=order_by,
	)


def _find(doctype, fields, query, limit, labels, pcodes=(), *, filters=None, active=None, tie_break=None) -> list[dict]:
	"""The best ``limit`` rows whose label contains, or whose code equals, the query.

	Names that start with the query are read first. A registry of any size then
	gives its best matches, even where the row limit of ``_rows`` cuts a wider
	pattern short.
	"""
	ranked = []
	for pattern in like_patterns(query):
		rows = _rows(
			doctype, fields, filters=filters, order_by=f"{labels[0]} asc, name asc",
			or_filters=[[doctype, label, "like", pattern] for label in labels]
			+ [[doctype, code, "=", query] for code in pcodes],
		)
		ranked = rank_candidates(
			query, _active_first(rows, active), label_keys=labels, pcode_keys=pcodes, tie_break=tie_break
		)
		if len(ranked) >= limit:
			break
	return ranked[:limit]


def _with_ancestors(rows: list[dict], load) -> dict[str, dict]:
	"""``rows`` and all their ancestors by pcode. ``load(codes)`` reads one level."""
	found = {row["pcode"]: row for row in rows if row.get("pcode")}
	level = rows
	while wanted := {row["parent_pcode"] for row in level if row.get("parent_pcode")} - found.keys():
		level = [row for row in load(sorted(wanted)) if row["pcode"] in wanted]
		found.update((row["pcode"], row) for row in level)
	return found


def _record_rows(doctype, fields):
	"""Permission-aware iterator for research records (document checks on)."""
	return list(readable_rows(doctype, fields, page_size=20000))


def _active_first(rows: list[dict], active, key="dataset") -> list[dict]:
	"""Put rows from the active dataset first; keep the rest as fallback."""
	if not active:
		return rows
	active_rows = [r for r in rows if r.get(key) == active]
	other = [r for r in rows if r.get(key) != active]
	return active_rows + other


# ---------------------------------------------------------------------------
# Coordinate branch
# ---------------------------------------------------------------------------

def _resolve_coordinate(result: dict, use_online: bool = False) -> dict:
	"""Attach the local administrative resolution to a parsed coordinate.

	Offline-first: `_resolve_one` reads local spatial data only; the hybrid
	Nominatim fallback is opt-in via ``use_online`` (geo_resolve's own
	contract). Any resolver failure degrades to ``resolve_error`` — a
	coordinate search must never die because geospatial libs are missing.
	The internal resolver uses raw spatial queries, so enforce the same Place
	read gate as its public ``resolve_point`` API before calling it.
	"""
	if not frappe.has_permission("Place", "read"):
		frappe.throw("Not permitted to resolve coordinates.", frappe.PermissionError)
	try:
		from siraj_research.api.geo_resolve import _resolve_one, _with_fallback
		lat, lon = float(result["lat"]), float(result["lon"])
		resolved = _resolve_one(lat, lon)
		if use_online:
			resolved = _with_fallback(resolved, lat, lon)
		chain = resolved.get("admin_chain") or {}
		return {
			"admin_chain": chain,
			"missing_levels": missing_chain_levels(chain),
			"on_land": bool(resolved.get("on_land")),
			"nearest_place": resolved.get("nearest_place"),
			"provenance": list(resolved.get("provenance") or []),
			"warnings": list(resolved.get("warnings") or []),
		}
	except Exception as exc:  # degrade, never fail the search itself
		return {"resolve_error": str(exc)[:200]}


def _nearby(lat: float, lon: float, radius_m: float, types: list[str], limit: int) -> list[dict]:
	"""Record pins and gazetteer places within ``radius_m`` of a point.

	Distances are haversine metres (derived ranking values — the stored
	coordinates themselves are never rewritten). Bounding boxes prefilter
	per SQL; the exact radius test runs in Python.
	"""
	lat, lon = float(lat), float(lon)
	radius_m = max(1.0, float(radius_m))
	boxes = radial_bboxes(lat, lon, radius_m)
	min_lat, max_lat = radial_lat_range(lat, radius_m)
	out = []

	def keep(point_lat, point_lon):
		point = map_point(point_lat, point_lon)
		if point is None:
			return None
		plat, plon = point
		if not any(point_in_bbox(plat, plon, (min_lat, b0, max_lat, b1))
		           for b0, b1 in boxes):
			return None
		dist = haversine_m(lat, lon, plat, plon)
		return (dist, plat, plon) if dist <= radius_m else None

	# Records (small tables — load + filter in Python, same as the map does).
	for doctype in (types or list(GEO_TYPES)):
		if doctype not in GEO_TYPES:
			continue
		title = ENTITIES.get(doctype, "display_name")
		try:
			rows = _record_rows(doctype, (title, "latitude", "longitude"))
		except Exception:
			continue
		for row in rows:
			hit = keep(row.get("latitude"), row.get("longitude"))
			if hit is None:
				continue
			dist, _plat, _plon = hit
			out.append({
				"kind": "record", "doctype": doctype, "name": row.get("name"),
				"label": row.get(title) or row.get("name"),
				"point": [_coord_str(row.get("latitude")), _coord_str(row.get("longitude"))],
				"distance_m": round(dist, 1),
			})
	# Gazetteer places (larger — SQL range prefilter per box first).
	try:
		place_rows = []
		for b0, b1 in boxes:
			place_rows.extend(_rows(
				"Gazetteer Place",
				("name_en", "name_ar", "pcode", "feature_code", "latitude", "longitude"),
				# frappe's db_query only special-cases `between` for Date/
				# Datetime; on Float it does flt([a, b]) -> 0.0 and emits
				# broken SQL. Two-sided numeric ranges must be >= / <=.
				filters=[["latitude", ">=", min_lat], ["latitude", "<=", max_lat],
				         ["longitude", ">=", b0], ["longitude", "<=", b1]],
			))
	except Exception:
		place_rows = []
	seen = set()
	for row in place_rows:
		key = row.get("name")
		if key in seen:
			continue
		seen.add(key)
		hit = keep(row.get("latitude"), row.get("longitude"))
		if hit is None:
			continue
		dist, _plat, _plon = hit
		out.append({
			"kind": "place",
			"name_en": row.get("name_en"), "name_ar": row.get("name_ar"),
			"pcode": row.get("pcode"), "feature_code": row.get("feature_code"),
			"point": [_coord_str(row.get("latitude")), _coord_str(row.get("longitude"))],
			"distance_m": round(dist, 1),
		})
	out.sort(key=lambda r: r["distance_m"])
	return out[: max(1, int(limit))]


def _coordinate_branch(query: str, use_online: bool = False, radius=5000,
                       nearby_types=None, limit: int = DEFAULT_LIMIT):
	parsed = parse_coordinate_query(query)
	if parsed is None:
		return None, False
	if "error" in parsed:
		return parsed, True  # error dicts carry {"error", "input", "suggestion"}
	result = dict(parsed)
	result.update(_resolve_coordinate(result, use_online=use_online))
	try:
		lat, lon = float(result["lat"]), float(result["lon"])
		result["radius_m"] = float(radius)
		result["nearby"] = _nearby(lat, lon, radius, nearby_types, limit)
	except (TypeError, ValueError):
		result["nearby"] = []
	return result, True


# ---------------------------------------------------------------------------
# Regions: Admin Boundary geometry rows + the hierarchy registry
# ---------------------------------------------------------------------------

def _boundary_regions(query: str, levels: list[int], active, limit: int) -> list[dict]:
	ranked = _find(
		"Admin Boundary", BOUNDARY_FIELDS, query, limit,
		("name_en", "name_ar", "local_name"), ("pcode", "parent_pcode"),
		filters={"level": ["in", levels]} if levels else None,
		active=active, tie_break=lambda r: r["level"],
	)
	by_pcode = _with_ancestors(ranked, lambda codes: reversed(  # the active dataset wins a shared pcode
		_active_first(_rows("Admin Boundary", BOUNDARY_FIELDS, filters={"pcode": ["in", codes]}), active)
	))
	return [_region_payload(row, by_pcode) for row in ranked]


def _hierarchy_regions(query: str, levels: list[int], limit: int) -> list[dict]:
	"""Search the hierarchy registry (Country → Community) by label/pcode."""
	ranked: list[dict] = []
	for level, doctype in HIERARCHY_DOCTYPES.items():
		if levels and level not in levels:
			continue
		if doctype == "Country":
			rows = _find("Country", ("name",), query, limit, ("name",))
		else:
			rows = _find(doctype, LABEL_FIELDS, query, limit, ("label_en", "label_ar"), ("pcode",),
			             filters={"disabled": 0})
		ranked += [{**row, "_level": level, "_source": "hierarchy",
		            "name_en": row.get("label_en") or row["name"], "name_ar": row.get("label_ar")} for row in rows]
	ranked.sort(key=lambda r: (-r["_score"], r["_level"], normalise_name(r["name_en"])))
	ranked = ranked[:limit]
	for row in ranked:
		centroid = _centroid_pair(row.get("latitude"), row.get("longitude"),
		                          bool(row.get("coordinate_origin_confirmed")))
		if row["_level"] == 1 and not all(centroid):
			centroid = _governorate_centroid(row) or centroid
		row["centroid_lat"], row["centroid_lon"] = centroid
	by_pcode = _with_ancestors(ranked, lambda codes: [
		{**row, "_level": level}
		for level, doctype in HIERARCHY_CHILD_DOCTYPE.items()
		for row in _rows(doctype, LABEL_FIELDS, filters={"pcode": ["in", codes]})
	])
	return [_region_payload(row, by_pcode) for row in ranked]


def _region_payload(row: dict, by_pcode: dict) -> dict:
	chain = []
	seen = set()
	cursor = row
	while cursor is not None and len(chain) < 6:
		pcode = cursor.get("pcode")
		if pcode and pcode in seen:
			break
		if pcode:
			seen.add(pcode)
		label = cursor.get("name_en") or cursor.get("label_en") or cursor.get("name")
		label_ar = cursor.get("name_ar") or cursor.get("label_ar")
		if label or label_ar:
			chain.append({"level": cursor.get("_level", cursor.get("level")),
			              "name_en": label, "name_ar": label_ar,
			              "pcode": pcode})
		parent = cursor.get("parent_pcode")
		cursor = by_pcode.get(parent) if parent else None
	level = row.get("_level", row.get("level"))
	if row.get("country") and level != 0 and all(link["level"] != 0 for link in chain):
		# The countries have no row in the registry and not in every boundary dataset.
		chain.append({"level": 0, "name_en": row["country"], "name_ar": None, "pcode": None})
	bbox = [row.get("bbox_min_lat"), row.get("bbox_min_lon"),
	        row.get("bbox_max_lat"), row.get("bbox_max_lon")]
	bbox = [ _coord_str(v) for v in bbox ]
	payload = {
		"kind": "region",
		"level": level if isinstance(level, int) else None,
		"level_name": LEVEL_LABELS.get(level if isinstance(level, int) else -1),
		"name_en": row.get("name_en") or row.get("label_en"),
		"name_ar": row.get("name_ar") or row.get("label_ar"),
		"pcode": row.get("pcode"),
		"parent_pcode": row.get("parent_pcode"),
		"source": row.get("_source", "boundary"),
		"dataset": row.get("dataset"),
		"centroid": [ _coord_str(row.get("centroid_lat")),
		              _coord_str(row.get("centroid_lon")) ],
		"bbox": bbox if all(bbox) else None,
		"chain": chain,
		"score": row.get("_score"),
	}
	return payload


def _search_regions(query: str, levels: list[int], active, limit: int) -> list[dict]:
	boundary = _boundary_regions(query, levels, active, limit)
	boundary_pcodes = {r.get("pcode") for r in boundary if r.get("pcode")}
	hierarchy = _hierarchy_regions(query, levels, limit)
	merged = boundary + [r for r in hierarchy
	                     if not (r.get("pcode") and r.get("pcode") in boundary_pcodes)]
	merged.sort(key=lambda r: (-r.get("score", 0), r.get("level") if r.get("level") is not None else 99,
	                           normalise_name(r.get("name_en") or r.get("name_ar") or "")))
	return merged[:limit]


# ---------------------------------------------------------------------------
# Gazetteer places
# ---------------------------------------------------------------------------

def _search_places(query: str, active, limit: int) -> list[dict]:
	fields = ("name_en", "name_ar", "asciiname", "pcode", "feature_code",
	          "latitude", "longitude", "admin1_pcode", "admin2_pcode", "dataset")
	ranked = _find("Gazetteer Place", fields, query, limit, ("name_en", "name_ar", "asciiname"), ("pcode",),
	               active=active)
	out = []
	for row in ranked:
		out.append({
			"kind": "place",
			"name_en": row.get("name_en"),
			"name_ar": row.get("name_ar"),
			"pcode": row.get("pcode"),
			"feature_code": row.get("feature_code"),
			"admin1_pcode": row.get("admin1_pcode"),
			"admin2_pcode": row.get("admin2_pcode"),
			"dataset": row.get("dataset"),
			"point": [_coord_str(row.get("latitude")), _coord_str(row.get("longitude"))],
			"score": row.get("_score"),
		})
	return out


# ---------------------------------------------------------------------------
# Research records (the pins already drawn on the map)
# ---------------------------------------------------------------------------

def _search_records(query: str, types: list[str], limit: int) -> list[dict]:
	allowed = types or list(GEO_TYPES)
	out = []
	for doctype in allowed:
		if doctype not in GEO_TYPES:
			continue
		title = ENTITIES.get(doctype, "display_name")
		try:
			rows = _record_rows(doctype, (title, "latitude", "longitude", "geo_precision"))
		except Exception:
			continue
		candidates = []
		for row in rows:
			if map_point(row.get("latitude"), row.get("longitude")) is None:
				continue
			candidates.append({**row, "_label": row.get(title) or row.get("name")})
		ranked = rank_candidates(query, candidates, label_keys=("_label",), pcode_keys=())
		for row in ranked:
			out.append({
				"kind": "record",
				"doctype": doctype,
				"name": row.get("name"),
				"label": row.get("_label"),
				"point": [_coord_str(row.get("latitude")), _coord_str(row.get("longitude"))],
				"geo_precision": row.get("geo_precision"),
				"score": row.get("_score"),
			})
	out.sort(key=lambda r: (-r.get("score", 0), normalise_name(r.get("label") or "")))
	return out[:limit]


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@frappe.whitelist(methods=["GET", "POST"])
def search(query="", scope="all", levels="", types="", limit=DEFAULT_LIMIT,
           use_online=0, radius=5000):
	"""Advanced map search: coordinates, regions, places, records.

	``scope``      all | regions | places | records
	``levels``     comma-separated region levels 0..5 (regions scope)
	``types``      comma-separated DocTypes (records scope, GEO_TYPES only)
	``limit``      per-group cap, 1..25
	``use_online`` coordinate resolution: 1 = allow the external
	               reverse-geocoder fallback (hybrid); default 0 = local only
	``radius``     nearby-search radius in metres around a coordinate

	Every coordinate in the payload is an exact string; a coordinate-like
	query always yields a ``coordinate`` entry (result or error) carrying
	the local admin chain, its explicitly-missing levels and nearby pins —
	never a coerced guess.
	"""
	try:
		limit = max(1, min(int(limit), MAX_LIMIT))
	except (TypeError, ValueError):
		limit = DEFAULT_LIMIT
	scope = (scope or "all").strip().lower()
	if scope not in ("all", "regions", "places", "records"):
		scope = "all"
	levels_wanted = parse_levels(levels)
	types_wanted = parse_types(types, GEO_TYPES)

	online = str(use_online).lower() in ("1", "true", "yes")
	try:
		radius_val = max(1.0, min(float(radius), 50000.0))
	except (TypeError, ValueError):
		radius_val = 5000.0

	query = (query or "").strip()
	coordinate, saw_coordinate = (
		_coordinate_branch(query, use_online=online, radius=radius_val,
		                   nearby_types=types_wanted, limit=limit)
		if query else (None, False)
	)

	result = {
		"query": query,
		"scope": scope,
		"coordinate": coordinate,
		"regions": [],
		"places": [],
		"records": [],
		"counts": {"regions": 0, "places": 0, "records": 0},
	}
	# A coordinate query answers for itself; textual scopes still run so a
	# pasted coordinate that also matches a name (rare) stays discoverable.
	need_text = len(query) >= MIN_QUERY_CHARS and not (saw_coordinate and coordinate and "error" not in coordinate)
	if not need_text:
		if saw_coordinate and coordinate and "error" in coordinate:
			result["counts"] = {"regions": 0, "places": 0, "records": 0}
		return result

	cfg = _settings()
	if scope in ("all", "regions"):
		result["regions"] = _search_regions(query, levels_wanted, cfg["boundary"], limit)
	if scope in ("all", "places"):
		result["places"] = _search_places(query, cfg["gazetteer"], limit)
	if scope in ("all", "records"):
		result["records"] = _search_records(query, types_wanted, limit)
	result["counts"] = {
		"regions": len(result["regions"]),
		"places": len(result["places"]),
		"records": len(result["records"]),
	}
	return result


# ---------------------------------------------------------------------------
# Viewport search ("search this area")
# ---------------------------------------------------------------------------

@frappe.whitelist(methods=["GET", "POST"])
def search_bbox(min_lat, min_lon, max_lat, max_lon, types="", limit=20):
	"""Records, gazetteer places and regions inside a map viewport.

	``min_lon > max_lon`` is accepted and treated as an antimeridian
	wrapping box (the west edge is east of the east edge). The echoed
	``bbox`` keeps the caller's strings verbatim — the float copies are
	used only for validation and the SQL prefilter, never for the reply.
	"""
	raw_bbox = [str(min_lat), str(min_lon), str(max_lat), str(max_lon)]
	try:
		min_lat, min_lon = float(min_lat), float(min_lon)
		max_lat, max_lon = float(max_lat), float(max_lon)
	except (TypeError, ValueError):
		return {"error": "invalid_bbox", "bbox": None,
		        "records": [], "places": [], "regions": [],
		        "counts": {"records": 0, "places": 0, "regions": 0}}
	if not (-90 <= min_lat <= max_lat <= 90
	        and -180 <= min_lon <= 180 and -180 <= max_lon <= 180):
		return {"error": "invalid_bbox", "bbox": None,
		        "records": [], "places": [], "regions": [],
		        "counts": {"records": 0, "places": 0, "regions": 0}}
	try:
		limit = max(1, min(int(limit), MAX_LIMIT))
	except (TypeError, ValueError):
		limit = 20
	bbox = (min_lat, min_lon, max_lat, max_lon)
	boxes = [(min_lon, max_lon)] if min_lon <= max_lon else [(min_lon, 180.0), (-180.0, max_lon)]
	types_wanted = parse_types(types, GEO_TYPES)

	records = []
	for doctype in types_wanted or list(GEO_TYPES):
		if doctype not in GEO_TYPES:
			continue
		title = ENTITIES.get(doctype, "display_name")
		try:
			rows = _record_rows(doctype, (title, "latitude", "longitude", "geo_precision"))
		except Exception:
			continue
		for row in rows:
			point = map_point(row.get("latitude"), row.get("longitude"))
			if point is None or not point_in_bbox(*point, bbox):
				continue
			records.append({
				"kind": "record", "doctype": doctype, "name": row.get("name"),
				"label": row.get(title) or row.get("name"),
				"point": [_coord_str(row.get("latitude")), _coord_str(row.get("longitude"))],
				"geo_precision": row.get("geo_precision"),
			})
	records.sort(key=lambda r: (r["doctype"], normalise_name(r.get("label") or "")))

	places, seen = [], set()
	for b0, b1 in boxes:
		try:
			rows = _rows(
				"Gazetteer Place",
				("name_en", "name_ar", "pcode", "feature_code", "latitude", "longitude"),
				# See _nearby: numeric between is broken in db_query — use >= / <=.
				filters=[["latitude", ">=", min_lat], ["latitude", "<=", max_lat],
				         ["longitude", ">=", b0], ["longitude", "<=", b1]],
			)
		except Exception:
			rows = []
		for row in rows:
			if row.get("name") in seen:
				continue
			seen.add(row.get("name"))
			point = map_point(row.get("latitude"), row.get("longitude"))
			if point is None or not point_in_bbox(*point, bbox):
				continue
			places.append({
				"kind": "place",
				"name_en": row.get("name_en"), "name_ar": row.get("name_ar"),
				"pcode": row.get("pcode"), "feature_code": row.get("feature_code"),
				"point": [_coord_str(row.get("latitude")), _coord_str(row.get("longitude"))],
			})

	boundaries = {}
	for west, east in boxes:
		overlapping = [["bbox_min_lat", "<=", max_lat], ["bbox_max_lat", ">=", min_lat],
		               ["bbox_min_lon", "<=", east], ["bbox_max_lon", ">=", west]]
		without_box = [["bbox_min_lat", "=", 0], ["bbox_max_lat", "=", 0],
		               ["centroid_lat", ">=", min_lat], ["centroid_lat", "<=", max_lat],
		               ["centroid_lon", ">=", west], ["centroid_lon", "<=", east]]
		for filters in (overlapping, without_box):
			boundaries.update((row["name"], row) for row in _rows("Admin Boundary", BOUNDARY_FIELDS, filters=filters))
	regions = []
	for row in _active_first(list(boundaries.values()), _settings()["boundary"]):
		row_bbox = [_coord_str(row.get(k)) for k in BBOX_FIELDS] if any(row.get(k) for k in BBOX_FIELDS) else None
		centroid = [_coord_str(row.get("centroid_lat")), _coord_str(row.get("centroid_lon"))]
		if row_bbox is None and map_point(*centroid) is None:
			continue  # neither a box nor a point: only its zeroes lie in view
		regions.append({
			"kind": "region",
			"level": row.get("level"),
			"level_name": LEVEL_LABELS.get(row.get("level")),
			"name_en": row.get("name_en"), "name_ar": row.get("name_ar"),
			"pcode": row.get("pcode"),
			"source": "boundary", "dataset": row.get("dataset"),
			"centroid": centroid,
			"bbox": row_bbox,
			"chain": [],
		})

	return {
		"bbox": raw_bbox,
		"records": records[:limit],
		"places": places[:limit],
		"regions": regions[:limit],
		"counts": {"records": len(records), "places": len(places),
		           "regions": len(regions)},
	}


# ---------------------------------------------------------------------------
# Cascading region browser (Country → Community)
# ---------------------------------------------------------------------------

@frappe.whitelist(methods=["GET", "POST"])
def region_children(level, parent="", query="", limit=50, country=None, parent_level=None):
	"""Children of one hierarchy selection — the cascade behind the picker.

	``level`` 0 = countries (Country registry, ISO code as pcode); 1..5 =
	Governorate…Community. With a ``parent`` of ``parent_level`` (by default the
	level above), the answer is the first level at or below ``level`` where that
	parent has children: a Dutch province has municipalities but no districts.
	``level`` in the answer says which one it is. Each child carries its exact
	centroid strings and, when a boundary dataset has its pcode, the polygon bbox
	for a precise fly-to.
	"""
	try:
		level = int(level)
		parent_level = level - 1 if parent_level in (None, "") else int(parent_level)
	except (TypeError, ValueError):
		return {"error": "invalid_level", "level": None, "children": []}
	if level not in range(0, 6) or parent_level not in range(-1, 5):
		return {"error": "invalid_level", "level": None, "children": []}
	try:
		limit = max(1, min(int(limit), MAX_CHILDREN))
	except (TypeError, ValueError):
		limit = 50
	parent = (parent or "").strip()
	if level == 0:
		rows = _rows("Country", ("name", "code"))
	else:
		filters = {"disabled": 0}
		if parent:
			filters[HIERARCHY_PARENT_FIELD[parent_level + 1]] = parent
		fields = ("name", "label_en", "label_ar", "pcode", "latitude", "longitude", "coordinate_origin_confirmed")
		rows = _rows(HIERARCHY_CHILD_DOCTYPE[level], fields, filters=filters)
		while parent and not rows and level < 5:
			level += 1
			rows = _rows(HIERARCHY_CHILD_DOCTYPE[level], fields, filters=filters)

	children = [{
		"name": row["name"],
		"pcode": row.get("pcode") or row.get("code"),
		"name_en": row.get("label_en") or row["name"],
		"name_ar": row.get("label_ar"),
		"level": level,
		"centroid": _centroid_pair(row.get("latitude"), row.get("longitude"),
		                           bool(row.get("coordinate_origin_confirmed"))),
	} for row in rows]
	if query_norm := normalise_name(query):
		children = [child for child in children
		            if any(query_norm in normalise_name(child[key]) for key in ("name_en", "name_ar", "pcode"))]
	children.sort(key=lambda child: (normalise_name(child["name_en"]), normalise_name(child["name_ar"])))
	shown = children[:limit]

	# What this level is called is a per-country fact (Japan: Prefecture,
	# Algeria: Wilaya). Without the country, use the app's own word.
	level_name = level_label(country, level)[0] if level and country else LEVEL_LABELS[level]
	boxes = _boxes([child["pcode"] for child in shown if child["pcode"]]) if level else {}
	for child in shown:
		child["level_name"] = level_name
		child["bbox"] = boxes.get(child["pcode"])
		# Whether picking this child can move the map to its area. Without a
		# boundary it only has a centre, and the picker should say so.
		child["has_geometry"] = bool(child["bbox"])
		if level == 1 and not all(child["centroid"]):
			child["centroid"] = _governorate_centroid(child) or child["centroid"]
	return {"level": level, "level_name": level_name, "parent": parent,
	        "children": shown, "counts": {"children": len(children)}}


def _boxes(pcodes: list[str]) -> dict[str, list[str]]:
	"""Polygon bounds by pcode, for the units that have a boundary."""
	rows = _rows("Admin Boundary", ("pcode", *BBOX_FIELDS), filters={"pcode": ["in", pcodes]}) if pcodes else []
	return {row["pcode"]: [_coord_str(row[field]) for field in BBOX_FIELDS]
	        for row in rows if any(row[field] for field in BBOX_FIELDS)}
