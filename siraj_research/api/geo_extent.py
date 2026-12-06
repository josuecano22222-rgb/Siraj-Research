# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Administrative selection → map extent (the reverse of a map click).

A click on the map resolves a point into an administrative chain. This module
answers the opposite question: given a selected country / governorate /
district, *where is it and how far in should the map be?*

Everything is answered from rows the site already has — ``Admin Boundary``
bbox columns (written by every importer), then the record's own ``bbox``
text, then the configured country bounds. No geometry library, no network, no
PostGIS: the extent is a rectangle and the zoom is derived from it, so the
answer costs one indexed read and a few arithmetic operations.

The client uses it to focus the map when the user *picks* an administrative
unit, which is why the payload carries everything the map needs
(``bbox``, ``center``, ``zoom``) plus provenance the UI can display.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

try:  # pragma: no cover - exercised inside a bench
    import frappe
except Exception:  # pragma: no cover - pure tests
    frappe = None

#: Assumed viewport when the caller does not supply one. The form map is
#: roughly this size on a laptop; the browser refines it with ``fitBounds``.
DEFAULT_WIDTH = 880
DEFAULT_HEIGHT = 560
#: Fraction of the viewport left as breathing room around the polygon.
DEFAULT_PADDING = 0.12
MIN_ZOOM = 3
MAX_ZOOM = 15
TILE_SIZE = 256

#: DocTypes whose ``code``/``pcode`` is an administrative P-code.
ADMIN_DOCTYPES = ("Governorate", "District", "Province", "Locality", "Place", "Country")


def parse_bbox(value) -> tuple[float, float, float, float] | None:
    """Parse ``"w,s,e,n"`` (any separator, any order of magnitude) → tuple.

    Accepts the several shapes a bbox reaches us in: the ``"w,s,e,n"`` string
    written by the importer, a JSON/JSON-ish list, or a 4-tuple already.
    Returns ``None`` for anything that is not a usable, non-degenerate box.
    """
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip().strip("[]()")
        if not text:
            return None
        parts = [part for part in text.replace(";", ",").replace(" ", ",").split(",") if part]
    elif isinstance(value, (list, tuple)):
        parts = list(value)
    else:
        return None
    if len(parts) != 4:
        return None
    try:
        numbers = [float(part) for part in parts]
    except (TypeError, ValueError):
        return None
    west, south, east, north = numbers
    if west > east:  # tolerate reversed input instead of silently inverting the box
        west, east = east, west
    if south > north:
        south, north = north, south
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        return None
    return (west, south, east, north)


def bbox_from_row(row) -> tuple[float, float, float, float] | None:
    """Read a bbox from an ``Admin Boundary``-style row (columns first, text last)."""
    get = row.get if isinstance(row, dict) else lambda key, default=None: getattr(row, key, default)
    min_lon, min_lat = get("bbox_min_lon"), get("bbox_min_lat")
    max_lon, max_lat = get("bbox_max_lon"), get("bbox_max_lat")
    if None not in (min_lon, min_lat, max_lon, max_lat):
        try:
            candidate = (float(min_lon), float(min_lat), float(max_lon), float(max_lat))
        except (TypeError, ValueError):
            candidate = None
        parsed = parse_bbox(candidate) if candidate else None
        if parsed:
            return parsed
    return parse_bbox(get("bbox"))


def _mercator_y(latitude: float) -> float:
    """Web-Mercator y for a latitude, in radians of the unit sphere."""
    clamped = max(-85.05112878, min(85.05112878, latitude))
    return math.log(math.tan(math.pi / 4 + math.radians(clamped) / 2))


def zoom_for_bbox(bbox, *, width: float = DEFAULT_WIDTH, height: float = DEFAULT_HEIGHT,
                  padding: float = DEFAULT_PADDING,
                  min_zoom: int = MIN_ZOOM, max_zoom: int = MAX_ZOOM) -> int:
    """Integer zoom at which ``bbox`` fits the viewport.

    Uses the Web-Mercator pixel geometry Leaflet uses, so the number matches
    what ``map.fitBounds`` would pick — but is available *before* the map
    exists (server-sent, cacheable, testable). Longitude and latitude are
    evaluated separately and the tighter of the two wins; a degenerate box
    (a city-sized unit) lands on ``max_zoom``.
    """
    west, south, east, north = bbox
    padding = max(0.0, min(0.45, float(padding)))
    usable_w = max(1.0, width * (1.0 - padding))
    usable_h = max(1.0, height * (1.0 - padding))
    lon_fraction = max(abs(east - west) / 360.0, 1e-9)
    y_fraction = max((_mercator_y(north) - _mercator_y(south)) / (2 * math.pi), 1e-9)
    zoom_lon = math.log2(usable_w / (TILE_SIZE * lon_fraction))
    zoom_lat = math.log2(usable_h / (TILE_SIZE * y_fraction))
    return int(max(min_zoom, min(max_zoom, math.floor(min(zoom_lon, zoom_lat)))))


