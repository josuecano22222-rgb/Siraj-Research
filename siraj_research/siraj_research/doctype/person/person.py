# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate

from siraj_research.database import all_or_nothing
from siraj_research.siraj_research.doctype.person_marriage.person_marriage import (
	PROBLEM_MESSAGES as MARRIAGE_PROBLEMS,
)
from siraj_research.utils.display_name import set_display_name
from siraj_research.utils.family import build_family_summary, derive_is_grandparent
from siraj_research.utils.marriage import (
	derive_marital_status,
	is_current_union,
	newest_union,
	reciprocal_index,
	reciprocal_payload,
	union_problems,
)
from siraj_research.utils.military import SERVICE_STATUS_TRANSITIONS, check_transition
from siraj_research.utils.name_parts import compose_full_name, decompose_full_name
from siraj_research.utils.phone import (
	find_duplicate_normalized,
	normalize_phone,
	validate_single_primary,
)


class Person(Document):
	def before_validate(self):
		self.build_full_names()
		set_display_name(
			self,
			"full_name_en",
			"full_name_ar",
			"name_en",
			"name_ar",
		)

	def build_full_names(self):
		"""Compose the English and Arabic full names from name components.

		Skips blank parts, joins with single spaces, and writes the result to
		the read-only full-name fields. The stored text stays as typed; this
		only produces the searchable, display-ready composed form.
		"""
		self.full_name_en = compose_full_name(
			self.get("first_name_en"),
			self.get("second_name_en"),
			self.get("third_name_en"),
			self.get("last_name_en"),
		)
		self.full_name_ar = compose_full_name(
			self.get("first_name_ar"),
			self.get("second_name_ar"),
			self.get("third_name_ar"),
			self.get("last_name_ar"),
		)

	@frappe.whitelist(methods=["POST"])
	def decompose_name_components(
		self, full_name=None, lang="en", strategy="edges", overwrite=False
	):
		"""Distribute a full-name string across the four name-component fields.

		The reverse of :meth:`build_full_names`: takes a full name and splits
		it back across first / second / third / last name fields using
		:func:`siraj_research.utils.name_parts.decompose_full_name`.

		Parameters
		----------
		full_name : str, optional
			The full name to split. If omitted, the user-editable
			``name_{lang}`` field is used — the full_name_{lang} field is
			read-only and computed *from* the components, so it is empty
			until they are filled. The button therefore sources the text the
			user actually typed.
		lang : "en" or "ar"
			Which language's component fields to fill.
		strategy : "edges" or "sequential"
			Distribution strategy forwarded to the pure helper.
		overwrite : bool
			When False (default), only blank component fields are filled —
			existing manual edits are preserved. When True, the four fields
			are replaced wholesale.

		Returns the dict of the four component fields actually written, so the
		caller (form button / API) can confirm what changed.
		"""
		if lang not in ("en", "ar"):
			frappe.throw(_("lang must be 'en' or 'ar'."), title=_("Invalid language"))
		if strategy not in ("edges", "sequential"):
			frappe.throw(
				_("strategy must be 'edges' or 'sequential'."),
				title=_("Invalid strategy"),
			)

		if full_name is None:
			full_name = self.get(f"name_{lang}") or self.get(f"full_name_{lang}") or ""

		parts = decompose_full_name(full_name, strategy=strategy)

		field_map = {
			"first_name": f"first_name_{lang}",
			"second_name": f"second_name_{lang}",
			"third_name": f"third_name_{lang}",
			"last_name": f"last_name_{lang}",
		}
		written = {}
		for key, fieldname in field_map.items():
			value = parts[key]
			if not overwrite and self.get(fieldname):
				# Preserve an existing manual value; skip this field.
				written[key] = self.get(fieldname)
				continue
			setattr(self, fieldname, value)
			written[key] = value

		# Recompose so full_name stays consistent with the (possibly partly
		# preserved) component fields — the two directions stay in sync.
		self.build_full_names()
		set_display_name(
			self, "full_name_en", "full_name_ar", "name_en", "name_ar"
		)
		# Persist the decomposed components (and the recomputed full name /
		# display name). Without this save the in-memory attribute changes
		# are lost — the form reload reloads from the DB, showing empty
		# fields. self.save() runs the standard validation hooks and
		# respects the caller's write permissions.
		self.save()
		return written

	def on_trash(self):
		from siraj_research.utils.relationship_delete import block_delete_if_referenced

		block_delete_if_referenced(self.doctype, self.name)

	def validate(self):
		self.validate_phone_table()
		self.validate_military()
		self.validate_service_status()
		self.validate_leadership_assessments()
		self.validate_marriages()
		self.validate_family()  # its summary names the marital status and the spouse
		self.validate_additional_fields()

	def validate_phone_table(self):
		"""Normalize each phone row, reject blanks/duplicates, one primary.

		The pure helpers do the arithmetic; this only applies the rules to the
		child-table rows and surfaces them in the form's language.
		"""
		rows = self.get("phone_table") or []
		if not rows:
			return

		for row in rows:
			normalized = normalize_phone(row.phone_number or "")
			if normalized is None:
				frappe.throw(
					_("Row {0}: the phone number is empty or contains letters.").format(row.idx),
					title=_("Invalid phone number"),
				)
			row.normalized_number = normalized

		duplicates = find_duplicate_normalized(rows)
		if duplicates:
			frappe.throw(
				_("Duplicate phone number(s) on this Person: {0}.").format(
					", ".join(sorted(duplicates))
				),
				title=_("Duplicate phone number"),
			)

		ok, primary_count = validate_single_primary(rows)
		if not ok:
			frappe.throw(
				_("At most one primary phone number is allowed: {0}.").format(primary_count),
				title=_("Primary phone number"),
			)

	def validate_military(self):
		"""The six military attributes only apply to a military person (migration 020)."""
		if self.category == "Military":
			return
		if self.service_status or self.rank_title:
			frappe.msgprint(
				_("Rank and service status are only meaningful for a person of the Military category."),
				indicator="orange",
				alert=True,
			)

	def validate_service_status(self):
		"""app/schemas.py SERVICE_STATUS_TRANSITIONS, plus the source's retire guard.

		`_person_service_guard` in `app/military/service.py` refuses to retire a person
		while a current command appointment is open:
		    the evidence lives on another
		DocType, which is why this cannot be a field rule.
		"""
		before = self.get_doc_before_save()
		if not before or before.service_status == self.service_status:
			return
		check_transition(
			SERVICE_STATUS_TRANSITIONS, "service_status", before.service_status, self.service_status, "Person"
		)
		if self.service_status == "Retired":
			open_appointment = frappe.db.get_value(
				"Command Appointment",
				{"commander": self.name, "is_current": 1, "relieved_date": ("is", "not set")},
				"name",
			)
			if open_appointment:
				frappe.throw(
					_("{0} still holds a current appointment ({1}). Relieve them first.").format(
						self.name, open_appointment
					),
					title=_("Cannot retire"),
				)

	def validate_leadership_assessments(self):
		"""rules.check_trait — an assessment needs a basis and cannot be future-dated."""
		today = getdate()
		for row in self.get("leadership_assessments") or []:
			if not (row.assessed_by or row.assessed_at or row.evidence_note):
				frappe.throw(
					_(
						"Row {0}: a leadership assessment needs a basis — an assessor, a date or evidence."
					).format(row.idx),
					title=_("Assessment without a basis"),
				)
			if row.assessed_at and getdate(row.assessed_at) > today:
				frappe.throw(_("Row {0}: an assessment cannot be dated in the future.").format(row.idx))

	def validate_additional_fields(self):
		"""Keep per-person custom labels clear and unambiguous."""
		seen = set()
		for row in self.get("additional_fields") or []:
			label = (row.field_label or "").strip()
			if not label:
				frappe.throw(_("Row {0}: a custom field needs a label.").format(row.idx))
			row.field_label = label
			key = label.casefold()
			if key in seen:
				frappe.throw(
					_("Row {0}: custom field label '{1}' is already used on this Person.").format(
						row.idx, label
					),
					title=_("Duplicate custom field label"),
				)
			seen.add(key)

	def validate_family(self):
		"""Family tab: date sanity, person-exclusive rules, derived fields.

		Spouse/children/grandchildren are embedded rows — they never Link to
		another Person, so a person's family stays exclusive to their record.
		Siblings may optionally link (a sibling can be a subject in their own
		right). Marital status only gates the UI: hidden values are kept.
		"""
		today = getdate()
		if self.marriage_date and getdate(self.marriage_date) > today:
			frappe.throw(_("Marriage date cannot be in the future."))
		if (self.marriage_date and self.birth_date
				and getdate(self.marriage_date) < getdate(self.birth_date)):
			frappe.throw(_("Marriage date cannot precede the person's birth date."))
		if self.spouse_birth_date and getdate(self.spouse_birth_date) > today:
			frappe.throw(_("Spouse date of birth cannot be in the future."))

		children = self.get("children") or []
		child_births = {}
		for row in children:
			if row.child_name:
				child_births[row.child_name] = row.birth_date
			if not row.birth_date:
				continue
			bd = getdate(row.birth_date)
			if bd > today:
				frappe.throw(
					_("Row {0}: a child's date of birth cannot be in the future.").format(row.idx),
					title=_("Family data"),
				)
			if self.birth_date and bd < getdate(self.birth_date):
				frappe.throw(
					_("Row {0}: a child cannot be born before the person.").format(row.idx),
					title=_("Family data"),
				)

		child_names = set(child_births)
		for row in self.get("grandchildren") or []:
			if row.through_child and row.through_child not in child_names:
				frappe.throw(
					_("Row {0}: 'Through' must name one of this person's children.").format(row.idx),
					title=_("Family data"),
				)
			if row.birth_date:
				bd = getdate(row.birth_date)
				if bd > today:
					frappe.throw(
						_("Row {0}: a grandchild's date of birth cannot be in the future.").format(row.idx),
						title=_("Family data"),
					)
				if self.birth_date and bd < getdate(self.birth_date):
					frappe.throw(
						_("Row {0}: a grandchild cannot be born before the person.").format(row.idx),
						title=_("Family data"),
					)
				parent_birth = child_births.get(row.through_child)
				if parent_birth and bd < getdate(parent_birth):
					frappe.throw(
						_("Row {0}: a grandchild cannot be born before their parent.").format(row.idx),
						title=_("Family data"),
					)

		for row in self.get("siblings") or []:
			if row.person and self.name and row.person == self.name:
				frappe.throw(
					_("Row {0}: a person cannot be listed as their own sibling.").format(row.idx),
					title=_("Family data"),
				)
			if not row.sibling_name and row.person:
				# Convenience only: fill the visible name from the linked Person when readable.
				if frappe.has_permission("Person", "read", doc=row.person):
					row.sibling_name = (
						frappe.db.get_value("Person", row.person, "display_name")
						or frappe.db.get_value("Person", row.person, "name_en")
						or row.person
					)

		# Derived, recomputed on every save so every surface agrees.
		self.is_grandparent = derive_is_grandparent(
			row.number_of_children for row in children
		)
		marriages = self.get("marriages") or []
		current = newest_union(marriages)
		self.family_summary = build_family_summary(
			{
				"marital_status": self.marital_status,
				"spouse_name": self.spouse_name,
				"children_count": len(children),
				"grandchildren_count": len(self.get("grandchildren") or []),
				"siblings_count": len(self.get("siblings") or []),
				"marriages_count": len(marriages),
				"current_spouse_name": (
					(current.get("spouse_name") or current.get("person")) if current else None
				),
			},
			translate=_,
		)

	def validate_marriages(self):
		"""The Marriages table: validate each union, derive the two summary facts.

		A person may have several spouses — at once or in sequence — so each row
		is one union with its own status and dates. The person-level marital
		status is *derived* while rows exist, because the rows are the record;
		with no rows it stays exactly as typed, so a legacy record that only has
		the flat Spouse block keeps working. ``current_spouse`` answers the
		question the field cannot: who is the spouse *now*.
		"""
		rows = self.get("marriages") or []
		for row in rows:
			problems = union_problems(
				spouse_person=row.person,
				spouse_name=row.spouse_name,
				status=row.status,
				marriage_date=row.marriage_date,
				end_date=row.end_date,
				person_name=self.name,
			)
			if problems:
				frappe.throw(
					_("Row {0}: {1}.").format(
						row.idx,
						" ".join(_(MARRIAGE_PROBLEMS[token]) for token in problems),
					),
					title=_("Marriage record"),
				)
			row.is_current = is_current_union(row.status, row.end_date)

		derived = derive_marital_status([(row.status, row.end_date) for row in rows])
		if derived:
			self.marital_status = derived

		current = newest_union(rows)
		self.current_spouse = (current.get("person") if current else None) or None

	def on_update(self):
		"""One union, both dossiers: mirror what this save changed on the spouse."""
		self.sync_marriages()

	def sync_marriages(self):
		"""Keep the reciprocal row on each linked spouse's record in step.

		Recursion is stopped with a flag: the spouse's own save must not mirror
		back. A spouse this user may not write to is reported, never bypassed.
		"""
		before = self.get_doc_before_save()
		previous = [row for row in (before.get("marriages") or []) if row.person] if before else []
		current = [row for row in (self.get("marriages") or []) if row.person]
		if not previous and not current:
			return
		flags = getattr(frappe, "flags", None)
		if flags is not None and flags.get("siraj_marriage_sync"):
			return

		if flags is not None:
			flags.siraj_marriage_sync = True
		try:
			for row in current:
				self._mirror_union(row)
			for row in previous:
				if not self._union_still_listed(row, current):
					self._forget_union(row)
		finally:
			if flags is not None:
				flags.siraj_marriage_sync = False

	def _mirror_union(self, row):
		"""Write (or update) this same union on the spouse's own record."""

		def write(spouse):
			payload = reciprocal_payload(row, self.name, self.display_name or self.full_name_en or self.name)
			rows = spouse.get("marriages") or []
			index = reciprocal_index(rows, self.name, row.marriage_date)
			if index is None:
				spouse.append("marriages", payload)
				return True
			changed = {
				key: value for key, value in payload.items() if (rows[index].get(key) or None) != (value or None)
			}
			for key, value in changed.items():
				rows[index].set(key, value)
			return bool(changed)

		self._change_spouse(row.person, write, _("The marriage could not be recorded on {0}: {1}"))

	def _forget_union(self, row):
		"""A row removed here removes its mirror there — otherwise a ghost remains."""

		def remove(spouse):
			rows = spouse.get("marriages") or []
			index = reciprocal_index(rows, self.name, row.marriage_date)
			if index is not None:
				rows.pop(index)
			return index is not None

		self._change_spouse(row.person, remove, _("The marriage could not be removed from {0}: {1}"))

	def _change_spouse(self, name, change, failed):
		"""Apply ``change`` to the spouse's record, completely or not at all.

		This record is already written, so a problem with the other one is only
		reported.
		"""
		if not frappe.has_permission("Person", "write", doc=name):
			self._report_spouse(failed.format(name, _("you may not change that record.")))
			return
		messages = len(frappe.message_log)
		try:
			with all_or_nothing():
				spouse = frappe.get_doc("Person", name)
				if change(spouse):
					spouse.flags.siraj_marriage_sync = True
					spouse.save()
		except Exception as exc:
			del frappe.message_log[messages:]  # its error is not an error of this record
			self._report_spouse(failed.format(name, exc))

	@staticmethod
	def _report_spouse(message):
		frappe.msgprint(message, indicator="orange", alert=True)

	@staticmethod
	def _union_still_listed(row, current) -> bool:
		key = (row.person, str(row.marriage_date or ""))
		return any(
			(candidate.person, str(candidate.marriage_date or "")) == key for candidate in current
		)
