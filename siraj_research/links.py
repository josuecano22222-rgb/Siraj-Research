# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Find — and repair — Link values that point at a document that does not exist.

Frappe stores a Link as text. Nothing checks it on read, and ``bulk_insert`` does
not check it on write, so a site can hold a `Place` whose ``governorate`` is
``IL-D`` from a dataset that was imported, renamed or removed. The form then says
"Governorate: IL-D did not match any results." on every open, and the map's
extent lookup is asked about a unit that is not there.

Two outcomes are possible, and this module keeps them apart:

* **repointable** — the value is the ``pcode`` or ``code`` of a row that exists,
  so the Link can be pointed at that row's docname. A fact, not a guess.
* **dangling** — nothing in the target table answers to it. Only an operator can
  decide what it should have been, so this is reported, never rewritten silently.
"""

from __future__ import annotations

import json
from pathlib import Path

try:  # pragma: no cover - exercised inside a bench
    import frappe
except Exception:  # pragma: no cover - pure tests
    frappe = None

#: The DocTypes an administrative Link can point at.
HIERARCHY = ("Country", "Governorate", "District", "Municipality", "Village", "Community")

#: At most this many offending rows are named per field; the count is exact.
SAMPLE = 5


def link_fields() -> list[tuple[str, str, str]]:
    """Every ``(doctype, fieldname, target)`` the app defines, read from its JSON.

    Read from the app's own DocType files rather than a hand-written list: a new
    administrative field is covered the day it is added, and a field that was
    removed stops being reported.
    """
    if frappe is None:  # pragma: no cover - pure tests
        return []
    base = Path(frappe.get_app_path("siraj_research", "siraj_research"))
    found: list[tuple[str, str, str]] = []
    for path in sorted(base.glob("doctype/*/*.json")):
        try:
            payload = json.loads(path.read_text("utf-8"))
        except Exception:  # pragma: no cover - unreadable JSON is not a finding
            continue
        doctype = payload.get("name")
        if not doctype:
            continue
        for field in payload.get("fields") or []:
            target = field.get("options")
            if field.get("fieldtype") == "Link" and target in HIERARCHY:
                found.append((doctype, field["fieldname"], target))
    return found


def _names(doctype: str) -> set[str]:
    """Every docname in a table. ``pluck`` where available, dicts otherwise."""
    try:
        raw = frappe.get_all(doctype, pluck="name", limit_page_length=0)
    except Exception:  # pragma: no cover - older call shapes
        raw = frappe.get_all(doctype, fields=["name"], limit_page_length=0)
    names: set[str] = set()
    for item in raw or []:
        names.add(item if isinstance(item, str) else str((item or {}).get("name") or ""))
    names.discard("")
    return names


def _codes(doctype: str, values: set[str]) -> dict[str, str]:
    """Which dangling values are a ``pcode``/``code`` of a row that *does* exist."""
    if not values:
        return {}
    resolved: dict[str, str] = {}
    for column in ("pcode", "code"):
        try:
            rows = frappe.get_all(doctype, filters={column: ["in", sorted(values)]},
                                  fields=["name", column], limit_page_length=0)
        except Exception:  # pragma: no cover - a DocType without the column
            continue
        for row in rows or []:
            value = row.get(column)
            if value and row.get("name"):
                resolved.setdefault(str(value), str(row["name"]))
    return resolved


def _scan(doctypes: list[str] | None = None) -> list[dict]:
    """Every offending field with its rows, its values and what can be re-pointed."""
    wanted = {doctype for doctype in (doctypes or [])} or None
    links = [link for link in link_fields() if not wanted or link[0] in wanted]

    targets: dict[str, set[str]] = {}
    by_doctype: dict[str, list[tuple[str, str]]] = {}
    for doctype, fieldname, target in links:
        by_doctype.setdefault(doctype, []).append((fieldname, target))
        targets.setdefault(target, _names(target))

    findings: list[dict] = []
    for doctype, fields in by_doctype.items():
        try:
            rows = frappe.get_all(doctype, fields=["name", *(field for field, _ in fields)],
                                  limit_page_length=0)
        except Exception:  # pragma: no cover - a table that cannot be read
            continue
        for fieldname, target in fields:
            offending = [(str(row.get("name")), str(row.get(fieldname)))
                         for row in rows or []
                         if row.get(fieldname) and str(row.get(fieldname)) not in targets[target]]
            if not offending:
                continue
            values = {value for _, value in offending}
            fixes = _codes(target, values)
            findings.append({
                "doctype": doctype, "field": fieldname, "target": target,
                "rows": len(offending), "values": len(values),
                "repointable": len(fixes), "dangling": len(values) - len(fixes),
                "rows_sample": [{"row": name, "value": value,
                                 "repoint_to": fixes.get(value)}
                                for name, value in offending[:SAMPLE]],
                "offending": offending, "fixes": fixes,
            })
    return findings


def _public(findings: list[dict]) -> dict:
    """The JSON a command prints: counts and a sample, never a whole table."""
    return {
        "checked": len(link_fields()),
        "findings": [{key: value for key, value in item.items()
                      if key not in ("offending", "fixes")} for item in findings],
        "rows_affected": sum(item["rows"] for item in findings),
        "repointable": sum(item["repointable"] for item in findings),
        "dangling": sum(item["dangling"] for item in findings),
    }


def audit(doctypes: list[str] | None = None) -> dict:
    """Report every administrative Link that points at nothing, per field."""
    if frappe is None:  # pragma: no cover - pure tests
        raise RuntimeError("frappe is not available")
    return _public(_scan(doctypes))


def repair(doctypes: list[str] | None = None, *, apply: bool = False,
           clear: bool = False) -> dict:
    """Re-point what is provable, and (with ``clear``) unset what is not.

    ``apply=False`` is a rehearsal: the same work is described and nothing is
    written. A value that is the ``pcode``/``code`` of a real document is
    re-pointed at that document's name; a value that answers to nothing is unset
    only when the operator asks for ``clear``, and never invented.
    """
    findings = _scan(doctypes)
    report = _public(findings)
    report["apply"] = bool(apply or clear)
    report["repointed"] = 0
    report["cleared"] = 0
    report["would_repoint"] = sum(item["repointable"] for item in findings)
    report["would_clear"] = sum(item["dangling"] for item in findings) if clear else 0
    if not report["apply"]:
        return report

    for item in findings:
        doctype, fieldname = item["doctype"], item["field"]
        fixes = item["fixes"]
        for row_name, value in item["offending"]:
            target = fixes.get(value)
            if target:
                frappe.db.set_value(doctype, row_name, {fieldname: target},
                                    update_modified=False)
                report["repointed"] += 1
            elif clear:
                frappe.db.set_value(doctype, row_name, {fieldname: None},
                                    update_modified=False)
                report["cleared"] += 1
    try:
        frappe.db.commit()
    except Exception:  # pragma: no cover - defensive
        pass
    return report
