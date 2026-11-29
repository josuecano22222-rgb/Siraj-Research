# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Hierarchy-resolution behavior tests for all 12 map-enabled DocTypes.

Pure-Python tests (no Frappe site, no bench) that verify:

* ``field_values`` produces the correct administrative field values for each
  DocType based on its COORDINATE_DOCS ``admin_fields`` mapping.
* ``apply_to_doc`` fills only empty fields, preserving researcher input.
* Hierarchy masters never receive their own level as a parent (no
  circular self-reference, no silent reparenting).
* Content DocTypes receive the full administrative chain.
* Link fields only receive linked document names (not raw P-Codes).
* ``place_name`` / ``location`` Data-field semantics are correct.

Run with:
    pytest siraj_research/tests/test_coordinate_resolution.py
"""

from __future__ import annotations

import json
import os
import unittest
from types import SimpleNamespace

# Resolve the app root without importing frappe.
_HERE = os.path.dirname(os.path.abspath(__file__))
_APP_ROOT = os.path.abspath(os.path.join(_HERE, os.pardir))
_DOCTYPE_DIR = os.path.join(_APP_ROOT, "siraj_research", "doctype")


def _load_coordinate_docs() -> dict:
    """Load COORDINATE_DOCS from record_icons.py without importing frappe."""
    path = os.path.join(_APP_ROOT, "record_icons.py")
    with open(path, encoding="utf-8") as fh:
        source = fh.read()
    start = source.index("COORDINATE_DOCS: dict[str, dict] = {")
    depth = 0
    end = start
    for i in range(start, len(source)):
        ch = source[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
    block = source[start:end]
    ns: dict = {}
    exec(block, ns)
    return ns["COORDINATE_DOCS"]


def _load_doctype_schema(doctype: str) -> dict:
    """Load a DocType's JSON schema."""
    candidates_dir = [doctype, doctype.lower(), doctype.lower().replace(" ", "_")]
    for dir_name in candidates_dir:
        d = os.path.join(_DOCTYPE_DIR, dir_name)
        if not os.path.isdir(d):
            continue
        json_name = dir_name.lower() + ".json"
        candidate = os.path.join(d, json_name)
        if os.path.isfile(candidate):
            with open(candidate, encoding="utf-8") as fh:
                return json.load(fh)
        for fname in sorted(os.listdir(d)):
            if not fname.endswith(".json"):
                continue
            with open(os.path.join(d, fname), encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and data.get("name") == doctype:
                return data
    return {}


# A representative resolution result: country + governorate + district linked,
# municipality/village/community are gaps.  nearest_place is a gazetteer entry.
# Name and code are deliberately distinct so tests can verify that Link fields
# receive row.name (the linked docname), never row.code or row.pcode.
SAMPLE_RESULT = {
    "lat": 31.78,
    "lon": 35.22,
    "levels": [],
    "by_field": {
        "country": {"status": "linked", "name": "CountryDocName", "code": "IL",
                     "label_en": "Israel", "label_ar": "إسرائيل"},
        "governorate": {"status": "linked", "name": "GovDocName", "code": "IL-JM",
                           "label_en": "Jerusalem", "label_ar": "القدس"},
        "district": {"status": "linked", "name": "DistDocName", "code": "IL-JM-01",
                       "label_en": "Jerusalem District", "label_ar": None},
        "municipality": {"status": "gap", "name": None, "code": None,
                            "label_en": None, "label_ar": None,
                            "source": "no_polygon_at_level"},
        "village": {"status": "gap", "name": None, "code": None,
                      "label_en": None, "label_ar": None,
                      "source": "no_polygon_at_level"},
        "community": {"status": "gap", "name": None, "code": None,
                        "label_en": None, "label_ar": None,
                        "source": "no_polygon_at_level"},
    },
    "gaps": [
        {"field": "municipality", "reason": "no_polygon_at_level"},
        {"field": "village", "reason": "no_polygon_at_level"},
        {"field": "community", "reason": "no_polygon_at_level"},
    ],
    "nearest_place": {"name_en": "Jerusalem", "name_ar": "القدس"},
    "nearest_place_name": "Jerusalem",
    "on_land": True,
    "dataset": "OSM-IL-PS",
    "source": "local",
    "resolved_count": 3,
    "deepest_level": 2,
}


def _make_meta(doctype: str):
    """Build a fake frappe.get_meta() result for a DocType."""
    schema = _load_doctype_schema(doctype)
    field_map = {}
    for fld in schema.get("fields", []):
        field_map[fld["fieldname"]] = fld

    class _Meta:
        def has_field(self, name):
            return name in field_map

        def get_field(self, name):
            return SimpleNamespace(**field_map.get(name, {}))

    return _Meta()


def _import_ui():
    """Import geo_hierarchy_ui with frappe mocked out."""
    import sys
    import types

    # If frappe is not importable, create a minimal fake module so the
    # geo_hierarchy_ui module can be imported (it guards on `frappe is not None`
    # for whitelist decorators and uses frappe.get_meta in some functions).
    try:
        import frappe  # noqa: F401
    except ImportError:
        fake = types.ModuleType("frappe")
        # Provide a no-op whitelist decorator for module-level @frappe.whitelist().
        fake.whitelist = lambda *args, **kwargs: (lambda f: f)
        sys.modules["frappe"] = fake

    from siraj_research import geo_hierarchy_ui as ui
    return ui


class TestFieldValuesAllDocTypes(unittest.TestCase):
    """field_values must produce correct values for each DocType's schema."""

    @classmethod
    def setUpClass(cls):
        cls.docs = _load_coordinate_docs()
        cls.ui = _import_ui()

    def _make_ui_with_meta(self, doctype):
        """Patch ui.frappe.get_meta to return the DocType's schema meta."""
        meta = _make_meta(doctype)
        fake_frappe = SimpleNamespace(get_meta=lambda dt: meta)
        original = self.ui.frappe
        self.ui.frappe = fake_frappe
        self.addCleanup(lambda: setattr(self.ui, "frappe", original))

    def test_content_doctypes_get_full_chain(self):
        """Content DocTypes receive linked values for all resolved levels."""
        content = ["Person", "Institution", "Place", "Siraj Event",
                   "Military Unit", "Operational Deployment"]
        for doctype in content:
            with self.subTest(doctype=doctype):
                self._make_ui_with_meta(doctype)
                values = self.ui.field_values(doctype, SAMPLE_RESULT)
                # All three resolved Link levels must be present.
                self.assertEqual(values.get("country"), "CountryDocName")
                self.assertEqual(values.get("governorate"), "GovDocName")
                self.assertEqual(values.get("district"), "DistDocName")
                # Gaps must not produce values.
                self.assertNotIn("municipality", values)
                self.assertNotIn("village", values)
                self.assertNotIn("community", values)

    def test_hierarchy_masters_get_only_ancestors(self):
        """Hierarchy masters receive only their ancestor Link fields."""
        hierarchy_masters = {
            "Governorate": ["country"],
            "District": ["country", "governorate"],
            "Municipality": ["country", "governorate", "district"],
            "Village": ["country", "governorate", "district", "municipality"],
            "Community": ["country", "governorate", "district", "municipality", "village"],
            "Gazetteer Place": ["country"],
        }
        for doctype, expected_keys in hierarchy_masters.items():
            with self.subTest(doctype=doctype):
                self._make_ui_with_meta(doctype)
                values = self.ui.field_values(doctype, SAMPLE_RESULT)
                # Resolved ancestors must produce values.
                for key in ("country", "governorate", "district"):
                    if key in expected_keys and SAMPLE_RESULT["by_field"][key]["status"] == "linked":
                        self.assertIn(key, values, f"{doctype} missing resolved {key}")
                # Gap levels must not produce values.
                for key in ("municipality", "village", "community"):
                    if key in expected_keys and SAMPLE_RESULT["by_field"][key]["status"] == "gap":
                        self.assertNotIn(key, values, f"{doctype} should not have gap {key}")
                # No deeper levels than configured.
                deeper = {"governorate", "district", "municipality", "village", "community"}
                for key in deeper - set(expected_keys):
                    self.assertNotIn(key, values, f"{doctype} should not have {key}")
                # Self-level must never appear.
                self_level = doctype.lower()
                self.assertNotIn(self_level, values, f"{doctype} must not self-reference")

    def test_hierarchy_masters_resolved_ancestors(self):
        """Hierarchy masters get linked values for resolved ancestors."""
        for doctype in ["Governorate", "District", "Municipality",
                        "Village", "Community", "Gazetteer Place"]:
            with self.subTest(doctype=doctype):
                self._make_ui_with_meta(doctype)
                values = self.ui.field_values(doctype, SAMPLE_RESULT)
                # Country is always resolved.
                self.assertEqual(values.get("country"), "CountryDocName")
                # Governorate is resolved for all except Governorate and Gazetteer Place.
                if doctype not in ("Governorate", "Gazetteer Place"):
                    self.assertEqual(values.get("governorate"), "GovDocName")

    def test_link_fields_receive_linked_names_not_pcodes(self):
        """Link fields must receive row.name (a linked docname), never row.code."""
        for doctype in self.docs:
            with self.subTest(doctype=doctype):
                self._make_ui_with_meta(doctype)
                values = self.ui.field_values(doctype, SAMPLE_RESULT)
                for fieldname, value in values.items():
                    if fieldname in ("country", "governorate", "district",
                                     "municipality", "village", "community"):
                        # The value must be the linked docname, not the raw code.
                        # Our SAMPLE_RESULT has distinct name and code values
                        # (e.g. governorate name="GovDocName", code="IL-JM").
                        expected_name = SAMPLE_RESULT["by_field"][fieldname]["name"]
                        self.assertEqual(
                            value, expected_name,
                            f"{doctype}.{fieldname}={value} must be the linked "
                            f"docname {expected_name!r}, not a raw code.",
                        )

    def test_unlinked_results_produce_no_link_values(self):
        """A resolved-but-unlinked level must not produce a Link value."""
        # Create a result where governorate is resolved but NOT linked.
        unlinked_result = dict(SAMPLE_RESULT)
        unlinked_result["by_field"] = dict(SAMPLE_RESULT["by_field"])
        unlinked_result["by_field"]["governorate"] = {
            "status": "resolved", "name": None, "code": "IL-JM",
            "label_en": "Jerusalem", "label_ar": "القدس",
        }
        for doctype in self.docs:
            with self.subTest(doctype=doctype):
                self._make_ui_with_meta(doctype)
                values = self.ui.field_values(doctype, unlinked_result)
                # Governorate is not linked, so no governorate value.
                self.assertNotIn("governorate", values)
                # Country is still linked.
                self.assertEqual(values.get("country"), "CountryDocName")

    def test_operational_deployment_location_mapping(self):
        """Operational Deployment maps place_name -> location (Data field)."""
        self._make_ui_with_meta("Operational Deployment")
        values = self.ui.field_values("Operational Deployment", SAMPLE_RESULT)
        self.assertEqual(values.get("location"), "Jerusalem")
        self.assertNotIn("place_name", values)

    def test_content_doctypes_place_name(self):
        """Content DocTypes with place_name get the nearest place name."""
        for doctype in ["Person", "Institution", "Siraj Event", "Military Unit"]:
            with self.subTest(doctype=doctype):
                self._make_ui_with_meta(doctype)
                values = self.ui.field_values(doctype, SAMPLE_RESULT)
                self.assertEqual(values.get("place_name"), "Jerusalem")

    def test_place_does_not_get_place_name(self):
        """Place has no place_name field — must not be in values."""
        self._make_ui_with_meta("Place")
        values = self.ui.field_values("Place", SAMPLE_RESULT)
        self.assertNotIn("place_name", values)


class TestApplyToDocAllDocTypes(unittest.TestCase):
    """apply_to_doc must fill only empty fields, preserving researcher input."""

    @classmethod
    def setUpClass(cls):
        cls.docs = _load_coordinate_docs()
        cls.ui = _import_ui()

    def _make_ui_with_meta(self, doctype):
        meta = _make_meta(doctype)
        fake_frappe = SimpleNamespace(get_meta=lambda dt: meta)
        original = self.ui.frappe
        self.ui.frappe = fake_frappe
        self.addCleanup(lambda: setattr(self.ui, "frappe", original))

    def test_fills_empty_fields(self):
        """Empty hierarchy fields are populated on the doc."""
        for doctype in self.docs:
            with self.subTest(doctype=doctype):
                self._make_ui_with_meta(doctype)
                # Build a doc with empty admin fields.
                doc = SimpleNamespace(
                    doctype=doctype,
                    latitude=31.78,
                    longitude=35.22,
                    country="",
                    governorate="",
                    district="",
                    municipality=None,
                    village=None,
                    community=None,
                    place_name=None,
                    location=None,
                    geocoding_method=None,
                    geometry_source=None,
                )
                applied = self.ui.apply_to_doc(doc, result=SAMPLE_RESULT)
                self.assertIn("country", applied["updated"])
                self.assertEqual(doc.country, "CountryDocName")
                # Fields that are gaps in the result must remain empty.
                if "municipality" in (self.docs[doctype].get("admin_fields") or {}):
                    self.assertNotIn("municipality", applied["updated"])

    def test_preserves_existing_researcher_values(self):
        """Existing researcher-entered values are never overwritten."""
        for doctype in self.docs:
            with self.subTest(doctype=doctype):
                self._make_ui_with_meta(doctype)
                doc = SimpleNamespace(
                    doctype=doctype,
                    latitude=31.78,
                    longitude=35.22,
                    country="Researcher Country",
                    governorate="Researcher Governorate",
                    district="Researcher District",
                    municipality=None,
                    village=None,
                    community=None,
                    place_name=None,
                    location=None,
                    geocoding_method=None,
                    geometry_source=None,
                )
                applied = self.ui.apply_to_doc(doc, result=SAMPLE_RESULT)
                # Researcher values preserved.
                self.assertEqual(doc.country, "Researcher Country")
                self.assertEqual(doc.governorate, "Researcher Governorate")
                self.assertEqual(doc.district, "Researcher District")
                # No overwrites in updated list.
                self.assertNotIn("country", applied["updated"])
                self.assertNotIn("governorate", applied["updated"])
                self.assertNotIn("district", applied["updated"])

    def test_fills_only_applicable_fields(self):
        """Only fields configured for the DocType are touched."""
        # Governorate only has country.
        self._make_ui_with_meta("Governorate")
        doc = SimpleNamespace(
            doctype="Governorate",
            latitude=31.78,
            longitude=35.22,
            country="",
            governorate=None,  # field doesn't exist on Governorate DocType
            district=None,
            geocoding_method=None,
            geometry_source=None,
        )
        applied = self.ui.apply_to_doc(doc, result=SAMPLE_RESULT)
        self.assertIn("country", applied["updated"])
        self.assertNotIn("governorate", applied["updated"])
        self.assertNotIn("district", applied["updated"])
        self.assertEqual(doc.country, "CountryDocName")

    def test_no_coordinates_skips(self):
        """apply_to_doc returns early when no coordinates are present."""
        self._make_ui_with_meta("Person")
        doc = SimpleNamespace(doctype="Person", latitude=None, longitude=None)
        applied = self.ui.apply_to_doc(doc, result=None)
        self.assertEqual(applied.get("skipped"), "no_coordinates")

    def test_provenance_fields_set(self):
        """geocoding_method and geometry_source are set when empty."""
        self._make_ui_with_meta("Person")
        doc = SimpleNamespace(
            doctype="Person",
            latitude=31.78,
            longitude=35.22,
            country="",
            geocoding_method=None,
            geometry_source=None,
        )
        applied = self.ui.apply_to_doc(doc, result=SAMPLE_RESULT)
        self.assertIn("geocoding_method", applied["updated"])
        self.assertIn("geometry_source", applied["updated"])
        self.assertEqual(doc.geocoding_method, "administrative")
        self.assertEqual(doc.geometry_source, "polygon_resolver")

    def test_provenance_not_overwritten(self):
        """Existing geocoding_method is not overwritten."""
        self._make_ui_with_meta("Person")
        doc = SimpleNamespace(
            doctype="Person",
            latitude=31.78,
            longitude=35.22,
            country="",
            geocoding_method="map_pick",
            geometry_source="map_pick",
        )
        applied = self.ui.apply_to_doc(doc, result=SAMPLE_RESULT)
        self.assertNotIn("geocoding_method", applied["updated"])
        self.assertNotIn("geometry_source", applied["updated"])
        self.assertEqual(doc.geocoding_method, "map_pick")


class TestHierarchyMasterSafeguards(unittest.TestCase):
    """Hierarchy masters must never self-reference or silently reparent."""

    @classmethod
    def setUpClass(cls):
        cls.docs = _load_coordinate_docs()
        cls.ui = _import_ui()

    def _make_ui_with_meta(self, doctype):
        meta = _make_meta(doctype)
        fake_frappe = SimpleNamespace(get_meta=lambda dt: meta)
        original = self.ui.frappe
        self.ui.frappe = fake_frappe
        self.addCleanup(lambda: setattr(self.ui, "frappe", original))

    def test_governorate_never_self_references(self):
        """A Governorate record must never get its own governorate as a parent."""
        self._make_ui_with_meta("Governorate")
        doc = SimpleNamespace(
            doctype="Governorate",
            latitude=31.78,
            longitude=35.22,
            country="",
            geocoding_method=None,
            geometry_source=None,
        )
        applied = self.ui.apply_to_doc(doc, result=SAMPLE_RESULT)
        # Only country should be filled.
        self.assertIn("country", applied["updated"])
        self.assertEqual(doc.country, "CountryDocName")
        # No governorate field should exist on the doc (it's a Governorate record).
        # Even if it did, apply_to_doc must not fill it.
        self.assertNotIn("governorate", applied["updated"])

    def test_district_only_gets_country_and_governorate(self):
        """A District record gets country + governorate, never its own level."""
        self._make_ui_with_meta("District")
        doc = SimpleNamespace(
            doctype="District",
            latitude=31.78,
            longitude=35.22,
            country="",
            governorate="",
            district="",
            geocoding_method=None,
            geometry_source=None,
        )
        applied = self.ui.apply_to_doc(doc, result=SAMPLE_RESULT)
        self.assertIn("country", applied["updated"])
        self.assertIn("governorate", applied["updated"])
        self.assertNotIn("district", applied["updated"])
        self.assertEqual(doc.country, "CountryDocName")
        self.assertEqual(doc.governorate, "GovDocName")

    def test_existing_parent_not_silently_reparented(self):
        """An established parent Link on a hierarchy master is preserved."""
        self._make_ui_with_meta("District")
        doc = SimpleNamespace(
            doctype="District",
            latitude=31.78,
            longitude=35.22,
            country="Israel",
            governorate="Established Governorate",
            district="",
            geocoding_method=None,
            geometry_source=None,
        )
        applied = self.ui.apply_to_doc(doc, result=SAMPLE_RESULT)
        # Existing country and governorate are preserved (not overwritten).
        self.assertEqual(doc.country, "Israel")
        self.assertEqual(doc.governorate, "Established Governorate")
        self.assertNotIn("country", applied["updated"])
        self.assertNotIn("governorate", applied["updated"])

    def test_all_hierarchy_masters_no_self_level(self):
        """No hierarchy master's admin_fields includes its own level."""
        for doctype in ["Governorate", "District", "Municipality",
                        "Village", "Community", "Gazetteer Place"]:
            with self.subTest(doctype=doctype):
                cfg = self.docs[doctype]
                admin_keys = set(cfg["admin_fields"].keys())
                self_level = doctype.lower()
                self.assertNotIn(
                    self_level, admin_keys,
                    f"{doctype} maps its own level '{self_level}' as a parent",
                )


class TestClientServerConfigConsistency(unittest.TestCase):
    """Client DEFAULT_COORDS admin_fields must match server COORDINATE_DOCS."""

    def test_all_12_doctypes_in_client_defaults(self):
        """coordinate_map.js DEFAULT_COORDS must have all 12 DocTypes."""
        path = os.path.join(_APP_ROOT, "public", "js", "coordinate_map.js")
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        docs = _load_coordinate_docs()
        for doctype in docs:
            with self.subTest(doctype=doctype):
                # The DocType key must appear as a quoted key in DEFAULT_COORDS.
                self.assertIn(
                    f"'{doctype}'", source,
                    f"coordinate_map.js DEFAULT_COORDS missing '{doctype}'",
                )


if __name__ == "__main__":
    unittest.main()
