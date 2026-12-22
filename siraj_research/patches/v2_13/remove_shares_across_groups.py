"""Withdraw shares that opened a record of one Data Group to the other section.

Until v2.13 a record could be shared, or assigned, to a user of another group,
which gave that user access despite the group check. New shares are refused by
``permissions.refuse_share``. Shares inside a section are left alone. Frappe notes
each withdrawal in the timeline of the record.
"""

from __future__ import annotations

import frappe

from siraj_research.hooks import SCOPED_DOCTYPES
from siraj_research.permissions import DATA_GROUP_FIELD, get_user_data_group, is_official


def execute() -> None:
	removed = 0
	for share in frappe.get_all(
		"DocShare",
		filters={"share_doctype": ["in", list(SCOPED_DOCTYPES)]},
		fields=["name", "share_doctype", "share_name", "user"],
		limit_page_length=0,
	):
		if share.user and (share.user == "Administrator" or is_official(share.user)):
			continue
		group = frappe.db.get_value(share.share_doctype, share.share_name, DATA_GROUP_FIELD)
		if share.user and group and get_user_data_group(share.user) == group:
			continue
		frappe.delete_doc("DocShare", share.name, ignore_permissions=True, flags={"ignore_share_permission": True})
		removed += 1
	if removed:
		print(f"siraj_research: withdrew {removed} share(s) that crossed the Data Group boundary")
