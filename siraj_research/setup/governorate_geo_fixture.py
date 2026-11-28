# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Governorate geo fixture: ship precomputed geometry as core install data.

This module turns the generated ``reference_data/governorate_geo.json`` fixture
into live ``Governorate`` geo fields. It is the install-time counterpart of
``siraj_research.api.governorate_geo.fill_governorate_geo``: instead of
resolving geometry live on every migrate, the geometry-derived values
(latitude, longitude, bbox, antimeridian flag, provenance) are computed once
by the generator (``tools/generate_governorate_geo.py``) and shipped in the
app, so a **fresh install loads the full geo set with no provisioning and no
network**.

The loader reuses the *exact* precedence rules of ``plan_fill`` via
``plan_fill_precomputed``, so it honors the standing contract:

* never overwrite an **imported Admin Boundary** result;
* a **finer** NE scale may replace a **coarser** one (10m > 50m > 110m);
* the zero-pair convention (0/0 counts as unset unless
  ``coordinate_origin_confirmed``);
* partial rows (some geo set, some empty) are skipped, never guessed.

The operation is **idempotent**: a second run changes nothing, because every
row already holds a value at the finest available scale. It performs no
``frappe.db.commit()`` -- Frappe controls the surrounding install/migrate
transaction.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

try:
    import frappe
    _HAS_FRAPPE = True
except Exception:  # pragma: no cover - pure-Python test gate
    frappe = None  # type: ignore[assignment]
    _HAS_FRAPPE = False

from siraj_research.api.governorate_geo import (
    ANTIMERIDIAN_FIELD,
    GOVERNORATE_DOCTYPE,
    PROVENANCE_FIELDS,
    plan_fill_precomputed,
)

DATA = Path(__file__).parent / "reference_data"
FIXTURE_NAME = "governorate_geo.json"
COVERAGE_NAME = "governorate_geo_coverage_report.json"
FIXTURE_PATH = DATA / FIXTURE_NAME
COVERAGE_PATH = DATA / COVERAGE_NAME

# Source kind for every Natural Earth fixture entry (mirrors the DocType
# Select; NE is "Online"). Constant across the fixture.
FIXTURE_SOURCE_KIND = "Online"

# Fields an installer needs from each Governorate row to apply the
# precedence rules. Includes provenance + the zero-pair confirmation flag.
_ROW_FIELDS = (
    "code", "country", "latitude", "longitude", "bbox",
    "coordinate_origin_confirmed", *PROVENANCE_FIELDS, ANTIMERIDIAN_FIELD,
)

# Required keys per fixture entry (schema contract).
FIXTURE_REQUIRED_KEYS = (
    "code", "latitude", "longitude", "bbox", "antimeridian_crossing",
    "source_dataset", "source_scale", "source_feature_id",
)


