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
   validation and the dialog's subject lookup both resolve — but only while
   that is the site's only group. With several groups the owner of a blank
   row is unknown, and adopting it would show it to one section by guesswork:
   it stays Administrator-only until Administrator assigns a group.

The backfill iterates the ``SCOPED_DOCTYPES`` registry (never a hardcoded
list) and skips any DocType without the column. HD-4 itself is untouched:
the data is made to satisfy it, the validation is not relaxed.
"""

from __future__ import annotations

import frappe

from siraj_research.hooks import SCOPED_DOCTYPES
from siraj_research.setup.install import ensure_default_data_group

DATA_GROUP = "Data Group"


def execute() -> None:
	default = ensure_default_data_group()
	frappe.db.set_value(DATA_GROUP, default, "is_default", 1, update_modified=False)
	only_group = frappe.db.count(DATA_GROUP) == 1

	for doctype in SCOPED_DOCTYPES:
		if not frappe.db.has_column(doctype, "data_group"):
			continue
		blank = "COALESCE(data_group, '') = ''"
		if only_group:
			frappe.db.sql(f"UPDATE `tab{doctype}` SET data_group=%s WHERE {blank}", (default,))
		elif count := frappe.db.sql(f"SELECT COUNT(*) FROM `tab{doctype}` WHERE {blank}")[0][0]:
			print(f"SIRAJ: {count} {doctype} rows have no Data Group; Administrator must assign one")
