# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The bundled **world** pack: every country, every first-level unit.

Two packs, two jobs:

* ``admin_pack_v1`` — the detail pack for the six configured countries. It is
  the *active* dataset, it is what the browser syncs, and its polygons are
  fine enough to click a neighbourhood border.
* ``world_pack_v1`` — this one. 239 countries and 4 476 first-level units from
  Natural Earth 1:10m, coarse on purpose, in the database and **never** in the
  browser package. It answers "where in the world is this click?" when the
  click lands outside the detail pack.

They are separate datasets so the detail layer always wins: importing the world
pack must never overwrite a `PS-RBH` with the coarser `PS-WBK`, and it must
never re-activate or re-export anything. `resolve_point` consults the world
pack only for countries the active dataset has no polygon for, and then only
the polygons of that one country — 4 476 geometries in one STRtree would cost
hundreds of megabytes on a small bench, while a country's units cost
kilobytes.
"""
from __future__ import annotations

import gzip
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path

try:  # pragma: no cover - exercised inside a bench
    import frappe
except Exception:  # pragma: no cover - pure-Python tests
    frappe = None  # type: ignore[assignment]

PACK_ID = "siraj-offline-world-1"
PACK_DIRNAME = "world_pack_v1"
DATASET_CODE = "SIRAJ-OFFLINE-WORLD"
DATASET_LABEL_EN = "SIRAJ offline world pack"
DATASET_LABEL_AR = "حزمة العالم دون اتصال في سراج"
DATASET_SOURCE = "Natural Earth 1:10m (public domain) — countries + first-level units"
DATASET_LICENSE = "Public Domain"  # the `license_id` Select's own wording
BATCH_SIZE = 100

DATASET_PROVENANCE = (
    "Bundled world pack: Natural Earth 1:10m admin-0 countries and admin-1 "
    "first-level units. Public domain (CC0 1.0). Coarse by design: it "
    "identifies a click anywhere on Earth; finer local datasets take precedence."
)


# ---------------------------------------------------------------------------
# Pack files
# ---------------------------------------------------------------------------
def pack_dir() -> Path:
    return Path(__file__).resolve().parent / "offline_data" / PACK_DIRNAME


def pack_path() -> Path:
    return pack_dir() / "pack.geojson.gz"


def manifest() -> dict:
    return json.loads((pack_dir() / "manifest.json").read_text(encoding="utf-8"))


def pack_sha256() -> str:
    digest = hashlib.sha256()
    with pack_path().open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_pack() -> dict:
    """Check the artifact against its manifest before touching the database."""
    problems: list[str] = []
    try:
        info = manifest()
    except Exception as exc:
        return {"ok": False, "problems": [f"manifest unreadable: {exc}"], "manifest": {}}
    if not pack_path().is_file():
        problems.append("pack.geojson.gz is missing")
    else:
        digest = pack_sha256()
        if digest != info.get("sha256"):
            problems.append(f"sha256 mismatch: file {digest[:16]} vs manifest "
                            f"{str(info.get('sha256'))[:16]}")
        if pack_path().stat().st_size != info.get("bytes"):
            problems.append("byte size does not match the manifest")
    if info.get("pack") != PACK_ID:
        problems.append(f"unexpected pack id {info.get('pack')!r}")
    return {"ok": not problems, "problems": problems, "manifest": info}


def read_collection() -> dict:
    return json.loads(gzip.decompress(pack_path().read_bytes()).decode("utf-8"))


def iter_features(levels=None) -> Iterator[dict]:
    wanted = set(levels) if levels is not None else None
    for feature in read_collection().get("features", []):
        props = feature.get("properties") or {}
        if wanted is None or props.get("lvl") in wanted:
            yield feature


def coverage() -> dict:
    """Per-country unit counts, so a gap is visible before anyone clicks it."""
    info = manifest()
    units: dict[str, int] = {}
    for feature in iter_features([1]):
        parent = str(feature["properties"].get("parent") or "")
        units[parent] = units.get(parent, 0) + 1
    countries = info.get("countries") or []
    return {
        code: {"level1_polygons": units.get(code, 0),
               "complete": units.get(code, 0) > 0}
        for code in countries
    }


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
def _require_deps() -> None:
    from siraj_research.geo_import import geometry_ok

    ok, missing = geometry_ok()
    if not ok:
        from siraj_research.geo_capabilities import install_hint

        if frappe is not None:
            frappe.throw("The world pack needs shapely to import geometry: "
                         + install_hint(missing))


def _fit(value, length: int):
    from siraj_research.offline_admin import _fit as fit

    return fit(value, length)


def _dataset_up_to_date(info: dict) -> bool:
    if frappe.db.exists("Boundary Dataset", DATASET_CODE) is None:
        return False
    row = frappe.db.get_value(
        "Boundary Dataset", DATASET_CODE,
        ["version_tag", "import_status", "feature_count"], as_dict=True) or {}
    return (
        str(row.get("version_tag") or "") == str(info.get("sha256") or "")[:16]
        and row.get("import_status") == "Complete"
        and int(row.get("feature_count") or 0) == int(info.get("feature_count") or 0)
    )


def _ensure_dataset(info: dict):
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
    doc.url = _fit("https://www.naturalearthdata.com/", 500)
    doc.simplification_tolerance_m = 0
    doc.flags.ignore_permissions = True
    doc.save(ignore_permissions=True)
    return doc


def import_world_pack(force: int | bool = 0, limit: int = 0) -> dict:
    """Import ``world_pack_v1`` as its own dataset. Never activates, never exports.

    Activation and the browser package belong to the detail pack: changing them
    here would silently replace the six-country layer the site is configured
    for with a world-wide one.

    ``limit`` writes at most that many polygons and stops, leaving the dataset
    ``Running``: run it again to continue. Rows that already match the pack are
    skipped, so a corrected pack replaces the rows of an older one. The
    resolver ignores a dataset that is not ``Complete``, so a half-imported
    world layer can never answer a click.
    """
    _require_deps()
    from siraj_research.geo_import import _upsert_admin_boundary
    from siraj_research.offline_admin import (
        _area_capacity,
        _area_value,
        _flush_resolver_caches,
        feature_record,
    )

    forced = bool(int(force)) if isinstance(force, (int, str, bool)) else bool(force)
    info = manifest()
    verify = verify_pack()
    if not verify["ok"]:
        frappe.throw("The bundled world pack is corrupt: "
                     + "; ".join(verify["problems"][:5]))

    if not forced and _dataset_up_to_date(info):
        return {
            "skipped": "up_to_date",
            "dataset": DATASET_CODE,
            "pack": info.get("pack"),
            "version": str(info.get("sha256") or "")[:16],
            "feature_count": info.get("feature_count"),
            "counts": info.get("counts"),
        }

    doc = _ensure_dataset(info)
    doc.db_set("import_status", "Running", update_modified=False)
    doc.db_set("import_progress", 0, update_modified=False)
    frappe.db.commit()

    capacity = _area_capacity()
    written = 0
    skipped = 0
    per_level: dict[int, int] = {}
    unresolved: list[str] = []
    countries = _country_names()
    imported = _imported_rows()
    stopped_early = False
    try:
        for feature in iter_features():
            props = feature.get("properties") or {}
            level = int(props.get("lvl") or 0)
            code = props.get("parent") if level else props.get("pcode")
            record = feature_record(feature, countries.get(str(code or "").upper()))
            if record.get("geom_full") is None:
                unresolved.append(str(props.get("pcode")))
                continue
            row = imported.pop(record["pcode"], None)
            if row and not forced and all(row[field] == record[field] for field in _ROW_IDENTITY):
                skipped += 1
                continue
            if limit and written >= int(limit):
                stopped_early = True
                break
            if row:
                _correct_copies(row, record)
            record["area_m2"] = _area_value(record.get("area_m2"), capacity)
            if _upsert_admin_boundary(DATASET_CODE, level, record, store_geojson=False):
                written += 1
                per_level[level] = per_level.get(level, 0) + 1
            if written and written % BATCH_SIZE == 0:
                doc.db_set("import_progress", min(99, int(written / max(
                    int(info.get("feature_count") or 1), 1) * 100)), update_modified=False)
                frappe.db.commit()
        doc.reload()
        if stopped_early and (written + skipped) < int(info.get("feature_count") or 0):
            doc.db_set("import_status", "Running", update_modified=False)
            doc.db_set("import_progress", min(99, int((written + skipped) / max(
                int(info.get("feature_count") or 1), 1) * 100)), update_modified=False)
            doc.db_set("import_log", (
                "Chunked import in progress: {done} of {total} polygons written; "
                "run install-world-pack again to continue. The world layer does "
                "not answer clicks until this reads Complete."
            ).format(done=written + skipped, total=info.get("feature_count")),
                update_modified=False)
            frappe.db.commit()
            return {
                "dataset": DATASET_CODE,
                "status": "Running",
                "written": written,
                "skipped": skipped,
                "remaining": max(int(info.get("feature_count") or 0) - written - skipped, 0),
                "chunk": int(limit),
                "resume": "bench siraj-research install-world-pack --limit %s" % (limit or 1000),
                "active_dataset": _active_dataset(),
            }
        for row in imported.values():  # units that the pack no longer has
            _correct_copies(row, {})
            frappe.delete_doc("Admin Boundary", row["name"], force=True, ignore_permissions=True)
        total = written + skipped  # a resumed run must report the whole dataset
        doc.db_set("import_status", "Complete", update_modified=False)
        doc.db_set("feature_count", total, update_modified=False)
        doc.db_set("import_progress", 100, update_modified=False)
        doc.db_set("imported_at", frappe.utils.now(), update_modified=False)
        doc.db_set("index_version", int(doc.index_version or 0) + 1, update_modified=False)
        doc.db_set("import_log", (
            DATASET_PROVENANCE + " Pack {pack} ({sha}); {count} polygons at levels "
            "{levels}; {countries} countries; {gaps} documented gap(s); sha256 "
            "verified before import."
        ).format(pack=info.get("pack"), sha=str(info.get("sha256"))[:16], count=total,
                 levels=", ".join(str(k) for k in sorted(per_level)),
                 countries=info.get("country_count"), gaps=len(info.get("gaps") or [])),
                    update_modified=False)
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
    try:  # the depth cache is per worker; a new level must be visible at once
        from siraj_research import geo_depth

        geo_depth.clear_cache()
    except Exception:  # pragma: no cover - defensive
        pass
    return {
        "dataset": DATASET_CODE,
        "pack": info.get("pack"),
        "version": str(info.get("sha256") or "")[:16],
        "feature_count": total,
        "written": written,
        "per_level": {str(k): v for k, v in sorted(per_level.items())},
        "skipped": skipped,
        "unresolved": unresolved,
        "countries": info.get("country_count"),
        "gaps": info.get("gaps") or [],
        "active_dataset": _active_dataset(),
        "note": "The world pack is a fallback layer: the active detail dataset "
                "still answers first, and the browser package is unchanged.",
    }


#: What tells an imported polygon apart from another version of it.
_ROW_IDENTITY = ("source_id", "name_en", "bbox")


def _imported_rows() -> dict[str, dict]:
    """The rows of this dataset by P-code, in one query."""
    rows = frappe.get_all("Admin Boundary", filters={"dataset": DATASET_CODE}, limit_page_length=0,
                          fields=["name", "pcode", "centroid_lat", "centroid_lon", *_ROW_IDENTITY])
    return {row["pcode"]: row for row in rows}


def _correct_copies(old: dict, new: dict) -> None:
    """Move a governorate that copied the old polygon's box and centre to the new one.

    The copied point moves only when it is exactly the old polygon's usable centre.
    The replacement is the new usable centre; when the new polygon has no usable
    centre, the copied point is cleared to the unset pair and the origin flag is
    reset, so no zero is ever stored as a confirmed location. Nothing is invented.
    """
    from siraj_research.utils.coordinates import usable_pair

    old_centre = usable_pair(old.get("centroid_lat"), old.get("centroid_lon"))
    new_centre = usable_pair(new.get("centroid_lat"), new.get("centroid_lon"))
    for governorate in frappe.get_all(
        "Governorate", filters={"pcode": old["pcode"], "bbox": old["bbox"]},
        fields=["name", "latitude", "longitude", "coordinate_origin_confirmed"],
    ):
        values = {"bbox": new.get("bbox")}
        stored = usable_pair(governorate["latitude"], governorate["longitude"],
                             origin_confirmed=bool(governorate.get("coordinate_origin_confirmed")))
        if old_centre is not None and stored is not None and all(
            abs(a - b) < 1e-6 for a, b in zip(stored, old_centre, strict=True)
        ):
            if new_centre is not None:
                values |= {"latitude": new_centre[0], "longitude": new_centre[1]}
            else:
                values |= {"latitude": 0, "longitude": 0, "coordinate_origin_confirmed": 0}
        if not new:
            values["boundary"] = None
        frappe.db.set_value("Governorate", governorate["name"], values, update_modified=False)


def _country_names() -> dict[str, str]:
    """ISO alpha-2 → Country document name, without inventing records."""
    from siraj_research.geo_import import _country_lookup, _resolve_country_name

    by_code, by_name = _country_lookup()
    names = {}
    for feature in iter_features([0]):
        code = str(feature["properties"].get("pcode") or "").upper()
        if code and code not in names:
            # Never fall back to the code: `country` is a Link to Country, and
            # writing "JP" there would fail validation on a site whose Country
            # list lacks the record. None is honest and keeps the geometry.
            names[code] = _resolve_country_name(code, by_code, by_name) or None
    return names


def _active_dataset() -> str | None:
    try:
        return frappe.get_single("Geo Settings").active_boundary_dataset
    except Exception:
        return None


def status() -> dict:
    """What the world pack holds and whether the site has imported it."""
    info = manifest()
    verify = verify_pack()
    row = {}
    if frappe is not None and frappe.db.exists("Boundary Dataset", DATASET_CODE):
        row = frappe.db.get_value(
            "Boundary Dataset", DATASET_CODE,
            ["import_status", "feature_count", "index_version", "version_tag",
             "imported_at"], as_dict=True) or {}
        rows = frappe.db.count("Admin Boundary", {"dataset": DATASET_CODE})
    else:
        rows = 0
    return {
        "pack": info.get("pack"),
        "pack_sha256": pack_sha256(),
        "pack_ok": verify["ok"],
        "pack_problems": verify["problems"],
        "bytes": info.get("bytes"),
        "counts": info.get("counts"),
        "countries": info.get("country_count"),
        "countries_without_units": info.get("countries_without_units"),
        "sources": info.get("sources"),
        "dataset": row,
        "rows": rows,
        "active_dataset": _active_dataset(),
        "active_is_world": _active_dataset() == DATASET_CODE,
    }
