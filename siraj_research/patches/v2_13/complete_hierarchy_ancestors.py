"""Units below the district did not name their governorate and country (geo_hierarchy.set_ancestors)."""

import frappe

from siraj_research.geo_hierarchy import LEVELS


def execute():
	for spec in LEVELS[3:]:  # Municipality, Village, Community: from the top, so that parents are complete
		fields = [level["field"] for level in LEVELS[:spec["level"]] if frappe.get_meta(spec["doctype"]).has_field(level["field"])]
		for parent in reversed(LEVELS[2:spec["level"]]):
			meta = frappe.get_meta(parent["doctype"])
			for field in fields[:fields.index(parent["field"])]:
				if not meta.has_field(field):
					continue
				incomplete = frappe.get_all(spec["doctype"], filters={field: ["is", "not set"], parent["field"]: ["is", "set"]},
				                            distinct=True, pluck=parent["field"])
				for name in incomplete:
					value = frappe.db.get_value(parent["doctype"], name, field)
					if value:
						frappe.db.set_value(spec["doctype"], {parent["field"]: name, field: ["is", "not set"]}, field, value,
						                    update_modified=False)
