"""Point stored naming series at the corrected year token.

``MIL-DEP-.YYYY-.####`` never expanded the year: Frappe splits a series at its
dots and only replaces a part that is exactly ``YYYY``, so records were named
``MIL-DEP-YYYY-0001``. The DocTypes now offer ``.YYYY.-.``, but two copies of
the old text would keep it alive on a site that already has records:

- Frappe saves the old options as a Property Setter whenever it re-imports a
  DocType with records, and that overrides the DocType.
- Each row stores the series it was made with, and "Duplicate" copies it.

Existing record names stay as they are, because other records refer to them.
"""

from __future__ import annotations

import frappe

PREFIXES = {
	"Command Appointment": "MIL-ASG",
	"Mission": "MIL-MIS",
	"Operational Deployment": "MIL-DEP",
	"Training Exercise": "MIL-TRN",
}


def execute() -> None:
	for doctype, prefix in PREFIXES.items():
		old, new = f"{prefix}-.YYYY-.####", f"{prefix}-.YYYY.-.####"
		frappe.db.set_value(
			doctype, {"naming_series": old}, "naming_series", new, update_modified=False
		)
		for setter in frappe.get_all(
			"Property Setter",
			filters={"doc_type": doctype, "field_name": "naming_series", "value": ("like", f"%{old}%")},
			fields=["name", "value"],
		):
			frappe.db.set_value("Property Setter", setter.name, "value", setter.value.replace(old, new))
		frappe.clear_cache(doctype=doctype)
