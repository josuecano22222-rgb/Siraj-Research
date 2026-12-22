"""Drop the empty legacy Research Event table in its own patch transaction.

This post-model-sync patch follows ``v2_1.delete_research_event``. Frappe's
patch runner commits each patch before invoking the next one, so no metadata
writes are pending when this DDL runs: MariaDB commits by itself before it, while
PostgreSQL takes it back with the rest if the migration fails. The framework's
implicit-commit guard remains enabled; this patch never edits
``transaction_writes`` or calls ``commit()``. Existing parent or Evidence child
rows stop the migration without being deleted.
"""

from __future__ import annotations

import frappe


def _legacy_row_counts() -> tuple[int, int]:
	parent_rows = 0
	if frappe.db.table_exists("Research Event", cached=False):
		parent_rows = int(frappe.db.sql("SELECT COUNT(*) FROM `tabResearch Event`")[0][0] or 0)

	child_rows = 0
	if frappe.db.table_exists("Evidence", cached=False):
		child_rows = int(
			frappe.db.sql(
				"SELECT COUNT(*) FROM `tabEvidence` WHERE `parenttype` = %s",
				"Research Event",
			)[0][0]
			or 0
		)
	return parent_rows, child_rows


def execute():
	if not frappe.db.table_exists("Research Event", cached=False):
		return

	parent_rows, child_rows = _legacy_row_counts()
	if parent_rows or child_rows:
		raise RuntimeError(
			"Refusing to drop tabResearch Event: it contains "
			f"{parent_rows} parent row(s) and tabEvidence contains {child_rows} "
			"child row(s) with parenttype='Research Event'. Export and reconcile "
			"the data on a verified staging clone first."
		)

	database_type = getattr(frappe.db, "db_type", None)
	if database_type not in ("mariadb", "postgres"):
		raise RuntimeError(
			"Dropping tabResearch Event is validated only for MariaDB and PostgreSQL; "
			f"refusing DDL for database type {database_type!r}."
		)

	# A fresh patch invocation starts after patch_handler's explicit commit.
	# Frappe's SQL layer rejects implicit-commit DDL if writes are pending;
	# leave that protection intact and let its error abort this patch.
	frappe.db.sql("DROP TABLE IF EXISTS `tabResearch Event`")
