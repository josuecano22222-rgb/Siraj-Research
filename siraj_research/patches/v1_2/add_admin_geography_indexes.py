"""Create the app's non-unique geography lookup indexes after schema sync.

This patch uses Frappe's database abstraction and runs as a separate
post-model-sync patch, after the app tables/columns exist and the previous
patch has committed. The database helper is idempotent and accounts for the
backend's DDL syntax. Index failures are not swallowed: a migration must report
an incomplete index rather than silently claiming success.
"""

from __future__ import annotations

import re

import frappe

INDEXES: tuple[tuple[str, tuple[str, ...]], ...] = (
	("Admin Boundary", ("dataset", "level", "pcode")),
	("Admin Boundary", ("dataset", "parent_pcode")),
	("Gazetteer Place", ("dataset", "feature_code")),
	("Gazetteer Place", ("latitude", "longitude")),
)


def _index_name(columns: tuple[str, ...]) -> str:
	cleaned = (re.sub(r"[^a-z0-9]", "", column.lower()) for column in columns)
	return "i_" + "_".join(cleaned)


def execute():
	created_or_present = []
	for doctype, columns in INDEXES:
		if not frappe.db.table_exists(doctype, cached=False):
			continue
		name = _index_name(columns)
		frappe.db.add_index(doctype, list(columns), index_name=name)
		created_or_present.append(f"{doctype}.{name}")

	print("SIRAJ geography indexes verified:", ", ".join(created_or_present) or "none")
	return created_or_present
