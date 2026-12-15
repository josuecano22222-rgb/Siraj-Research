# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document

from siraj_research.utils.display_name import set_display_name
from siraj_research.utils.tree_group import promote_parent_group

#: app/geo_chain.py ADMIN_CHAIN — each level must sit under the level before it
ADMIN_CHAIN = [
	("country", "Country", None),
	("governorate", "Governorate", "country"),
	("district", "District", "governorate"),
	("municipality", "Municipality", "district"),
	("village", "Village", "municipality"),
	("community", "Community", "village"),
]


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

		               `link_filters` already offer only the children of the level above
		this is the
		               server-side guarantee for records created by API, import or patch.
		"""
		for fieldname, doctype, parent_field in ADMIN_CHAIN:
			value = self.get(fieldname)
			if not value or not parent_field:
				continue
			declared = self.get(parent_field)
			actual = frappe.db.get_value(doctype, value, parent_field)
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
			if declared and actual and actual != declared:
				frappe.throw(
					_("{0} {1} belongs to {2} {3}, not {4}.").format(
						_(doctype), value, _(parent_field), actual, declared
					),
					title=_("Administrative chain broken"),
				)
