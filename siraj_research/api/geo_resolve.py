"""Administrative-hierarchy and gazetteer resolution (Phase 3).

Given a lat/lon, ``resolve_point`` walks the ACTIVE Boundary Dataset and
returns country / governorate / district / municipality / community /
village / place_name along with provenance, distance, confidence and any
ambiguity flags.

Design notes
------------

* **Per-worker STRtree cache.** Building an STRtree over all Admin Boundary
  polygons at each request is too slow; we build one per worker process
  the first time it's needed, keyed by (dataset, index_version, precision).
  When an import job bumps ``index_version`` the next request transparently
  rebuilds. Cache entries are tuples ``(tree, records, by_pcode, by_parent)``.

* **Hierarchy from the finest polygon.** We query the tree at the point
  and pick the smallest (by area) polygon that contains it, then walk its
  ``parent_pcode`` chain up to country. This is more reliable than
  independent per-level point-in-polygon queries, which can disagree near
  borders.

* **Border tolerance / ambiguity.** If the point is within N metres of
  the nearest polygon boundary (computed in a local AEQD projection), or
  if two polygons at the same level both claim the point (we check with
  buffer(tolerance) to detect near-miss containment), we set
  ``ambiguous: true`` and list the candidates.

* **Sea/gap detection.** If no polygon contains the point and it is
  farther than ``sea_gap_warning_distance_km`` from the nearest polygon,
  ``on_land`` is false and the admin chain is empty.

* **Gazetteer.** For the "nearest place" component (village level), we
  query the Gazetteer Place rows and compute haversine distance + initial
  bearing; results within ``reverse_max_distance_m`` are returned sorted
  by distance. Polygon-derived admin fields always win over gazetteer
  fields (higher confidence).

* **No raw SQL.** All reads go through Frappe ORM; bulk geometry is
  fetched once per cache build with a single query.

* **Rounded-coordinate cache.** Fine-grained coordinate rounding
  (4 decimals ≈ 11 m) gives a per-process LRU cache of recent resolutions
  so the client's rapid drag events don't recompute the chain on every
  mousemove (we debounce client-side too; this is belt-and-suspenders).

* **Input validation.** Lat/lon ranges, swapped (>90 lat), null-island
  flagged with warnings in the response.
"""
from __future__ import annotations

import functools
import math
import re
import time
from collections import OrderedDict
from typing import Optional

try:  # pragma: no cover - exercised inside a bench
	import frappe
except Exception:  # pragma: no cover - pure-Python tests
	frappe = None  # type: ignore[assignment]

from siraj_research import geo_depth
from siraj_research.admin_level_names import level_label
from siraj_research.geo_import import geometry_ok, shapely  # shapely is required for resolve
from siraj_research.natural_earth_geography import on_land
from siraj_research.utils.coordinates import usable_pair

# One worker process serves every site of a bench, so each key names its site.
_CACHE: dict[tuple, dict] = {}
_COORD_CACHE: OrderedDict[tuple, dict] = OrderedDict()
_COORD_CACHE_MAX = 1024
_GOVERNORATE_BOXES_TTL_S = 300
#: How long resolve_batch asks the geocoder before it goes on with local answers.
_BATCH_ONLINE_S = 20


def _site() -> str:
	return getattr(getattr(frappe, "local", None), "site", None) or ""


def _remember(cache: dict, key: tuple, value: dict) -> dict:
	"""Store ``value`` and drop older versions; the version is the last part of a key."""
	for old in [other for other in cache if other[:-1] == key[:-1]]:
		del cache[old]
	cache[key] = value
	return value


def _data_state() -> tuple:
	"""What a resolved point depends on. An import or a changed setting changes it."""
	versions = frappe.get_all(
		"Boundary Dataset", fields=["name", "index_version", "import_status"], order_by="name", as_list=True
	)
	return _site(), tuple(_settings().values()), tuple(map(tuple, versions))


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_LEVELS = [  # (level, DocType field on returned record, label)
	(0, "country",     "Country"),
	(1, "governorate", "Governorate"),
	(2, "district",    "District"),
	(3, "municipality","Municipality"),
	(4, "village",     "Village"),
	(5, "community",   "Community"),
]


def _settings() -> dict:
	try:
		s = frappe.get_single("Geo Settings")
		return {
			"active_dataset": s.active_boundary_dataset,
			"gazetteer_dataset": s.active_gazetteer_dataset,
			"border_tolerance_m": float(s.border_tolerance_m or 50),
			"reverse_max_m": float(s.reverse_max_distance_m or 5000),
			"ambiguity_m": float(s.reverse_ambiguity_threshold_m or 250),
			"country_code": (s.default_country_code or "IQ").strip().upper(),
			"sea_gap_m": float(s.sea_gap_warning_distance_km or 5) * 1000.0,
		}
	except Exception:
		return {
			"active_dataset": None,
			"gazetteer_dataset": None,
			"border_tolerance_m": 50,
			"reverse_max_m": 5000,
			"ambiguity_m": 250,
			"country_code": "IQ",
			"sea_gap_m": 5000,
		}


# ---------------------------------------------------------------------------
# STRtree cache build
# ---------------------------------------------------------------------------

def _load_trees(dataset: str) -> dict:
	"""Build STRtree(s) for `dataset` if not already cached at current version."""
	version = frappe.db.get_value("Boundary Dataset", dataset, "index_version") or 0
	cache_key = ("trees", _site(), dataset, version)
	if cache_key in _CACHE:
		return _CACHE[cache_key]
	if not shapely:
		frappe.throw("shapely is required for geo_resolve (install with ./env/bin/pip install shapely)")
	from shapely.strtree import STRtree

	# Fetch every Admin Boundary in the dataset with its full geometry.
	# We read the WKB hex child rows directly to avoid one query per feature.
	rows = frappe.db.sql(
		"""SELECT ab.name, ab.pcode, ab.level, ab.name_en, ab.name_ar, ab.country,
		          ab.parent_pcode, ab.centroid_lat, ab.centroid_lon,
		          ag.`precision`, ag.geom_wkb_hex
		   FROM `tabAdmin Boundary` ab
		   LEFT JOIN `tabAdmin Boundary Geom` ag ON ag.parent = ab.name AND ag.`precision`='full'
		   WHERE ab.dataset = %s""",
		(dataset,),
		as_dict=True,
	)
	records = []
	geoms = []
	geom_for = {}
	by_pcode: dict[str, dict] = {}
	# The approved reference corrects the level and parent a boundary was imported with, and
	# marks reorganised countries whose polygons cannot establish the current unit (see
	# siraj_research/reference_alignment.py). Historical rows never enter the containment tree.
	from siraj_research.reference_alignment import HISTORICAL_GEOMETRY, align

	references = _governorate_references()
	alignment: dict[str, int] = {}
	historical: list[str] = []
	for r in rows:
		if not r.geom_wkb_hex:
			continue
		try:
			g = shapely.wkb.loads(bytes.fromhex(r.geom_wkb_hex))
		except Exception:
			continue
		if g is None or g.is_empty:
			continue
		rec = {
			"name": r.name,
			"pcode": r.pcode,
			"level": int(r.level or 0),
			"name_en": r.name_en,
			"name_ar": r.name_ar,
			"country": r.country,
			"parent_pcode": r.parent_pcode,
			"centroid": usable_pair(r.centroid_lat, r.centroid_lon),
		}
		rec, outcome = align(rec, references.get(str(r.pcode or "")))
		alignment[outcome] = alignment.get(outcome, 0) + 1
		if outcome == HISTORICAL_GEOMETRY:
			historical.append(r.pcode)
			continue
		records.append(rec)
		geoms.append(g)
		geom_for[id(rec)] = g
		if r.pcode:
			by_pcode[r.pcode] = rec
	tree = STRtree(geoms) if geoms else None
	# Per-level record index for nearest-place lookups and gazetteer query.
	per_level: dict[int, list[dict]] = {}
	for rec in records:
		per_level.setdefault(rec["level"], []).append(rec)
	return _remember(_CACHE, cache_key, {
		"tree": tree,
		"alignment": alignment,
		"historical": historical,
		"records": records,
		"geom_for": geom_for,
		"by_pcode": by_pcode,
		"per_level": per_level,
		"geoms": geoms,
		"version": version,
	})


