# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""How deep the geography actually goes — per country, per level.

SIRAJ declares up to six levels (country → governorate → district →
municipality → village → community). A declaration is not a capability. For any
given country there are four separate facts, and the app used to conflate them:

===========  ==================================================================
declared     levels the country's configuration names, with their own labels
catalogued   records that exist with a code and a bilingual label (reference
             data: 4 006 governorates across 200 countries, 1 411 districts
             across 22, 80 sub-district units across 6)
geometry     levels with a bundled polygon, i.e. what containment can *prove*
determinable the deepest level a click can actually return, and by which method
             (containment, or the labelled nearest-record fallback)
===========  ==================================================================

The point of this module is to stop the app from implying the fourth from the
first. "Recognised to Governorate — 4 levels configured, 2 with boundary data,
61 municipalities catalogued without geometry" is the honest sentence, and it
is computable from what ships in the app.

Pure where it matters: :func:`catalogued`, :func:`depth_row` and
:func:`matrix` take their inputs as arguments, so the whole table can be tested
without a database. :func:`geometry_levels` is the one function that reads a
site, and it is optional at call time.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

from siraj_research.admin_level_names import level_label
from siraj_research.country_admin_config import (
    COUNTRY_ADMIN_CONFIG,
    get_country_config,
    is_country_configured,
)

REFERENCE_DIR = Path(__file__).with_name("setup") / "reference_data"

#: Reference files → the level they populate.
CATALOGUE_FILES: tuple[tuple[str, int], ...] = (
    ("governorates.json", 1),
    ("districts.json", 2),
    ("admin_units.json", None),  # carries its own "level" key
)

UNIT_LEVELS = {"municipality": 3, "village": 4, "community": 5}

#: Level → the DocType that stores it (the app's generic containers).
LEVEL_DOCTYPE = {
    1: "Governorate",
    2: "District",
    3: "Municipality",
    4: "Village",
    5: "Community",
}

#: Level → the Link field that points at the parent DocType.
LEVEL_PARENT_FIELD = {
    1: "country",
    2: "governorate",
    3: "district",
    4: "municipality",
    5: "village",
}


def _country_of(code: Any) -> str:
    return str(code or "").strip().upper()[:2]


@lru_cache(maxsize=1)
def catalogued() -> dict[str, dict[int, int]]:
    """``{country: {level: count}}`` from the reference data that ships here."""
    counts: dict[str, dict[int, int]] = {}
    for filename, fixed_level in CATALOGUE_FILES:
        path = REFERENCE_DIR / filename
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for row in rows:
            if fixed_level is None:
                level = UNIT_LEVELS.get(str(row.get("level") or "").lower())
            else:
                level = fixed_level
            if not level:
                continue
            code = row.get("country") or row.get("code") or ""
            country = str(code).strip().upper()[:2]
            if not country:
                continue
            counts.setdefault(country, {})
            counts[country][level] = counts[country].get(level, 0) + 1
    return counts


def declared_levels(country_code: Any) -> list[dict[str, Any]]:
    """The levels this country's configuration names, in order."""
    cfg = get_country_config(country_code)
    levels = []
    for level in cfg.get("levels") or []:
        boundary = level.get("boundary_level")
        levels.append({
            "level": int(boundary) if boundary is not None else None,
            "id": level.get("id"),
            "label": level.get("label_en"),
            "doctype": level.get("doctype"),
        })
    return levels


def depth_row(country_code: Any, geometry_levels: Iterable[int] | None = None,
              reached: int | None = None) -> dict[str, Any]:
    """One country's depth facts. ``geometry_levels`` comes from the site.

    ``proof_depth`` is what containment can prove (the deepest bundled
    boundary); ``frontier`` is the first level below it, with the two reasons
    the app might stop there: no boundary, and — separately — no records
    either.
    """
    code = _country_of(country_code)
    configured = is_country_configured(code)
    declared = declared_levels(code)
    declared_numeric = [lv["level"] for lv in declared if lv["level"] is not None]
    geo = sorted({int(v) for v in (geometry_levels or [])})
    cat = catalogued().get(code, {})

    proof_depth = max(geo) if geo else 0
    # A country can skip a level: below a Dutch province comes the municipality.
    deeper = [level for level in declared_numeric if level > proof_depth]
    frontier_level = min(deeper) if configured and deeper else proof_depth + 1
    frontier_label = level_label(code, frontier_level)[0] if configured else None
    frontier_cat = cat.get(frontier_level, 0)
    frontier_declared = frontier_level in declared_numeric

    frontier = {
        "level": frontier_level,
        "label": frontier_label,
        "catalogued": frontier_cat,
        "declared": frontier_declared,
        "geometry": frontier_level in geo,
        "reason": ("no_geometry" if frontier_cat or frontier_declared
                   else "no_geometry_and_no_records"),
    }

    beyond = {str(lv): cat[lv] for lv in sorted(cat) if lv > proof_depth}
    return {
        "country": code,
        "configured": configured,
        "declared": declared_numeric,
        "declared_labels": [lv["label"] for lv in declared],
        "catalogued": {str(lv): cat[lv] for lv in sorted(cat)},
        "geometry_levels": geo,
        "proof_depth": proof_depth,
        "reached": reached,
        "frontier": frontier,
        "beyond_frontier": beyond,
        "beyond_frontier_total": sum(beyond.values()),
    }


