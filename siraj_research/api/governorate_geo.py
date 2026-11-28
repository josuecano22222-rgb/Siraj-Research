# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Governorate geo-data completion.

Fills ``latitude``, ``longitude`` and ``bbox`` (W, S, E, N) on every
``Governorate`` so that map-click auto-fills country and governorate. All
geometry is derived from authoritative sources -- never hand-written:

* **Imported Admin Boundary** geometry (``pcode == code`` at ``level == 1``),
  which takes precedence;
* **Natural Earth** admin-1 (``iso_3166_2 == code``) as a fallback, finest
  available scale first (10m > 50m > 110m).

Source precedence is strict: imported Admin Boundary > NE 10m > NE 50m >
NE 110m. A higher-precedence result is never overwritten by a lower one.
Every filled row records provenance: ``source_dataset``, ``source_scale`` and
``source_feature_id``.

Country consistency is verified, not guessed: the ISO-3166-1 alpha-2 is
derived from the Governorate ``code`` prefix (``US-MN`` -> ``US``) and
verified against the linked ``Country`` record's ``code`` field; a mismatch
is logged and the row is skipped (never guessed).

Every calculation uses ``shapely.representative_point`` (NOT centroid), with
antimeridian handling. The operation is idempotent, fills only empty fields,
sets provenance only on an actual fill, and never calls ``frappe.db.commit``.

Run it via the ``bench execute`` entry point:

    bench --site frappe.com execute \\
        siraj_research.api.governorate_geo.fill_governorate_geo --kwargs '{}'

Pass ``{"dry_run": true}`` to plan without writing.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from typing import Any

try:
    import frappe
    _HAS_FRAPPE = True
except Exception:  # pragma: no cover - pure-Python test gate
    frappe = None  # type: ignore[assignment]
    _HAS_FRAPPE = False


try:
    from shapely import get_coordinates as _get_coordinates
    from shapely import transform as _shapely_transform
    from shapely import wkb as _shapely_wkb
    from shapely import wkt as _shapely_wkt
    from shapely.geometry import Point as _shapely_Point
    from shapely.geometry import base as _shapely_base
    from shapely.geometry import shape as _shapely_shape

    _HAS_SHAPELY = True
except Exception:  # pragma: no cover - shapely is an optional runtime dep
    _shapely_shape = None  # type: ignore[assignment]
    _shapely_Point = None  # type: ignore[assignment]
    _shapely_base = None  # type: ignore[assignment]
    _shapely_wkb = None  # type: ignore[assignment]
    _shapely_wkt = None  # type: ignore[assignment]
    _get_coordinates = None  # type: ignore[assignment]
    _shapely_transform = None  # type: ignore[assignment]
    _HAS_SHAPELY = False


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Constants / contract
# ---------------------------------------------------------------------------

GOVERNORATE_DOCTYPE = "Governorate"
ADMIN_BOUNDARY_DOCTYPE = "Admin Boundary"
ADMIN_BOUNDARY_GEOM_DOCTYPE = "Admin Boundary Geom"
COUNTRY_DOCTYPE = "Country"

# Sources are recorded on the filled Governorate. "Imported" = imported Admin
# Boundary geometry; "Online" = Natural Earth (mirrors geo_resolve SOURCE_ONLINE).
SOURCE_IMPORTED = "Imported"
SOURCE_NATURAL_EARTH = "Online"

# Natural Earth admin-1 scales, finest first. The finest available scale is
# preferred; a coarser scale may never replace a finer one.
NE_SCALE_ORDER = ["10m", "50m", "110m"]

# Source precedence rank (lower = higher precedence). A result only fills or
# upgrades a row when its rank is strictly lower than the row's current rank.
# Imported Admin Boundary is the highest precedence and is never overwritten by
# any NE result. Within NE, a finer scale (lower number) upgrades a coarser one.
IMPORTED_RANK = 0
NE_SCALE_RANK = {"10m": 1, "50m": 2, "110m": 3}


def _source_rank(source_kind, source_scale):
    """Precedence rank of a source result (lower = higher precedence).

    Imported Admin Boundary -> 0 (never overwritten). NE scales -> their rank.
    Manual/unknown -> 99 (never auto-upgraded).
    """
    if source_kind == SOURCE_IMPORTED or source_scale == "admin-boundary":
        return IMPORTED_RANK
    if source_scale in NE_SCALE_RANK:
        return NE_SCALE_RANK[source_scale]
    return 99

# Governorate fields that are filled (fill-only-empty) and never overwritten.
GEO_FIELDS = ("latitude", "longitude", "bbox")
# Provenance we own; set ONLY on an actual fill.
PROVENANCE_FIELDS = ("source_kind", "source_dataset", "source_scale",
                     "source_feature_id")
ANTIMERIDIAN_FIELD = "antimeridian_crossing"


# ---------------------------------------------------------------------------
# Code normalization / matching / country verification
# ---------------------------------------------------------------------------

