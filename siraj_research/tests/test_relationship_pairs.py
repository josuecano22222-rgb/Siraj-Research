# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Endpoint policy of every Relationship Type (fail-closed registry).

Pure tests check the reviewed registry file. The Frappe tests run against the
types that the installation actually seeded, with no manual Allowed Pair rows,
so they prove a fresh install enforces the policy.
"""

import unittest

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research.relationship_pairs import (
    ENDPOINT_DOCTYPES,
    apply_registry,
    load_lookup_meta,
    load_registry,
    validate_registry,
)
from siraj_research.siraj_research.doctype.relationship.test_relationship_enforcement import (
    TestRelationshipEnforcement as _Helpers,
)


class TestRegistryFile(unittest.TestCase):
    def test_registry_is_valid(self):
        self.assertEqual(validate_registry(load_registry(), load_lookup_meta()), [])

    def test_every_lookup_code_has_pairs(self):
        registry = load_registry()
        self.assertEqual(set(registry), set(load_lookup_meta()))
        self.assertTrue(all(registry.values()))

    def test_symmetric_type_not_closed_under_swap_is_rejected(self):
        registry = {"colleague_of": [("Person", "Institution")]}
        meta = {"colleague_of": {"symmetric": True}}
        problems = validate_registry(registry, meta)
        self.assertTrue(any("closed under swap" in p for p in problems), problems)

    def test_unknown_endpoint_is_rejected(self):
        registry = {"employed_by": [("Person", "Source Document")]}
        problems = validate_registry(registry, {"employed_by": {}})
        self.assertTrue(any("not an endpoint DocType" in p for p in problems), problems)

    def test_inverse_mismatch_is_rejected(self):
        registry = {"member_of": [("Person", "Institution")], "has_member": [("Person", "Institution")]}
        meta = {"member_of": {"inverse": "has_member"}, "has_member": {"inverse": "member_of"}}
        problems = validate_registry(registry, meta)
        self.assertTrue(any("not the swap of inverse" in p for p in problems), problems)

    def test_missing_code_is_rejected(self):
        problems = validate_registry({}, {"employed_by": {}})
        self.assertTrue(any("missing from the pair registry" in p for p in problems), problems)


class TestInstalledPolicy(FrappeTestCase):
    """Runs on the seeded site; never creates Allowed Pair rows by hand."""

    _ensure_data_group = staticmethod(_Helpers._ensure_data_group)
    _ensure_vocab = staticmethod(_Helpers._ensure_vocab)
    _cleanup = staticmethod(_Helpers._cleanup)
    _make_endpoint = _Helpers._make_endpoint

    def _type_for(self, code):
        name = frappe.db.get_value("Relationship Type", {"code": code}, "name")
        self.assertTrue(name, f"seeded Relationship Type {code} is missing")
        return name

    def _installed_pairs(self, name):
        rows = frappe.get_all(
            "Relationship Type Allowed Pair",
            filters={"parenttype": "Relationship Type", "parent": name},
            fields=["subject_doctype", "object_doctype"],
        )
        return {(r.subject_doctype, r.object_doctype) for r in rows}

    def test_every_installed_type_matches_the_registry(self):
        registry = load_registry()
        for code, pairs in registry.items():
            name = frappe.db.get_value("Relationship Type", {"code": code}, "name")
            if not name:
                continue  # not every code is installed on every site
            self.assertEqual(self._installed_pairs(name), set(pairs), code)

    def test_no_installed_type_is_unrestricted(self):
        for name in frappe.get_all("Relationship Type", pluck="name"):
            self.assertTrue(self._installed_pairs(name), f"{name} has no allowed pairs")

    def test_endpoints_match_relationship_doctype_options(self):
        options = frappe.get_meta("Relationship").get_field("subject_type").options.split("\n")
        self.assertEqual(set(options), set(ENDPOINT_DOCTYPES))
        self.assertEqual(
            set(frappe.get_meta("Relationship").get_field("object_type").options.split("\n")),
            set(ENDPOINT_DOCTYPES),
        )

    def test_apply_registry_is_idempotent(self):
        result = apply_registry()
        self.assertEqual(result["filled"], [])

    def test_invalid_endpoint_refused_on_seeded_type(self):
        rt = self._type_for("employed_by")
        person = self._make_endpoint("Person", "PAIRS Person Invalid")
        place = self._make_endpoint("Place", "PAIRS Place Invalid")
        try:
            doc = frappe.get_doc(
                {
                    "doctype": "Relationship",
                    "naming_series": "REL-.####",
                    "relationship_type": rt,
                    "subject_type": "Person",
                    "subject": person.name,
                    "object_type": "Place",
                    "object": place.name,
                    "data_group": person.data_group,
                }
            )
            with self.assertRaises(frappe.ValidationError):
                doc.insert(ignore_permissions=True)
        finally:
            self._cleanup(person, place)

    def test_valid_endpoint_accepted_on_seeded_type(self):
        rt = self._type_for("employed_by")
        person = self._make_endpoint("Person", "PAIRS Person Valid")
        institution = self._make_endpoint("Institution", "PAIRS Institution Valid")
        rel = None
        try:
            rel = frappe.get_doc(
                {
                    "doctype": "Relationship",
                    "naming_series": "REL-.####",
                    "relationship_type": rt,
                    "subject_type": "Person",
                    "subject": person.name,
                    "object_type": "Institution",
                    "object": institution.name,
                    "data_group": person.data_group,
                }
            ).insert(ignore_permissions=True)
            self.assertEqual(rel.direction, "Directed")
        finally:
            if rel is not None:
                frappe.delete_doc("Relationship", rel.name, ignore_permissions=True, force=True)
            self._cleanup(person, institution)
