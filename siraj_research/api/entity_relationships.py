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

	cache: dict = {}
	rows = _edges(doctype, name, side="subject", cache=cache) + _edges(doctype, name, side="object", cache=cache)
	rows.sort(key=lambda r: (r["relationship_type_label"], r["other_title"]))
	return {"relationships": rows[:MAX_RELATIONSHIPS], "truncated": len(rows) > MAX_RELATIONSHIPS}


def _type_info(relationship_type: str, cache: dict) -> dict:
	"""Label and inverse of one Relationship Type, read once per request."""
	if relationship_type not in cache:
		row = frappe.db.get_value(
			"Relationship Type",
			relationship_type,
			["label_en", "inverse_type", "is_symmetric"],
			as_dict=True,
		)
		cache[relationship_type] = row or {"label_en": None, "inverse_type": None, "is_symmetric": 0}
	return cache[relationship_type]


def _edge_label(relationship_type: str, side: str, cache: dict) -> str:
	"""Name of the relationship as seen from this entity.

	The incoming side of a directed type reads with its inverse ("Employs" for
	the institution of an "Employed by" link). Symmetric types have no inverse.
	"""
	info = _type_info(relationship_type, cache)
	if side == "object" and info["inverse_type"] and not info["is_symmetric"]:
		inverse = _type_info(info["inverse_type"], cache)
		if inverse["label_en"]:
			return inverse["label_en"]
	return info["label_en"] or relationship_type


def _edges(doctype: str, name: str, side: str, cache: dict | None = None) -> list[dict]:
	cache = {} if cache is None else cache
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
				"relationship_type_label": _edge_label(rel["relationship_type"], side, cache),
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
