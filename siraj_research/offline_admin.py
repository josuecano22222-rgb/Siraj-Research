# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Bundled offline administrative geography (the "offline admin pack").

This module is the *data* half of SIRAJ's offline GIS. The app ships a
deterministic GeoJSON pack containing, for every country SIRAJ has a
hierarchy configuration for:

* **level 0** — the country polygon, and
* **level 1** — every ISO 3166-2 subdivision the site seeds as a
  ``Governorate`` record (whatever the local name: governorate, district,
  province, muhafazah).

Importing it creates a ``Boundary Dataset`` plus ``Admin Boundary`` rows, so
the server's polygon resolver (STRtree over WKB, keyed on
``index_version``) answers country *and* governorate for any clicked point —
and the browser package built from the same rows does the same offline, in
milliseconds, with no network.

Nothing here downloads anything. The pack is a file inside the app:

    siraj_research/offline_data/admin_pack_v1/pack.geojson.gz
    siraj_research/offline_data/admin_pack_v1/manifest.json

built by ``tools/build_offline_admin_pack.py`` from Natural Earth 1:10m
(public domain) and OpenStreetMap administrative boundaries (©
OpenStreetMap contributors, ODbL 1.0). Both sources, their versions and the
exact file hash are recorded in the manifest and copied onto the dataset.

Usage on a bench::

    bench --site <site> execute siraj_research.offline_admin.import_pack
    bench --site <site> execute siraj_research.offline_admin.status

    # or the CLI
    bench --site <site> siraj-research install-offline-pack

The import is idempotent: it upserts by ``(dataset, pcode)``, skips work when
the pack hash already matches the dataset, and can be forced with
``force=1`` after a pack update.
"""
from __future__ import annotations

import gzip
import hashlib
import json
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

try:  # pragma: no cover - exercised inside a bench
    import frappe
except Exception:  # pragma: no cover - pure tests
    frappe = None

try:  # shapely is the only hard dependency of the polygon layer
    from shapely.geometry import shape as _shapely_shape

    has_shapely = True
except Exception:  # pragma: no cover - shapely is optional at import time
    _shapely_shape = None
    has_shapely = False

PACK_ID = "siraj-offline-admin-1"
PACK_DIRNAME = "admin_pack_v1"
DATASET_CODE = "SIRAJ-OFFLINE-ADMIN"
DATASET_LABEL_EN = "SIRAJ offline administrative pack"
DATASET_LABEL_AR = "حزمة التقسيمات الإدارية دون اتصال في سراج"
#: ``Boundary Dataset.source`` is a 120-character Data field. Keep the table
#: value short and put the full attribution in ``import_log`` (Long Text) —
#: a longer string aborts the insert with CharacterLengthExceededError before
#: a single polygon is written.
DATASET_SOURCE = (
    "Natural Earth 1:10m (public domain) + OpenStreetMap via "
    "country-levels-export (ODbL 1.0)"
)
#: Full attribution, written to ``import_log`` and documented in the manifest.
DATASET_PROVENANCE = (
    "Bundled pack: Natural Earth 1:10m admin-0 countries (public domain) + "
    "OpenStreetMap ISO 3166-2 boundaries via country-levels-export "
    "(ODbL 1.0, © OpenStreetMap contributors)"
)
DATASET_LICENSE = "Other (see notes)"
#: Rows per commit while importing. Small enough to keep one transaction from
#: growing, large enough that a 95-feature pack commits a handful of times.
BATCH_SIZE = 25


# ---------------------------------------------------------------------------
# Pack access (no frappe, no bench required)
# ---------------------------------------------------------------------------
def pack_dir() -> Path:
    """Return the directory that holds the bundled pack."""
    return Path(__file__).resolve().parent / "offline_data" / PACK_DIRNAME


def pack_path() -> Path:
    return pack_dir() / "pack.geojson.gz"


def manifest() -> dict:
    """Return the pack manifest (counts, sources, licences, hash, gaps)."""
    path = pack_dir() / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


def pack_sha256() -> str:
    digest = hashlib.sha256()
    with pack_path().open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_collection() -> dict:
    """Return the unpacked FeatureCollection."""
    return json.loads(gzip.decompress(pack_path().read_bytes()).decode("utf-8"))


def iter_features(levels: Iterable[int] | None = None) -> Iterator[dict]:
    """Yield pack features, optionally filtered to ``levels``."""
    wanted = set(levels) if levels is not None else None
    for feature in read_collection().get("features", []):
        props = feature.get("properties") or {}
        if wanted is not None and props.get("lvl") not in wanted:
            continue
        yield feature


def feature_geometry(feature: dict):
    """Return the feature's shapely geometry (None when shapely is absent)."""
    if _shapely_shape is None:
        return None
    return _shapely_shape(feature["geometry"])