def normalize_code(code):
    """Trim + uppercase an administrative code. Returns ``None`` if empty."""
    if code is None:
        return None
    value = str(code).strip().upper()
    return value or None


def iso_suffix(code):
    """Extract the subdivision suffix from an ISO-3166-2 code (``US-MN`` -> ``MN``)."""
    value = normalize_code(code)
    if value is None:
        return None
    return value.split("-", 1)[1] if "-" in value else None


def _country_key(country):
    """Country key used for matching (case-insensitive)."""
    if country is None:
        return None
    return str(country).strip().upper() or None


def _is_iso2(token):
    """True if ``token`` is a two-letter ISO-3166-1 alpha-2 code."""
    if not token:
        return False
    value = str(token).strip().upper()
    return len(value) == 2 and value.isalpha()


def _iso2_from_code(code):
    """Derive the ISO-3166-1 alpha-2 from a code's prefix (``US-MN`` -> ``US``).

    Returns ``None`` when the code has no ``-`` separator or its prefix is not
    a two-letter alpha code (e.g. GADM-style ``IRQ019``).
    """
    target = normalize_code(code)
    if target is None or "-" not in target:
        return None
    prefix = target.split("-", 1)[0]
    return prefix if _is_iso2(prefix) else None


def _resolve_country_iso2(name, lookup=None):
    """Resolve a Country Link name to its ISO-3166-1 alpha-2.

    If ``name`` is already a two-letter code, it is returned directly. Otherwise
    ``lookup(name)`` (typically a ``Country.code`` query) is consulted. Returns
    ``None`` when the name cannot be resolved without a lookup.
    """
    if not name:
        return None
    if _is_iso2(name):
        return str(name).strip().upper()
    if lookup is not None:
        try:
            resolved = lookup(name)
        except Exception:  # pragma: no cover - defensive
            return None
        if resolved and _is_iso2(resolved):
            return str(resolved).strip().upper()
    return None


def verify_country_iso2(code, country, lookup=None):
    """Verify the Governorate's country ISO2 against the Country record.

    Derives the ISO-3166-1 alpha-2 from the ``code`` prefix (the canonical
    source) and resolves the ``country`` Link to its ``Country.code``. Returns
    ``(iso2, ok)``:

    * ``ok=True`` when there is no disagreement (either side missing, or both
      resolve to the same value). The returned ``iso2`` is the resolved or
      derived value (whichever is available).
    * ``ok=False`` when the code prefix and the Country record's code differ --
      a data inconsistency that is logged and must NOT be guessed at.
    """
    derived = _iso2_from_code(code)
    resolved = _resolve_country_iso2(country, lookup)
    if derived and resolved and derived != resolved:
        logger.warning(
            "Country ISO2 mismatch for code=%s: code prefix=%s, Country record=%s",
            code, derived, resolved,
        )
        return resolved, False
    return (resolved or derived), True


def match_admin_boundary(code, country, rows, country_iso2=None):
    """Return the unique matching Admin Boundary row for ``code`` at level 1.

    Matching is on normalized ``pcode == code`` and ``level == 1``. Country
    consistency: when the row's ``country`` is a two-letter code it is compared
    against the code-prefix ISO2 (or ``country_iso2``); otherwise the Link names
    are compared case-insensitively. A duplicate ``pcode`` (conflict) returns
    ``None`` so it can be reported and skipped rather than arbitrarily resolved.
    """
    target = normalize_code(code)
    if target is None:
        return None
    target_iso2 = _iso2_from_code(target)
    iso2 = country_iso2 or target_iso2
    matches = []
    for row in rows:
        if normalize_code(row.get("pcode")) != target:
            continue
        if row.get("level") != 1:
            continue
        row_country = row.get("country")
        if row_country and _is_iso2(row_country):
            # Row country is a code -> compare against the verified ISO2.
            if iso2 and row_country.strip().upper() != iso2:
                continue
        elif row_country and country:
            # Both Link names -> compare case-insensitively.
            if _country_key(row_country) != _country_key(country):
                continue
        matches.append(row)
    return matches[0] if len(matches) == 1 else None


def match_natural_earth(code, country, features, country_iso2=None):
    """Return the unique matching NE admin-1 feature for ``code``.

    Matching is on ``iso_3166_2 == code`` (verified against the real bundled
    110m admin-1 schema). The ISO-3166-1 alpha-2 is derived from the code
    prefix (``US-MN`` -> ``US``) -- or taken from ``country_iso2`` when the
    caller has verified it against the Country record -- and compared against
    the feature's ``iso_a2`` as a consistency check; a mismatch rejects the
    match (logged, never guessed). A missing ``iso_3166_2`` never matches;
    there is **no name fallback**.
    """
    target = normalize_code(code)
    if target is None:
        return None
    target_iso2 = _iso2_from_code(target)
    iso2 = country_iso2 or target_iso2
    matches = []
    for feat in features:
        if normalize_code(feat.get("iso_3166_2")) != target:
            continue
        feat_iso2 = (feat.get("iso_a2") or "").strip().upper()
        if iso2 and feat_iso2 and feat_iso2 != iso2:
            logger.warning(
                "NE country mismatch for code=%s: expected iso_a2=%s, feature=%s",
                target, iso2, feat_iso2,
            )
            continue
        matches.append(feat)
    return matches[0] if len(matches) == 1 else None


