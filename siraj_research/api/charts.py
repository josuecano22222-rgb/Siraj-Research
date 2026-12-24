# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Frappe's chart endpoint, with groups in the same order on every database."""

import frappe


@frappe.whitelist(methods=["GET", "POST"])
def get_chart(**kwargs):
	"""Replaces ``frappe.desk.doctype.dashboard_chart.dashboard_chart.get``.

	Frappe asks for the largest group first, but on PostgreSQL it drops the order of
	every query that groups: the 200 bars of a chart stood in no order at all. Groups
	of one size are sorted by their label.
	"""
	from frappe.desk.doctype.dashboard_chart.dashboard_chart import get

	data = frappe.call(get, **kwargs)
	if kwargs.get("chart_name"):
		chart_type = frappe.db.get_value("Dashboard Chart", kwargs["chart_name"], "chart_type")
	else:
		chart_type = frappe.parse_json(kwargs.get("chart") or "{}").get("chart_type")
	if data and chart_type == "Group By":
		sizes = data["datasets"][0]
		groups = zip(data["labels"], sizes["values"], strict=True)
		groups = sorted(groups, key=lambda group: (-(group[1] or 0), str(group[0] or "")))
		data["labels"], sizes["values"] = [group[0] for group in groups], [group[1] for group in groups]
	return data