def bbox_of(geometry) -> list[float]:
    min_lon, min_lat, max_lon, max_lat = geometry.bounds
    return [min_lon, min_lat, max_lon, max_lat]


def feature_record(feature: dict, country_name: str | None = None) -> dict:
    """Convert one pack feature into an ``Admin Boundary`` record.

    Pure function: everything a site needs for a row, and nothing that
    touches the database, so the mapping is unit-testable.

    ``country_name`` is the *Country document name* ("Palestinian Territory,
    Occupied"), not the ISO code — a Link field must point at a record.
    """
    props = feature.get("properties") or {}
    geometry = feature_geometry(feature)
    record: dict[str, Any] = {
        "pcode": props.get("pcode"),
        "name_en": props.get("name_en") or props.get("pcode"),
        "name_ar": props.get("name_ar") or None,
        "parent_pcode": props.get("parent") or None,
        "country": country_name,
        "source_id": str(props.get("src_id") or ""),
        "level": int(props.get("lvl") or 0),
        "source": props.get("src"),
    }
    if geometry is None or geometry.is_empty:
        return record
    point = geometry.representative_point()
    bounds = geometry.bounds
    record.update({
        "centroid_lat": point.y,
        "centroid_lon": point.x,
        "bbox": ",".join(f"{value:.6f}" for value in bounds),
        "bbox_min_lon": bounds[0],
        "bbox_min_lat": bounds[1],
        "bbox_max_lon": bounds[2],
        "bbox_max_lat": bounds[3],
        "area_m2": _whole(_area_m2(geometry)),
        "geom_full": geometry,
    })
    return record


def iter_records(countries: dict[str, str]) -> Iterator[tuple[int, dict]]:
    """Yield ``(level, Admin Boundary record)`` for every usable feature.

    ``countries`` maps ISO alpha-2 → Country document name; a feature whose
    country cannot be resolved still yields a record (the row keeps its
    P-code and geometry) but with ``country=None`` so an operator can see the
    gap instead of silently losing the polygon.
    """
    for feature in iter_features():
        props = feature["properties"]
        level = int(props.get("lvl") or 0)
        code = props.get("parent") if level else props.get("pcode")
        yield level, feature_record(feature, countries.get(code))


def _whole(value):
    """Round to a whole unit, preserving ``None`` (``round`` returns an int)."""
    return None if value is None else round(float(value))


def _area_m2(geometry) -> float | None:
    """Area in square metres, using a local equal-area projection.

    ``shapely`` measures in degrees; a degree of longitude shrinks with
    latitude, so a planar area is wrong by up to 35 % at Israel's latitude.
    The equirectangular correction below is accurate to well under 1 % for
    country- and governorate-sized polygons, needs no pyproj, and is what the
    ``Admin Boundary`` list view shows.
    """
    if geometry is None or geometry.is_empty:
        return None
    import math

    lat = geometry.centroid.y
    metres_per_degree = 111_319.49079327358
    lon_scale = metres_per_degree * math.cos(math.radians(lat))
    return float(geometry.area) * lon_scale * metres_per_degree