def _haversine_m(lat1, lon1, lat2, lon2):
	R = 6371000.0
	p1, p2 = math.radians(lat1), math.radians(lat2)
	dp = math.radians(lat2 - lat1)
	dl = math.radians(lon2 - lon1)
	a = math.sin(dp/2)**2 + math.cos(p1) * math.cos(p2) * math.sin(dl/2)**2
	c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
	return R * c


def _initial_bearing_deg(lat1, lon1, lat2, lon2):
	p1, p2 = math.radians(lat1), math.radians(lat2)
	dl = math.radians(lon2 - lon1)
	y = math.sin(dl) * math.cos(p2)
	x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
	return (math.degrees(math.atan2(y, x)) + 360) % 360


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------

def _nearest_gazetteer(lat, lon, dataset, max_m, feature_codes=None):
	"""Return the nearest Gazetteer Place within max_m, or None.

	Uses a coarse bbox pre-filter in SQL and an exact haversine in Python.
	"""
	if not dataset:
		return None
	dlat = max_m / 111320.0
	dlon = max_m / (111320.0 * max(0.1, math.cos(math.radians(lat))))
	rows = frappe.db.sql(
		"""SELECT name, name_en, name_ar, feature_code, pcode, latitude, longitude,
		          admin1_pcode, admin2_pcode, source_id
		   FROM `tabGazetteer Place`
		   WHERE dataset=%s AND latitude BETWEEN %s AND %s
		         AND longitude BETWEEN %s AND %s""",
		(dataset, lat - dlat, lat + dlat, lon - dlon, lon + dlon),
		as_dict=True,
	)
	best = None
	best_d = max_m
	for r in rows:
		if feature_codes and r.feature_code not in feature_codes:
			continue
		d = _haversine_m(lat, lon, r.latitude, r.longitude)
		if d <= best_d:
			best_d = d
			best = dict(r)
			best["distance_m"] = round(d, 1)
			best["bearing_deg"] = round(_initial_bearing_deg(lat, lon, r.latitude, r.longitude), 1)
	return best


_HIER_PARENT_FIELD = {"Municipality": "district",
                      "Village": "municipality",
                      "Community": "village"}


def _pick_nearest_record(rows, lat, lon, max_m, parent_hint=None):
    """Pick the nearest coordinate-bearing row within max_m.

    Rows whose ``parent_ref`` equals ``parent_hint`` (the chain's entry at
    the level above) win over nearer rows from elsewhere — a village that
    belongs to the point's own municipality beats one across the border.
    Returns the row with ``distance_m``/``bearing_deg`` attached, or None.
    """
    best = None
    best_key = None
    for r in rows or ():
        try:
            rlat, rlon = float(r.get("latitude")), float(r.get("longitude"))
        except (TypeError, ValueError):
            continue
        d = _haversine_m(lat, lon, rlat, rlon)
        if d > max_m:
            continue
        match = (1 if parent_hint
                 and str(r.get("parent_ref") or "") == str(parent_hint) else 0)
        key = (match, -d)
        if best_key is None or key > best_key:
            best_key = key
            best = (r, d)
    if best is None:
        return None
    r, d = best
    return {**dict(r), "distance_m": round(d, 1),
            "bearing_deg": round(_initial_bearing_deg(
                lat, lon, float(r["latitude"]), float(r["longitude"])), 1)}


def _nearest_hierarchy_record(lat, lon, doctype, max_m, parent_hint=None):
    """Nearest row of ``doctype`` (Municipality/Village/Community) with coordinates."""
    parent_field = _HIER_PARENT_FIELD.get(doctype)
    if frappe is None or parent_field is None or not max_m:
        return None
    dlat = max_m / 111320.0
    dlon = max_m / (111320.0 * max(0.1, math.cos(math.radians(lat))))
    rows = frappe.db.sql(
        f"SELECT name, label_en AS name_en, label_ar AS name_ar, "
        f"pcode, latitude, longitude, "
        f"{parent_field} AS parent_ref FROM `tab{doctype}` "
        "WHERE latitude BETWEEN %s AND %s AND longitude BETWEEN %s AND %s",
        (lat - dlat, lat + dlat, lon - dlon, lon + dlon), as_dict=True)
    return _pick_nearest_record(rows, lat, lon, max_m, parent_hint)


