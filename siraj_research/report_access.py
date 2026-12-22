"""Permission-aware report helpers, including custom per-document permission hooks."""

from __future__ import annotations

import frappe

# This app's own hook repeats, for one document, the condition it adds to every
# list query (see permissions.get_permission_query_conditions).
_DATA_GROUP_HOOK = "siraj_research.permissions.has_permission"
_LINKS_PER_QUERY = 200


def _list_query_is_enough(doctype: str) -> bool:
	"""Whether ``get_list`` alone applies every rule a document check would.

	It covers roles, owners, shares, the Data Group and User Permissions on the
	record's own fields. Two rules need the whole document: ``has_permission``
	hooks of other apps, and User Permissions that only a child row violates.
	The check loads each document with its child tables, so asking for it
	without need cost 13 queries per person.
	"""
	if frappe.session.user == "Administrator":
		return True
	hooks = frappe.get_hooks("has_permission", {})
	if {*hooks.get(doctype, ()), *hooks.get("*", ())} - {_DATA_GROUP_HOOK}:
		return False
	return set(frappe.permissions.get_user_permissions(frappe.session.user)) <= {"Data Group"}


def _can_read_doctype(doctype: str) -> bool:
	does_not_exist = getattr(getattr(frappe, "exceptions", None), "DoesNotExistError", ())
	try:
		return bool(frappe.has_permission(doctype, "read"))
	except does_not_exist:
		return False


def readable_rows(
	doctype,
	fields,
	filters=None,
	page_size=200,
	*,
	or_filters=None,
	max_rows=None,
):
	"""Iterate permitted documents without an implicit 20-row limit.

	Frappe's list query enforces role, owner, user and query permissions. Each
	document is checked as well when that query cannot see every rule.
	``or_filters`` mirrors ``frappe.get_list``; ``max_rows`` caps yielded,
	permission-checked results rather than raw query rows.
	"""
	if not _can_read_doctype(doctype):
		return
	start = 0
	visible = 0
	check_each = not _list_query_is_enough(doctype)
	fields = list(dict.fromkeys(["name", *fields]))
	while True:
		query = {
			"fields": fields,
			"filters": filters or {},
			"order_by": "name asc",
			"limit_start": start,
			"limit_page_length": page_size,
		}
		if or_filters:
			query["or_filters"] = or_filters
		rows = frappe.get_list(doctype, **query)
		for row in rows:
			if check_each and not frappe.has_permission(doctype, "read", doc=row["name"], throw=False):
				continue
			yield row
			visible += 1
			if max_rows is not None and visible >= max_rows:
				return
		if len(rows) < page_size:
			break
		start += len(rows)


def readable_links(links, allowed_types):
	"""The ``(doctype, name)`` pairs of ``links`` that this user may read.

	A link to a deleted record, to another kind of record or to one that the user
	may not see is left out. Names are looked up together, because a report over
	thousands of relationships asks for as many links.
	"""
	names_by_type = {}
	for doctype, name in links:
		if name and doctype in allowed_types:
			names_by_type.setdefault(doctype, set()).add(name)
	readable = set()
	for doctype, names in names_by_type.items():
		names = sorted(names)
		for start in range(0, len(names), _LINKS_PER_QUERY):
			filters = {"name": ["in", names[start : start + _LINKS_PER_QUERY]]}
			rows = readable_rows(doctype, ["name"], filters, page_size=_LINKS_PER_QUERY + 1)
			readable.update((doctype, row["name"]) for row in rows)
	return readable


def can_read_link(doctype, name, allowed_types):
	"""Don't expose a Dynamic Link to an inaccessible or deleted document."""
	return (doctype, name) in readable_links([(doctype, name)], allowed_types)