# ---------------------------------------------------------------------------
# Antimeridian + geometry
# ---------------------------------------------------------------------------

def wrap_longitude(lon):
    """Normalize a longitude into [-180, 180], preserving +180."""
    lon = float(lon)
    while lon > 180.0:
        lon -= 360.0
    while lon < -180.0:
        lon += 360.0
    return lon


def is_antimeridian_crossing(geom):
    """True if a geometry crosses the antimeridian.

    A polygon crosses the antimeridian when it is represented in a continuous
    frame: either a vertex longitude lies outside [-180, 180], or the
    longitude extent exceeds 180 degrees. Both representations (split across
    +/-180 in [-180,180], or continuous past 180) are detected.
    """
    if geom is None or getattr(geom, "is_empty", False):
        return False
    minx, _, maxx, _ = geom.bounds
    if maxx - minx > 180.0:
        return True
    if not _HAS_SHAPELY:
        return False
    for x, _ in _get_coordinates(geom):
        if x < -180.0 or x > 180.0:
            return True
    return False


def _to_continuous_frame(geom):
    """Return a copy of ``geom`` with longitudes in a continuous frame.

    Polygons that cross the antimeridian (longitude extent > 180, or vertices
    outside [-180,180]) are shifted so their longitudes are continuous (no
    wrap-back at +/-180). Polygons that do not cross are returned unchanged.
    """
    if not is_antimeridian_crossing(geom):
        return geom
    return _shapely_transform(geom, _shift_east_of_antimeridian)


def _shift_east_of_antimeridian(coords):
    """Vectorized longitude shift for shapely 2.x ``transform``.

    Receives an (N, 2) coordinate array; shifts negative longitudes (+360) so
    a polygon crossing the antimeridian becomes continuous in the frame where
    its longitudes increase past 180.
    """
    import numpy as np
    coords = np.asarray(coords, dtype=float)
    coords = coords.copy()
    coords[:, 0] = np.where(coords[:, 0] < 0, coords[:, 0] + 360.0, coords[:, 0])
    return coords


def _validated_polygonal(geom):
    """Validate ``geom`` is a non-empty Polygon/MultiPolygon; raise otherwise."""
    if geom is None or getattr(geom, "is_empty", True):
        raise ValueError("geometry is empty or missing")
    if not _HAS_SHAPELY:  # pragma: no cover
        raise RuntimeError("shapely is required for geometry calculations")
    if geom.geom_type not in ("Polygon", "MultiPolygon"):
        raise ValueError(f"unsupported geometry type: {geom.geom_type}")
    if not geom.is_valid:
        # Detect-and-skip: an invalid geometry is reported, never silently
        # repaired (repairing could shift coordinates away from the source).
        raise ValueError("geometry is invalid")
    return geom


def representative_point(geom):
    """Return ``(lat, lon)`` for the shapely representative point.

    The representative point is guaranteed inside the polygon -- unlike the
    centroid, which may fall outside a concave polygon. Invalid, empty or
    non-Polygonal (e.g. GeometryCollection) geometries raise ``ValueError``.
    The longitude is normalized into [-180, 180].
    """
    geom = _validated_polygonal(geom)
    rp = geom.representative_point()
    return rp.y, wrap_longitude(rp.x)


def compute_bbox(geom):
    """Return ``(W, S, E, N)`` for ``geom`` with ``W <= E``.

    Antimeridian-crossing polygons are expressed in the continuous frame so
    ``W <= E`` always holds; the stored bbox is the continuous-frame bounds.
    """
    geom = _validated_polygonal(geom)
    cont = _to_continuous_frame(geom)
    minx, miny, maxx, maxy = cont.bounds
    return (float(minx), float(miny), float(maxx), float(maxy))


def bbox_contains(bbox, lat, lon):
    """True if point ``(lat, lon)`` falls inside bbox ``(W, S, E, N)``."""
    w, s, e, n = bbox
    return w <= lon <= e and s <= lat <= n


def _point_in_bbox(bbox, lat, lon):
    """True if a point is inside a bbox that may cross the antimeridian.

    Accepts a 4-tuple/list or a comma-separated string. A crossing bbox is
    stored with ``W > E`` in [-180, 180]; the point is then inside if its
    longitude is at or east of W *or* at or west of E.
    """
    if not bbox:
        return True
    if isinstance(bbox, str):
        parts = [p for p in bbox.replace(",", " ").split() if p]
        if len(parts) != 4:
            return True
        try:
            w, s, e, n = (float(x) for x in parts)
        except ValueError:
            return True
    else:
        bbox = list(bbox)
        if len(bbox) != 4:
            return True
        try:
            w, s, e, n = (float(x) for x in bbox)
        except (TypeError, ValueError):
            return True
    if w <= e:
        return w <= lon <= e and s <= lat <= n
    # antimeridian-crossing bbox (W > E in [-180, 180])
    return (lon >= w or lon <= e) and s <= lat <= n


