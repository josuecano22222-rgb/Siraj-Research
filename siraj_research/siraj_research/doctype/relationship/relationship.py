# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document

from siraj_research.doc_validation import lock_for_rule_check
from siraj_research.utils.display_name import set_relationship_display_name
from siraj_research.utils.relationship_rules import pair_allowed

#: What makes two rows the same edge.
EDGE_FIELDS = ("relationship_type", "subject_type", "subject", "object_type", "object")


class Relationship(Document):
	def before_validate(self):
		set_relationship_display_name(self)

	def validate(self):
		# Never trust a value supplied by a browser or API client for this
		# read-only field. Link validation still handles a missing type.
		symmetric = False
		hierarchical = False
		if self.relationship_type:
			# One fetch for both flags: three identical get_value calls per save
			# were pure overhead (A-20).
			rel_type = frappe.db.get_value(
				"Relationship Type",
				self.relationship_type,
				["is_symmetric", "is_hierarchical"],
				as_dict=True,
			)
			if rel_type is not None:
				symmetric = bool(rel_type.is_symmetric)
				hierarchical = bool(rel_type.is_hierarchical)
				self.direction = "Symmetric" if symmetric else "Directed"

		# Fail closed: a type without allowed pairs must not accept any endpoints.
		# Seeding and the v2_13 patch fill every registered type (see
		# siraj_research/relationship_pairs.py).
		if self.relationship_type:
			allowed = self._allowed_pairs()
			if not allowed:
				frappe.throw(
					frappe._("Relationship type '{0}' has no allowed endpoint pairs. Configure them before linking records.").format(
						self.relationship_type
					),
					frappe.ValidationError,
					title=frappe._("Pairs not configured"),
				)
			self.validate_allowed_pair(allowed, symmetric)
		# These two rules need no pairs. They judge an edge when it is made or
		# changed, so an older row that breaks them can still be edited.
		if self._edge_changed():
			if not hierarchical:
				self.validate_self_link()
			self.validate_duplicate(symmetric)

	def _edge_changed(self) -> bool:
		before = self.get_doc_before_save()
		return not before or any(before.get(field) != self.get(field) for field in EDGE_FIELDS)

	def _allowed_pairs(self) -> list[tuple[str, str]]:
		"""Return the (subject_doctype, object_doctype) rows for this type.

		Empty when the type has no `allowed_pairs` rows; the caller refuses the
		edge in that case (fail closed).
		"""
		if not self.relationship_type:
			return []
		return [
			(row.subject_doctype, row.object_doctype)
			for row in frappe.get_all(
				"Relationship Type Allowed Pair",
				filters={"parenttype": "Relationship Type", "parent": self.relationship_type},
				fields=["subject_doctype", "object_doctype"],
			)
		]

	def validate_allowed_pair(self, allowed: list[tuple[str, str]], symmetric: bool) -> None:
		"""Require ``(subject_type, object_type)`` among the type's pairs (§3.2).

		Symmetric types accept either orientation.
		"""
		if not pair_allowed(allowed, self.subject_type, self.object_type, symmetric=symmetric):
			frappe.throw(
				frappe._("Relationship type '{0}' does not allow a {1} → {2} link.").format(
					self.relationship_type, self.subject_type, self.object_type
				),
				frappe.ValidationError,
				title=frappe._("Pair not allowed"),
			)

	def validate_self_link(self) -> None:
		if self.subject and self.subject_type == self.object_type and self.subject == self.object:
			frappe.throw(
				frappe._("A non-hierarchical relationship cannot link a record to itself."),
				frappe.ValidationError,
				title=frappe._("Self link"),
			)

	def validate_duplicate(self, symmetric: bool) -> None:
		"""Reject a duplicate edge for the same Relationship Type (§8).

		Directed types reject a repeat of the exact ordered pair; for symmetric
		types ``(A→B)`` and ``(B→A)`` are one edge, so both are looked up.
		"""
		if not self.subject or not self.object:
			return
		lock_for_rule_check("Relationship Type", self.relationship_type)
		subject, object_ = (self.subject_type, self.subject), (self.object_type, self.object)
		if not (self._edge_exists(subject, object_) or (symmetric and self._edge_exists(object_, subject))):
			return
		message = (
			frappe._("A symmetric relationship for '{0}' → '{1}' already exists.")
			if symmetric
			else frappe._("A relationship '{0}' → '{1}' already exists for this type.")
		)
		frappe.throw(
			message.format(self.subject, self.object),
			frappe.ValidationError,
			title=frappe._("Duplicate relationship"),
		)

	def _edge_exists(self, subject: tuple[str, str], object_: tuple[str, str]) -> bool:
		"""Whether another row holds this exact ``subject → object`` edge."""
		return bool(
			frappe.db.get_value(
				"Relationship",
				{
					"relationship_type": self.relationship_type,
					"subject_type": subject[0],
					"subject": subject[1],
					"object_type": object_[0],
					"object": object_[1],
					"name": ["!=", self.name or ""],
				},
				"name",
				for_update=True,
			)
		)
