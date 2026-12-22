"""Drop the physical tables of the 14 legacy relationship pair DocTypes.

Runs after ``retire_legacy_pair_doctypes``, which Frappe's patch runner commits
first. Frappe does not drop tables when a DocType is deleted, so this explicit
DDL is required. It is guarded again immediately before execution and never
copies, moves or deletes rows.
"""

from __future__ import annotations

import frappe

from siraj_research.patches.v2_13.legacy_pair_guard import (
	LEGACY_PAIR_DOCTYPES,
	assert_no_legacy_rows,
)


def execute():
	# DROP TABLE IF EXISTS is portable: Frappe's PostgreSQL layer rewrites the
	# backtick-quoted identifier. Both engines are verified by the test suite.
	assert_no_legacy_rows("drop_legacy_pair_tables")

	for doctype in LEGACY_PAIR_DOCTYPES:
		if frappe.db.table_exists(doctype, cached=False):
			# Frappe's implicit-commit guard stays enabled; no commit() here.
			frappe.db.sql(f"DROP TABLE IF EXISTS `tab{doctype}`")
