# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The entity Relationships panel API (replaces the removed Connections links)."""

from unittest import mock

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research import hooks
from siraj_research.api.entity_relationships import ENTITY_DOCTYPES, get_entity_relationships
from siraj_research.siraj_research.doctype.relationship.test_relationship_enforcement import (
	TestRelationshipEnforcement as _Helpers,
)
from siraj_research.tests._isolation_fixtures import _ensure_user

GC_USER = "rel.panel.gc@siraj.test"


class TestEntityRelationships(FrappeTestCase):
	_ensure_data_group = staticmethod(_Helpers._ensure_data_group)
	_ensure_vocab = staticmethod(_Helpers._ensure_vocab)
	_cleanup = staticmethod(_Helpers._cleanup)
	_make_endpoint = _Helpers._make_endpoint

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		self._ensure_data_group("GC")
		self.person = self._make_endpoint("Person", "PANEL Person")
		self.other_person = self._make_endpoint("Person", "PANEL Colleague")
		self.institution = self._make_endpoint("Institution", "PANEL Institution")
		self.rels = []

	def tearDown(self):
		frappe.set_user("Administrator")
		for rel in self.rels:
			frappe.delete_doc("Relationship", rel, ignore_permissions=True, force=True)
		self._cleanup(self.person, self.other_person, self.institution)
		if frappe.db.exists("User", GC_USER):
			frappe.delete_doc("User", GC_USER, ignore_permissions=True, force=True)
		super().tearDown()

	def _relate(self, rel_type_code, subject_type, subject, object_type, obj):
		rt = frappe.db.get_value("Relationship Type", {"code": rel_type_code}, "name")
		rel = frappe.get_doc(
			{
				"doctype": "Relationship",
				"naming_series": "REL-.####",
				"relationship_type": rt,
				"subject_type": subject_type,
				"subject": subject,
				"object_type": object_type,
				"object": obj,
				"data_group": self.person.data_group,
			}
		).insert(ignore_permissions=True)
		self.rels.append(rel.name)
		return rel

	def test_panel_lists_outgoing_from_subject_and_incoming_on_object(self):
		rel = self._relate("employed_by", "Person", self.person.name, "Institution", self.institution.name)

		person_view = get_entity_relationships("Person", self.person.name)["relationships"]
		self.assertEqual([r["name"] for r in person_view], [rel.name])
		self.assertEqual(person_view[0]["direction"], "outgoing")
		self.assertEqual(person_view[0]["other_doctype"], "Institution")
		self.assertEqual(person_view[0]["other_name"], self.institution.name)

		inst_view = get_entity_relationships("Institution", self.institution.name)["relationships"]
		self.assertEqual([r["name"] for r in inst_view], [rel.name])
		self.assertEqual(inst_view[0]["direction"], "incoming")
		self.assertEqual(inst_view[0]["other_name"], self.person.name)

	def test_incoming_side_reads_with_the_inverse_label(self):
		# "Employed by" from the person is "Employs" from the institution (Relationship Type.inverse_type).
		self._relate("employed_by", "Person", self.person.name, "Institution", self.institution.name)
		person_view = get_entity_relationships("Person", self.person.name)["relationships"]
		inst_view = get_entity_relationships("Institution", self.institution.name)["relationships"]
		self.assertEqual(person_view[0]["relationship_type_label"], "Employed by")
		self.assertEqual(inst_view[0]["relationship_type_label"], "Employs")

	def test_symmetric_type_keeps_its_label_on_both_ends(self):
		self._relate("colleague_of", "Person", self.person.name, "Person", self.other_person.name)
		labels = {
			get_entity_relationships("Person", name)["relationships"][0]["relationship_type_label"]
			for name in (self.person.name, self.other_person.name)
		}
		self.assertEqual(labels, {frappe.db.get_value("Relationship Type", {"code": "colleague_of"}, "label_en")})

	def test_symmetric_relationship_is_mutual_on_both_entities(self):
		rel = self._relate("colleague_of", "Person", self.person.name, "Person", self.other_person.name)
		for doctype, name in (("Person", self.person.name), ("Person", self.other_person.name)):
			rows = get_entity_relationships(doctype, name)["relationships"]
			self.assertEqual([r["direction"] for r in rows], ["symmetric"], name)
			self.assertEqual(rows[0]["name"], rel.name)

	def test_self_link_on_non_hierarchical_type_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			self._relate("colleague_of", "Person", self.person.name, "Person", self.person.name)

	def test_empty_entity_returns_empty_list(self):
		result = get_entity_relationships("Person", self.person.name)
		self.assertEqual(result, {"relationships": [], "truncated": False})

	def test_other_data_group_cannot_read_the_entity_or_its_edges(self):
		self._relate("employed_by", "Person", self.person.name, "Institution", self.institution.name)
		_ensure_user(GC_USER, "Panel GC", ("Group Member", "SIRAJ Researcher"), data_group="GC")
		frappe.set_user(GC_USER)
		try:
			with self.assertRaises(frappe.PermissionError):
				get_entity_relationships("Person", self.person.name)
		finally:
			frappe.set_user("Administrator")

	def test_edge_is_omitted_when_the_other_endpoint_is_unreadable(self):
		self._relate("employed_by", "Person", self.person.name, "Institution", self.institution.name)
		real = frappe.has_permission
		hidden = self.institution.name

		def hide_institution(doctype, ptype="read", doc=None, *args, **kwargs):
			if doctype == "Institution" and doc == hidden:
				return False
			return real(doctype, ptype, doc, *args, **kwargs)

		with mock.patch("frappe.has_permission", side_effect=hide_institution):
			rows = get_entity_relationships("Person", self.person.name)["relationships"]
		self.assertEqual(rows, [])

	def test_endpoint_is_reached_by_its_dotted_path_as_the_client_calls_it(self):
		self._relate("employed_by", "Person", self.person.name, "Institution", self.institution.name)
		result = frappe.call(
			"siraj_research.api.entity_relationships.get_entity_relationships",
			doctype="Person",
			name=self.person.name,
		)
		self.assertEqual(len(result["relationships"]), 1)

	def test_only_entity_doctypes_are_served(self):
		with self.assertRaises(frappe.PermissionError):
			get_entity_relationships("Relationship", self.person.name)

	def test_panel_script_is_registered_on_each_entity_form(self):
		for doctype in ENTITY_DOCTYPES:
			files = hooks.doctype_js[doctype]
			self.assertIn("public/js/entity_relationships.js", files, doctype)
			self.assertIn("public/js/data_group_scope.js", files, doctype)