def _fill_chain_gaps(lat, lon, chain, result, cfg):
    """Complete municipality/village/community for coverage holes.

    Extracts like OSM-IL-PS ship no polygon at levels 3-5 everywhere
    (Gaza neighborhoods are points, not boundaries). For any chain level
    still missing after containment, fill from the strongest available
    evidence, always labelled with source + confidence + distance:

    * municipality → nearest Municipality record (parent-preferring);
    * village → the gazetteer's nearest place, else nearest Village record;
    * community → the resolved village's single child (real parent-child
      data), else nearest Community record.

    Returns the provenance tags to append to the result.
    """
    provenance = []
    max_m = cfg["reverse_max_m"]

    if "municipality" not in chain:
        rec = _nearest_hierarchy_record(
            lat, lon, "Municipality", max_m,
            (chain.get("district") or {}).get("pcode"))
        if rec:
            chain["municipality"] = {
                "pcode": rec.get("pcode") or rec.get("name"),
                "name_en": rec.get("name_en"), "name_ar": rec.get("name_ar"),
                "source": "nearest_record", "confidence": "low",
                "distance_m": rec.get("distance_m"),
            }
            provenance.append("record_fallback")

    if "village" not in chain:
        place = result.get("nearest_place")
        if place and place.get("name_en"):
            chain["village"] = {
                "pcode": place.get("pcode") or place.get("source_id"),
                "name_en": place.get("name_en"), "name_ar": place.get("name_ar"),
                "source": "gazetteer_nearest", "confidence": "low",
                "distance_m": place.get("distance_m"),
            }
            provenance.append("gazetteer_nearest")
        else:
            rec = _nearest_hierarchy_record(
                lat, lon, "Village", max_m,
                (chain.get("municipality") or {}).get("pcode"))
            if rec:
                chain["village"] = {
                    "pcode": rec.get("pcode") or rec.get("name"),
                    "name_en": rec.get("name_en"), "name_ar": rec.get("name_ar"),
                    "source": "nearest_record", "confidence": "low",
                    "distance_m": rec.get("distance_m"),
                }
                provenance.append("record_fallback")

    if "community" not in chain:
        filled = False
        village_pcode = (chain.get("village") or {}).get("pcode")
        if village_pcode and frappe is not None:
            try:
                vname = (frappe.db.exists("Village", village_pcode)
                         or frappe.db.get_value("Village", {"pcode": village_pcode},
                                                "name"))
                children = (frappe.get_all(
                    "Community", filters={"village": vname},
                    fields=["name", "label_en", "label_ar", "pcode"], limit=2)
                    if vname else [])
            except Exception:
                # A lookup failure must degrade to the next fallback, not
                # kill resolution for the whole point.
                children = []
            if len(children) == 1:
                child = children[0]
                chain["community"] = {
                    "pcode": child.get("pcode") or child.get("name"),
                    "name_en": child.get("label_en"),
                    "name_ar": child.get("label_ar"),
                    "source": "hierarchy_child", "confidence": "medium",
                }
                provenance.append("hierarchy_child")
                filled = True
        if not filled:
            rec = _nearest_hierarchy_record(
                lat, lon, "Community", max_m,
                (chain.get("village") or {}).get("pcode"))
            if rec:
                chain["community"] = {
                    "pcode": rec.get("pcode") or rec.get("name"),
                    "name_en": rec.get("name_en"), "name_ar": rec.get("name_ar"),
                    "source": "nearest_record", "confidence": "low",
                    "distance_m": rec.get("distance_m"),
                }
                provenance.append("record_fallback")
                filled = True
        if not filled and chain.get("village"):
            # Settlement fallback: no neighborhood-level row exists anywhere
            # nearby, but the field asks for Community/Settlement — the
            # resolved settlement itself is the honest answer, labelled
            # low-confidence with its own source so nobody mistakes it for
            # surveyed neighborhood data. pcode stays None so the derived
            # code never collides with the Village row.
            village = chain["village"]
            chain["community"] = {
                "pcode": None,
                "name_en": village.get("name_en"),
                "name_ar": village.get("name_ar"),
                "source": "settlement_fallback", "confidence": "low",
            }
            provenance.append("settlement_fallback")
    return provenance


def _validate(lat, lon):
	if not isinstance(lat, int | float) or not isinstance(lon, int | float):
		return None, "latitude and longitude must be numbers"
	if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
		return None, "coordinates out of range (lat −90..90, lon −180..180)"
	warnings = []
	if lat == 0 and lon == 0:
		warnings.append("zero_pair")
	# Swapped heuristic: if the user passed something that's actually a
	# longitude into latitude we can't tell from values alone, but very
	# large |lat|>90 is already caught by the range check.
	return (lat, lon), warnings


def build_admin_chain(best_by_level: dict, by_pcode: dict,
                      country_code: str | None = None) -> dict:
	"""Assemble the ``admin_chain`` from containment results.

	``best_by_level`` maps each level to the smallest containing polygon
	(level 0 = country). The chain is built from those polygons directly —
	one entry per level — because many sources (OSM exports in particular)
	ship no ``parent_pcode`` links at all, and a broken parent chain must
	not silently drop levels that we *know* contain the point.

	Levels whose polygon did not contain the point are then filled by
	walking ``parent_pcode`` upwards from the finest containing polygon,
	and finally the finest record's ``country`` link is used as a country
	fallback for datasets without level-0 polygons (populated-place
	layers). Keys are the lowercase chain fields expected by
	:func:`siraj_research.geo_hierarchy.normalise_chain`.

	When ``country_code`` is provided, the returned chain is filtered to
	only include levels configured for that country (via
	``country_admin_config.get_country_levels``). Levels that are present
	in the boundary data but not configured for the country are omitted —
	they are not errors, they simply don't apply to that country's
	administrative structure.
	"""
	from siraj_research.country_admin_config import get_country_levels

	# Determine which chain keys are configured for the country. We filter
	# by the level field name (the key in DEFAULT_LEVELS), not by the
	# boundary_level integer, because different countries map different
	# boundary levels to different field names.
	if country_code:
		configured_level_ids = {l["id"] for l in get_country_levels(country_code)}
	else:
		# No country filter: include all levels (legacy behaviour).
		configured_level_ids = None

	chain: dict = {}
	for lvl, key, _label in DEFAULT_LEVELS:
		if configured_level_ids is not None and key not in configured_level_ids:
			continue
		rec = best_by_level.get(lvl)
		if rec is not None:
			chain[key] = {"pcode": rec["pcode"], "name_en": rec["name_en"],
			              "name_ar": rec["name_ar"]}
	finest_level = max(best_by_level.keys()) if best_by_level else None
	if finest_level is not None:
		cur = best_by_level[finest_level]
		seen: set = set()
		while cur is not None and id(cur) not in seen:
			seen.add(id(cur))
			key = next((k for lvl, k, _l in DEFAULT_LEVELS if lvl == cur["level"]), None)
			if key and key not in chain:
				if configured_level_ids is not None and key not in configured_level_ids:
					# Level not configured for this country — skip but
					# continue walking up the parent chain.
					cur = by_pcode.get(cur["parent_pcode"]) if cur.get("parent_pcode") else None
					continue
				chain[key] = {"pcode": cur["pcode"], "name_en": cur["name_en"],
				              "name_ar": cur["name_ar"]}
			cur = by_pcode.get(cur["parent_pcode"]) if cur.get("parent_pcode") else None
	# Country fallback from the finest record's `country` link (Populated
	# Place datasets often don't ship level-0 polygons).
	if "country" not in chain and finest_level is not None:
		country = best_by_level[finest_level].get("country")
		if country:
			chain["country"] = {"pcode": None, "name_en": country, "name_ar": None}
	return chain


def _iso_prefix(pcode):
	"""ISO2 country code from a governorate pcode prefix (``PS-GZA`` -> ``PS``)."""
	text = str(pcode or "").strip().upper()
	if not text:
		return None
	match = re.match(r"^([A-Z]{2})[-:_.\s]", text)
	if match:
		return match.group(1)
	if len(text) >= 2 and text[:2].isalpha():
		return text[:2]
	return None


def _parse_bbox(text):
	"""Parse a ``W,S,E,N`` bbox string into a shapely box, or None."""
	if not text:
		return None
	try:
		parts = [float(x) for x in str(text).split(",")]
	except (TypeError, ValueError):
		return None
	if len(parts) != 4:
		return None
	w, s, e, n = parts
	if w == 0 and s == 0 and e == 0 and n == 0:
		return None
	if not (-180 <= w <= 180 and -180 <= e <= 180 and -90 <= s <= 90 and -90 <= n <= 90):
		return None
	if w > e or s > n:
		return None
	return shapely.geometry.box(w, s, e, n)


