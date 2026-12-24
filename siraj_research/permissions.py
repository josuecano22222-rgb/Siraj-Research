"""Fail-closed row-level isolation for group-scoped DocTypes."""

from __future__ import annotations

import frappe
from frappe import _

DATA_GROUP_DOCTYPE = "Data Group"
DATA_GROUP_FIELD = "data_group"
OFFICIAL_ROLE = "SIRAJ Official"


def _user(user: str | None = None) -> str:
	return user or frappe.session.user or "Guest"


def is_official(user: str | None = None) -> bool:
	"""Return whether the user is explicitly appointed to oversee both sections."""
	user = _user(user)
	return user != "Guest" and OFFICIAL_ROLE in frappe.get_roles(user)


def get_user_data_group(user: str | None = None) -> str | None:
	"""Return the user's Data Group User Permission, or None.

	The setup creates exactly one such permission per member. ``get_value`` is
	intentional: this helper is called in request permission paths and never
	bypasses permissions with SQL, ``get_all`` or ``ignore_permissions``.
	"""
	user = _user(user)
	if user in ("Administrator", "Guest"):
		return None
	return frappe.db.get_value(
		"User Permission",
		{"user": user, "allow": DATA_GROUP_DOCTYPE},
		"for_value",
	)


def get_default_data_group() -> str | None:
	"""The single fixed default Data Group for every user and new record.

	The group flagged ``is_default`` — the Data Group form keeps at most one
	flagged (its ``validate`` moves the flag). Until a flag exists (fresh or
	pre-patch sites) fall back to the oldest group so the answer stays
	deterministic; ``None`` means the site has no Data Groups at all.
	"""
	# The column is absent before `bench migrate` brings a very old site up to date.
	if frappe.db.has_column(DATA_GROUP_DOCTYPE, "is_default"):
		flagged = frappe.db.get_value(DATA_GROUP_DOCTYPE, {"is_default": 1}, "name")
		if flagged:
			return flagged
	rows = frappe.get_all(
		DATA_GROUP_DOCTYPE, pluck="name", order_by="creation asc", limit=1
	)
	return rows[0] if rows else None


def get_permission_query_conditions(
	user: str | None = None, doctype: str | None = None
) -> str:
	"""SQL condition used by lists, reports, searches, exports and counts.

	Frappe v16 passes the queried DocType by keyword to permission-query hooks.
	Always qualify ``data_group`` against that primary table: List View can join
	linked DocTypes for display fields, several of which also carry a
	``data_group`` column, making an unqualified predicate ambiguous in MariaDB.
	"""
	user = _user(user)
	field = f"`tab{doctype}`.`{DATA_GROUP_FIELD}`" if doctype else f"`{DATA_GROUP_FIELD}`"
	if user == "Administrator":
		return ""
	if is_official(user):
		# Officials oversee both sections, but blank legacy rows remain
		# Administrator-only as required by the fail-closed policy.
		return f"COALESCE({field}, '') != ''"
	data_group = get_user_data_group(user)
	if not data_group:
		return "1=0"
	return f"{field} = {frappe.db.escape(data_group)}"


def has_permission(
	doc,
	user: str | None = None,
	permission_type: str | None = None,
	ptype: str | None = None,
	**kwargs,
):
	"""Deny cross-group/scope-less documents; defer positive role checks to Frappe.

	Frappe v16 treats a falsey controller-hook result as a denial before it
	evaluates the user's ordinary role permissions. Return ``True`` only for
	rows that pass the SIRAJ scope check; this does not grant a permission the
	user's roles do not already have. New section members are server-stamped
	before native User Permission checks, and officials must choose a Data
	Group when creating a scoped row. The document event remains the
	authoritative immutable-group guard.
	"""
	user = _user(user)
	if user == "Administrator":
		return True
	if is_official(user):
		# A scoped record without a Data Group is Administrator-only. Officials
		# may create across sections, but must explicitly select one section.
		return bool(doc.get(DATA_GROUP_FIELD))
	data_group = get_user_data_group(user)
	if not data_group:
		return False

	permission_type = permission_type or ptype
	if doc.is_new() or not doc.get("name"):
		# Every permission check on an unsaved row gets the caller's section
		# stamped first, so Frappe's User Permission filter sees the group this
		# row will actually be saved with. The document event
		# ``stamp_and_lock_data_group`` remains the authoritative guard.
		#
		# ``not doc.get("name")`` matters on v16: ``Document.is_new()`` is
		# ``bool(doc.get("__islocal"))`` only, and docs built from a plain dict
		# (API payloads, tests, ``frappe.get_doc({...})``) never set ``__islocal``.
		doc.set(DATA_GROUP_FIELD, data_group)
		return True
	if doc.get(DATA_GROUP_FIELD) != data_group:
		return False
	return True


def refuse_share(doc, method: str | None = None) -> None:
	"""DocShare event: records of a Data Group are never shared.

	A share outranks the checks above. Frappe asks for shares after the
	permission hook has denied, and adds shared records to every list. Assigning
	a record to someone who cannot read it creates a share as well.
	"""
	from siraj_research.hooks import SCOPED_DOCTYPES

	if doc.share_doctype in SCOPED_DOCTYPES:
		frappe.throw(
			_("Records of a Data Group cannot be shared or assigned to users outside the group."),
			frappe.PermissionError,
		)


