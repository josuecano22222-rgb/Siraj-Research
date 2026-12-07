"""Retire the obsolete Research Event metadata after checking legacy data.

The old physical table is dropped by the following post-model-sync patch,
which runs after this patch's transaction has been committed by Frappe's
patch runner. This patch itself performs only transactional metadata/DML work.
The destructive table drop is guarded again immediately before execution.
"""

from __future__ import annotations

import frappe


def _legacy_row_counts() -> tuple[int, int]:
	"""Return Research Event and orphaned Evidence child-row counts."""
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
	parent_rows, child_rows = _legacy_row_counts()
	if parent_rows or child_rows:
		raise RuntimeError(
			"Cannot retire Research Event metadata while legacy data remains: "
			f"tabResearch Event has {parent_rows} row(s), and tabEvidence has "
			f"{child_rows} child row(s) with parenttype='Research Event'. "
			"Export and reconcile those records on a verified staging clone before "
			"authorizing any data deletion. This patch will not delete research data.\n\n"
			"Only after that reconciliation is signed off on a disposable copy, empty the "
			"legacy tables from `bench --site <site> console` and re-run the migration:\n"
			'\tfrappe.db.delete("Evidence", {"parenttype": "Research Event"})\n'
			'\tfrappe.db.delete("Research Event", {})\n'
			"\tfrappe.db.commit()"
		)

	if frappe.db.exists("Number Card", "Total Research Events"):
		if frappe.db.exists("Workspace Number Card", {"number_card_name": "Total Research Events"}):
			frappe.db.delete("Workspace Number Card", {"number_card_name": "Total Research Events"})
		frappe.delete_doc(
			"Number Card", "Total Research Events", force=True, ignore_permissions=True
		)

	if frappe.db.exists("DocType", "Research Event"):
		frappe.delete_doc(
			"DocType", "Research Event", force=True, ignore_permissions=True
		)
