# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Turn the flat, single-spouse fields into the first marriage row.

The `Person` form has always had one `spouse_name` / `marriage_date` block. The
`Person Marriage` table (v2.10.0) is now the record of unions, so an existing
dossier keeps its spouse in fields the table never sees — and a researcher who
adds a second marriage would quietly lose the first.

This module converts what the flat fields already say into one row, and only
what they can prove:

* `marital_status = Married` → a row marked Married with no end date;
* `marital_status = Divorced` → a row marked Divorced;
* anything else (Single, blank, Widowed, …) is **not** converted: those fields do
  not say whether a union existed, and inventing one would be worse than
  leaving the legacy field alone. It is reported as `skipped_ambiguous`.

A rehearsal is the default. Nothing is written without ``apply=True``.
"""

from __future__ import annotations

try:  # pragma: no cover - exercised inside a bench
	import frappe
except Exception:  # pragma: no cover - pure tests
	frappe = None

from siraj_research.database import all_or_nothing

#: How many records a rehearsal reads unless told otherwise.
DEFAULT_LIMIT = 200

#: The statuses a flat field can turn into a union row.
CONVERTIBLE = {"Married": "Married", "Divorced": "Divorced"}


def plan_row(person_row: dict) -> dict | None:
	"""The first marriage row a flat Person row implies, or ``None``.

	Pure: no database, no translation. ``person_row`` is a mapping with
	``spouse_name``, ``marital_status``, ``marriage_date``,
	``marriage_date_as_stated``, ``marriage_place`` and ``spouse_notes``.
	"""
	name = str(person_row.get("spouse_name") or "").strip()
	if not name:
		return None
	status = CONVERTIBLE.get(str(person_row.get("marital_status") or ""))
	if not status:
		return None
	return {
		"spouse_name": name,
		"status": status,
		"marriage_date": person_row.get("marriage_date") or None,
		"marriage_date_as_stated": person_row.get("marriage_date_as_stated") or None,
		"marriage_place": person_row.get("marriage_place") or None,
		"notes": person_row.get("spouse_notes") or None,
	}


def backfill(limit: int = DEFAULT_LIMIT, apply: bool = False) -> dict:
	"""Offer (or write) one marriage row for every flat spouse still unrepresented."""
	if frappe is None:  # pragma: no cover - pure tests
		raise RuntimeError("frappe is not available")

	rows = frappe.get_all(
		"Person",
		filters={"spouse_name": ["is", "set"]},
		fields=[
			"name", "spouse_name", "marital_status", "marriage_date",
			"marriage_date_as_stated", "marriage_place", "spouse_notes",
		],
		limit_page_length=limit or DEFAULT_LIMIT,
		order_by="modified desc",
	)

	# A report that says "examined: 0" without saying *why* is a dead end: the
	# operator cannot tell an empty archive from a field nobody filled. These two
	# counts answer that, and `skipped_no_name` names the case this command
	# deliberately refuses to convert.
	nameless = frappe.get_all(
		"Person",
		filters={"marital_status": ["in", ["Married", "Divorced"]]},
		fields=["name", "spouse_name", "marriage_date", "marriage_date_as_stated",
				"marriage_place"],
		limit_page_length=limit or DEFAULT_LIMIT,
		order_by="modified desc",
	)
	report = {
		"apply": bool(apply),
		"persons_total": frappe.db.count("Person"),
		"examined": len(rows or []),
		"already_has_rows": 0,
		"skipped_ambiguous": 0,
		"skipped_no_name": sum(
			1 for row in nameless or []
			if not (row.get("spouse_name") or "").strip()
			and (row.get("marriage_date") or row.get("marriage_date_as_stated")
				 or row.get("marriage_place"))
		),
		"would_create": 0,
		"created": 0,
		"rows": [],
	}
	for row in rows or []:
		planned = plan_row(row)
		if planned is None:
			report["skipped_ambiguous"] += 1
			continue
		if frappe.db.count("Person Marriage", {"parent": row["name"], "parenttype": "Person"}):
			report["already_has_rows"] += 1
			continue
		report["would_create"] += 1
		report["rows"].append({"person": row["name"], "row": planned})
		if not apply:
			continue
		try:
			with all_or_nothing():
				person = frappe.get_doc("Person", row["name"])
				person.append("marriages", planned)
				person.save()
			report["created"] += 1
		except Exception as exc:
			report.setdefault("errors", []).append({"person": row["name"], "error": str(exc)[:200]})

	if not report["examined"]:
		report["hint"] = (
			"No Person on this site has a spouse name, so there is nothing to convert. "
			"Only marital_status Married or Divorced plus a spouse name proves a union; "
			"new marriages are recorded in the Marriages table."
		)
	if apply:
		frappe.db.commit()
	return report
