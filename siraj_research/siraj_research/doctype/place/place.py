# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document

from siraj_research.country_admin_config import get_country_levels, is_country_configured
from siraj_research.utils.display_name import set_display_name
from siraj_research.utils.tree_group import promote_parent_group

#: Administrative fields and the DocTypes they link to, highest level first.
ADMIN_CHAIN = (
	("country", "Country"),
	("governorate", "Governorate"),
	("district", "District"),
	("municipality", "Municipality"),
	("village", "Village"),
	("community", "Community"),
)


def _levels_of(country: str | None) -> set[str]:
	"""Fields of the levels a country has; all of them when it is not configured."""
	if not is_country_configured(country):
		return {fieldname for fieldname, _doctype in ADMIN_CHAIN}
	return {level["id"] for level in get_country_levels(country)}


class Place(Document):
	def before_validate(self):
		set_display_name(self, "name_en", "name_ar")

	def on_trash(self):
		from siraj_research.utils.relationship_delete import block_delete_if_referenced

		block_delete_if_referenced(self.doctype, self.name)

	def validate(self):
		self.validate_admin_chain()
		self.promote_parent_group()

	def promote_parent_group(self):
		"""A parent with a child is a group, or the tree never renders the child."""
		promote_parent_group(self, "parent_place")

	def validate_admin_chain(self):
		"""app/geo_chain.expected_parent — the six-level chain, checked end to end.

		The form already offers only the children of the level above; this is the
		server-side guarantee for records created by API, import or patch.

		The parent of a level is the one its own row names, and an empty parent
		field is filled from it. A row may skip a level only when its country
		has no such level: a Dutch municipality sits directly under its province.
		"""
		# Deepest first, so that a parent filled here is checked in its turn.
		for index in range(len(ADMIN_CHAIN) - 1, 0, -1):
			fieldname, doctype = ADMIN_CHAIN[index]
			value = self.get(fieldname)
			if not value:
				continue
			candidates = [ancestor for ancestor, _doctype in reversed(ADMIN_CHAIN[:index])]
			row = frappe.db.get_value(doctype, value, candidates, as_dict=True) or {}
			levels = _levels_of(row.get("country") or self.country)
			parent_field = next(f for f in candidates if row.get(f) or f in levels)
			actual, declared = row.get(parent_field), self.get(parent_field)
			if not actual:
				# The linked row exists (links were validated first) but carries
				# no parent of its own, so the claim cannot be corroborated.
				# Fail closed on the row's own parent: `declared` may already
				# have been erased by fetch_from (Place.governorate <-
				# district.governorate runs during insert's link validation),
				# so the local field is not the authority here.
				frappe.throw(
					_("{0} {1} has no {2}, so its administrative chain cannot be verified.").format(
						_(doctype), value, _(parent_field)
					),
					title=_("Administrative chain broken"),
				)
			if not declared:
				self.set(parent_field, actual)
			elif actual != declared:
				frappe.throw(
					_("{0} {1} belongs to {2} {3}, not {4}.").format(
						_(doctype), value, _(parent_field), actual, declared
					),
					title=_("Administrative chain broken"),
				)