def _governorate_bbox_tree():
	"""STRtree of Governorate bbox rectangles, rebuilt every few minutes.

	The Governorate registry ships a ``bbox`` for every matched governorate
	(the core-data fixture). When the active boundary dataset has no polygon
	for an area, these rectangles are the coarsest on-land signal that still
	pins country + governorate -- far better than reporting the point as sea.
	"""
	key = ("governorate_bbox", _site(), int(time.monotonic() / _GOVERNORATE_BOXES_TTL_S))
	if key in _CACHE:
		return _CACHE[key]
	if frappe is None or not shapely:
		return None
	try:
		rows = frappe.db.sql(
			"SELECT name, pcode, label_en, label_ar, country, bbox "
			"FROM tabGovernorate "
			"WHERE bbox IS NOT NULL AND bbox <> '' AND bbox <> '0,0,0,0'",
			as_dict=True,
		)
	except Exception:
		return None
	recs = []
	geoms = []
	for r in rows:
		g = _parse_bbox(r.get("bbox"))
		if g is None:
			continue
		recs.append({
			"name": r.get("name"), "pcode": r.get("pcode"),
			"name_en": r.get("label_en"), "name_ar": r.get("label_ar"),
			"country": r.get("country"),
		})
		geoms.append(g)
	tree = shapely.strtree.STRtree(geoms) if geoms else None
	return _remember(_CACHE, key, {"tree": tree, "records": recs, "geoms": geoms})


def _governorate_bbox_hit(pt):
	"""Smallest Governorate bbox containing ``pt``, or None."""
	entry = _governorate_bbox_tree()
	if not entry or entry["tree"] is None:
		return None
	# ``tree.query`` returns indices into the geoms list built with the tree.
	hit_idx = entry["tree"].query(pt) if entry["tree"] else []
	best = None
	best_area = None
	for i in hit_idx:
		g = entry["geoms"][i]
		if g is None or not g.contains(pt):
			continue
		area = float(g.area or 0)
		if best_area is None or area < best_area:
			best_area = area
			best = entry["records"][i]
	return best


def _chain_from_governorate(gov):
	"""Build a {country, governorate} chain from a Governorate registry row."""
	chain = {}
	country_code = _iso_prefix(gov.get("pcode"))
	country_name = gov.get("country")
	if country_code:
		chain["country"] = {"pcode": country_code, "name_en": country_name,
							"name_ar": None}
	elif country_name:
		chain["country"] = {"pcode": None, "name_en": country_name, "name_ar": None}
	chain["governorate"] = {
		"pcode": gov.get("pcode"),
		"name_en": gov.get("name_en") or gov.get("pcode"),
		"name_ar": gov.get("name_ar"),
	}
	return chain or None


def _chain_from_gazetteer(place):
	"""Build a {country, governorate} chain from a gazetteer place's pcodes."""
	admin1 = place.get("admin1_pcode")
	if not admin1:
		return None
	# Look up the Governorate name for a well-labelled chain (one query).
	name_en = name_ar = None
	try:
		gov = frappe.db.get_value(
			"Governorate", {"pcode": admin1},
			["label_en", "label_ar"], as_dict=True)
		if gov:
			name_en = gov.get("label_en")
			name_ar = gov.get("label_ar")
	except Exception:
		pass
	chain = {}
	country_code = _iso_prefix(admin1)
	country_name = place.get("country")
	if country_code:
		chain["country"] = {"pcode": country_code, "name_en": country_name,
							"name_ar": None}
	elif country_name:
		chain["country"] = {"pcode": None, "name_en": country_name, "name_ar": None}
	chain["governorate"] = {
		"pcode": admin1,
		"name_en": name_en or admin1,
		"name_ar": name_ar,
	}
	return chain or None


def _coverage_hole_chain(lat, lon, cfg):
	"""Populate country + governorate for a coverage hole (no boundary polygon).

	Returns ``(chain, nearest_place, provenance)`` or ``(None, None, [])``.
	Tries the nearest gazetteer place first (a reliable on-land signal that
	carries ``admin1_pcode``), then the Governorate bbox registry.
	"""
	# 1. Gazetteer nearest -- precise for points near a known settlement.
	place = _nearest_gazetteer(lat, lon, cfg["gazetteer_dataset"],
							   cfg["reverse_max_m"])
	if place:
		chain = _chain_from_gazetteer(place)
		if chain:
			return chain, place, ["gazetteer_chain"]
	# 2. Governorate bbox -- coarse but covers the whole matched registry.
	pt = shapely.geometry.Point(lon, lat)
	gov = _governorate_bbox_hit(pt)
	if gov:
		chain = _chain_from_governorate(gov)
		if chain:
			return chain, None, ["governorate_bbox"]
	return None, None, []


def _apply_country_fallback(result: dict, lat: float, lon: float) -> bool:
	"""Fill ``admin_chain["country"]`` from bundled Natural Earth geometry.

	Called on every path that ends with no country of its own: no active
	dataset, an empty one, and a point no imported polygon contains. Without
	this, a site that has never imported a boundary dataset resolved *nothing*
	and still reported success, so the country and governorate fields stayed
	blank with no error anywhere. 1:110m is coarse, so the entry carries
	``confidence: low`` and the caller records ``country_from_natural_earth``.
	"""
	chain = result.setdefault("admin_chain", {})
	if chain.get("country"):
		return False
	try:
		from siraj_research.geo_country_fallback import chain_entry
	except Exception:  # pragma: no cover - bundled pack missing/corrupt
		return False
	entry = chain_entry(lat, lon)
	if not entry:
		return False
	chain["country"] = entry
	provenance = result.setdefault("provenance", [])
	if entry["source"] not in provenance:
		provenance.append(entry["source"])
	warnings = result.setdefault("warnings", [])
	if "country_from_natural_earth" not in warnings:
		warnings.append("country_from_natural_earth")
	return True


def _data_free_chain(result: dict, lat: float, lon: float, cfg: dict) -> None:
	"""Best chain available without any imported boundary dataset.

	Two sources need no dataset: the gazetteer (nearest place carries an
	``admin1_pcode``) and the Governorate bbox registry. Both were unreachable
	before because ``_resolve_one`` returned as soon as it saw no active
	dataset — the exact configuration a fresh site starts with.
	"""
	try:
		hole_chain, hole_place, hole_prov = _coverage_hole_chain(lat, lon, cfg)
	except Exception:  # pragma: no cover - shapely absent or registry unreadable
		hole_chain, hole_place, hole_prov = None, None, []
	if hole_chain:
		result["admin_chain"] = hole_chain
		result["on_land"] = True
		if hole_place:
			result["nearest_place"] = hole_place
			result["provenance"].append("gazetteer_nearest")
		for tag in hole_prov:
			if tag not in result["provenance"]:
				result["provenance"].append(tag)
		for tag in _fill_chain_gaps(lat, lon, result["admin_chain"], result, cfg):
			if tag not in result["provenance"]:
				result["provenance"].append(tag)
	if _apply_country_fallback(result, lat, lon):
		# A country polygon contains the point, so it is land even when no
		# imported boundary does.
		result["on_land"] = True


