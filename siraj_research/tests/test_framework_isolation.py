"""Frappe features with their own access rules must respect the Data Group too.

The permission hooks cover documents, lists, searches, reports and exports. Shares
(also created by assigning a record) and tags follow rules of their own, and used
to show records of one section to the other.
"""

import json
from unittest.mock import patch

import frappe
import frappe.share
from frappe.desk.doctype.tag.tag import add_tag
from frappe.desk.form import assign_to
from frappe.desk.form.load import getdoc
from frappe.desk.query_report import run as run_report
from frappe.tests.utils import FrappeTestCase
from frappe.utils.password import check_password, update_password

from siraj_research import report_access
from siraj_research.patches.v2_13 import remove_shares_across_groups
from siraj_research.setup.install import setup
from siraj_research.tests._isolation_fixtures import (
	GC_ADMIN_USER,
	GD_ADMIN_USER,
	OFFICIAL_USER,
	RESEARCHER_GD_USER,
	_ensure_user,
)

COLLEAGUE = "gd2@example.com"


class TestFrameworkIsolation(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		frappe.set_user("Administrator")
		setup(frappe.generate_hash(length=16), commit=False)
		_ensure_user(OFFICIAL_USER, "Official", ("Group Member", "SIRAJ Administrator", "SIRAJ Official"))
		_ensure_user(RESEARCHER_GD_USER, "Researcher", ("Group Member", "SIRAJ Researcher"), "GD")
		# Frappe's default. The boundary must not depend on a site setting.
		frappe.db.set_single_value("System Settings", "disable_document_sharing", 0)

	def setUp(self):
		frappe.set_user(GD_ADMIN_USER)
		self.person = frappe.get_doc({"doctype": "Person", "name_en": "Hidden Person"}).insert()
		self.addCleanup(frappe.set_user, "Administrator")

	def readable_by(self, user):
		frappe.set_user(user)
		listed = bool(frappe.get_list("Person", filters={"name": self.person.name}))
		opened = frappe.has_permission("Person", "read", doc=self.person.name)
		self.assertEqual(listed, opened)
		return opened

	def test_a_record_cannot_be_shared(self):
		with self.assertRaises(frappe.PermissionError):
			frappe.share.add("Person", self.person.name, GC_ADMIN_USER)
		# Role permissions can be edited on a site; the rule must hold without them.
		frappe.set_user("Administrator")
		for target in ({"user": GC_ADMIN_USER}, {"everyone": 1}):
			with self.assertRaisesRegex(frappe.PermissionError, "Data Group"):
				frappe.share.add_docshare("Person", self.person.name, **target)
		self.assertFalse(self.readable_by(GC_ADMIN_USER))

	def test_assignment_stays_inside_the_section(self):
		frappe.set_user(RESEARCHER_GD_USER)
		task = {"doctype": "Person", "name": self.person.name, "description": "Please check"}
		assign_to.add({**task, "assign_to": [COLLEAGUE]})
		self.assertEqual([row.owner for row in assign_to.get(task)], [COLLEAGUE])
		with self.assertRaises(frappe.PermissionError):
			assign_to.add({**task, "assign_to": [GC_ADMIN_USER]})
		self.assertFalse(self.readable_by(GC_ADMIN_USER))

	def test_running_the_setup_again_leaves_accounts_alone(self):
		"""A disabled member stays disabled, and nobody gets the first password back."""
		frappe.set_user("Administrator")
		update_password(COLLEAGUE, "their-own-password")
		frappe.db.set_value("User", COLLEAGUE, "enabled", 0)
		setup("the-first-password", commit=False)
		self.assertEqual(frappe.db.get_value("User", COLLEAGUE, "enabled"), 0)
		self.assertEqual(check_password(COLLEAGUE, "their-own-password"), COLLEAGUE)
		frappe.db.set_value("User", COLLEAGUE, "enabled", 1)

	def test_patch_withdraws_only_shares_that_cross_the_boundary(self):
		def share(**target):
			doc = frappe.get_doc(
				{"doctype": "DocShare", "share_doctype": "Person", "share_name": self.person.name, "read": 1, **target}
			)
			doc.name = frappe.generate_hash(length=10)
			doc.db_insert()
			return doc.name

		frappe.set_user("Administrator")
		inside, outside, everyone = share(user=COLLEAGUE), share(user=GC_ADMIN_USER), share(everyone=1)
		self.assertTrue(self.readable_by(GC_ADMIN_USER), "a share that was made before the rule opens the record")
		frappe.set_user("Administrator")
		remove_shares_across_groups.execute()
		self.assertEqual(
			frappe.get_all("DocShare", {"name": ["in", [inside, outside, everyone]]}, pluck="name"), [inside]
		)
		self.assertFalse(self.readable_by(GC_ADMIN_USER))

	def test_a_tag_does_not_reveal_the_record(self):
		add_tag("Watch", "Person", self.person.name)
		link = {"document_type": "Person", "document_name": self.person.name}
		tagged = frappe.get_attr(frappe.override_whitelisted_method("frappe.desk.doctype.tag.tag.get_tagged_docs"))
		for user, visible in ((GD_ADMIN_USER, True), (OFFICIAL_USER, True), (GC_ADMIN_USER, False)):
			with self.subTest(user=user):
				frappe.set_user(user)
				self.assertEqual(bool(frappe.get_list("Tag Link", filters=link)), visible)
				doc = frappe.get_doc("Tag Link", frappe.db.get_value("Tag Link", link))
				self.assertEqual(bool(doc.has_permission("read")), visible)
				names = [row[0] for row in tagged("Person", "%Watch%")]
				self.assertEqual(self.person.name in names, visible)

	def test_tags_of_shared_reference_records_stay_visible(self):
		frappe.set_user("Administrator")
		country = frappe.db.get_value("Country", {})
		add_tag("Watch", "Country", country)
		frappe.set_user(GC_ADMIN_USER)
		self.assertTrue(frappe.get_list("Tag Link", filters={"document_type": "Country", "document_name": country}))

	def test_administrator_and_official_can_run_every_report(self):
		reports = frappe.get_all("Report", {"module": "Siraj Research", "is_standard": "Yes"}, pluck="name")
		self.assertTrue(reports)
		for user in (GD_ADMIN_USER, OFFICIAL_USER):
			frappe.set_user(user)
			for report in reports:
				with self.subTest(user=user, report=report):
					self.assertIn("result", run_report(report, filters=json.dumps({})))

	def test_a_shared_record_does_not_name_the_records_of_a_section_it_links_to(self):
		"""Frappe sends the titles of linked records with a form without asking for permission."""
		frappe.set_user(GD_ADMIN_USER)
		source_type = frappe.get_all("Source Type", pluck="name", limit_page_length=1)[0]
		source = frappe.get_doc({"doctype": "Source", "title": "Hidden Source", "source_type": source_type}).insert()
		frappe.set_user("Administrator")
		values = {"armament_name": "Shared Rifle", "primary_source": source.name, "evidence": [{"source": source.name}]}
		armament = _new_with_defaults("Armament", values)
		for user, visible in ((GC_ADMIN_USER, False), (GD_ADMIN_USER, False), (OFFICIAL_USER, True)):
			with self.subTest(user=user):
				frappe.set_user(user)
				frappe.local.response = frappe._dict(docs=[])
				getdoc("Armament", armament.name)
				self.assertEqual("Hidden Source" in frappe.as_json(frappe.local.response), visible)
				listed = frappe.get_list("Armament", filters={"name": armament.name}, fields=["name", "primary_source"])
				self.assertEqual(bool(listed[0].get("primary_source")), visible)
		# Someone who cannot see the link must not remove it by saving the record.
		frappe.set_user(GD_ADMIN_USER)
		copy = frappe.get_doc("Armament", armament.name)
		copy.apply_fieldlevel_read_permissions()
		copy.update({"primary_source": None, "evidence": []})
		copy.save()
		frappe.set_user("Administrator")
		armament.reload()
		self.assertEqual((armament.primary_source, len(armament.evidence)), (source.name, 1))

	def test_lists_check_each_document_only_when_the_query_cannot_see_a_rule(self):
		def names():
			return [row["name"] for row in report_access.readable_rows("Person", ["name_en"])]

		self.assertIn(self.person.name, names())
		with patch.object(frappe, "has_permission", wraps=frappe.has_permission) as check:
			names()
		self.assertEqual([call for call in check.call_args_list if call.kwargs.get("doc")], [])

		hooks = frappe.get_hooks("has_permission")
		foreign = {**hooks, "Person": [*hooks["Person"], f"{__name__}.refuse"]}
		original = frappe.get_hooks
		with patch.object(
			frappe,
			"get_hooks",
			lambda hook=None, *args, **kwargs: foreign
			if hook == "has_permission"
			else original(hook, *args, **kwargs),
		):
			self.assertNotIn(self.person.name, names())

	def test_lists_respect_user_permissions(self):
		first, second = frappe.get_all("Country", pluck="name", limit_page_length=2)
		self.person.db_set("nationality", first)
		frappe.set_user("Administrator")
		permission = frappe.get_doc(
			{"doctype": "User Permission", "user": GD_ADMIN_USER, "allow": "Country", "for_value": second}
		).insert()
		self.addCleanup(permission.delete, ignore_permissions=True)
		frappe.set_user(GD_ADMIN_USER)
		listed = [row["name"] for row in report_access.readable_rows("Person", ["name_en"])]
		self.assertNotIn(self.person.name, listed)


def _new_with_defaults(doctype, values):
	"""Insert a document, filling the required fields that the test does not care about."""
	doc = frappe.get_doc({"doctype": doctype, **values})
	for field in doc.meta.get("fields", {"reqd": 1}):
		if doc.get(field.fieldname) or field.fieldtype not in ("Data", "Link", "Select"):
			continue
		first = {"Data": "Test", "Select": (field.options or "").strip().split("\n")[0]}
		doc.set(field.fieldname, first.get(field.fieldtype) or frappe.db.get_value(field.options, {}))
	return doc.insert()


def refuse(doc, **kwargs):
	"""Stands for the ``has_permission`` hook of another app."""
	return False