def tag_link_conditions(user: str | None = None, doctype: str | None = None) -> str:
	"""Hide the Tag Links of hidden records: each one holds a copy of the record's title."""
	from siraj_research.hooks import SCOPED_DOCTYPES

	user = _user(user)
	if user == "Administrator":
		return ""
	link = "`tabTag Link`"
	conditions = [f"{link}.`document_type` NOT IN ({', '.join(map(frappe.db.escape, SCOPED_DOCTYPES))})"]
	for scoped in SCOPED_DOCTYPES:
		conditions.append(
			f"({link}.`document_type` = {frappe.db.escape(scoped)} AND {link}.`document_name` IN "
			f"(SELECT `name` FROM `tab{scoped}` WHERE {get_permission_query_conditions(user, scoped)}))"
		)
	return f"({' OR '.join(conditions)})"


def has_tag_link_permission(doc, user: str | None = None, **kwargs) -> bool:
	from siraj_research.hooks import SCOPED_DOCTYPES

	return doc.document_type not in SCOPED_DOCTYPES or bool(
		frappe.has_permission(doc.document_type, "read", doc=doc.document_name, user=_user(user))
	)


def stamp_and_lock_data_group(doc, method: str | None = None) -> None:
	"""Server-stamp new rows and prohibit changing the immutable group."""
	if doc.doctype == DATA_GROUP_DOCTYPE:
		return

	if doc.is_new():
		if frappe.session.user == "Administrator" or is_official():
			# Officials and Administrator rely on the UI to show the group;
			# when nothing was set, fill the single fixed default (A-30) so
			# the row can never validate with a blank source.
			if not doc.get(DATA_GROUP_FIELD):
				default = get_default_data_group()
				if default:
					doc.set(DATA_GROUP_FIELD, default)
			return
		data_group = get_user_data_group() or get_default_data_group()
		if not data_group:
			frappe.throw(_("A Data Group membership is required."), frappe.PermissionError)
		doc.set(DATA_GROUP_FIELD, data_group)
		return

	original = frappe.db.get_value(doc.doctype, doc.name, DATA_GROUP_FIELD)
	if not original and frappe.session.user == "Administrator":
		return  # assigning an owner to a legacy row is not moving it
	if doc.get(DATA_GROUP_FIELD) != original:
		frappe.throw(_("Data Group cannot be changed after creation."), frappe.PermissionError)


def _collect_scoped_link_targets(
	container,
	scoped_set: frozenset[str],
	targets_by_dt: dict[str, set[str]],
) -> None:
	meta = frappe.get_meta(container.doctype)
	if not meta:
		return
	for df in meta.fields:
		ft = df.fieldtype
		if ft == "Link":
			target_dt = df.options
			if target_dt in scoped_set:
				val = container.get(df.fieldname)
				if val:
					targets_by_dt.setdefault(target_dt, set()).add(str(val))
		elif ft == "Dynamic Link":
			type_field = df.options
			target_dt = container.get(type_field) if type_field else None
			if target_dt in scoped_set:
				val = container.get(df.fieldname)
				if val:
					targets_by_dt.setdefault(target_dt, set()).add(str(val))


def validate_same_data_group_links(doc, method: str | None = None) -> None:
	"""Reject Link / Dynamic Link references to scoped records in another Data Group (HD-4).

	Wired on ``validate`` for all ``SCOPED_DOCTYPES`` so it runs inside
	``Document.run_before_save_methods`` AFTER ``before_validate``
	(``stamp_and_lock_data_group``) has stamped/locked ``doc.data_group`` and
	AFTER ``Document._validate_links`` has verified target existence. Covers
	parent fields and all child-table rows (evaluated against parent
	``doc.data_group``) for every role including ``SIRAJ Official`` and
	``Administrator``.
	"""
	from siraj_research.hooks import SCOPED_DOCTYPES

	scoped_set = frozenset(SCOPED_DOCTYPES)
	if doc.doctype not in scoped_set:
		return

	source_group = (doc.get(DATA_GROUP_FIELD) or "").strip()

	targets_by_dt: dict[str, set[str]] = {}
	_collect_scoped_link_targets(doc, scoped_set, targets_by_dt)
	for child in doc.get_all_children():
		_collect_scoped_link_targets(child, scoped_set, targets_by_dt)

	if not targets_by_dt:
		return

	if not source_group:
		frappe.throw(
			_("Linked records must belong to the same Data Group."),
			frappe.PermissionError,
		)

	# Single justified exception to Invariant 1 (recorded in HD-4 / C-03a):
	# perform ONE batched ``frappe.get_all`` per referenced scoped target DocType
	# selecting only ``("name", "data_group")`` so we can detect and reject
	# cross-group or blank-group links across ALL roles (including SIRAJ Official
	# and Administrator, where permission-scoped ``get_list`` would return
	# cross-group rows instead of distinguishing them). Target names/titles are
	# NEVER interpolated into the raised error message.
	for target_dt, names in targets_by_dt.items():
		rows = frappe.get_all(
			target_dt,
			filters={"name": ["in", sorted(names)]},
			fields=["name", DATA_GROUP_FIELD],
			limit_page_length=0,
		)
		group_by_name = {
			row["name"]: (row.get(DATA_GROUP_FIELD) or "").strip()
			for row in rows
		}
		for target_name in names:
			target_group = group_by_name.get(target_name, "")
			if not target_group or target_group != source_group:
				frappe.throw(
					_("Linked records must belong to the same Data Group."),
					frappe.PermissionError,
				)