def _bbox_to_text(bbox):
    return f"{bbox[0]:.6f},{bbox[1]:.6f},{bbox[2]:.6f},{bbox[3]:.6f}"


def _geometry_ok(geom):
    """True if ``geom`` yields a valid representative point + bbox (no raise)."""
    try:
        representative_point(geom)
        compute_bbox(geom)
        return True
    except (ValueError, RuntimeError):
        return False


# ---------------------------------------------------------------------------
# Empty / fill-only-empty
# ---------------------------------------------------------------------------

def is_empty(value):
    """True if a field value is empty (None or blank)."""
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def coord_is_empty(value, zero_confirmed):
    """True if a coordinate is unset/placeholder.

    A coordinate is empty when it is ``None``/blank, or when it is the zero
    value and the zero pair has **not** been confirmed as a deliberate real
    location. This honors the Governorate ``coordinate_origin_confirmed``
    convention: latitude 0 and longitude 0 are treated as unset unless
    explicitly confirmed (the field's own description).
    """
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    try:
        if float(value) == 0.0 and not zero_confirmed:
            return True
    except (TypeError, ValueError):
        return False
    return False


def geo_field_empty(gov, field):
    """True if a geo field is empty/placeholder for fill-only-empty purposes.

    ``latitude``/``longitude`` honor the zero-pair convention (0 is unset
    unless ``coordinate_origin_confirmed``); ``bbox`` uses plain emptiness.
    """
    zero_confirmed = bool(gov.get("coordinate_origin_confirmed"))
    if field == "latitude":
        return coord_is_empty(gov.get("latitude"), zero_confirmed)
    if field == "longitude":
        return coord_is_empty(gov.get("longitude"), zero_confirmed)
    return is_empty(gov.get(field))  # bbox


def select_geometry(imported_geom, imported_kind, ne_geom, ne_kind):
    """Apply source precedence: imported first, NE only when no imported.

    Returns ``(geom, kind)``. A coarser-scale NE geometry never replaces a
    finer one -- that rule is enforced by the caller via scale ordering.
    """
    if imported_geom is not None:
        return imported_geom, imported_kind
    if ne_geom is not None:
        return ne_geom, ne_kind
    return None, None


def _can_fill_or_upgrade(gov, new_rank):
    """Decide whether a candidate result may fill or upgrade ``gov``.

    Returns True for an all-empty row (fill), or for a fully-populated row
    whose current source is strictly coarser (lower precedence) than the
    candidate and is not imported Admin Boundary (imported is never
    overwritten). Partial rows (some geo fields set, others empty) are never
    upgraded -- partial completion would risk a malformed coord/bbox pair.
    """
    if all(geo_field_empty(gov, f) for f in GEO_FIELDS):
        return True
    current_rank = _source_rank(gov.get("source_kind"), gov.get("source_scale"))
    if current_rank <= new_rank:
        return False
    if any(geo_field_empty(gov, f) for f in GEO_FIELDS):
        return False
    return True


def _build_geo_updates(lat, lon, bbox_text, source_kind, source_dataset,
                       source_scale, source_feature_id, antimeridian):
    updates = {
        "latitude": lat,
        "longitude": lon,
        "bbox": bbox_text,
        "source_kind": source_kind,
        "source_scale": source_scale,
        "source_feature_id": source_feature_id,
        ANTIMERIDIAN_FIELD: 1 if antimeridian else 0,
    }
    if source_dataset is not None:
        updates["source_dataset"] = source_dataset
    return updates


def plan_fill_precomputed(gov, lat, lon, bbox_text, source_kind,
                           source_dataset=None, source_scale=None,
                           source_feature_id=None, antimeridian=False):
    """Apply precomputed geometry values with the ``plan_fill`` precedence rules.

    Used by the fixture loader, which ships precomputed lat/lon/bbox (derived
    from geometry at generation time) instead of a live geometry. Shares the
    exact fill/upgrade decision with ``plan_fill`` so the installer never
    overwrites imported Admin Boundary, allows a finer scale to replace a
    coarser one, honors the zero-pair (0/0 unset) convention, and skips
    partial rows.
    """
    new_rank = _source_rank(source_kind, source_scale)
    if not _can_fill_or_upgrade(gov, new_rank):
        return None
    return _build_geo_updates(lat, lon, bbox_text, source_kind, source_dataset,
                              source_scale, source_feature_id, antimeridian)