# ---------------------------------------------------------------------------
# World-pack fallback
# ---------------------------------------------------------------------------
#: Dataset the world pack imports into. It is a *fallback* layer: the active
#: dataset answers first, and this one is consulted only for a point that no
#: active polygon contains.
WORLD_DATASET = "SIRAJ-OFFLINE-WORLD"
_WORLD_CACHE: dict = {}
#: Largest distance to the nearest country, in degrees: about 83 km on land
#: (Hargeisa is 52 km from Ethiopia) and 5 km at sea.
_LAND_GAP_DEG, _COAST_DEG = 0.75, 0.05


def _world_dataset(cfg: dict) -> str | None:
    """The world dataset name when it exists, is complete and is not active."""
    name = WORLD_DATASET
    try:
        if not frappe.db.exists("Boundary Dataset", name):
            return None
        row = frappe.db.get_value(
            "Boundary Dataset", name, ["import_status", "index_version"], as_dict=True) or {}
    except Exception:  # pragma: no cover - defensive
        return None
    if row.get("import_status") != "Complete":
        return None
    if name == cfg.get("active_dataset"):
        return None  # it *is* the active layer; normal resolution covers it
    return name


def _world_version(dataset: str) -> int:
    return int(frappe.db.get_value("Boundary Dataset", dataset, "index_version") or 0)


def _world_countries(dataset: str) -> dict:
    """STRtree over the world pack's 239 country polygons (small: ~1.8 MB)."""
    key = ("world", _site(), dataset, _world_version(dataset))
    if key in _WORLD_CACHE:
        return _WORLD_CACHE[key]
    from shapely.strtree import STRtree

    rows = frappe.db.sql(
        """SELECT ab.pcode, ab.name_en, ab.name_ar, ag.geom_wkb_hex
           FROM `tabAdmin Boundary` ab
           LEFT JOIN `tabAdmin Boundary Geom` ag
                  ON ag.parent = ab.name AND ag.`precision`='full'
           WHERE ab.dataset = %s AND ab.level = 0""",
        (dataset,), as_dict=True,
    )
    records, geoms = [], []
    for row in rows:
        if not row.geom_wkb_hex:
            continue
        try:
            geom = shapely.wkb.loads(bytes.fromhex(row.geom_wkb_hex))
        except Exception:
            continue
        if geom is None or geom.is_empty:
            continue
        records.append({"pcode": row.pcode, "level": 0, "name_en": row.name_en,
                        "name_ar": row.name_ar})
        geoms.append(geom)
    cache = {"tree": STRtree(geoms) if geoms else None, "records": records,
             "geoms": geoms}
    return _remember(_WORLD_CACHE, key, cache)


def _world_units(dataset: str, country: str) -> dict:
    """First-level polygons of *one* country.

    Loading all 4 476 world units into one tree would cost hundreds of
    megabytes on a small bench; a country's units cost kilobytes, and the
    country is already known from containment.
    """
    key = ("units", _site(), dataset, country, _world_version(dataset))
    if key in _WORLD_CACHE:
        return _WORLD_CACHE[key]
    from shapely.strtree import STRtree

    if len(_WORLD_CACHE) > 400:  # bounded: a long session may cross many countries
        for stale in [k for k in _WORLD_CACHE if k[0] == "units"]:
            _WORLD_CACHE.pop(stale, None)
    rows = frappe.db.sql(
        """SELECT ab.pcode, ab.name_en, ab.name_ar, ag.geom_wkb_hex
           FROM `tabAdmin Boundary` ab
           LEFT JOIN `tabAdmin Boundary Geom` ag
                  ON ag.parent = ab.name AND ag.`precision`='full'
           WHERE ab.dataset = %s AND ab.level = 1 AND ab.parent_pcode = %s""",
        (dataset, country), as_dict=True,
    )
    from siraj_research.reference_alignment import HISTORICAL_GEOMETRY, align

    references = _governorate_references()
    records, geoms = [], []
    for row in rows:
        if not row.geom_wkb_hex:
            continue
        try:
            geom = shapely.wkb.loads(bytes.fromhex(row.geom_wkb_hex))
        except Exception:
            continue
        if geom is None or geom.is_empty:
            continue
        # Only a unit the approved reference still places at level 1 may answer as a first-level
        # unit. A province the reference moved to level 2 (or a reorganised country's polygon) is
        # left out, so the answer stops at the country instead of naming an outdated unit.
        stored = {"pcode": row.pcode, "level": 1, "parent_pcode": country, "country": country}
        aligned, outcome = align(stored, references.get(str(row.pcode or "")))
        if outcome == HISTORICAL_GEOMETRY or int(aligned.get("level") or 0) != 1:
            continue
        records.append({"pcode": row.pcode, "level": 1, "name_en": row.name_en,
                        "name_ar": row.name_ar})
        geoms.append(geom)
    cache = {"tree": STRtree(geoms) if geoms else None, "records": records,
             "geoms": geoms}
    return _remember(_WORLD_CACHE, key, cache)


def _governorate_references() -> dict:
    """``{code: {admin_level, parent_pcode}}`` from the approved reference, per site and version."""
    key = ("refs", _site(), _governorate_version())
    if key in _WORLD_CACHE:
        return _WORLD_CACHE[key]
    rows = frappe.db.sql(
        "SELECT code, admin_level, parent_pcode FROM `tabGovernorate`", as_dict=True)
    refs = {str(r.code): {"admin_level": r.admin_level, "parent_pcode": r.parent_pcode}
            for r in rows if r.code}
    return _remember(_WORLD_CACHE, key, refs)


def _governorate_version() -> str:
    """A cheap change marker: row count plus the latest modification time."""
    rows = frappe.db.sql("SELECT COUNT(*), MAX(modified) FROM `tabGovernorate`") or [(0, "")]
    row = rows[0]
    return f"{row[0]}:{row[1]}"


def _world_fallback(lat, lon, cfg) -> dict | None:
    """Country (and first-level unit) from the world pack, or None.

    Used only when no active-dataset polygon contains the point, so the detail
    layer always wins: a Ramallah click returns ``PS-RBH`` from the detail pack
    even though the world pack also claims ``PS-WBK`` there.
    """
    dataset = _world_dataset(cfg)
    if not dataset or not shapely:
        return None
    countries = _world_countries(dataset)
    if not countries["tree"]:
        return None
    try:
        pt = shapely.geometry.Point(lon, lat)
        containing = [(countries["records"][i], countries["geoms"][i])
                      for i in countries["tree"].query(pt)
                      if countries["geoms"][i].contains(pt)]
    except Exception:  # pragma: no cover - defensive
        return None
    if not containing:
        # Natural Earth's `-99` polygons (Somaliland, Northern Cyprus, the
        # sovereign base areas, Guantanamo) carry no ISO code and stay out of
        # the pack, so those clicks land in a country-sized hole. Report the
        # *nearest* country instead of nothing, flagged as approximate. At sea
        # only a few kilometres count, because coastlines are simplified: a
        # ship is not in a country.
        limit = _LAND_GAP_DEG if on_land(lon, lat) else _COAST_DEG
        nearest = None
        for rec, geom in zip(countries["records"], countries["geoms"], strict=True):
            distance = geom.distance(pt)
            if nearest is None or distance < nearest[0]:
                nearest = (distance, rec, geom)
        if nearest is None or nearest[0] > limit:
            return None
        rec, geom = nearest[1], nearest[2]
        chain = {"country": {"pcode": rec["pcode"], "name_en": rec["name_en"],
                             "name_ar": rec["name_ar"]}}
        return {"dataset": dataset, "chain": chain, "unit": None,
                "approximate": True,
                "country_distance_m": round(nearest[0] * 111320.0, 1)}
    country, country_geom = min(containing, key=lambda pair: pair[1].area)
    chain = {"country": {"pcode": country["pcode"], "name_en": country["name_en"],
                         "name_ar": country["name_ar"]}}
    unit = None
    units = _world_units(dataset, country["pcode"])
    if units["tree"]:
        try:
            unit_matches = [(units["records"][i], units["geoms"][i])
                            for i in units["tree"].query(pt)
                            if units["geoms"][i].contains(pt)]
            if unit_matches:
                unit, _ = min(unit_matches, key=lambda pair: pair[1].area)
                chain["governorate"] = {"pcode": unit["pcode"],
                                        "name_en": unit["name_en"],
                                        "name_ar": unit["name_ar"]}
        except Exception:  # pragma: no cover - defensive
            unit = None
    return {"dataset": dataset, "chain": chain, "unit": unit,
            "approximate": bool(country_geom.distance(pt) > 0),
            "country_distance_m": round(country_geom.distance(pt) * 111320.0, 1)}


