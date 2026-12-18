"""A-32: make the fixed-default chain work on a site with no Data Groups.

``set_default_data_group`` only flags an EXISTING group. On a site that has
never had one, the A-30 chain had nothing to fall back to: the boot key
stayed empty, the read-only Data Group in the Explorer relationship dialog
could never fill, and every save failed with "Missing Values Required".
HD-4 also rejects links to records whose group is blank, so legacy rows
with an empty ``data_group`` keep blocking relationship saves even after a
default exists.

This patch (post-model-sync, after ``set_default_data_group``):

1. flags the oldest group when rows exist but none is flagged;
2. inserts the group ``Default`` (flagged) when the site has none;
3. adopts every blank scoped row into that default, so HD-4 link
   validation and the dialog's subject lookup both resolve.

The backfill iterates the ``SCOPED_DOCTYPES`` registry (never a hardcoded
list) and skips any DocType without the column. HD-4 itself is untouched:
the data is made to satisfy it, the validation is not relaxed.
"""

from __future__ import annotations

import frappe

from siraj_research.hooks import SCOPED_DOCTYPES

DATA_GROUP = "Data Group"


def execute() -> None:
	default = frappe.db.get_value(DATA_GROUP, {"is_default": 1}, "name")
	if not default:
		oldest = frappe.get_all(
			DATA_GROUP, pluck="name", order_by="creation asc", limit=1
		)
		if oldest:
			default = oldest[0]
			frappe.db.set_value(
				DATA_GROUP, default, "is_default", 1, update_modified=False
			)
		else:
			doc = frappe.get_doc(
				{
					"doctype": DATA_GROUP,
					"group_name": "Default",
					"is_default": 1,
				}
			)
			doc.insert(ignore_permissions=True)
			default = doc.name

	for doctype in SCOPED_DOCTYPES:
		if doctype == DATA_GROUP or not frappe.db.has_column(doctype, "data_group"):
			continue
		frappe.db.sql(
			f"UPDATE `tab{doctype}` SET data_group=%s WHERE IFNULL(data_group, '')=''",
			(default,),
		)
