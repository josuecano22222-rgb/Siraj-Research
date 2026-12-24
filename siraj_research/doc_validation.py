# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Rules shared by several DocTypes: period order and rules spanning several rows."""

from __future__ import annotations

import frappe

#: (earlier, later) field pairs. A DocType is checked for the pairs it defines.
PERIOD_FIELDS = (
	("start_date", "end_date"),
	("assigned_date", "relieved_date"),
	("founded_date", "closed_date"),
	("birth_date", "death_date"),
)


def validate_period_order(doc, method: str | None = None) -> None:
	"""Reject a period that ends before it starts (wired for all scoped DocTypes).

	Document dates are ``str`` when they come from a form or the API and
	``date`` when they come from the database, so they must never be compared
	directly. Frappe's helper converts both sides.
	"""
	for earlier, later in PERIOD_FIELDS:
		doc.validate_from_to_dates(earlier, later)


def lock_for_rule_check(doctype: str, name: str | None) -> None:
	"""Serialise concurrent saves that check one rule across several rows.

	The caller must follow this with a *locking* read of those rows: under
	MariaDB's REPEATABLE READ a plain read still shows the transaction's old
	snapshot, even after waiting for this lock.

	An UPDATE that changes nothing locks the record like ``for_update``. PostgreSQL
	needs it: at REPEATABLE READ it never shows the rows that somebody stored
	meanwhile, but it stops a transaction that updates a record which another one
	updated. ``database.read_latest_in_request`` spares the users that error.
	"""
	if name:
		table = frappe.qb.DocType(doctype)
		frappe.qb.update(table).set(table.modified, table.modified).where(table.name == name).run()
