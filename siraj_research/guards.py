# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Refuse to migrate a database this checkout is too old to understand.

Frappe's schema sync makes the database look like the *code*: a column the code
does not define is dropped, with its data, and a field whose type got smaller is
altered. That is correct when the checkout is the version the database was
written by, and destructive when it is not.

On 2026-12-03 a bench app directory was switched to a branch left over from the
2.2.0 era while the site held a 2.9.1 database. `bench --site site1.local
migrate` then tried to turn `tabAdmin Boundary.area_m2` (a bigint holding square
metres) back into `decimal(21,9)`, which overflows above 1 000 000 km²::

    MySQLdb.DataError: (1264, "Out of range value for column 'area_m2' at row 2")

That one failed, so no harm was done. The next stale checkout may drop columns
instead of overflowing on them, and nothing would stop it.
"""

from __future__ import annotations

import json
from pathlib import Path

import frappe

#: The tables the geo layers and the civil catalogue write to. A checkout that
#: predates the columns on these tables is not the checkout this database wants.
GUARDED_DOCTYPES = (
    "Country",
    "Admin Boundary",
    "Governorate",
    "District",
    "Municipality",
    "Village",
    "Community",
)

#: Columns every table has whatever the DocType says — never evidence of staleness.
STANDARD_COLUMNS = frozenset({
    "name", "owner", "creation", "modified", "modified_by", "docstatus", "idx",
    "_user_tags", "_comments", "_assign", "_liked_by", "_seen",
})

#: One removed field is a normal edit. Three at once means the code is from
#: another release, not another commit.
TOLERANCE = 2


def code_fields(doctype: str) -> set[str] | None:
    """The columns this checkout's JSON defines for a DocType, or ``None``.

    ``None`` means "cannot tell" — a missing or unreadable file must never block
    a migration.
    """
    slug = doctype.lower().replace(" ", "_")
    try:
        base = Path(frappe.get_app_path("siraj_research", "siraj_research"))
        payload = json.loads((base / "doctype" / slug / f"{slug}.json").read_text("utf-8"))
    except Exception:
        return None
    return {field["fieldname"] for field in payload.get("fields") or [] if field.get("fieldname")}


def custom_columns(doctype: str) -> set[str]:
    """Columns a site added itself — somebody's work, not evidence of staleness."""
    try:
        rows = frappe.db.sql("select fieldname from `tabCustom Field` where dt = %s",
                             (doctype,), as_list=True)
    except Exception:
        return set()
    return {str(row[0]) for row in rows if row and row[0]}


def stale_columns() -> list[tuple[str, list[str]]]:
    """Tables holding columns this checkout would drop, with those columns.

    Only tables that already have rows are considered: an empty table can lose a
    column for free, and a half-built site must not be blocked by nothing.
    """
    stale: list[tuple[str, list[str]]] = []
    for doctype in GUARDED_DOCTYPES:
        try:
            if not frappe.db.table_exists(doctype):
                continue
            stored = set(frappe.db.get_table_columns(doctype)) - STANDARD_COLUMNS
        except Exception:
            continue
        defined = code_fields(doctype)
        if defined is None:
            continue
        extra = sorted(stored - defined - custom_columns(doctype))
        if len(extra) <= TOLERANCE:
            continue
        try:
            if not frappe.db.count(doctype):
                continue
        except Exception:
            continue
        stale.append((doctype, extra))
    return stale


def before_migrate() -> None:
    """Stop a migrate whose code is older than the database.

    Runs in Frappe's ``pre_schema_updates``, before any DocType is synced, so a
    refusal costs nothing but the wait.
    """
    if frappe.conf.get("allow_siraj_downgrade"):
        return
    stale = stale_columns()
    if not stale:
        return
    lines = [f"{doctype}: {', '.join(columns[:6])}"
             + (" …" if len(columns) > 6 else "")
             for doctype, columns in stale[:4]]
    frappe.throw(
        "This checkout is older than the database it is migrating.\n\n"
        "Its DocType definitions do not contain these columns, which hold data "
        "in the site:\n\n  " + "\n  ".join(lines) + "\n\n"
        "Frappe's schema sync would drop them (or fail altering a column whose "
        "type got smaller). Nothing has been changed: this check runs before "
        "the first DocType is synced.\n\n"
        "Put the app directory on the release the site was built with, then "
        "migrate again:\n\n"
        "  cd ~/frappe-bench/apps/siraj_research\n"
        "  REMOTE=$(git remote | head -1)\n"
        "  git fetch \"$REMOTE\"\n"
        "  git status --short            # must be empty\n"
        "  git reset --hard \"$REMOTE/main\"   # or the release branch this site was built from\n"
        "  grep -n '__version__' siraj_research/__init__.py\n\n"
        "If you really mean to migrate backwards, record that decision first:\n\n"
        "  bench --site <site> set-config allow_siraj_downgrade 1",
        frappe.ValidationError,
    )
