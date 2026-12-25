# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Data for the floating onboarding panel.

The panel (`public/js/siraj-onboarding-panel.js`) is a presentation layer over
the same standard records the native workspace block used: `Module Onboarding`,
`Onboarding Step` and `Form Tour`. Names, descriptions, completion rules and
tour steps stay configurable records; only the panel copy is JavaScript config.
"""

from __future__ import annotations

import frappe
from frappe import _


@frappe.whitelist(methods=["GET", "POST"])
def get_onboarding(name: str) -> dict | None:
	"""Return one onboarding for the session user, with derived step status.

	Returns ``None`` when onboarding is disabled, the record is missing, or the
	user's roles do not include one of its ``allow_roles``. A completed
	onboarding is still returned with ``is_complete = 1`` so the panel can hide
	it deliberately (and show its completion toast once).
	"""
	doc = _visible_onboarding(name)
	if not doc:
		return None

	steps = [_step_payload(row) for row in doc.steps]
	required = [step for step in steps if not step["is_optional"]]
	# Same rule as the panel: required steps when there are any, else every step.
	counted = required or steps
	return {
		"name": doc.name,
		"title": _(doc.title),
		"module": doc.module,
		"is_complete": int(bool(doc.is_complete or all(_is_done(step) for step in counted))),
		"steps": steps,
		"total": len(steps),
		"done": sum(1 for step in steps if _is_done(step)),
		"required_total": len(required),
		"required_done": sum(1 for step in required if _is_done(step)),
	}


@frappe.whitelist(methods=["POST"])
def skip_all(name: str) -> dict | None:
	"""Skip every step that is still open, through Frappe's own step endpoint.

	Progress is site-wide, so the panel confirms this with the user first. The
	existing ``update_onboarding_step`` path keeps permission checks, telemetry
	and onboarding completion identical to a per-step Skip.
	"""
	doc = _visible_onboarding(name)
	if not doc:
		frappe.throw(_("You are not allowed to see this onboarding"), frappe.PermissionError)

	from frappe.desk.desktop import update_onboarding_step

	for row in doc.steps:
		step = frappe.get_doc("Onboarding Step", row.step)
		if step.is_complete or step.is_skipped:
			continue
		update_onboarding_step(step.name, "is_skipped", 1)

	return get_onboarding(name)


def _visible_onboarding(name: str):
	if not name or not frappe.db.exists("Module Onboarding", name):
		return None
	if not frappe.get_system_settings("enable_onboarding"):
		return None

	doc = frappe.get_doc("Module Onboarding", name)
	if not set(doc.get_allowed_roles()) & set(frappe.get_roles()):
		return None
	return doc


def _step_payload(row) -> dict:
	from frappe.desk.doctype.onboarding_step.onboarding_step import get_step_details

	step = get_step_details(row.step, row.is_optional)
	step["is_done"] = int(_is_done(step))
	step["can_action"] = int(_can_action(step))
	return step


def _is_done(step: dict) -> bool:
	return bool(step.get("is_complete") or step.get("is_skipped"))


def _can_action(step: dict) -> bool:
	"""Whether the session user can do what the row's action needs.

	The optional geography step is read-only for Researchers and Reviewers: the
	panel still tells them it exists, but must not invite them into a form they
	cannot save.
	"""
	action = step.get("action")
	doctype = step.get("reference_document")
	if action in ("Create Entry", "Show Form Tour"):
		if not doctype:
			return False
		perm = "create" if action == "Create Entry" else "read"
		return bool(frappe.has_permission(doctype, perm))
	if action == "Update Settings":
		return bool(doctype and frappe.has_permission(doctype, "write"))
	if action == "View Report":
		return bool(step.get("reference_report"))
	if action in ("Go to Page", "View Docs"):
		return bool(step.get("path"))
	if action == "Complete Onboarding":
		return bool(step.get("module_onboarding"))
	return False