def matrix(countries: Iterable[str] | None = None,
           geometry: dict[str, Iterable[int]] | None = None,
           reached: dict[str, int] | None = None) -> dict[str, Any]:
    """The full table: configured countries first, then any others asked for."""
    geometry = geometry or {}
    reached = reached or {}
    codes = list(countries) if countries else list(COUNTRY_ADMIN_CONFIG)
    rows = [depth_row(code, geometry.get(_country_of(code)),
                      reached.get(_country_of(code))) for code in codes]
    rows.sort(key=lambda r: (not r["configured"], r["country"]))

    cat = catalogued()
    return {
        "rows": rows,
        "totals": {
            "countries_in_catalogue": len(cat),
            "countries_with_geometry": len([c for c, lv in geometry.items() if lv]),
            "max_geometry_level": max((max(v) for v in geometry.values() if v), default=0),
            "max_catalogued_level": max((max(v) for v in cat.values() if v), default=0),
        },
        "levels": {
            "1": "first-level division (governorate, province, prefecture, …)",
            "2": "second-level (district, county, department, …)",
            "3": "municipality / city / sub-district",
            "4": "village / ward / locality",
            "5": "community / neighbourhood",
        },
        "notes": [
            "Declared levels come from each country's configuration; they describe "
            "the form, not a capability.",
            "Catalogued counts are the reference records that ship with the app "
            "(codes and bilingual labels only — no geometry).",
            "A click can only prove a level that has a bundled boundary; below "
            "that it can name the nearest record, and says so.",
        ],
    }


# ---------------------------------------------------------------------------
# Site-backed helpers (optional at call time)
# ---------------------------------------------------------------------------

_LEVEL_CACHE: dict[tuple, list[int]] = {}


def geometry_levels_for(country_code: Any, fresh: bool = False) -> list[int]:
    """Which levels of this country have a bundled polygon, as a short list.

    Level 0 is the country outline itself; 1..5 are the units beneath it. The
    test is deliberately prefix-based (``PS-%``) so it does not depend on the
    Country Link being populated in a particular way.
    """
    code = _country_of(country_code)
    if not code:
        return []
    levels: list[int] = []
    try:  # pragma: no cover - bench only
        import frappe

        # Every import raises the version of its dataset.
        versions = frappe.get_all("Boundary Dataset", pluck="index_version", order_by="name")
        key = (code, frappe.local.site, *versions)
        if not fresh and key in _LEVEL_CACHE:
            return list(_LEVEL_CACHE[key])
        if frappe.db.exists("Admin Boundary", {"pcode": code}):
            levels.append(0)
        for level in range(1, 6):
            if frappe.db.exists("Admin Boundary",
                                {"pcode": ["like", f"{code}-%"], "level": level}):
                levels.append(level)
    except Exception:
        return []
    _LEVEL_CACHE[key] = levels
    return list(levels)


def geometry_map(dataset: str | None = None) -> dict[str, list[int]]:
    """``{country: [levels]}`` for every boundary row on the site, in one read."""
    result: dict[str, list[int]] = {}
    try:  # pragma: no cover - bench only
        import frappe

        filters: dict[str, Any] = {}
        if dataset:
            filters["dataset"] = dataset
        rows = frappe.get_all("Admin Boundary", filters=filters,
                              fields=["pcode", "level"], limit_page_length=0)
    except Exception:
        return result
    for row in rows:
        code = _country_of(row.get("pcode"))
        if not code:
            continue
        level = int(row.get("level") or 0)
        result.setdefault(code, set()).add(level)
    return {code: sorted(levels) for code, levels in result.items()}


def clear_cache() -> None:
    """Drop the per-country cache (tests, and after an import)."""
    _LEVEL_CACHE.clear()
