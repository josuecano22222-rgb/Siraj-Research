# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Relationships of one entity, for the form panel that replaces Connections.

Standard Connections need a static Link field on the other DocType. A
``Relationship`` stores its endpoints as Dynamic Links, so a Connections link
cannot express it. This endpoint is the server-side replacement.

Rules, all enforced here rather than in the browser:

- the caller must be able to read the current entity;
- each returned edge comes from a ``Relationship`` the caller can list (the
  Data Group permission query applies to that list);
- an edge is returned only when the caller can also read the *other* endpoint,
  so no title or existence of a hidden record leaks.
"""

import frappe
from frappe import _

#: Entity DocTypes that show the panel. Must be scoped endpoints in hooks.py.
ENTITY_DOCTYPES = (
	"Person",
	"Institution",
	"Place",
	"Military Unit",
	"Siraj Event",
)

#: Upper bound per request so a heavily linked entity cannot exhaust the page.
MAX_RELATIONSHIPS = 200


@frappe.whitelist(methods=["GET", "POST"])
def get_entity_relationships(doctype: str, name: str) -> dict:
	if doctype not in ENTITY_DOCTYPES:
		frappe.throw(_("Relationships are not shown for this DocType."), frappe.PermissionError)
	# Raises when the caller cannot read the entity itself.
	frappe.has_permission(doctype, "read", name, throw=True)

	rows = _edges(doctype, name, side="subject") + _edges(doctype, name, side="object")
	rows.sort(key=lambda r: (r["relationship_type_label"], r["other_title"]))
	return {"relationships": rows[:MAX_RELATIONSHIPS], "truncated": len(rows) > MAX_RELATIONSHIPS}


def _edges(doctype: str, name: str, side: str) -> list[dict]:
	other = "object" if side == "subject" else "subject"
	filters = {f"{side}_type": doctype, side: name}
	found = frappe.get_list(
		"Relationship",
		filters=filters,
		fields=[
			"name",
			"relationship_type",
			"direction",
			"subject_type",
			"subject",
			"object_type",
			"object",
			"start_date_as_stated",
			"end_date_as_stated",
			"is_current",
		],
		limit=MAX_RELATIONSHIPS + 1,
		order_by="modified desc",
	)
	out = []
	for rel in found:
		other_doctype = rel[f"{other}_type"]
		other_name = rel[other]
		if (other_doctype, other_name) == (doctype, name):
			continue  # self-link appears once, from the subject side
		if not frappe.has_permission(other_doctype, "read", other_name):
			continue
		symmetric = rel["direction"] == "Symmetric"
		out.append(
			{
				"name": rel["name"],
				"relationship_type": rel["relationship_type"],
				"relationship_type_label": frappe.db.get_value(
					"Relationship Type", rel["relationship_type"], "label_en"
				)
				or rel["relationship_type"],
				"direction": "symmetric" if symmetric else ("outgoing" if side == "subject" else "incoming"),
				"other_doctype": other_doctype,
				"other_name": other_name,
				"other_title": _title(other_doctype, other_name),
				"start_date_as_stated": rel.get("start_date_as_stated") or "",
				"end_date_as_stated": rel.get("end_date_as_stated") or "",
				"is_current": bool(rel.get("is_current")),
			}
		)
	return out


def _title(doctype: str, name: str) -> str:
	field = frappe.get_meta(doctype).get_title_field()
	if field and field != "name":
		value = frappe.db.get_value(doctype, name, field)
		if value:
			return str(value)
	return name
