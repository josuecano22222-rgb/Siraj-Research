"""The option for the Toner map was misspelled, so choosing it showed the standard map."""

import frappe


def execute():
	if frappe.db.get_single_value("Geo Settings", "default_tile_layer") == "tonter":
		frappe.db.set_single_value("Geo Settings", "default_tile_layer", "toner")
