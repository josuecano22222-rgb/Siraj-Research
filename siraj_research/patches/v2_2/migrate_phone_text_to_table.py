"""Move legacy free-text phone values into the Person Phone Number table.

Before this change, ``Person.phone_numbers`` was a ``Small Text`` field
holding one mobile number per line. It is now a child table
(``Person Phone Number``) so each number can carry its normalized form,
provider, type and primary flag.

This patch runs ``[pre_model_sync]`` — before Frappe's model sync drops the
old ``phone_numbers`` column — so the stored lines can still be read. For
each Person it splits the old text on newlines, normalises each line, and
appends a ``Person Phone Number`` child row. It is a clean no-op on a site
with no phone data (the project ships no records), and idempotent: a second
run finds no legacy text left to migrate.

Primary flags are NOT guessed: the old free-text field had no notion of a
primary number, so migrated rows are left non-primary. The "one primary"
rule is enforced by the controller on the next edit, per the design contract.

Only the Person-level ``phone_numbers`` field is migrated. The spouse /
father / mother / child-table phone fields are untouched by this change.
"""

from __future__ import annotations

import frappe

from siraj_research.utils.phone import normalize_phone


def _legacy_column_exists() -> bool:
    """Whether the old phone_numbers column is still present on Person."""
    return frappe.db.column_exists("Person", "phone_numbers")


def execute():
    if not _legacy_column_exists():
        # Already migrated (or the column never existed). Nothing to do.
        print("SIRAJ phone migration: no legacy phone_numbers column; nothing to do")
        return 0

    migrated = 0
    skipped = 0
    for name in frappe.get_all("Person", pluck="name", order_by="name"):
        legacy = frappe.db.get_value("Person", name, "phone_numbers") or ""
        if not str(legacy).strip():
            skipped += 1
            continue

        parent = frappe.get_doc("Person", name)
        # Already has phone rows? Don't duplicate what a prior run inserted.
        if parent.get("phone_table"):
            skipped += 1
            continue

        rows = []
        seen = set()
        for raw in str(legacy).splitlines():
            raw = raw.strip()
            if not raw:
                continue
            normalized = normalize_phone(raw)
            if normalized is None or normalized in seen:
                continue
            seen.add(normalized)
            rows.append({
                "phone_number": raw,
                "normalized_number": normalized,
                "phone_type": "Mobile",
                "is_primary": 0,
            })

        if not rows:
            skipped += 1
            continue

        for row in rows:
            parent.append("phone_table", row)
        parent.save(ignore_permissions=True)
        # The legacy column is dropped by model sync right after this patch.
        frappe.db.set_value("Person", name, {"phone_numbers": None}, update_modified=False)
        migrated += 1

    frappe.db.commit()
    print(
        f"SIRAJ phone migration: {migrated} person(s) migrated, {skipped} skipped"
    )
    return migrated
