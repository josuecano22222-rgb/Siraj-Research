# Copyright (c) 2026, SIRAJ and contributors
import frappe
from frappe.model.document import Document


class DataGroup(Document):
	def validate(self) -> None:
		"""Keep exactly one universal default group (A-30).

		Flagging a group moves the flag off every other group; saving a group
		while nothing is flagged (the first group, or the one saved after the
		default was deleted) makes it the default, so a site always has one.
		"""
		if int(self.is_default or 0):
			for name in frappe.get_all(
				"Data Group",
				filters={"is_default": 1, "name": ("!=", self.name)},
				pluck="name",
			):
				frappe.db.set_value(
					"Data Group", name, "is_default", 0, update_modified=False
				)
			return
		if not frappe.db.exists("Data Group", {"is_default": 1}):
			self.is_default = 1
