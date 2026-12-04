"""Keep a tree's ``is_group`` flag true for every node that has children.

Frappe's own tree dialog (`frappe.desk.treeview.add_node`) promotes the parent
for you. SIRAJ creates tree rows through the real form instead — naming series,
admin chain, commander and holdings rules all need to run — so the promotion has
to happen on the server, on save, or the new child exists but never renders:
`frappe.desk.treeview.get_children` only descends into nodes whose `is_group` is
set.

The flag is deliberately sticky. Removing the last child does not demote the
parent: an empty group still opens in the tree, and demoting it behind the
user's back would hide the very node they are editing.
"""

from __future__ import annotations

import frappe


def promote_parent_group(doc, parent_field: str, group_field: str = "is_group") -> bool:
	"""Mark ``doc``'s parent as a group and return whether this call did it.

	Does nothing when the row has no parent, when the parent is the row itself,
	when the parent is already a group, or when the parent no longer exists.
	``frappe.db.set_value`` is used rather than a document save so the parent's
	own validation does not run in the middle of the child's validate hook.
	"""
	parent = doc.get(parent_field)
	if not parent:
		return False
	if parent == doc.get("name"):
		return False
	if not frappe.db.exists(doc.doctype, parent):
		return False
	if frappe.db.get_value(doc.doctype, parent, group_field):
		return False

	frappe.db.set_value(doc.doctype, parent, group_field, 1)
	return True