def load_fixture(path=None):
    """Read and lightly validate the geo fixture. Returns a list of dicts.

    Raises ``ValueError`` on a missing file, malformed JSON, or an entry that
    lacks a required key -- a broken fixture must fail loudly at install, not
    silently fill nothing.
    """
    path = Path(path) if path else FIXTURE_PATH
    if not path.is_file():
        raise ValueError(f"Governorate geo fixture not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"Governorate geo fixture must be a JSON array: {path}")
    entries = []
    for idx, entry in enumerate(data):
        if not isinstance(entry, dict):
            raise ValueError(f"Fixture entry {idx} is not an object: {path}")
        missing = [k for k in FIXTURE_REQUIRED_KEYS if k not in entry]
        if missing:
            raise ValueError(
                f"Fixture entry {idx} missing keys {missing}: {path}"
            )
        entries.append(entry)
    return entries


def _empty_report():
    return {
        "total": 0, "filled": 0, "already_set": 0, "unmatched": 0,
        "by_scale": {"10m": 0, "50m": 0, "110m": 0},
        "per_country": {}, "applied": False,
    }


def _bump_country(report, country, key):
    name = country if country else "(none)"
    bucket = report["per_country"].setdefault(
        name, {"total": 0, "filled": 0, "already_set": 0, "unmatched": 0})
    bucket[key] = bucket.get(key, 0) + 1
    return bucket


def load_governorate_geo_fixture(apply=None, summary_only=False, rows=None,
                                 fixture_path=None):
    """Apply the geo fixture to Governorate rows. Idempotent; no commit().

    Args:
        apply: optional ``apply(code, updates)`` write callback. When omitted,
            the loader only plans (dry) and reports what it would do. The
            installer passes a callback that writes via ``frappe.db.set``.
        summary_only: when True, omit per-code detail (unmatched codes) and
            keep only totals + per-country table.
        rows: optional list of Governorate row dicts. When provided, the
            loader uses them instead of ``frappe.db.get_all`` -- this makes
            the core logic testable without a Frappe bench.
        fixture_path: optional path to a fixture file (tests inject a temp
            file); defaults to the shipped ``reference_data/governorate_geo.json``.

    Returns a report dict with ``total``, ``filled``, ``already_set``,
    ``unmatched``, ``by_scale`` and ``per_country``. Reconciles:
    ``total == filled + already_set + unmatched``.
    """
    entries = load_fixture(fixture_path)
    report = _empty_report()
    report["total"] = len(entries)

    if rows is None:
        if not _HAS_FRAPPE:
            raise RuntimeError(
                "load_governorate_geo_fixture needs rows or a Frappe bench")
        rows = frappe.db.get_all(
            GOVERNORATE_DOCTYPE, fields=list(_ROW_FIELDS), limit_page_length=0)

    rows_by_code = {}
    for row in rows:
        code = row.get("code")
        if code:
            rows_by_code[str(code).casefold()] = row

    unmatched_codes = []
    for entry in entries:
        code = str(entry["code"])
        bucket = rows_by_code.get(code.casefold())
        country = bucket.get("country") if bucket else None
        _bump_country(report, country, "total")

        if bucket is None:
            report["unmatched"] += 1
            _bump_country(report, country, "unmatched")
            unmatched_codes.append(code)
            continue

        # Apply the fixture's precomputed values through the shared
        # plan_fill_precomputed rules (fill-empty / finer-upgrade / never
        # overwrite imported / skip partial).
        updates = plan_fill_precomputed(
            bucket,
            entry.get("latitude"),
            entry.get("longitude"),
            entry.get("bbox"),
            entry.get("source_kind") or FIXTURE_SOURCE_KIND,
            source_dataset=entry.get("source_dataset"),
            source_scale=entry.get("source_scale"),
            source_feature_id=entry.get("source_feature_id"),
            antimeridian=bool(entry.get("antimeridian_crossing")),
        )
        if updates is None:
            report["already_set"] += 1
            _bump_country(report, country, "already_set")
            continue

        scale = entry.get("source_scale")
        if scale in report["by_scale"]:
            report["by_scale"][scale] += 1
        report["filled"] += 1
        _bump_country(report, country, "filled")
        if apply is not None:
            apply(code, updates)

    report["applied"] = apply is not None
    if not summary_only and unmatched_codes:
        report["unmatched_codes"] = unmatched_codes
    return report


def seed_governorate_geo():
    """Install hook entry point: load the fixture, write, return the report.

    Safe to re-run on every ``after_migrate``: idempotent, never overwrites
    imported Admin Boundary, never downgrades a finer scale. No commit() --
    Frappe commits the surrounding migrate transaction.
    """
    if not _HAS_FRAPPE:
        raise RuntimeError("seed_governorate_geo requires the Frappe bench")

    def _apply(code, updates):
        if not frappe.db.exists(GOVERNORATE_DOCTYPE, {"code": code}):
            return
        # ``frappe.db.set_value`` (NOT ``frappe.db.set``): the Database class
        # exposes ``set_value(dt, dn, field, val, update_modified=...)`` where
        # ``dn`` is the filters dict and ``field`` may be a dict of columns.
        # ``frappe.db.set`` has no ``filters`` kwarg and is not a Database
        # method on v15 -- calling it here raised on the real bench while the
        # pure-Python tests (custom apply callback) never reached this write.
        frappe.db.set_value(
            GOVERNORATE_DOCTYPE, {"code": code}, updates,
            update_modified=False,
        )

    report = load_governorate_geo_fixture(apply=_apply)
    print(
        "SIRAJ governorate geo fixture: "
        f"total={report['total']} filled={report['filled']} "
        f"already_set={report['already_set']} unmatched={report['unmatched']}"
    )
    return report
