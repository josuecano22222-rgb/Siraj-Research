# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document

from siraj_research.doc_validation import lock_for_rule_check
from siraj_research.utils.military import DEPLOYMENT_TRANSITIONS, check_transition


class OperationalDeployment(Document):
	def validate(self):
		self.validate_transition()
		self.validate_end_date()
		self.validate_one_current()

	def validate_transition(self):
		"""vocab.DEPLOYMENT_TRANSITIONS — Planned → Active/Suspended → Completed."""
		if self.is_new():
			return
		before = self.get_doc_before_save()
		check_transition(
			DEPLOYMENT_TRANSITIONS,
			"status",
			before.status if before else None,
			self.status,
			"Operational Deployment",
		)

	def validate_end_date(self):
		"""rules.check_deployment — a Completed deployment needs an end date."""
		if self.status == "Completed" and not self.end_date:
			frappe.throw(_("A completed deployment needs an end date."), title=_("Missing end date"))

	def validate_one_current(self):
		"""rules.check_deployment — at most one current deployment per unit."""
		if not self.is_current:
			return
		lock_for_rule_check("Military Unit", self.unit)
		other = frappe.db.get_value(
			self.doctype,
			{"unit": self.unit, "is_current": 1, "name": ("!=", self.name)},
			"name",
			for_update=True,
		)
		if other:
			frappe.throw(
				_("{0} already has a current deployment ({1}). Clear it first.").format(self.unit, other),
				title=_("Duplicate current deployment"),
			)

	def _clear_unit_current_deployment(self, unit_name: str | None) -> None:
		if not unit_name:
			return
		if frappe.db.get_value("Military Unit", unit_name, "current_deployment") == self.name:
			frappe.db.set_value(
				"Military Unit", unit_name, "current_deployment", None, update_modified=False
			)

	def on_update(self):
		before = self.get_doc_before_save()
		old_unit = before.get("unit") if before else None
		if old_unit and old_unit != self.unit:
			self._clear_unit_current_deployment(old_unit)
		if self.unit:
			if self.is_current:
				frappe.db.set_value(
					"Military Unit", self.unit, "current_deployment", self.name, update_modified=False
				)
			else:
				self._clear_unit_current_deployment(self.unit)

	def on_trash(self):
		self._clear_unit_current_deployment(self.unit)