def _detected_entries(chain: dict, dataset: str | None) -> list[dict]:
    """What was *identified* without a registered hierarchy record behind it.

    Option C of the hierarchy design: the world layer answers a global click,
    but it will not invent ``Governorate`` documents for 4 476 foreign units.
    So the detection is reported as data — country, unit, code, level, source
    and the fact that it is a detection — and the form decides what to show.
    """
    entries = []
    country_code = (chain.get("country") or {}).get("pcode")
    for level, key, _label in DEFAULT_LEVELS:
        node = chain.get(key)
        if not node:
            continue
        # The app's taxonomy is Palestinian; a detected Tokyo is a Prefecture.
        # Registered configuration wins, then the reference vocabulary, then a
        # neutral name — never a wrong institutional one.
        detected_label, label_source = level_label(country_code, level)
        entries.append({
            "level": level,
            "level_label": detected_label,
            "label_source": label_source,
            "code": node.get("pcode"),
            "name_en": node.get("name_en"),
            "name_ar": node.get("name_ar"),
            "dataset": dataset,
            "status": "detected",
        })
    return entries


def _resolve_one(lat, lon, country_code=None):
	"""Resolve a point, then state how deep the answer actually goes.

	The depth block is the difference between "we identified a governorate" and
	"the country has four levels, two of them have boundaries, and the click
	stopped at the first". It is computed in one place so every caller — the
	form, the batch sweep, the tests — reports the same frontier.
	"""
	result = _resolve_one_body(lat, lon, country_code)
	_attach_depth(result)
	return result


def _attach_depth(result):
	chain = result.get("admin_chain") or {}
	country = chain.get("country") or {}
	code = country.get("pcode")
	if not code:
		result.setdefault("depth", {})
		return result
	# Containment is proof; the labelled fallbacks are not, and the difference
	# is exactly what the depth block exists to report.
	proven = [level for level, key, _label in DEFAULT_LEVELS
	          if chain.get(key) and chain[key].get("source") not in
	          {"nearest_record", "gazetteer_nearest", "settlement_fallback"}]
	approximate = [level for level, key, _label in DEFAULT_LEVELS
	               if chain.get(key) and chain[key].get("source") in
	               {"nearest_record", "gazetteer_nearest", "settlement_fallback"}]
	reached = max(proven) if proven else 0
	try:
		levels = geo_depth.geometry_levels_for(code)
	except Exception:  # pragma: no cover - never let a label break a click
		levels = []
	row = geo_depth.depth_row(code, levels, reached=reached)
	result["depth"] = {
		"configured": row["configured"],
		"declared": row["declared"],
		"declared_labels": row["declared_labels"],
		"catalogued": row["catalogued"],
		"geometry_levels": row["geometry_levels"],
		"proof_depth": row["proof_depth"],
		"reached": reached,
		"approximate": approximate,
		"frontier": row["frontier"],
		"beyond_frontier_total": row["beyond_frontier_total"],
	}
	return result


def _world_answer(result: dict, lat, lon, cfg: dict) -> bool:
	"""Answer from the world pack, if the site has imported it.

	It serves the points that no active polygon contains, and every point on a site
	without an active dataset. A click in Tokyo returns JP + JP-13 offline.
	"""
	try:
		world = _world_fallback(lat, lon, cfg)
	except Exception:
		# A fallback layer must never turn a resolvable click into a 500.
		frappe.log_error(message=frappe.get_traceback(), title="siraj world pack fallback")
		result["warnings"].append("world_pack_error")
		return False
	if not world:
		return False
	result["admin_chain"] = world["chain"]
	result["on_land"] = not world.get("approximate")
	result["provenance"] = ["polygon_containment", "world_pack"]
	result["fallback_dataset"] = world["dataset"]
	result["detected"] = _detected_entries(result["admin_chain"], world["dataset"])
	result["warnings"].append("world_pack_fallback")
	if world.get("approximate"):
		result["warnings"].append("nearest_country")
		result["country_distance_m"] = world["country_distance_m"]
	for tag in _fill_chain_gaps(lat, lon, result["admin_chain"], result, cfg):
		if tag not in result["provenance"]:
			result["provenance"].append(tag)
	return True


