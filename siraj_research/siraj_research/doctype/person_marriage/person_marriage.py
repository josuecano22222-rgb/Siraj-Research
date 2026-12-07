# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document

from siraj_research.utils.marriage import is_current_union, union_problems

#: Row problems → the sentence the form shows. Kept beside the row so a lone
#: `Person Marriage` record (edited outside a Person) still refuses bad data.
PROBLEM_MESSAGES = {
	"self_marriage": _("A person cannot be married to themselves."),
	"spouse_missing": _("Name the spouse, or link their Person record."),
	"unknown_status": _("The marriage status is not one this record understands."),
	"end_before_start": _("The end date cannot precede the marriage date."),
	"ongoing_with_end": _("A marriage marked Married cannot also have an end date."),
	"future_marriage": _("A marriage date cannot be in the future."),
	"future_end": _("An end date cannot be in the future."),
}


class PersonMarriage(Document):
	def validate(self):
		self.is_current = is_current_union(self.status, self.end_date)
		problems = union_problems(
			spouse_person=self.person,
			spouse_name=self.spouse_name,
			status=self.status,
			marriage_date=self.marriage_date,
			end_date=self.end_date,
			person_name=self.parent if self.parenttype == "Person" else None,
		)
		if problems:
			frappe.throw(
				" ".join(PROBLEM_MESSAGES[token] for token in problems),
				title=_("Marriage record"),
			)
