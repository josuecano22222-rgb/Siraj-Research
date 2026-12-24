# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from siraj_research.doc_validation import lock_for_rule_check, validate_period_order
from siraj_research.utils.military import military_person


class CommandAppointment(Document):
	def validate(self):
		self.validate_commander()
		validate_period_order(self)
		self.validate_overlap()

	def validate_commander(self):
		"""rules.check_commander_person — the appointee must be a military person."""
		if not military_person(self.commander):
			frappe.throw(
				_("{0} is not a person of the Military category.").format(self.commander),
				title=_("Invalid commander"),
			)

	def validate_overlap(self):
		"""rules.check_assignment — no two overlapping appointments for one (unit, role).

		An empty `relieved_date` means the appointment is open-ended, so it overlaps
		anything that starts before "forever".
		"""
		lock_for_rule_check("Military Unit", self.unit)
		others = frappe.db.get_values(
			self.doctype,
			{
				"unit": self.unit,
				"role": self.role,
				"name": ("!=", self.name),
				"docstatus": ("<", 2),
			},
			"*",
			as_dict=True,
			for_update=True,
		)
		for other in others:
			if self.assigned_date and other.relieved_date:
				if getdate(other.relieved_date) < getdate(self.assigned_date):
					continue
			if self.relieved_date and other.assigned_date:
				if getdate(self.relieved_date) < getdate(other.assigned_date):
					continue
			# The rule covers every appointment of the unit, but the message
			# names the other commander only to someone who may read that row.
			# Checked on the row as read: loading it by name could still miss an
			# appointment committed after this transaction's snapshot.
			if not frappe.has_permission(self.doctype, "read", doc=frappe.get_doc({"doctype": self.doctype, **other})):
				frappe.throw(
					_("Another appointment already covers this role and period."),
					title=_("Overlapping appointment"),
				)
			frappe.throw(
				_("{0} is already {1} of {2} from {3} to {4}.").format(
					other.commander,
					other.role,
					self.unit,
					other.assigned_date,
					other.relieved_date or _("now"),
				),
				title=_("Overlapping appointment"),
			)
