"""Change the type of ``Admin Boundary.area_m2`` before Frappe does.

Up to 2.4.4 it was a Float, which is never empty; now it is a Long Int, which may be.
For that change Frappe sets an empty text as the default, because its list of types
(``frappe/utils/defaults.py``) lacks ``Long Int``. PostgreSQL refuses that for a number,
and the whole update stopped there.
"""

import frappe

DOCTYPE, FIELD = "Admin Boundary", "area_m2"


def execute() -> None:
	if not frappe.db.table_exists(DOCTYPE) or "bigint" in frappe.db.get_column_type(DOCTYPE, FIELD):
		return
	frappe.db.change_column_type(DOCTYPE, FIELD, "bigint", nullable=True)