def plan_fill(gov, geom, source_kind, source_dataset=None, source_scale=None,
              source_feature_id=None, antimeridian=False):
    """Return an update dict for ``gov`` or ``None`` when nothing can be filled.

    Fill-only-empty with a scale-precedence upgrade:

    * An **empty** row (lat/lon/bbox all empty, honoring the zero-pair
      convention) is filled with the candidate geometry.
    * A **fully-populated** row is upgraded only when the candidate is
      **strictly finer** (lower precedence rank) than the row's current source,
      and the current source is **not** imported Admin Boundary (imported is
      never overwritten). This lets a 50m/10m NE result replace a value
      previously filled from a coarser NE scale -- fill-only-empty does not
      block that upgrade, because the upgrade writes the full, valid geometry.
    * A **partial** row (some geo fields set, others empty) is skipped --
      partial completion would risk a malformed coord/bbox pair, so it is not
      upgraded or guessed at.

    Provenance (``source_dataset``, ``source_scale``, ``source_feature_id``)
    and the ``antimeridian_crossing`` flag are recorded on every fill/upgrade.
    """
    new_rank = _source_rank(source_kind, source_scale)
    if not _can_fill_or_upgrade(gov, new_rank):
        return None
    try:
        lat, lon = representative_point(geom)
        bbox = compute_bbox(geom)
    except (ValueError, RuntimeError):
        return None
    return _build_geo_updates(lat, lon, _bbox_to_text(bbox), source_kind,
                              source_dataset, source_scale, source_feature_id,
                              antimeridian)


# ---------------------------------------------------------------------------
# Orchestration (testable against stubbed providers)
# ---------------------------------------------------------------------------

def _norm_geom(geom):
    """Coerce a provider geometry (WKB/WKT/GeoJSON dict/shapely) to shapely."""
    if geom is None:
        return None
    if _HAS_SHAPELY:
        if isinstance(geom, _shapely_base.BaseGeometry):
            return geom
        if isinstance(geom, bytes | bytearray):
            return _shapely_wkb.loads(bytes(geom))
        if isinstance(geom, str):
            return _shapely_wkt.loads(geom)
        if isinstance(geom, dict):
            return _shapely_shape(geom)
    # Fallback: store raw; representative_point will reject non-shapely.
    return geom


def _coerce_imported(value):
    """Normalize an imported-geometry map value into a provenance dict.

    Accepts a bare shapely geometry (backward compat) or a provenance dict with
    a ``geometry`` key (plus ``dataset``/``feature_id``/``scale``). Returns a
    provenance dict with all provenance keys defaulted to ``None``.
    """
    if isinstance(value, dict) and "geometry" in value:
        return {
            "geometry": value.get("geometry"),
            "dataset": value.get("dataset"),
            "feature_id": value.get("feature_id"),
            "scale": value.get("scale"),
        }
    return {"geometry": value, "dataset": None, "feature_id": None, "scale": None}


def _empty_report(dry_run):
    return {
        "total": 0, "filled": 0, "imported": 0, "natural_earth": 0,
        "ne_10m": 0, "ne_50m": 0, "ne_110m": 0,
        "already_set": 0, "unmatched": 0, "partial": 0,
        "invalid_geometry": 0, "duplicate_match": 0, "conflicting_match": 0,
        "country_mismatch": 0, "antimeridian_count": 0,
        "unmatched_codes": [], "country_mismatches": [], "antimeridian_codes": [],
        "per_country": {}, "dry_run": dry_run,
    }


def _bump_country(report, country, key):
    name = country if country else "(none)"
    bucket = report["per_country"].setdefault(
        name, {"total": 0, "filled": 0, "unmatched": 0, "already_set": 0,
               "partial": 0, "imported": 0, "natural_earth": 0})
    # Dynamic keys (e.g. ne_110m) are added on first bump.
    bucket[key] = bucket.get(key, 0) + 1
    return bucket