def coverage_report() -> dict:
    """Compare the pack with the administrative units the site seeds.

    Returns per-country expected/imported P-codes and the documented gaps.
    Pure: reads the bundled reference data, not the database.
    """
    reference = json.loads((Path(__file__).resolve().parent / "setup" / "reference_data"
                            / "governorates.json").read_text(encoding="utf-8"))
    expected: dict[str, list[str]] = {}
    for row in reference:
        if row.get("code"):
            expected.setdefault(row["country"], []).append(row["code"])
    pack_units: dict[str, list[str]] = {}
    countries: set[str] = set()
    for feature in iter_features():
        props = feature["properties"]
        if props["lvl"] == 0:
            countries.add(props["pcode"])
        else:
            pack_units.setdefault(props["parent"], []).append(props["pcode"])
    report = {}
    for country in sorted(set(expected) & countries):
        expected_codes = sorted(expected[country])
        present = sorted(pack_units.get(country, []))
        missing = [code for code in expected_codes if code not in present]
        report[country] = {
            "country_polygon": True,
            "expected_units": len(expected_codes),
            "level1_polygons": len(present),
            "missing": missing,
            "complete": not missing,
        }
    return report


def gap_codes() -> list[str]:
    """Return the P-codes the pack has no polygon for.

    The manifest stores operator-facing notes ("``PS-BTH``: no level-1
    polygon in the OSM source …"); this strips the note so callers can assert
    on codes.
    """
    codes = []
    for entry in manifest().get("gaps") or []:
        code = str(entry).split(":", 1)[0].strip()
        if code:
            codes.append(code)
    return codes


def verify_pack() -> dict:
    """Validate the shipped pack against its manifest.

    Checks the hash, the feature count, per-feature structure, ring closure
    and geometric validity. Used by ``status`` and by the test suite, so a
    corrupted or hand-edited pack can never reach a site silently.
    """
    problems: list[str] = []
    info = manifest()
    actual = pack_sha256()
    if info.get("sha256") != actual:
        problems.append("sha256 mismatch: manifest={} actual={}".format(
            info.get("sha256"), actual))
    collection = read_collection()
    features = collection.get("features") or []
    if len(features) != info.get("feature_count"):
        problems.append("feature_count mismatch: manifest={} pack={}".format(
            info.get("feature_count"), len(features)))
    seen: set[str] = set()
    level0: set[str] = set()
    for feature in features:
        props = feature.get("properties") or {}
        pcode = props.get("pcode")
        if not pcode:
            problems.append("feature without pcode")
            continue
        if pcode in seen:
            problems.append(f"duplicate pcode {pcode}")
        seen.add(pcode)
        if props.get("lvl") == 0:
            level0.add(pcode)
        if not props.get("name_en"):
            problems.append(f"{pcode} has no name_en")
        geometry = feature.get("geometry") or {}
        if geometry.get("type") != "MultiPolygon":
            problems.append(f"{pcode} is not a MultiPolygon")
            continue
        for polygon in geometry.get("coordinates") or []:
            for ring in polygon:
                if len(ring) < 4:
                    problems.append(f"{pcode} has a ring with {len(ring)} points")
                elif ring[0] != ring[-1]:
                    problems.append(f"{pcode} has an unclosed ring")
        if _shapely_shape is not None:
            geom = _shapely_shape(geometry)
            if not geom.is_valid:
                problems.append(f"{pcode} geometry is invalid")
    for feature in features:
        props = feature.get("properties") or {}
        parent = props.get("parent")
        if props.get("lvl") == 1 and parent and parent not in level0:
            problems.append("{} has parent {} with no country polygon".format(
                props.get("pcode"), parent))
    return {
        "ok": not problems,
        "pack": info.get("pack"),
        "sha256": actual,
        "bytes": info.get("bytes"),
        "feature_count": len(features),
        "counts": info.get("counts"),
        "coverage": coverage_report(),
        "problems": problems,
    }


# ---------------------------------------------------------------------------
# Site import
# ---------------------------------------------------------------------------
def _require_deps() -> None:
    if frappe is None:  # pragma: no cover - pure tests
        raise RuntimeError("frappe is not available")
    if not has_shapely:
        frappe.throw(
            "shapely is required to import the offline administrative pack. "
            "Install it with: ./env/bin/pip install shapely"
        )


def _country_lookup() -> tuple[dict[str, str], dict[str, str]]:
    from siraj_research.geo_import import _country_lookup as lookup

    return lookup()


def _fit(value, limit: int):
    """Truncate a Data-field value to the column's declared length.

    Frappe raises ``CharacterLengthExceededError`` *before* an insert when a
    value exceeds ``df.length``; one over-long constant then aborts an import
    that would otherwise have succeeded. Truncating here keeps a manifest or
    label change from becoming a deploy failure.
    """
    if value is None:
        return None
    text = str(value)
    return text if len(text) <= limit else text[: max(0, limit - 1)] + "…"