def _resolve_one_body(lat, lon, country_code=None):
	(point, warnings) = _validate(lat, lon)
	cfg = _settings()
	result = {
		"lat": lat, "lon": lon,
		"warnings": list(warnings),
		"on_land": False,
		"admin_chain": {},
		"ambiguous": False,
		"candidates": [],
		"nearest_place": None,
		"dataset": cfg["active_dataset"],
		"provenance": [],
		# Detections that have no registered hierarchy record behind them
		# (Option C). Empty for answers the detail dataset fully covers.
		"detected": [],
	}
	if point is None:
		result["error"] = warnings if isinstance(warnings, str) else None
		return result
	lat, lon = point
	if not cfg["active_dataset"]:
		result["warnings"].append("no_active_dataset")
		if not _world_answer(result, lat, lon, cfg):
			_data_free_chain(result, lat, lon, cfg)
		return result
	ok, missing = geometry_ok()
	if not ok:
		# Polygon containment needs shapely and nothing else. Without it the
		# configured bounding boxes and the bundled country layer still answer
		# -- degrading to them is the difference between "country + governorate
		# via bbox" and "country only, with an error".
		from siraj_research.geo_capabilities import install_hint

		result["warnings"].append("missing_geometry_lib")
		result["error"] = ("polygon resolution needs shapely (" + install_hint(missing)
		                   + "); answered from bounding boxes instead")
		_data_free_chain(result, lat, lon, cfg)
		return result
	cache = _load_trees(cfg["active_dataset"])
	tree = cache["tree"]
	if tree is None:
		result["warnings"].append("empty_dataset")
		if not _world_answer(result, lat, lon, cfg):
			_data_free_chain(result, lat, lon, cfg)
		return result
	pt = shapely.geometry.Point(lon, lat)  # x=lon, y=lat

	# Find all polygons whose envelopes intersect the buffered point; then
	# keep those that actually contain the point (exact containment).
	tol_deg = cfg["border_tolerance_m"] / 111320.0
	query_geom = pt.buffer(tol_deg) if tol_deg > 0 else pt
	hits = [cache["records"][i] for i in tree.query(query_geom)] if tree else []
	containing = []
	for rec in hits:
		g = cache["geom_for"].get(id(rec))
		if g is None:
			continue
		if g.contains(pt):
			containing.append(rec)
		elif tol_deg > 0 and g.distance(pt) * 111320.0 <= cfg["border_tolerance_m"]:
			# Close but not containing — treat as ambiguous candidate.
			result["candidates"].append({
				"level": rec["level"], "pcode": rec["pcode"],
				"name_en": rec["name_en"], "distance_m": round(g.distance(pt)*111320,1),
			})

	if not containing:
		# The detail layer keeps precedence wherever it has a polygon.
		if _world_answer(result, lat, lon, cfg):
			return result
		# Compute gap distance to any polygon (useful diagnostic either way).
		nearest_geom = None
		nearest_d = float("inf")
		for g in cache["geoms"]:
			d = g.distance(pt) * 111320.0
			if d < nearest_d:
				nearest_d = d
				nearest_geom = g
		result["nearest_boundary_m"] = round(nearest_d, 1) if nearest_geom else None
		# Coverage-hole fallback: the active boundary dataset has no polygon
		# here, but the point may still sit inside a known Governorate bbox or
		# near a gazetteer place. Populate country + governorate from those so
		# the chain is not empty and the point is not falsely reported as sea.
		hole_chain, hole_place, hole_prov = _coverage_hole_chain(lat, lon, cfg)
		if hole_chain:
			result["admin_chain"] = hole_chain
			result["on_land"] = True
			if hole_place:
				result["nearest_place"] = hole_place
				result["provenance"].append("gazetteer_nearest")
			result["provenance"].extend(hole_prov)
			result["warnings"].append("coverage_hole_fallback")
			# Cover the same lower levels the on-land path would (municipality
			# / village / community) from the nearest records + gazetteer.
			for tag in _fill_chain_gaps(lat, lon, result["admin_chain"],
			                          result, cfg):
				if tag not in result["provenance"]:
					result["provenance"].append(tag)
			if nearest_d > cfg["sea_gap_m"]:
				result["warnings"].append("far_from_boundary_polygon")
			return result
		# True sea / no data: no polygon, no governorate bbox, no gazetteer.
		# The bundled country geometry is the last honest word on "is this on
		# land, and in which country" without any imported dataset.
		result["on_land"] = _apply_country_fallback(result, lat, lon)
		if nearest_d > cfg["sea_gap_m"]:
			result["warnings"].append("over_water_or_no_data")
		else:
			result["warnings"].append("near_boundary")
		return result
	result["on_land"] = True

	# At each level pick the smallest-area containing polygon as primary.
	best_by_level: dict[int, dict] = {}
	best_area_by_level: dict[int, float] = {}
	for rec in containing:
		lvl = rec["level"]
		g = cache["geom_for"].get(id(rec))
		area = g.area if g is not None else float("inf")
		if lvl not in best_by_level or area < best_area_by_level[lvl]:
			best_by_level[lvl] = rec
			best_area_by_level[lvl] = area

	# Areas claimed by two sources (East Jerusalem: PS-JEM from geoBoundaries
	# overlaps IL-JM from OSM) must not be reduced to a boolean: the caller
	# gets the primary -- the smallest containing polygon, so the finer claim
	# wins -- and every rival containing polygon at the same level, marked
	# `contains: true`. Silently dropping the rival would hide a real dispute.
	for rec in containing:
		lvl = rec["level"]
		if lvl < 1 or best_by_level.get(lvl) is rec:
			continue
		result["candidates"].append({
			"level": lvl,
			"pcode": rec["pcode"],
			"name_en": rec["name_en"],
			"distance_m": 0.0,
			"contains": True,
		})
	if result["candidates"]:
		result["candidates"].sort(key=lambda c: (c.get("level") or 0, c.get("pcode") or ""))

	# Flag ambiguity if multiple polygons at the same level contain the
	# point (overlapping claims) OR if we have candidates within tolerance.
	levels_with_multiple = [lvl for lvl, rec in best_by_level.items()
	                        if sum(1 for r in containing if r["level"] == lvl) > 1]
	if levels_with_multiple or result["candidates"]:
		result["ambiguous"] = True
		result["warnings"].append("boundary_ambiguity")

	result["admin_chain"] = build_admin_chain(best_by_level, cache["by_pcode"],
		                                        country_code=country_code)
	result["provenance"].append("polygon_containment")

	# Gazetteer: nearest place within radius, treated as village/settlement.
	g = _nearest_gazetteer(lat, lon, cfg["gazetteer_dataset"], cfg["reverse_max_m"],
	                       feature_codes={"PPL", "PPLA", "PPLA2", "PPLA3", "PPLA4", "PPLC", "PPLCH"})
	if g:
		result["nearest_place"] = g
		result["provenance"].append("gazetteer_nearest")
	# Coverage-hole completion: levels the extract has no polygon for
	# (municipality/village/community anywhere OSM ships only points).
	for tag in _fill_chain_gaps(lat, lon, result["admin_chain"], result, cfg):
		if tag not in result["provenance"]:
			result["provenance"].append(tag)
	return result