def classify_and_fill(rows, imported_geoms, ne_features, dry_run=False,
                      apply=None, country_lookup=None, summary_only=False):
    """Plan (and optionally apply) the fill for a batch of Governorate rows.

    ``rows`` are plain dicts (the Governorate fields). ``imported_geoms`` maps
    ``code -> geometry|provenance-dict`` from Admin Boundary (a provenance dict
    carries ``geometry``, ``dataset``, ``feature_id`` and ``scale``; a list of
    them for the same code signals a conflict). ``ne_features`` is a list of
    dicts each carrying ``iso_3166_2``, ``iso_a2``, a ``geometry``, a ``scale``
    and a ``feature_id``.

    ``apply(code, updates)`` is the write callback; when omitted or ``dry_run``
    is True, nothing is written. ``country_lookup(name)`` resolves a Country
    Link name to its ``Country.code`` for ISO2 verification.

    A fully-populated row is **upgraded** when a strictly finer source result
    (lower precedence rank) is available and the current source is not imported
    Admin Boundary; otherwise it is reported ``already_set``. Imported Admin
    Boundary is never overwritten by any NE result.

    ``summary_only=True`` omits the per-code detail lists (``unmatched_codes``,
    ``country_mismatches``, ``antimeridian_codes``) and keeps totals +
    ``per_country``. Returns a coverage report dict that reconciles:
    ``total == filled + already_set + unmatched + partial + invalid_geometry
    + duplicate_match + conflicting_match + country_mismatch``.
    """
    report = _empty_report(dry_run)

    # Index imported geometries by normalized pcode -> list of provenance dicts
    # (a list of 2+ entries signals a pcode conflict).
    imported_by_code: dict[str, list] = {}
    for code, value in imported_geoms.items():
        key = normalize_code(code)
        if key is None:
            continue
        if isinstance(value, list):
            entries = [_coerce_imported(v) for v in value]
        else:
            entries = [_coerce_imported(value)]
        imported_by_code.setdefault(key, []).extend(entries)

    for gov in rows:
        report["total"] += 1
        code = normalize_code(gov.get("code"))
        country = gov.get("country")
        _bump_country(report, country, "total")

        any_empty = any(geo_field_empty(gov, f) for f in GEO_FIELDS)
        any_set = any(not geo_field_empty(gov, f) for f in GEO_FIELDS)

        # Partial (some geo fields set, others empty) -> skip, never guess or
        # upgrade (would risk a malformed coord/bbox pair).
        if any_empty and any_set:
            report["partial"] += 1
            _bump_country(report, country, "partial")
            continue

        # Verify country ISO2 (code prefix vs Country record). A mismatch is
        # logged and skipped -- never guessed.
        iso2, ok = verify_country_iso2(code, country, lookup=country_lookup)
        if not ok:
            report["country_mismatch"] += 1
            report["country_mismatches"].append(code)
            _bump_country(report, country, "unmatched")
            continue

        # Resolve source geometry with precedence: imported first, NE fallback.
        geom = None
        kind = None
        provenance = {"dataset": None, "scale": None, "feature_id": None}

        imported_entries = imported_by_code.get(code, []) if code else []
        if len(imported_entries) > 1:
            # Duplicate pcode -> conflict, reported and skipped.
            report["conflicting_match"] += 1
            report["unmatched_codes"].append(code)
            _bump_country(report, country, "already_set" if any_set else "unmatched")
            continue
        if len(imported_entries) == 1:
            imported = imported_entries[0]
            candidate = _norm_geom(imported["geometry"])
            if candidate is not None:
                geom, kind = select_geometry(candidate, SOURCE_IMPORTED, None, None)
                provenance = {
                    "dataset": imported.get("dataset"),
                    "scale": "admin-boundary" if imported.get("scale") is None
                    else imported.get("scale"),
                    "feature_id": imported.get("feature_id"),
                }
        if geom is None:
            ne_match = match_natural_earth(code, country, ne_features,
                                           country_iso2=iso2) if code else None
            if ne_match is not None:
                candidate = _norm_geom(ne_match.get("geometry"))
                if candidate is not None:
                    geom, kind = select_geometry(None, None, candidate,
                                                 SOURCE_NATURAL_EARTH)
                    provenance = {
                        "dataset": ne_match.get("dataset"),
                        "scale": ne_match.get("scale"),
                        "feature_id": ne_match.get("feature_id"),
                    }
                else:
                    report["invalid_geometry"] += 1
                    continue

        if geom is None:
            # No candidate at all: empty -> unmatched, populated -> already_set.
            if any_set:
                report["already_set"] += 1
                _bump_country(report, country, "already_set")
            else:
                report["unmatched"] += 1
                report["unmatched_codes"].append(code)
                _bump_country(report, country, "unmatched")
            continue

        # Invalid geometry (representative_point/compute_bbox would raise) is
        # reported, never silently repaired.
        if not _geometry_ok(geom):
            report["invalid_geometry"] += 1
            continue

        antimeridian = is_antimeridian_crossing(geom)
        updates = plan_fill(gov, geom, kind,
                            source_dataset=provenance["dataset"],
                            source_scale=provenance["scale"],
                            source_feature_id=provenance["feature_id"],
                            antimeridian=antimeridian)
        if updates is None:
            # Valid geometry but not fillable/upgradeable -> already_set.
            report["already_set"] += 1
            _bump_country(report, country, "already_set")
            continue

        if kind == SOURCE_IMPORTED:
            report["imported"] += 1
            _bump_country(report, country, "imported")
        elif kind == SOURCE_NATURAL_EARTH:
            report["natural_earth"] += 1
            _bump_country(report, country, "natural_earth")
            scale = provenance.get("scale")
            ne_key = f"ne_{scale}" if scale else None
            if ne_key and ne_key in report:
                report[ne_key] += 1
                _bump_country(report, country, ne_key)
        report["filled"] += 1
        if antimeridian:
            report["antimeridian_count"] += 1
            report["antimeridian_codes"].append(code)
        _bump_country(report, country, "filled")
        if apply is not None and not dry_run:
            apply(code, updates)

    if summary_only:
        # Omit per-code detail lists; keep all counters + per_country.
        for key in ("unmatched_codes", "country_mismatches", "antimeridian_codes"):
            report.pop(key, None)
    return report

