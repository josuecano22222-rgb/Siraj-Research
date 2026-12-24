"""Retire DocType metadata for the 14 legacy relationship pair DocTypes.

Runs in ``[post_model_sync]``. The DocType JSON files were removed from the app,
so sync no longer recreates them. This patch deletes only metadata, and only
after ``legacy_pair_guard.assert_no_legacy_rows`` confirms that no legacy rows
remain. Nothing is copied into ``Relationship``.
"""

from __future__ import annotations

import frappe

from siraj_research.patches.v2_13.legacy_pair_guard import (
	LEGACY_PAIR_DOCTYPES,
	assert_no_legacy_rows,
	referencing_link_fields,
)


def execute():
	assert_no_legacy_rows("retire_legacy_pair_doctypes")

	references = referencing_link_fields()
	if references:
		raise RuntimeError(
			"retire_legacy_pair_doctypes: other DocTypes still link to legacy pairs: "
			+ ", ".join(sorted(references))
		)

	# Delete only configuration pointing at the legacy names; never record data.
	for doctype in ("Property Setter", "Custom Field"):
		column = "doc_type" if doctype == "Property Setter" else "dt"
		if frappe.db.table_exists(doctype, cached=False):
			frappe.db.sql(
				f"DELETE FROM `tab{doctype}` WHERE `{column}` IN ({', '.join(['%s'] * len(LEGACY_PAIR_DOCTYPES))})",
				LEGACY_PAIR_DOCTYPES,
			)

	for doctype in LEGACY_PAIR_DOCTYPES:
		if frappe.db.exists("DocType", doctype):
			frappe.delete_doc("DocType", doctype, force=True, ignore_permissions=True)
