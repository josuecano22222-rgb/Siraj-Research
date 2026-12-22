"""Shared guard for retiring the 14 legacy relationship pair DocTypes.

The pair DocTypes (``Person Event``, ``Siraj Event Person`` and so on) were
replaced by the single ``Relationship`` DocType. Their rows are NOT copied,
migrated, merged or moved into ``Relationship`` or any other table. The two
patches that use this module only refuse to proceed while legacy data exists:

* ``retire_legacy_pair_doctypes`` deletes DocType metadata, but only when every
  legacy table is empty, including the ``Evidence`` and ``External Identifier``
  child rows that carry ``parenttype`` equal to a legacy name;
* ``drop_legacy_pair_tables`` drops the physical tables after the same check.

Any site that still holds legacy rows fails the upgrade with a message listing
the exact counts. Nothing is deleted or transferred automatically; that
requires an explicit, authorised data decision (see the removal report).
"""

from __future__ import annotations

import frappe

LEGACY_PAIR_DOCTYPES = (
	"Person Event",
	"Person Institution",
	"Person Location",
	"Person Military Unit",
	"Institution Event",
	"Institution Location",
	"Institution Military Unit",
	"Siraj Event Person",
	"Siraj Event Institution",
	"Siraj Event Location",
	"Siraj Event Military Unit",
	"Military Unit Event",
	"Military Unit Institution",
	"Military Unit Location",
)

# Shared child tables. Only rows whose parenttype is a legacy name are counted.
LEGACY_CHILD_TABLES = ("Evidence", "External Identifier")


def legacy_row_report() -> dict:
	"""Return rows that still exist for each legacy DocType and its children.

	Keys are ``"<DocType>"`` for parent tables and ``"<child>:<DocType>"`` for
	child rows. Empty entries are omitted, so an empty dict means it is safe.
	"""
	found: dict[str, int] = {}
	for doctype in LEGACY_PAIR_DOCTYPES:
		if frappe.db.table_exists(doctype, cached=False):
			count = int(frappe.db.sql(f"SELECT COUNT(*) FROM `tab{doctype}`")[0][0] or 0)
			if count:
				found[doctype] = count
		for child in LEGACY_CHILD_TABLES:
			if not frappe.db.table_exists(child, cached=False):
				continue
			count = int(
				frappe.db.sql(
					f"SELECT COUNT(*) FROM `tab{child}` WHERE `parenttype` = %s",
					doctype,
				)[0][0]
				or 0
			)
			if count:
				found[f"{child}:{doctype}"] = count
	return found


def assert_no_legacy_rows(step: str) -> None:
	"""Raise without changing anything if any legacy row remains."""
	found = legacy_row_report()
	if found:
		details = ", ".join(f"{key}={count}" for key, count in sorted(found.items()))
		raise RuntimeError(
			f"{step}: refusing to continue because legacy relationship rows remain "
			f"({details}). Rows are never copied into Relationship. Export and "
			"review them on a disposable copy, then obtain an explicit data-removal "
			"decision before deleting them. See the removal report."
		)


def referencing_link_fields() -> list[str]:
	"""Return fields in other DocTypes that still link to a legacy name."""
	placeholders = ", ".join(["%s"] * len(LEGACY_PAIR_DOCTYPES))
	rows = frappe.db.sql(
		f"""
		SELECT `parent`, `fieldname`
		FROM `tabDocField`
		WHERE `fieldtype` IN ('Link', 'Table', 'Table MultiSelect', 'Dynamic Link')
		  AND `options` IN ({placeholders})
		  AND `parent` NOT IN ({placeholders})
		""",
		LEGACY_PAIR_DOCTYPES + LEGACY_PAIR_DOCTYPES,
	)
	return [f"{parent}.{fieldname}" for parent, fieldname in rows]
