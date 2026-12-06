# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Read-only audit of the world dataset's Country links.

The world pack ships ISO 3166-1 codes, not Frappe ``Country`` documents. A row
whose country cannot be resolved keeps its polygon and its names but leaves
``country`` empty — the polygon is still true, and writing ``"PS"`` into a Link
would be an invalid reference. This module answers, without writing anything:

* how many polygons exist and how many carry a Country link;
* which polygons reference a Country document that does not exist (orphans);
* which ISO codes cannot be matched at all, and how many units each covers;
* where a resolved Country's own ``code`` disagrees with the P-code prefix —
  the case where a link exists but says the wrong country.

Nothing here creates a Country record. Whether an unmatched territory *should*
exist as a Country document is a data-governance decision, so the audit reports
it and stops.
"""
from __future__ import annotations

import re

try:  # pragma: no cover - exercised inside a bench
    import frappe
except Exception:  # pragma: no cover - pure tests
    frappe = None  # type: ignore[assignment]

from siraj_research.world_pack import DATASET_CODE

ISO2 = re.compile(r"^([A-Z]{2})(?:[-:]|$)")


def _iso2(pcode) -> str | None:
    match = ISO2.match(str(pcode or "").strip().upper())
    return match.group(1) if match else None


def _fetch_rows(dataset: str) -> list[dict]:
    return list(frappe.get_all(
        "Admin Boundary",
        filters={"dataset": dataset},
        fields=["pcode", "level", "country", "name_en"],
        limit_page_length=0,
    ) or [])


def _fetch_countries() -> dict[str, str]:
    """Country document name → its ISO code (may be empty)."""
    rows = frappe.get_all("Country", fields=["name", "code"], limit_page_length=0) or []
    return {row.get("name"): (row.get("code") or "").strip().upper()
            for row in rows if row.get("name")}


def audit(dataset: str = DATASET_CODE, sample: int = 4) -> dict:
    """Classify every polygon's Country link. Pure read: no writes, no commits."""
    if frappe is None:
        return {"dataset": dataset, "available": False,
                "reason": "frappe is not importable outside a bench"}

    rows = _fetch_rows(dataset)
    if not rows:
        return {
            "dataset": dataset,
            "available": False,
            "reason": "dataset has no rows — run install-world-pack first",
            "total": 0,
        }

    countries = _fetch_countries()          # name → code
    codes_present = {code for code in countries.values() if code}

    with_country = missing = 0
    orphans: list[dict] = []
    matched = 0
    unmatched: dict[str, dict] = {}
    mismatched: list[dict] = []

    for row in rows:
        country = (row.get("country") or "").strip()
        iso = _iso2(row.get("pcode"))
        if not country:
            missing += 1
            if iso and iso not in codes_present:
                entry = unmatched.setdefault(iso, {
                    "code": iso, "polygons": 0, "levels": set(), "samples": [],
                    "names": set(),
                })
                entry["polygons"] += 1
                entry["levels"].add(int(row.get("level") or 0))
                entry["names"].add(row.get("name_en"))
                if len(entry["samples"]) < sample:
                    entry["samples"].append(row.get("pcode"))
            continue
        with_country += 1
        if country not in countries:
            orphans.append({
                "pcode": row.get("pcode"), "level": row.get("level"),
                "country": country, "code": iso,
                "action": "country_document_missing",
            })
            continue
        matched += 1
        country_code = countries.get(country) or ""
        if iso and country_code and country_code != iso:
            mismatched.append({
                "pcode": row.get("pcode"), "level": row.get("level"),
                "country": country, "country_code": country_code, "pcode_code": iso,
                "action": "link_names_a_different_country",
            })

    unmatched_list = []
    for entry in sorted(unmatched.values(), key=lambda e: (-e["polygons"], e["code"])):
        unmatched_list.append({
            "code": entry["code"],
            "polygons": entry["polygons"],
            "levels": sorted(entry["levels"]),
            "samples": entry["samples"],
            "names": sorted(n for n in entry["names"] if n)[:sample],
            "action": "no_country_document_for_this_iso_code",
        })

    table = []
    for item in mismatched:
        table.append({
            "administrative_record": f"{item['pcode']} ({item.get('level')})",
            "country_code": item["pcode_code"],
            "resolved_country": item["country"],
            "link_status": "mismatch",
            "recommended_action": item["action"],
        })
    for item in orphans[:50]:
        table.append({
            "administrative_record": f"{item['pcode']} ({item['level']})",
            "country_code": item["code"],
            "resolved_country": item["country"],
            "link_status": "orphan",
            "recommended_action": item["action"],
        })
    for item in unmatched_list:
        table.append({
            "administrative_record": f"{item['code']} × {item['polygons']} "
                                     f"({', '.join(item['samples'])})",
            "country_code": item["code"],
            "resolved_country": None,
            "link_status": "unmatched_code",
            "recommended_action": item["action"],
        })

    return {
        "dataset": dataset,
        "available": True,
        "total": len(rows),
        "level_0": sum(1 for row in rows if int(row.get("level") or 0) == 0),
        "level_1": sum(1 for row in rows if int(row.get("level") or 0) == 1),
        "with_country": with_country,
        "matched_country": matched,
        "missing_country": missing,
        "orphan_country": len(orphans),
        "clean": missing == 0 and not orphans and not mismatched,
        "unmatched_codes": unmatched_list,
        "mismatched": mismatched,
        "table": table,
        "country_documents": len(countries),
        "notes": [
            "An unmatched ISO code is not a bug by itself: some Natural Earth "
            "entities have no ISO 3166-1 code and no Country document.",
            "This audit writes nothing; creating a Country record is an "
            "operator decision, not an import side effect.",
        ],
    }