def span_km(bbox) -> dict:
    """Approximate width/height of the box in kilometres (for display only)."""
    west, south, east, north = bbox
    mid_lat = (south + north) / 2.0
    km_per_deg_lat = 111.32
    km_per_deg_lon = 111.32 * math.cos(math.radians(mid_lat))
    return {
        "width_km": round(abs(east - west) * km_per_deg_lon, 1),
        "height_km": round(abs(north - south) * km_per_deg_lat, 1),
    }


def _country_display(pcode: str | None, level: int | None,
                    name_en: str | None) -> tuple[str | None, str | None]:
    """``(iso2, english_label)`` for the country an extent belongs to.

    ``country`` is a **Link** to the ``Country`` DocType, so its value is
    whatever the site's Country records are named — Frappe ships
    "Palestinian Territory, Occupied" while the map chain says "Palestine".
    Printing the link value as a place name next to that chain is confusing,
    so the payload carries both: ``country`` (link) and ``country_name``
    (display). Neither is invented: the label comes from the shipped
    reference countries, and for a country extent from its own name.
    """
    code = None
    if pcode:
        head = str(pcode).split("-")[0].strip().upper()
        if 2 <= len(head) <= 3 and head.isalpha():
            code = head
    if level == 0 and not name_en:
        return code, None
    label = None
    if level == 0:
        label = (name_en or "").strip() or None
    if code and not label:
        try:
            from siraj_research.geo_hierarchy import _reference_country_name

            label = _reference_country_name(code)
        except Exception:  # pragma: no cover - reference data missing
            label = None
    return code, label


def extent_payload(bbox, *, pcode: str | None = None, name_en: str | None = None,
                   name_ar: str | None = None, level: int | None = None,
                   source: str | None = None, country: str | None = None,
                   width: float = DEFAULT_WIDTH, height: float = DEFAULT_HEIGHT,
                   padding: float = DEFAULT_PADDING) -> dict:
    """Build the client-facing extent payload for a bbox.

    Pure: no database, no frappe. ``found`` is always True here; callers that
    could not find anything return ``{"found": False, ...}`` themselves.
    """
    west, south, east, north = bbox
    country_code, country_name = _country_display(pcode, level, name_en)
    return {
        "found": True,
        "pcode": pcode,
        "name_en": name_en,
        "name_ar": name_ar,
        "level": level,
        # `country` is the Link value; `country_name` is for display.
        "country": country,
        "country_code": country_code,
        "country_name": country_name,
        "bbox": [west, south, east, north],
        "center": [(south + north) / 2.0, (west + east) / 2.0],  # Leaflet [lat, lon]
        "zoom": zoom_for_bbox(bbox, width=width, height=height, padding=padding),
        "source": source or "bbox",
        "span": span_km(bbox),
    }


def not_found(reason: str, **extra) -> dict:
    payload = {"found": False, "reason": reason, "bbox": None, "center": None, "zoom": None}
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# Site resolution
# ---------------------------------------------------------------------------
#: A sub-national unit whose stored box is this wide is usually trailed by
#: outlying islands: Tokyo Metropolis reaches 1 000 km into the Pacific for the
#: Ogasawara group, Alaska's box crosses the antimeridian, and fitting either
#: zooms out to an ocean. Above this width the main part decides the fit.
OUTLIER_SPAN_DEGREES = 3.0
#: ...but only when the main part's box is a small share of the whole one. A
#: mainland-shaped unit (Queensland, New South Wales) keeps its full extent.
OUTLIER_BOX_SHARE = 0.5


def _box_area(bbox) -> float:
    west, south, east, north = bbox
    return max(east - west, 0.0) * max(north - south, 0.0)


def _largest_part_bounds(row: dict) -> list[float] | None:
    """Bounds of the largest polygon of a row's stored full-precision geometry."""
    if frappe is None:
        return None
    name = row.get("name")
    if not name:
        return None
    try:
        hex_text = frappe.db.get_value("Admin Boundary Geom",
                                       {"parent": name, "precision": "full"},
                                       "geom_wkb_hex")
    except Exception:  # pragma: no cover - defensive
        return None
    if not hex_text:
        return None
    try:
        from shapely import wkb

        geom = wkb.loads(bytes.fromhex(str(hex_text)))
    except Exception:  # pragma: no cover - defensive
        return None
    parts = list(getattr(geom, "geoms", [geom]))
    if len(parts) < 2:
        return None
    biggest = max(parts, key=lambda part: part.area)
    return list(biggest.bounds)


