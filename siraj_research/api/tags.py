# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Replacement for the one tag endpoint of Frappe that ignores record permissions."""

import frappe


@frappe.whitelist(methods=["GET", "POST"])
def get_tagged_docs(doctype: str, tag: str):
	"""Replaces ``frappe.desk.doctype.tag.tag.get_tagged_docs``."""
	return frappe.get_list(doctype, filters={"_user_tags": ["like", tag]}, as_list=True, limit_page_length=0)