def _ensure_dataset(info: dict) -> Any:
    """Create (or refresh) the ``Boundary Dataset`` that holds the pack."""
    if frappe.db.exists("Boundary Dataset", DATASET_CODE):
        doc = frappe.get_doc("Boundary Dataset", DATASET_CODE)
    else:
        doc = frappe.new_doc("Boundary Dataset")
        doc.code = _fit(DATASET_CODE, 64)
        doc.level = 0
    doc.label_en = _fit(DATASET_LABEL_EN, 200)
    doc.label_ar = _fit(DATASET_LABEL_AR, 200)
    doc.source = _fit(DATASET_SOURCE, 120)
    doc.license_id = DATASET_LICENSE
    doc.release_date = info.get("generated")
    doc.version_tag = _fit(str(info.get("sha256") or "")[:16], 64)
    doc.url = _fit("https://github.com/josuecano22222-rgb/Siraj-Research", 500)
    doc.simplification_tolerance_m = 0
    doc.flags.ignore_permissions = True
    doc.save(ignore_permissions=True)
    return doc


def _dataset_up_to_date(info: dict) -> bool:
    if not frappe.db.exists("Boundary Dataset", DATASET_CODE):
        return False
    row = frappe.db.get_value(
        "Boundary Dataset", DATASET_CODE,
        ["version_tag", "import_status", "feature_count"], as_dict=True) or {}
    return (
        str(row.get("version_tag") or "") == str(info.get("sha256") or "")[:16]
        and row.get("import_status") == "Complete"
        and int(row.get("feature_count") or 0) == int(info.get("feature_count") or 0)
    )


def _resolve_country_names() -> dict[str, str]:
    """Map ISO alpha-2 → Country document name, without guessing."""
    from siraj_research.geo_import import _resolve_country_name

    by_code, by_name = _country_lookup()
    resolved = {}
    for code in ("IL", "PS", "EG", "IQ", "LB", "NL"):
        name = _resolve_country_name(code, by_code, by_name)
        if name:
            resolved[code] = name
    return resolved


def _capacity_from_column(data_type, precision, scale):
    """Largest value a numeric column holds, from its declared type.

    Pure, so the arithmetic is testable without a database. MariaDB's
    ``decimal(21,9)`` — Frappe's type for Float — stops at
    ``999999999999.999999999``, i.e. one million km² in square metres, which
    is why an Egyptian country polygon overflowed it. ``None`` means
    "unbounded" (double/float).
    """
    if not data_type:
        return None
    kind = str(data_type).lower()
    if kind in ("decimal", "numeric"):
        digits = int(precision or 0)
        decimals = int(scale or 0)
        if digits <= 0:
            return None
        return 10 ** (digits - decimals) - 10 ** (-decimals)
    if kind == "bigint":
        return float(2**63 - 1)
    if kind in ("int", "integer", "mediumint"):
        return 2147483647.0
    if kind == "smallint":
        return 32767.0
    if kind == "tinyint":
        return 127.0
    return None


def _area_capacity():
    """Read the live ``Admin Boundary.area_m2`` column capacity.

    The DocType now declares ``Long Int``; a bench that has not migrated yet
    still has a decimal column. Reading the real type lets the import succeed
    either way instead of dying on the widest polygon.
    """
    if frappe is None:  # pragma: no cover - pure tests
        return None
    try:
        rows = frappe.db.sql(
            "SELECT DATA_TYPE AS data_type, NUMERIC_PRECISION AS `precision`, "
            "NUMERIC_SCALE AS `scale` FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'tabAdmin Boundary' "
            "AND COLUMN_NAME = 'area_m2'", as_dict=True)
    except Exception:  # pragma: no cover - defensive
        return None
    if not rows:
        return None
    row = rows[0]
    return _capacity_from_column(
        row.get("data_type") or row.get("DATA_TYPE"),
        row.get("precision") or row.get("NUMERIC_PRECISION"),
        row.get("scale") or row.get("NUMERIC_SCALE"))


def _area_value(area, capacity):
    """Whole square metres, or ``None`` when the column cannot hold it."""
    if area is None:
        return None
    value = _whole(area)
    if capacity is not None and abs(value) > capacity:
        return None
    return value