def fit_bounds(row: dict, bbox, level) -> tuple[list[float], str, list[float] | None]:
    """Decide which rectangle the map should fit, and say which rule won.

    Returns ``(bbox, fit, bbox_all)``: ``fit`` is ``"stored"`` when the row's own
    box is used, ``"largest_part"`` when outlying parts were dropped, and
    ``bbox_all`` carries the untrimmed box (``None`` when nothing was trimmed)
    so nothing is hidden from a caller that wants the whole territory.
    """
    stored = list(bbox)
    if level is None or int(level) < 1:
        return stored, "stored", None  # a country's full extent is its extent
    if max(stored[2] - stored[0], stored[3] - stored[1]) <= OUTLIER_SPAN_DEGREES:
        return stored, "stored", None
    core = _largest_part_bounds(row)
    if core is None:
        return stored, "stored", None
    if _box_area(core) >= OUTLIER_BOX_SHARE * _box_area(stored):
        return stored, "stored", None
    return core, "largest_part", stored


def _pick_dataset() -> str | None:
    """Active boundary dataset, when one is configured and complete."""
    try:
        settings = frappe.get_single("Geo Settings")
        dataset = settings.active_boundary_dataset
    except Exception:  # pragma: no cover - defensive
        return None
    if not dataset:
        return None
    status = frappe.db.get_value("Boundary Dataset", dataset, "import_status")
    return dataset if status in (None, "Complete") else None


def _admin_boundary_row(pcode: str, dataset: str | None = None) -> dict | None:
    """Best ``Admin Boundary`` row for a P-code: shallowest level first.

    A P-code can exist at several levels (``PS`` is a country, ``PS-RBH`` a
    governorate). Level 1 is the useful default for map navigation, so the
    shallowest non-zero level is preferred and the country itself is the last
    resort.
    """
    filters = {"pcode": pcode}
    if dataset:
        filters["dataset"] = dataset
    rows = frappe.get_all(
        "Admin Boundary", filters=filters,
        fields=["name", "pcode", "level", "name_en", "name_ar", "country", "dataset",
                "bbox", "bbox_min_lon", "bbox_min_lat", "bbox_max_lon", "bbox_max_lat"],
        order_by="level desc", limit=20)
    if not rows:
        if dataset:
            return _admin_boundary_row(pcode, None)  # any dataset beats nothing
        return None
    for row in sorted(rows, key=lambda item: (item.get("level") in (0, None), item.get("level") or 0)):
        if bbox_from_row(row):
            return row
    return None


def _governorate_row(value: str) -> dict | None:
    """Find a ``Governorate`` by P-code, code or document name.

    Link fields store document names ("PS-RBH - Ramallah"), while callers
    hold P-codes, so the P-code is tried first and the name last. The row's
    ``bbox`` is written by the governorate geo fill and is the fallback of
    record for a unit the active dataset has no polygon for.
    """
    fields = ["name", "code", "pcode", "label_en", "label_ar", "country", "bbox",
              "latitude", "longitude"]
    for field in ("pcode", "code", "name"):
        try:
            rows = frappe.get_all("Governorate", filters={field: value}, fields=fields, limit=1)
        except Exception:  # pragma: no cover - defensive
            rows = None
        if rows:
            return rows[0]
    return None


#: Bundled Natural Earth country polygons, used only to bound a country when
#: no imported polygon covers it. 110m is exactly right here: a country-level
#: extent does not need street precision.
_COUNTRY_FILE = (Path(__file__).resolve().parents[1] / "public" / "natural_earth"
                 / "110m" / "ne_110m_admin_0_countries.geojson")
_COUNTRY_BBOX_CACHE: dict[str, tuple[float, float, float, float] | None] = {}


def country_bbox(code: str, *, path: Path | None = None):
    """Bounds of a country from the bundled Natural Earth polygon.

    Pure and cached. Returns ``None`` for an unknown or unusable code — a
    missing country must never produce a fabricated box.
    """
    code = (code or "").strip().upper()
    if not code:
        return None
    if code in _COUNTRY_BBOX_CACHE:
        return _COUNTRY_BBOX_CACHE[code]
    source = Path(path) if path else _COUNTRY_FILE
    result = None
    try:
        collection = json.loads(source.read_text(encoding="utf-8"))
    except Exception:  # pragma: no cover - defensive
        collection = {}
    for feature in collection.get("features") or []:
        props = feature.get("properties") or {}
        codes = {str(props.get("ISO_A2") or "").upper(),
                 str(props.get("WB_A2") or "").upper(),
                 str(props.get("POSTAL") or "").upper()}
        if code not in codes:
            continue
        result = _geometry_bounds(feature.get("geometry") or {})
        if result:
            break
    _COUNTRY_BBOX_CACHE[code] = result
    return result


