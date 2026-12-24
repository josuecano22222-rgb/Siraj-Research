"""Spatial data package endpoint for client-side offline reverse geocoding.

For every active Boundary Dataset the server produces a compact, compressed
GeoJSON package of simplified polygons (+ gazetteer points) that the client
downloads once per version and stores in IndexedDB. The ETag names the active
datasets and their versions; subsequent requests get HTTP 304 until the
administrator runs a new import, at which point the client re-fetches.

Building the package reads every polygon, so the result is kept in the private
folder of the site. This endpoint is the only way to it.

Package format
--------------
``GET /api/method/siraj_research.api.geo_package.current`` returns
``application/json``:

    {
      "etag": "<dataset>:<version>.<format>",
      "dataset": "<code>",
      "version": <int>,
      "levels":  [0,1,2,3,4],        // admin levels present
      "polygons": [                  // simplified (tolerance_m) polygons
        [level, pcode, parent_pcode, name_en, name_ar,
         [ [ [lon,lat], ... ] ], // GeoJSON-style coordinates (MultiPolygon)
         "<linked doc name>"      // deterministic name if a hierarchy row exists
      ],
      "places": [                    // gazetteer points
        [lat, lon, pcode, name_en, feature_code, admin1_pcode, admin2_pcode]
      ]
    }

Coordinates are already EPSG:4326. The polygon geometries are the *simplified*
variant (see Boundary Dataset.simplification_tolerance_m) so a typical
country pack compresses to <1 MB. The client feeds this into a Web Worker
that builds an in-memory rtree over the polygon bboxes and resolves points
locally in <5 ms — no server round-trip, works when the browser is offline
from the server.

Security / privacy
------------------
- Requires Place-read permission (same as resolve_point).
- Only the ACTIVE boundary + gazetteer datasets are served; disabled or
  imported-but-not-activated datasets are never downloadable.
- Polygons are served at the configured simplification tolerance (default
  ~500 m for the client pack) — that's sufficient for click/geocode accuracy
  while keeping payload small and reducing risk of misuse.
- Cache-Control: private, no-cache (the ETag drives reuse).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import uuid
from pathlib import Path
from typing import Optional

import frappe
from werkzeug.wrappers import Response

from siraj_research.geo_hierarchy import LEVELS, _country_names, level_spec, make_code, normalize_code
from siraj_research.geo_import import geometry_ok, shapely

# Bump when the polygon row shape changes so browsers re-fetch the static
# package after an app update. Format 2 adds the Country code at row[7].
PACKAGE_FORMAT = 2


def _settings() -> dict:
    try:
        s = frappe.get_single("Geo Settings")
        return {
            "active_boundary": s.active_boundary_dataset,
            "active_gazetteer": s.active_gazetteer_dataset,
        }
    except Exception:
        return {"active_boundary": None, "active_gazetteer": None}


def _flat_coords(geom) -> list:
    """Recursively flatten a shapely geometry into GeoJSON-style coordinates.
    Returns a list for Polygon and MultiPolygon; other geometry types are
    dropped (client only needs admin polygons, which are MultiPolygons).
    """
    gtype = geom.geom_type
    if gtype == "Polygon":
        return _poly_coords(geom)
    if gtype == "MultiPolygon":
        return [_poly_coords(p) for p in geom.geoms]
    return []


def _poly_coords(poly):
    exterior = list(poly.exterior.coords)
    rings = [exterior]
    for interior in poly.interiors:
        rings.append(list(interior.coords))
    return rings


def _linked_name_maps() -> dict[str, dict[str, str]]:
	"""Map pcode/code → real DocType name for every hierarchy level.

	The offline worker can only write a Link field safely when it knows the
	linked document exists. Shipping these names with the package lets it
	fill Country/Governorate (and deeper levels) with no server round-trip.
	"""
	maps: dict[str, dict[str, str]] = {}
	for spec in LEVELS[1:]:
		field = str(spec["field"])
		maps[field] = {}
		try:
			rows = frappe.get_all(spec["doctype"], fields=["name", "code", "pcode"],
			                      limit_page_length=0)
		except Exception:
			continue
		for row in rows:
			name = str(row.get("name") or "")
			if not name:
				continue
			for value in (row.get("pcode"), row.get("code")):
				if value:
					maps[field][normalize_code(value)] = name
	return maps


def _pack_polygons(dataset: str) -> tuple[list, int]:
    version = int(frappe.db.get_value("Boundary Dataset", dataset, "index_version") or 0)
    # Prefer 'simplified' geometries (smaller); fall back to 'full'.
    rows = frappe.db.sql(
        """SELECT ab.pcode, ab.parent_pcode, ab.level, ab.name_en, ab.name_ar,
                  ab.country, ag.`precision`, ag.geom_wkb_hex, ag.point_count
           FROM `tabAdmin Boundary` ab
           LEFT JOIN (
               SELECT `parent`, `precision`, geom_wkb_hex, point_count,
                      ROW_NUMBER() OVER (PARTITION BY `parent` ORDER BY
                          CASE WHEN `precision`='simplified' THEN 0 ELSE 1 END) AS rn
               FROM `tabAdmin Boundary Geom`
           ) ag ON ag.parent = ab.name AND ag.rn = 1
           WHERE ab.dataset=%s AND ag.geom_wkb_hex IS NOT NULL""",
        (dataset,),
        as_dict=True,
    )
    out = []
    if not shapely:
        return out, version
    linked_maps = _linked_name_maps()
    countries = _country_names()
    for r in rows:
        try:
            g = shapely.wkb.loads(bytes.fromhex(r.geom_wkb_hex))
        except Exception:
            continue
        if g is None or g.is_empty:
            continue
        coords = _flat_coords(g)
        if not coords:
            continue
        # Round to 5 decimals (~1.1 m) to shrink payload further without
        # meaningfully affecting point-in-polygon accuracy.
        coords = _round_coords(coords, 5)
        level = int(r.level or 0)
        pcode = r.pcode or ""
        name_en = (r.name_en or "")[:120]
        # Only reuse a real document name; never invent one offline.
        linked_name = ""
        if level == 0:
            linked_name = countries.get(pcode.upper()) or countries.get(name_en) or ""
        else:
            field = str(level_spec(level)["field"])
            candidates = [pcode, make_code(pcode, name_en, r.parent_pcode or "", level)]
            for candidate in candidates:
                linked_name = linked_maps.get(field, {}).get(normalize_code(candidate), "")
                if linked_name:
                    break
        out.append([
            level,
            pcode,
            r.parent_pcode or "",
            name_en,
            (r.name_ar or "")[:120],
            coords,
            linked_name,
            (r.country or ""),
        ])
    return out, version


def _round_coords(obj, ndigits):
    if isinstance(obj, int | float):
        return round(obj, ndigits)
    return [_round_coords(x, ndigits) for x in obj]


def _pack_places(dataset: str | None) -> list:
    if not dataset:
        return []
    rows = frappe.db.sql(
        """SELECT latitude, longitude, coordinate_origin_confirmed, pcode, name_en,
                  feature_code, admin1_pcode, admin2_pcode
           FROM `tabGazetteer Place`
           WHERE dataset=%s AND latitude IS NOT NULL AND longitude IS NOT NULL""",
        (dataset,),
        as_dict=True,
    )
    from siraj_research.utils.coordinates import usable_pair

    out = []
    for r in rows:
        # The unset (0, 0) pair is not a place unless its origin is confirmed;
        # a single zero is still a location.
        pair = usable_pair(r.latitude, r.longitude,
                           origin_confirmed=bool(r.coordinate_origin_confirmed))
        if pair is None:
            continue
        out.append([
            round(pair[0], 5),
            round(pair[1], 5),
            r.pcode or "",
            (r.name_en or "")[:80],
            (r.feature_code or "")[:8],
            r.admin1_pcode or "",
            r.admin2_pcode or "",
        ])
    return out


def build_package(dataset: str | None, gazetteer: str | None = None) -> dict:
    """Build the client package entirely from local bench data."""
    if not dataset:
        return {"etag": _etag(None, None), "dataset": None, "version": 0, "format": PACKAGE_FORMAT,
                "levels": [], "polygons": [], "places": []}
    # Packing polygons reads stored WKB and nothing else: shapely is the whole
    # requirement. pyproj/pyogrio belong to uploads, not to the offline package.
    ok, missing = geometry_ok()
    if not ok:
        from siraj_research.geo_capabilities import install_hint

        return {"dataset": dataset, "version": 0, "format": PACKAGE_FORMAT,
                "levels": [], "polygons": [], "places": [],
                "etag": f"{dataset}:0.{PACKAGE_FORMAT}", "error": "missing_dependencies",
                "missing": missing, "install": install_hint(missing)}
    polygons, version = _pack_polygons(dataset)
    places = _pack_places(gazetteer)
    return {
        "etag": _etag(dataset, gazetteer),  # first: _read_package looks for it there
        "dataset": dataset,
        "version": int(version or 0),
        "format": PACKAGE_FORMAT,
        "levels": sorted({row[0] for row in polygons}),
        "polygons": polygons,
        "places": places,
    }


def _etag(dataset: str | None, gazetteer: str | None) -> str:
    """Name the content of a package without reading any geometry."""
    if not dataset:
        return "none:0"
    names = [dataset, gazetteer] if gazetteer else [dataset]
    versions = {row["name"]: row["index_version"] for row in frappe.get_all(
        "Boundary Dataset", filters={"name": ["in", names]}, fields=["name", "index_version"])}
    return "+".join(f"{name}:{int(versions.get(name) or 0)}" for name in names) + f".{PACKAGE_FORMAT}"


def _import_status(dataset: str | None) -> str | None:
    """``Queued`` or ``Running`` while an import replaces the polygons, else None."""
    status = frappe.db.get_value("Boundary Dataset", dataset, "import_status") if dataset else None
    return status if status in ("Queued", "Running") else None


def _package_file() -> Path:
    return Path(frappe.get_site_path("private", "siraj_geo_package.json"))


def _save_package(payload: dict) -> str:
    """Keep the package for the next request; returns it as JSON text."""
    text = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    target = _package_file()
    draft = target.with_name(f"{target.name}.{uuid.uuid4().hex}")
    draft.write_text(text, encoding="utf-8")
    draft.replace(target)
    return text


def _read_package(etag: str) -> str | None:
    """The saved package as JSON text, unless it is missing or of older data."""
    try:
        text = _package_file().read_text(encoding="utf-8")
    except OSError:
        return None
    return text if text.startswith(json.dumps({"etag": etag}, separators=(",", ":"), ensure_ascii=False)[:-1]) else None


@frappe.whitelist(methods=["GET"])
def current():
    """Return the active spatial package as JSON, or 304 if the client has it.

    Clients send their ETag as ``?version=``, because some proxies drop the
    ``If-None-Match`` header.
    """
    if not frappe.has_permission("Place", "read"):
        frappe.throw("Not permitted.", frappe.PermissionError)
    cfg = _settings()
    etag = _etag(cfg["active_boundary"], cfg["active_gazetteer"])
    known = (frappe.request.headers.get("If-None-Match") if frappe.request else "") or ""
    if etag in (known or str(frappe.form_dict.get("version") or "")):
        frappe.response["http_status_code"] = 304
        return ""
    body = _read_package(etag)
    if body is None:
        payload = build_package(cfg["active_boundary"], cfg["active_gazetteer"])
        if not payload["polygons"] or _import_status(cfg["active_boundary"]):
            return payload
        body = _save_package(payload)
    headers = {"ETag": f'"{etag}"', "Cache-Control": "private, no-cache"}
    return Response(body, mimetype="application/json", headers=headers)


def export_offline_package() -> dict:
    """Build the package now, so that no browser has to wait for it after an import."""
    cfg = _settings()
    dataset = cfg["active_boundary"]
    if not dataset:
        return {"error": "No active boundary dataset", "written": False}
    if status := _import_status(dataset):
        return {"written": False, "skipped": "import_in_progress",
                "dataset": dataset, "import_status": status,
                "message": "Import in progress; wait for Complete, then export."}
    payload = build_package(dataset, cfg["active_gazetteer"])
    if payload.get("error"):
        return {**payload, "written": False}
    if not payload["polygons"]:
        return {"written": False, "skipped": "empty_package",
                "dataset": dataset, "version": payload["version"],
                "message": "Active dataset has no polygons; the saved package was kept."}
    _save_package(payload)
    return {
        "written": True,
        "path": str(_package_file()),
        "dataset": dataset,
        "version": payload["version"],
        "polygons": len(payload["polygons"]),
        "places": len(payload["places"]),
        "etag": payload["etag"],
    }