@frappe.whitelist(methods=["GET", "POST"])
def sweep_points(points):
    """Resolve many ``[name, lat, lon]`` points into compact completeness rows.

    The Gaza acceptance sweep::

        bench --site frappe.com execute siraj_research.api.geo_resolve.sweep_points \\
          --kwargs "{'points': [['Jabalia', 31.55, 34.47], ...]}"

    Each row carries the six chain fields, their evidence source, the
    provenance tags and the nearest place — so coverage holes are visible
    at a glance instead of one verbose payload at a time.
    """
    if not frappe.has_permission("Place", "read"):
        frappe.throw("Not permitted to resolve coordinates.", frappe.PermissionError)
    import json as _json
    if isinstance(points, str):
        try:
            pts = _json.loads(points)
        except Exception as e:
            frappe.throw("Invalid points JSON: " + str(e), frappe.ValidationError)
    else:
        pts = points or []
    if not isinstance(pts, list | tuple):
        frappe.throw("points must be a list of [name, lat, lon] triples.", frappe.ValidationError)
    rows = []
    for item in pts[:500]:
        if not isinstance(item, list | tuple) or len(item) != 3:
            frappe.throw(
                "Each entry in points must be a [name, lat, lon] triple.",
                frappe.ValidationError,
            )
        try:
            name = str(item[0])
            lat = float(item[1])
            lon = float(item[2])
        except (TypeError, ValueError) as e:
            frappe.throw(
                "Invalid point coordinates in sweep_points: " + str(e),
                frappe.ValidationError,
            )
        if not (math.isfinite(lat) and math.isfinite(lon)):
            frappe.throw(
                "Point latitude and longitude must be finite numbers.",
                frappe.ValidationError,
            )
        result = _resolve_one(lat, lon)
        chain = result.get("admin_chain") or {}
        row = {"point": name, "lat": lat, "lon": lon,
               "on_land": result.get("on_land"),
               "provenance": result.get("provenance") or [],
               "nearest_place": (result.get("nearest_place") or {}).get("name_en")}
        for field in ("country", "governorate", "district", "municipality",
                      "village", "community"):
            entry = chain.get(field) or {}
            row[field] = entry.get("name_en")
            row[field + "_src"] = (entry.get("source")
                                   or ("polygon_containment" if entry else None))
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _merge_online(local: dict, online: dict) -> dict:
	"""Merge external reverse-geocoding results into a local resolution.

	Local polygons always win. Online values are used only to fill missing
	levels or missing P-Codes, and are labelled as medium confidence so the
	UI and ``geo_hierarchy`` can show that they are not survey-verified.
	"""
	chain = dict(local.get("admin_chain") or {})
	online_chain = dict(online.get("admin_chain") or {})
	provider = online.get("provider") or "online"
	for field, entry in online_chain.items():
		if not isinstance(entry, dict) or not entry.get("name_en"):
			continue
		if field not in chain:
			chain[field] = {**entry, "source": provider, "confidence": "medium"}
		elif not chain[field].get("pcode") and entry.get("pcode"):
			chain[field] = {**chain[field], "pcode": entry["pcode"]}
	local["admin_chain"] = chain
	if not local.get("nearest_place") and online.get("nearest_place"):
		local["nearest_place"] = {**online["nearest_place"], "source": provider,
		                          "confidence": "medium"}
	if chain and not local.get("on_land"):
		local["on_land"] = True
	provenance = list(local.get("provenance") or [])
	if "online_reverse_geocode" not in provenance:
		provenance.append("online_reverse_geocode")
	local["provenance"] = provenance
	local["online_provider"] = provider
	return local


def _with_fallback(result: dict, lat: float, lon: float) -> dict:
	"""Complete a local answer with that of the geocoder, if Geo Settings allow it."""
	from siraj_research.geo_online import lookup, should_fallback
	if result.get("error") or not should_fallback(result):
		return result
	online = lookup(lat, lon)
	if online.get("error"):
		result.setdefault("warnings", []).append("online_fallback_failed")
	elif online.get("admin_chain") or online.get("nearest_place"):
		return _merge_online(result, online)
	elif online.get("provider"):
		result["online_provider"] = online["provider"]
		result.setdefault("warnings", []).append("online_no_result")
	return result


@frappe.whitelist(methods=["GET", "POST"])
def resolve_point(latitude, longitude, use_online=0, country_code=None):
	"""Resolve a single (lat, lon) to an admin chain + nearest place.

	Used by the client coordinate picker to auto-fill fields when the
	user clicks the map or drags the pin. ``use_online=1`` additionally
	consults the configured external reverse geocoder when local data is
	incomplete; the setting itself can disable that request entirely.

	``country_code`` (optional, e.g. ``"IL"``, ``"EG"``) filters the
	returned ``admin_chain`` to only include levels configured for that
	country. When omitted, all levels are returned (legacy behaviour).
	"""
	if not frappe.has_permission("Place", "read"):
		frappe.throw("Not permitted to resolve coordinates.", frappe.PermissionError)
	try:
		lat = float(latitude)
		lon = float(longitude)
	except Exception:
		frappe.throw("latitude and longitude must be numbers")
	if str(use_online) in ("1", "true", "True"):
		# Not remembered here: geo_online keeps the answers, and a failure must
		# not outlive the outage.
		return _with_fallback(_resolve_one(lat, lon, country_code=country_code), lat, lon)
	# Rounded-coordinate LRU. The country code decides which levels are returned.
	key = (round(lat, 4), round(lon, 4), country_code, _data_state())
	if key in _COORD_CACHE:
		_COORD_CACHE.move_to_end(key)
		return _COORD_CACHE[key]
	result = _resolve_one(lat, lon, country_code=country_code)
	_COORD_CACHE[key] = result
	_COORD_CACHE.move_to_end(key)
	while len(_COORD_CACHE) > _COORD_CACHE_MAX:
		_COORD_CACHE.popitem(last=False)
	return result


@frappe.whitelist(methods=["GET", "POST"])
def resolve_area(geojson, country_code=None):
	"""Resolve a GeoJSON geometry (Polygon/MultiPolygon) to the admin chain
	at its centroid, plus list of any Admin Boundaries that intersect the
	area at each level. Used by bulk-entry / radius drawing.

	``country_code`` (optional) filters the returned ``admin_chain`` to
	only include levels configured for that country.
	"""
	if not frappe.has_permission("Place", "read"):
		frappe.throw("Not permitted to resolve coordinates.", frappe.PermissionError)
	if not shapely:
		frappe.throw("shapely required")
	import json as _json
	try:
		g = shapely.geometry.shape(_json.loads(geojson))
	except Exception as e:
		frappe.throw("Invalid GeoJSON: " + str(e))
	c = g.representative_point()
	centroid = _resolve_one(c.y, c.x, country_code=country_code)
	# Bbox check for intersecting boundaries.
	cfg = _settings()
	intersecting = []
	if cfg["active_dataset"]:
		cache = _load_trees(cfg["active_dataset"])
		if cache["tree"] is not None:
			for rec in cache["records"]:
				geom = cache["geom_for"].get(id(rec))
				if geom is not None and geom.intersects(g):
					intersecting.append({"level": rec["level"], "pcode": rec["pcode"],
					                     "name_en": rec["name_en"]})
	centroid["area_intersecting"] = intersecting
	return centroid


@frappe.whitelist(methods=["GET", "POST"])
def resolve_batch(points, use_online=0, country_code=None):
	"""Resolve an array of [lat, lon] pairs (used by batch import wizard).

	``country_code`` (optional) filters each resolution's ``admin_chain``
	to only include levels configured for that country. ``use_online=1`` asks
	the geocoder for the first points only: public services allow about one
	request per second, and a web request must end.
	"""
	if not frappe.has_permission("Place", "read"):
		frappe.throw("Not permitted.", frappe.PermissionError)
	import json as _json
	pts = _json.loads(points) if isinstance(points, str) else points
	use_online = str(use_online) in ("1", "true", "True")
	online_until = time.monotonic() + _BATCH_ONLINE_S
	out = []
	for p in pts[:500]:
		try:
			lat, lon = float(p[0]), float(p[1])
			result = _resolve_one(lat, lon, country_code=country_code)
			if use_online and time.monotonic() < online_until:
				result = _with_fallback(result, lat, lon)
			elif use_online:
				result.setdefault("warnings", []).append("online_fallback_skipped")
			out.append(result)
		except Exception as e:
			out.append({"error": str(e)})
	return out


@frappe.whitelist(methods=["POST"])
def invalidate_cache():
	"""Clear the caches of the worker that answers this request.

	Imports do not need it: every key contains the version of the data."""
	if not frappe.has_permission("Boundary Dataset", "write"):
		frappe.throw("Administrator only.", frappe.PermissionError)
	_CACHE.clear()
	_WORLD_CACHE.clear()
	_COORD_CACHE.clear()
	return {"cleared": True}
