# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class GeoSettings(Document):
	def on_update(self):
		# The layers of the maps are part of what a session loads at its start.
		frappe.cache.delete_value("bootinfo")
