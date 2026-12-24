# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt

import json
from functools import cache
from pathlib import Path

import frappe
from frappe import _
from frappe.model.document import Document

REFERENCE_FILE = Path(__file__).resolve().parents[3] / "setup" / "reference_data" / "governorates.json"


@cache
def _reference_levels() -> dict[str, int | None]:
	"""Admin levels recorded in the shipped reference data, keyed by code."""
	return {row["code"]: row.get("admin_level") for row in json.loads(REFERENCE_FILE.read_text(encoding="utf-8"))}


class Governorate(Document):
	def validate(self):
		self._validate_admin_level()

	def _validate_admin_level(self):
		level = self.admin_level
		# Frappe stores an unset Int as 0; 0 is not a valid level.
		if level in (None, "", 0):
			# Seeders and the backfill patch insert ISO-unresolved rows explicitly,
			# with a level_note. Anything else must state its level.
			if self.is_new() and not self.flags.get("allow_unresolved_level"):
				frappe.throw(_("Admin Level is required for a new Governorate."))
			return

		if not isinstance(level, int) or level < 1:
			frappe.throw(_("Admin Level must be a whole number, 1 or greater."))

		expected = _reference_levels().get(self.code)
		if expected is not None and expected != level:
			frappe.throw(
				_("Admin Level {0} conflicts with the reference data for {1} (level {2}).").format(
					level, self.code, expected
				)
			)

		if level == 1:
			if self.parent_pcode:
				frappe.throw(_("A first-order Governorate must not have a parent."))
			return

		if not self.parent_pcode:
			frappe.throw(_("Admin Level {0} requires a parent Governorate.").format(level))
		parent = frappe.db.get_value("Governorate", self.parent_pcode, ["country", "admin_level"], as_dict=True)
		if not parent:
			frappe.throw(_("Parent Governorate {0} does not exist.").format(self.parent_pcode))
		if parent.country != self.country or parent.admin_level != level - 1:
			frappe.throw(
				_("Parent Governorate {0} must be in the same country at Admin Level {1}.").format(
					self.parent_pcode, level - 1
				)
			)