#: Test seam: when set, ``import_pack`` uses this callable instead of
#: ``geo_import._upsert_admin_boundary``. ``geo_import`` imports frappe at
#: module import time, so without this seam the import path could only be
#: exercised on a live bench — and that is exactly how a 172-character source
#: string in a 120-character column reached production.
_UPSERT_OVERRIDE = None


def _admin_boundary_writer():
    if _UPSERT_OVERRIDE is not None:
        return _UPSERT_OVERRIDE
    from siraj_research.geo_import import _upsert_admin_boundary

    return _upsert_admin_boundary


def import_pack(activate: int | bool = 1, export: int | bool = 1,
                force: int | bool = 0) -> dict:
    """Import the bundled pack into this site (idempotent).

    Parameters
    ----------
    activate : bool
        Point ``Geo Settings.active_boundary_dataset`` at the pack. Existing
        activation is left alone when this is 0.
    export : bool
        Rebuild the browser package (``public/data/geo-package.json``) after
        the import so map clicks resolve locally without a round-trip.
    force : bool
        Re-import even when the dataset already carries this pack's hash.

    Returns a summary dict suitable for ``bench --site … execute`` output.
    """
    _require_deps()

    activated = bool(int(activate)) if isinstance(activate, (int, str, bool)) else bool(activate)
    exported = bool(int(export)) if isinstance(export, (int, str, bool)) else bool(export)
    forced = bool(int(force)) if isinstance(force, (int, str, bool)) else bool(force)

    info = manifest()
    verify = verify_pack()
    if not verify["ok"]:
        frappe.throw("The bundled administrative pack is corrupt: " + "; ".join(
            verify["problems"][:5]))

    if not forced and _dataset_up_to_date(info):
        result = {
            "skipped": "up_to_date",
            "dataset": DATASET_CODE,
            "pack": info.get("pack"),
            "version": str(info.get("sha256") or "")[:16],
            "feature_count": info.get("feature_count"),
        }
        result["activation"] = _activate(DATASET_CODE) if activated else {"active": None}
        if exported:
            result["export"] = _export_package()
        return result

    # Resolved only when rows are actually written: the up-to-date path must
    # stay importable (and testable) without the geo importer's dependencies.
    upsert_admin_boundary = _admin_boundary_writer()

    doc = _ensure_dataset(info)
    doc.db_set("import_status", "Running", update_modified=False)
    doc.db_set("import_progress", 0, update_modified=False)
    frappe.db.commit()

    countries = _resolve_country_names()
    written = 0
    per_level: dict[int, int] = {}
    unresolved: list[str] = []
    area_overflow: list[dict] = []
    area_capacity = _area_capacity()
    try:
        for level, record in iter_records(countries):
            if record.get("geom_full") is None:
                unresolved.append(str(record.get("pcode")))
                continue
            area = record.get("area_m2")
            record["area_m2"] = _area_value(area, area_capacity)
            if area is not None and record["area_m2"] is None:
                area_overflow.append({
                    "pcode": record.get("pcode"),
                    "area_m2": _whole(area),
                    "area_km2": round(float(area) / 1e6, 1),
                })
            if upsert_admin_boundary(DATASET_CODE, level, record, store_geojson=True):
                written += 1
                per_level[level] = per_level.get(level, 0) + 1
            if written and written % BATCH_SIZE == 0:
                doc.db_set("import_progress", min(99, int(written / max(
                    int(info.get("feature_count") or 1), 1) * 100)), update_modified=False)
                doc.db_set("feature_count", written, update_modified=False)
                frappe.db.commit()
        doc.reload()
        doc.db_set("import_status", "Complete", update_modified=False)
        doc.db_set("feature_count", written, update_modified=False)
        doc.db_set("import_progress", 100, update_modified=False)
        doc.db_set("imported_at", frappe.utils.now(), update_modified=False)
        doc.db_set("index_version", int(doc.index_version or 0) + 1, update_modified=False)
        doc.db_set("import_log", (
            DATASET_PROVENANCE + " Pack {pack} ({sha}); {count} polygons at levels "
            "{levels}; {gaps} documented gap(s); {overflow} area(s) above the column "
            "capacity stored as NULL (exact values remain in the pack manifest); "
            "sha256 {sha} verified before import."
        ).format(
            pack=info.get("pack"), sha=str(info.get("sha256"))[:16], count=written,
            levels=", ".join(str(k) for k in sorted(per_level)),
            gaps=len(info.get("gaps") or []),
            overflow=len(area_overflow),
        ), update_modified=False)
        frappe.db.commit()
    except Exception:
        frappe.db.rollback()
        try:
            frappe.db.set_value("Boundary Dataset", DATASET_CODE, {
                "import_status": "Failed", "import_log": "Import failed; see the bench log."})
            frappe.db.commit()
        except Exception:
            pass
        raise

    _flush_resolver_caches()
    result = {
        "dataset": DATASET_CODE,
        "pack": info.get("pack"),
        "version": str(info.get("sha256") or "")[:16],
        "feature_count": written,
        "per_level": {str(k): v for k, v in sorted(per_level.items())},
        "unresolved": unresolved,
        "area_overflow": area_overflow,
        "area_capacity_m2": area_capacity,
        "gaps": info.get("gaps") or [],
        "coverage": coverage_report(),
    }
    result["activation"] = _activate(DATASET_CODE) if activated else {"active": None}
    if exported:
        result["export"] = _export_package()
    return result


