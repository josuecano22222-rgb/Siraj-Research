# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Frappe's group-by counts of a list sidebar, with the largest groups first on every database."""

import frappe


@frappe.whitelist(methods=["GET", "POST"])
def get_group_by_count(doctype: str, current_filters: str, field: str) -> list[dict]:
	"""Replaces ``frappe.desk.listview.get_group_by_count``.

	Frappe sorts the groups in the database and keeps the first 50 of at most 1,000. On
	PostgreSQL a grouped query drops its ORDER BY, so the 50 kept are any 50 of them and the
	largest group can be missing. This reads every group, then sorts them here.
	"""
	from frappe.desk.listview import get_group_by_count as frappe_count

	if field == "assigned_to":
		return frappe.call(frappe_count, doctype=doctype, current_filters=current_filters, field=field)

	filters = frappe.parse_json(current_filters)
	meta = frappe.get_meta(doctype)
	if not meta.has_field(field) and field not in ("owner", "modified_by", "_assign", "_user_tags"):
		raise ValueError("Field does not belong to doctype")

	rows = frappe.get_list(
		doctype,
		filters=filters,
		group_by=field,
		fields=[{"COUNT": "*", "as": "count"}, f"{field} as name"],
		limit=0,
		order_by=None,
	)
	rows = sorted(rows, key=lambda row: (-(row.count or 0), str(row.name or "")))

	if field == "owner":
		own = [row for row in rows if row.name == frappe.session.user]
		rows = own + [row for row in rows if row.name != frappe.session.user]
	rows = rows[:50]

	if (field_meta := meta.get_field(field)) and field_meta.fieldtype == "Link":
		link_meta = frappe.get_meta(field_meta.options)
		if link_meta.show_title_field_in_link:
			title_field = link_meta.get_title_field()
			for row in rows:
				row.title = frappe.get_value(field_meta.options, row.name, title_field)
	return rows