def _geometry_bounds(geometry: dict):
    """Bounding box of a GeoJSON geometry of any nesting depth."""
    xs: list[float] = []
    ys: list[float] = []

    def walk(node):
        if isinstance(node, (list, tuple)):
            if node and all(isinstance(value, (int, float)) for value in node) and len(node) >= 2:
                xs.append(float(node[0]))
                ys.append(float(node[1]))
            else:
                for child in node:
                    walk(child)

    walk(geometry.get("coordinates"))
    if not xs or not ys:
        return None
    return parse_bbox((min(xs), min(ys), max(xs), max(ys)))


def _country_extent(code: str, width: float = DEFAULT_WIDTH,
                    height: float = DEFAULT_HEIGHT) -> dict | None:
    parsed = country_bbox(code)
    if not parsed:
        return None
    return extent_payload(parsed, pcode=code, level=0, source="natural_earth",
                          width=width, height=height)


def resolve_extent(pcode: str | None = None, *, doctype: str | None = None,
                   name: str | None = None, width: float = DEFAULT_WIDTH,
                   height: float = DEFAULT_HEIGHT) -> dict:
    """Resolve a selection to an extent payload (frappe-dependent).

    Order: polygon bbox from ``Admin Boundary`` → the record's own ``bbox`` →
    configured country bounds. Each step is recorded in ``source`` so the UI
    can say whether the box is a real polygon or a configuration.
    """
    if frappe is None:  # pragma: no cover - pure tests
        raise RuntimeError("frappe is not available")

    code = pcode
    if not code and doctype and name:
        if frappe.db.exists(doctype, name):
            row = frappe.db.get_value(
                doctype, name,
                ["code", "pcode", "bbox", "label_en", "label_ar", "name_en", "name_ar",
                 "country", "latitude", "longitude"],
                as_dict=True) or {}
            code = row.get("pcode") or row.get("code")
            parsed = parse_bbox(row.get("bbox"))
            if parsed:
                return extent_payload(
                    parsed, pcode=code, level=_level_for_doctype(doctype),
                    name_en=row.get("label_en") or row.get("name_en"),
                    name_ar=row.get("label_ar") or row.get("name_ar"),
                    country=row.get("country"), source="record_bbox",
                    width=width, height=height)
        else:
            return not_found("document_not_found", doctype=doctype, name=name)

    if not code:
        return not_found("no_code")

    dataset = _pick_dataset()
    row = _admin_boundary_row(code, dataset)
    if row:
        parsed = bbox_from_row(row)
        if parsed:
            fitted, fit, whole = fit_bounds(row, parsed, row.get("level"))
            payload = extent_payload(
                fitted, pcode=row.get("pcode") or code, level=row.get("level"),
                name_en=row.get("name_en"), name_ar=row.get("name_ar"),
                country=row.get("country"),
                source="admin_boundary" if dataset and row.get("dataset") == dataset
                else "admin_boundary_other",
                width=width, height=height)
            payload["fit"] = fit
            if whole is not None:
                payload["bbox_all"] = whole
            return payload

    governorate = _governorate_row(code)
    if governorate:
        parsed = parse_bbox(governorate.get("bbox"))
        if parsed:
            return extent_payload(
                parsed, pcode=governorate.get("pcode") or code, level=1,
                name_en=governorate.get("label_en"), name_ar=governorate.get("label_ar"),
                country=governorate.get("country"), source="governorate_bbox",
                width=width, height=height)

    configured = _country_extent(code, width=width, height=height)
    if configured:
        return configured
    return not_found("no_geometry_for_code", pcode=code)


def _level_for_doctype(doctype: str) -> int | None:
    mapping = {"Country": 0, "Governorate": 1, "District": 1, "Province": 1,
               "Locality": 2, "Place": 2}
    return mapping.get(doctype)


if frappe is not None:  # pragma: no cover - bench only
    @frappe.whitelist(methods=["GET", "POST"])
    def admin_extent(pcode=None, doctype=None, name=None, width=None, height=None):
        """Extent of a selected administrative unit, for map navigation.

        ``pcode`` (``IL-TA``, ``PS``) or a ``doctype``/``name`` pair. Returns
        ``{found, bbox, center, zoom, source, span, …}``; never raises for a
        unit without geometry — ``found: false`` lets the UI stay quiet.
        """
        if not frappe.has_permission("Place", "read"):
            frappe.throw("Not permitted to resolve coordinates.", frappe.PermissionError)
        try:
            width = float(width) if width else DEFAULT_WIDTH
            height = float(height) if height else DEFAULT_HEIGHT
        except (TypeError, ValueError):
            width, height = DEFAULT_WIDTH, DEFAULT_HEIGHT
        return resolve_extent(pcode or None, doctype=doctype or None, name=name or None,
                              width=width, height=height)