def _activate(dataset: str) -> dict:
    """Make ``dataset`` the active boundary layer, if Geo Settings permits."""
    try:
        settings = frappe.get_single("Geo Settings")
        previous = settings.active_boundary_dataset
        settings.active_boundary_dataset = dataset
        settings.flags.ignore_permissions = True
        settings.save(ignore_permissions=True)
        frappe.db.commit()
        return {"active": settings.active_boundary_dataset, "previous": previous}
    except Exception as exc:  # pragma: no cover - defensive
        return {"active": None, "error": str(exc)}


def _export_package() -> dict:
    """Rebuild the browser package from the freshly imported rows."""
    try:
        from siraj_research.api.geo_package import export_offline_package

        return export_offline_package()
    except Exception as exc:  # pragma: no cover - defensive
        return {"written": False, "error": str(exc)}


def _flush_resolver_caches() -> None:
    try:
        from siraj_research import geo_depth

        geo_depth.clear_cache()
    except Exception:  # pragma: no cover - defensive
        pass
    try:
        from siraj_research.api import geo_resolve

        cache = getattr(geo_resolve, "_CACHE", None)
        if isinstance(cache, dict):
            cache.clear()
        coord_cache = getattr(geo_resolve, "_COORD_CACHE", None)
        if isinstance(coord_cache, dict):
            coord_cache.clear()
    except Exception:  # pragma: no cover - defensive
        pass
    for hook in ("clear_caches", "clear_site_caches"):
        fn = getattr(frappe, hook, None)
        if callable(fn):
            try:
                fn()
            except Exception:  # pragma: no cover - defensive
                pass


def status() -> dict:
    """Report the pack, the dataset row and the live coverage on this site."""
    verify = verify_pack()
    report: dict[str, Any] = {
        "pack": verify["pack"],
        "pack_sha256": verify["sha256"],
        "pack_ok": verify["ok"],
        "pack_problems": verify["problems"],
        "counts": verify["counts"],
        "coverage": verify["coverage"],
        "gaps": manifest().get("gaps") or [],
    }
    if frappe is None:  # pragma: no cover - pure tests
        return report
    row = frappe.db.get_value(
        "Boundary Dataset", DATASET_CODE,
        ["import_status", "feature_count", "index_version", "version_tag", "imported_at"],
        as_dict=True) if frappe.db.exists("Boundary Dataset", DATASET_CODE) else None
    report["dataset"] = dict(row) if row else None
    report["area_capacity_m2"] = _area_capacity()
    try:
        settings = frappe.get_single("Geo Settings")
        report["active_boundary"] = settings.active_boundary_dataset
        report["active_is_pack"] = settings.active_boundary_dataset == DATASET_CODE
    except Exception:  # pragma: no cover - defensive
        report["active_boundary"] = None
    if row:
        report["rows"] = frappe.db.count("Admin Boundary", {"dataset": DATASET_CODE})
    return report
