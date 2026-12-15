"""Flag the oldest Data Group as the universal default when none is flagged.

Runs post-model-sync so the ``is_default`` column exists. Sites that already
flagged a group are left alone; ``get_default_data_group()`` keeps the same
oldest-group fallback for anything the patch cannot reach.
"""

from __future__ import annotations

import frappe


def execute() -> None:
	if frappe.db.exists("Data Group", {"is_default": 1}):
		return
	oldest = frappe.get_all(
		"Data Group", pluck="name", order_by="creation asc", limit=1
	)
	if oldest:
		frappe.db.set_value(
			"Data Group", oldest[0], "is_default", 1, update_modified=False
		)