# ---------------------------------------------------------------------------
# Resolver: point -> governorate
# ---------------------------------------------------------------------------

def _haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km."""
    import math
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = (math.sin(dphi / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2)
    return 2 * r * math.asin(math.sqrt(a))


def resolve_point(lat, lon, candidates, max_distance_km=0):
    """Resolve a map-click ``(lat, lon)`` to a governorate.

    ``candidates`` is a list of ``{"code", "geometry"}`` dicts (an optional
    ``bbox`` is used for prefiltering). Strict mode (``max_distance_km == 0``):
    return the candidate whose geometry contains the point; a boundary point or
    an ambiguous (overlapping) match returns ``None`` rather than being
    arbitrarily assigned. Fallback mode (``max_distance_km > 0``): if no
    candidate contains the point, return the nearest candidate within the
    threshold; otherwise ``None``.
    """
    point = None
    if _HAS_SHAPELY:
        point = _shapely_Point(lon, lat)
    if point is None:  # pragma: no cover
        return None

    valid = []
    for cand in candidates:
        geom = _norm_geom(cand.get("geometry"))
        if geom is None or getattr(geom, "is_empty", True):
            continue
        bbox = cand.get("bbox")
        if bbox and not _point_in_bbox(bbox, lat, lon):
            continue
        valid.append((cand, geom))

    containing = []
    for cand, geom in valid:
        try:
            if geom.contains(point):
                containing.append(cand["code"])
        except Exception:
            continue

    if len(containing) == 1:
        return {"code": containing[0], "lat": lat, "lon": lon}
    if len(containing) > 1:
        # Ambiguous overlap -> do not arbitrarily assign.
        return None

    if max_distance_km and max_distance_km > 0:
        best = None
        best_d = None
        for cand, geom in valid:
            try:
                rp = geom.representative_point()
            except Exception:
                continue
            d = _haversine_km(lat, lon, rp.y, rp.x)
            if best_d is None or d < best_d:
                best_d, best = d, cand["code"]
        if best is not None and best_d is not None and best_d <= max_distance_km:
            return {"code": best, "lat": lat, "lon": lon, "distance_km": best_d}
    return None


def resolve_map_click(lat, lon, candidates, max_distance_km=0):
    """Resolve a map-click to a ``{country, governorate}`` pair to auto-fill.

    ``candidates`` are ``{"code", "country", "geometry"}`` dicts. Returns
    ``{"country", "governorate", "lat", "lon", "distance_km"}``. When the point
    does not resolve (offshore, on a border in strict mode), both
    ``country`` and ``governorate`` are ``None`` -- nothing is guessed.
    """
    resolved = resolve_point(lat, lon, candidates, max_distance_km=max_distance_km)
    if resolved is None:
        return {"country": None, "governorate": None, "lat": lat, "lon": lon}
    code = resolved["code"]
    country = None
    for cand in candidates:
        if cand.get("code") == code:
            country = cand.get("country")
            break
    result = {"country": country, "governorate": code,
              "lat": resolved["lat"], "lon": resolved["lon"]}
    if "distance_km" in resolved:
        result["distance_km"] = resolved["distance_km"]
    return result


# ---------------------------------------------------------------------------
# Data loading (bench-only)
# ---------------------------------------------------------------------------

def _load_governorates():
    """Load all Governorate rows as dicts (code/country/geo + provenance)."""
    if not _HAS_FRAPPE:
        raise RuntimeError("frappe is required to load Governorates")
    return frappe.db.get_all(
        GOVERNORATE_DOCTYPE,
        fields=["name", "code", "country", "latitude", "longitude", "bbox",
                "coordinate_origin_confirmed", *PROVENANCE_FIELDS,
                ANTIMERIDIAN_FIELD],
    )


def _load_admin_boundary_geoms():
    """Load imported Admin Boundary level-1 geometries keyed by pcode.

    Returns ``{pcode: [provenance, ...]}`` where each provenance dict carries
    ``geometry``, ``dataset`` (the Boundary Dataset Link), ``feature_id`` (the
    Admin Boundary ``source_id``) and ``scale`` (None). Multiple entries for the
    same pcode are preserved so the caller can detect a conflict.
    """
    if not _HAS_FRAPPE:
        raise RuntimeError("frappe is required to load Admin Boundary geoms")
    rows = frappe.db.get_all(
        ADMIN_BOUNDARY_DOCTYPE,
        fields=["name", "pcode", "country", "level", "dataset", "source_id"],
        filters={"level": 1},
    )
    geoms: dict[str, list] = {}
    for row in rows:
        pcode = normalize_code(row.get("pcode"))
        if pcode is None:
            continue
        geom_rows = frappe.db.get_all(
            ADMIN_BOUNDARY_GEOM_DOCTYPE,
            fields=["geometry"],
            filters={"parent": row["name"]},
        )
        for g in geom_rows:
            geom = _norm_geom(g.get("geometry"))
            if geom is None:
                continue
            geoms.setdefault(pcode, []).append({
                "geometry": geom,
                "dataset": row.get("dataset"),
                "feature_id": row.get("source_id") or row.get("name"),
                "scale": None,
            })
    return geoms


def _ne_feature_id(props, code, scale):
    """Stable feature id for an NE admin-1 feature (traceability)."""
    return (props.get("adm1_code") or props.get("ne_id")
            or f"{scale}:{code}")


def _load_natural_earth_features(scales=None):
    """Load Natural Earth admin-1 features for the available scales.

    Reuses the existing Natural Earth Vector API (``read_layer`` +
    ``available_scales``) -- no second provisioning implementation. Returns a
    list of dicts each carrying ``iso_3166_2``, ``iso_a2``, a shapely
    ``geometry``, a ``scale`` and a ``feature_id``. Scales are consumed
    finest-first; the finest available is preferred and a coarser scale never
    replaces it.
    """
    if not _HAS_FRAPPE:
        raise RuntimeError("frappe is required to load Natural Earth features")
    # The geo helpers (available_scales / read_layer) live in the package
    # module ``siraj_research.natural_earth_vector`` -- NOT the ``api``
    # wrapper, which only exposes them via its own ``nev`` import.
    from siraj_research.natural_earth_vector import (
        available_scales,
        read_layer,
    )

    scales = scales or [s for s in NE_SCALE_ORDER if s in available_scales()]
    if not scales:
        return []
    # finest first: a code already seen at a finer scale is kept; a coarser
    # scale never replaces it.
    scales = sorted(scales, key=lambda s: NE_SCALE_ORDER.index(s)
                    if s in NE_SCALE_ORDER else 99)
    features_by_code = {}
    for scale in scales:
        layer_name = f"ne_{scale}_admin_1_states_provinces.geojson"
        try:
            geojson_text = read_layer(layer_name)
        except Exception:
            continue
        # read_layer returns GeoJSON text (str) or None when the tier is not
        # provisioned on disk.
        if not geojson_text:
            continue
        geojson = json.loads(geojson_text)
        for feat in geojson.get("features", []):
            props = feat.get("properties", {})
            code = normalize_code(props.get("iso_3166_2"))
            if code is None or code in features_by_code:
                continue
            features_by_code[code] = {
                "iso_3166_2": props.get("iso_3166_2"),
                "iso_a2": props.get("iso_a2"),
                "geometry": _shapely_shape(feat["geometry"]),
                "scale": scale,
                "feature_id": _ne_feature_id(props, code, scale),
                "dataset": f"Natural Earth {scale} admin_1_states_provinces",
            }
    return list(features_by_code.values())


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def fill_governorate_geo(dry_run=False, scales=None, summary_only=False, **_kwargs):
    """Execute the Governorate geo fill. Safe, idempotent, no ``commit()``.

    Args:
        dry_run: plan without writing any document (still returns the report).
        scales: optional Natural Earth scale list (finest-first); defaults to
            the available scales.
        summary_only: omit per-code detail lists (``unmatched_codes``,
            ``country_mismatches``, ``antimeridian_codes``) from the report,
            keeping totals and the per-country coverage table.
    """
    if not _HAS_FRAPPE:
        raise RuntimeError("fill_governorate_geo requires the Frappe bench")

    governorates = _load_governorates()
    imported_geoms = _load_admin_boundary_geoms()
    ne_features = _load_natural_earth_features(scales=scales)

    # Resolve Country Link names -> Country.code (ISO2), cached per name.
    _country_cache: dict[str, str | None] = {}

    def _country_lookup(name):
        if not name:
            return None
        if name in _country_cache:
            return _country_cache[name]
        code = None
        try:
            code = frappe.db.get_value(COUNTRY_DOCTYPE, {"name": name}, "code")
        except Exception:  # pragma: no cover - defensive
            code = None
        _country_cache[name] = code
        return code

    def _apply(code, updates):
        if not frappe.db.exists(GOVERNORATE_DOCTYPE, {"code": code}):
            return
        # Set only the computed fields on the existing Governorate document.
        # update_modified=False keeps the fill idempotent and does not touch
        # last_modified noise; no commit() is made here.
        # ``frappe.db.set_value`` is the correct Database method (v15 has no
        # ``frappe.db.set``; ``set_value`` takes the filters dict positionally
        # as ``dn`` and accepts a dict of columns as ``field``).
        frappe.db.set_value(
            GOVERNORATE_DOCTYPE, {"code": code}, updates,
            update_modified=False,
        )

    report = classify_and_fill(
        rows=governorates,
        imported_geoms=imported_geoms,
        ne_features=ne_features,
        dry_run=dry_run,
        apply=None if dry_run else _apply,
        country_lookup=_country_lookup,
        summary_only=summary_only,
    )
    if dry_run:
        frappe.log_error(
            title="Governorate geo fill (dry run)",
            message=json.dumps(report, default=str),
        )
    return report
