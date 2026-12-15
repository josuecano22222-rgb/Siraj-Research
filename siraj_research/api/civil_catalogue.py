# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Civil catalogue endpoints: what the bundle holds, and storing it.

The app ships 421 822 municipal records from openadmindata.org (CC BY 4.0) as a
compressed offline pack — 194 countries, every level the source publishes. These
four endpoints expose the same truth the bench commands print, so a desk user
can see coverage for a country, preview a store, and (for a small country) run
it, without leaving the form.

Deliberate limits
-----------------
* ``coverage`` and ``levels`` are read-only and cheap (five GROUP BYs total).
* ``preview`` is a dry run: it computes every row, writes none, and is open to
  the same readers as ``coverage``.
* ``run`` refuses a country larger than :data:`MAX_INLINE_ROWS`. 88 000 rows in
  an HTTP request is not an import, it is a timeout; those countries are stored
  by ``bench --site <site> siraj-research civil-catalogue-import``, which commits
  per 100-row chunk and can be re-run safely.
"""

from __future__ import annotations

import frappe

from siraj_research import civil_catalogue as catalogue

#: Beyond this, ``run`` points at the bench command instead of tying up a worker.
MAX_INLINE_ROWS = 5000

#: Everything the app can place, in hierarchy order, for the UI to explain.
SIRAJ_LEVELS = (
    {"level": 1, "doctype": "Governorate", "parent": "Country"},
    {"level": 2, "doctype": "District", "parent": "Governorate"},
    {"level": 3, "doctype": "Municipality", "parent": "District"},
    {"level": 4, "doctype": "Village", "parent": "Municipality"},
    {"level": 5, "doctype": "Community", "parent": "Village"},
)


def _require_reader():
    """Anyone who may read geography may read its coverage."""
    if frappe.session.user == "Guest" or not frappe.has_permission("Country", "read"):
        frappe.throw("Not permitted to read the civil catalogue.", frappe.PermissionError)


def _require_administrator():
    if frappe.session.user == "Guest" or not frappe.has_permission("Country", "write"):
        frappe.throw("Administrator role required to store catalogue data.",
                     frappe.PermissionError)


def _levels_arg(raw) -> set[int] | None:
    """``"1,2"`` or ``[1, 2]`` or ``None`` -> ``{1, 2}`` or ``None``."""
    if raw in (None, "", [], ()):
        return None
    if isinstance(raw, str):
        raw = [part.strip() for part in raw.split(",") if part.strip()]
    wanted = set()
    for value in raw:
        try:
            number = int(value)
        except (TypeError, ValueError):
            frappe.throw(f"Not a level: {value!r}", frappe.ValidationError)
        if number not in catalogue.LEVEL_DOCTYPE:
            frappe.throw(f"SIRAJ has no level {number}.", frappe.ValidationError)
        wanted.add(number)
    return wanted or None


def _trim(report: dict) -> dict:
    """A country report without the per-row bookkeeping the UI never shows."""
    keep = ("country", "country_document", "created", "matched", "updated",
            "skipped", "orphans", "unmapped", "dry_run", "place_orphans",
            "error", "hint", "failures")
    trimmed = {key: report.get(key) for key in keep if key in report}
    trimmed["by_level"] = report.get("by_level") or {}
    trimmed["matched_by"] = report.get("matched_by") or {}
    trimmed["conflicts"] = (report.get("conflicts") or [])[:5]
    return trimmed


@frappe.whitelist(methods=["GET"])
def coverage(country: str | None = None):
    """What the pack publishes versus what this site stores, per country.

    ``country="PS"`` narrows it to one row (the Country form does this); with no
    argument you get every country, each with published/stored counts per level
    and the shortfall, which is the number that actually matters.
    """
    _require_reader()
    wanted = [country.strip().upper()] if country else None
    table = catalogue.status(wanted)
    rows = []
    for row in table["countries"]:
        rows.append({
            "country": row["country"],
            "country_document": row["country_document"],
            "published": row["published"],
            "placeable": row["placeable"],
            "stored": row["stored_total"],
            "stored_placeable": row["stored_placeable"],
            "missing": row["missing"],
            "surplus": row["surplus"],
            "surplus_total": row["surplus_total"],
            "complete": bool(row["placeable"]) and row["missing"] == 0,
            "counts": row["catalogue"].get("counts") or {},
            "stored_by_level": row["stored"],
            "mapping": row["mapping"],
            "unmapped": row["unmapped"],
            "levels": row["catalogue"].get("levels") or {},
        })
    return {
        "pack": table["pack"],
        "licence": catalogue.manifest().get("licence"),
        "attribution": table.get("attribution") or catalogue.attribution(),
        "verify": table["verify"],
        "levels": list(SIRAJ_LEVELS),
        "totals": table["totals"],
        "countries": rows,
    }


@frappe.whitelist(methods=["GET"])
def levels():
    """The source's own level names, so nobody has to guess what "Shiyakha" is."""
    _require_reader()
    table = []
    for code, meta in sorted(catalogue.countries().items()):
        vocabulary = meta.get("levels") or {}
        mapping, unmapped = catalogue.level_map(code, vocabulary)
        table.append({
            "country": code,
            "name_en": meta.get("name_en"),
            "records": meta.get("records"),
            "vocabulary": vocabulary,
            "mapping": {str(k): v for k, v in mapping.items()},
            "unmapped": unmapped,
        })
    return {"levels": list(SIRAJ_LEVELS), "countries": table}


@frappe.whitelist(methods=["POST"])
def preview(country: str, levels=None):
    """Compute exactly what storing ``country`` would do — and write nothing."""
    _require_reader()
    if not country:
        frappe.throw("A country code is required.", frappe.ValidationError)
    # A dry run writes nothing, so it is a read: any reader may ask.
    return _trim(catalogue.import_country(country.strip().upper(),
                                          levels=_levels_arg(levels), dry_run=True,
                                          commit_chunks=False))


@frappe.whitelist(methods=["POST"])
def run(country: str, levels=None, create_countries: int = 0, place_orphans: int = 0):
    """Store one country's catalogue rows (administrators, small countries).

    Re-running is safe: identity comes from the source id and then from the name,
    so a second run matches what the first one wrote instead of duplicating it.
    """
    _require_administrator()
    if not country:
        frappe.throw("A country code is required.", frappe.ValidationError)
    code = country.strip().upper()
    meta = catalogue.countries().get(code)
    if not meta:
        frappe.throw(f"{code} is not in the civil catalogue.", frappe.ValidationError)
    if int(meta.get("records") or 0) > MAX_INLINE_ROWS:
        frappe.throw(
            f"{code} publishes {meta['records']} records: too many for a web request. "
            f"Run: bench --site {frappe.local.site} siraj-research "
            f"civil-catalogue-import --country {code}",
            frappe.ValidationError,
        )
    report = catalogue.import_country(code, levels=_levels_arg(levels),
                                      create_countries=bool(int(create_countries)),
                                      place_orphans=bool(int(place_orphans)),
                                      commit_chunks=False)
    return _trim(report)
