# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Configuration consistency: COORDINATE_DOCS vs DocType schemas.

These are pure-Python static tests (no Frappe site, no bench) that verify
the authoritative ``COORDINATE_DOCS`` configuration in ``record_icons.py``
matches the actual DocType JSON schemas.  They guard against configuration
drift between the server-side config and the DocType field definitions.

The motivating defect: the six hierarchy-master DocTypes (Governorate,
District, Municipality, Village, Community, Gazetteer Place) carry a
``geo_point`` Geolocation field and ancestor Link fields, but were absent
from ``COORDINATE_DOCS`` — so map clicks and manual coordinate entry never
populated their administrative parent fields.  Expanding the registry
requires that every ``admin_fields`` mapping points to a field that actually
exists in the DocType schema, and that hierarchy masters never map their
own level as a parent (circular self-reference).

Run with:
    pytest siraj_research/tests/test_coordinate_config.py
"""

from __future__ import annotations

import json
import os
import unittest

# Resolve the app root without importing frappe.
_HERE = os.path.dirname(os.path.abspath(__file__))
_APP_ROOT = os.path.abspath(os.path.join(_HERE, os.pardir))
_DOCTYPE_DIR = os.path.join(_APP_ROOT, "siraj_research", "doctype")

# Import COORDINATE_DOCS from the app module.  We must not trigger a
# full frappe import, so we extract the dict via a lightweight exec of
# only the relevant portion of record_icons.py.


def _load_coordinate_docs() -> dict:
    """Load COORDINATE_DOCS from record_icons.py without importing frappe."""
    path = os.path.join(_APP_ROOT, "record_icons.py")
    with open(path, encoding="utf-8") as fh:
        source = fh.read()
    # Find the COORDINATE_DOCS assignment and exec just that block.
    start = source.index("COORDINATE_DOCS: dict[str, dict] = {")
    # Find the closing brace at column 0 (the dict's final '}').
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


def _load_doctype_schema(doctype: str) -> dict | None:
    """Load a DocType's JSON schema, returning None if not found.

    Directory names are lowercase with underscores (e.g. ``gazetteer_place``)
    while the DocType ``name`` field is PascalCase with spaces (e.g.
    ``Gazetteer Place``).  We try multiple directory-name candidates.
    """
    # Build candidate directory names: PascalCase, lowercase, and
    # lowercase-with-spaces-replaced-by-underscores.
    candidates_dir = [
        doctype,
        doctype.lower(),
        doctype.lower().replace(" ", "_"),
    ]
    for dir_name in candidates_dir:
        d = os.path.join(_DOCTYPE_DIR, dir_name)
        if not os.path.isdir(d):
            continue
        # The DocType JSON is conventionally <lowercase>.json.
        json_name = dir_name.lower() + ".json"
        candidate = os.path.join(d, json_name)
        if os.path.isfile(candidate):
            with open(candidate, encoding="utf-8") as fh:
                return json.load(fh)
        # Fallback: find any *.json in the directory whose 'name' matches.
        for fname in sorted(os.listdir(d)):
            if not fname.endswith(".json"):
                continue
            with open(os.path.join(d, fname), encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and data.get("name") == doctype:
                return data
    return None


# The 12 DocTypes that carry a Geolocation map field, per the authoritative
# inventory.  Verified by scanning all DocType JSONs for fieldtype=Geolocation.
EXPECTED_MAP_DOCTYPES = {
    "Person", "Institution", "Place", "Siraj Event",
    "Military Unit", "Operational Deployment",
    "Governorate", "District", "Municipality", "Village",
    "Community", "Gazetteer Place",
}

# Content DocTypes: full administrative chain expected.
CONTENT_DOCTYPES = {
    "Person", "Institution", "Place", "Siraj Event",
    "Military Unit", "Operational Deployment",
}

# Hierarchy-master DocTypes: only ancestor Link fields expected.
HIERARCHY_MASTER_DOCTYPES = {
    "Governorate", "District", "Municipality", "Village",
    "Community", "Gazetteer Place",
}

# Expected ancestor chain depth for each hierarchy master.
HIERARCHY_ANCESTORS = {
    "Governorate": {"country"},
    "District": {"country", "governorate"},
    "Municipality": {"country", "governorate", "district"},
    "Village": {"country", "governorate", "district", "municipality"},
    "Community": {"country", "governorate", "district", "municipality", "village"},
    "Gazetteer Place": {"country"},
}


class TestCoordinateDocsInventory(unittest.TestCase):
    """COORDINATE_DOCS must cover all map-enabled DocTypes."""

    def setUp(self):
        self.docs = _load_coordinate_docs()

    def test_covers_all_12_map_enabled_doctypes(self):
        """Every DocType with a Geolocation field must be in COORDINATE_DOCS."""
        # Scan all DocType JSONs for Geolocation fields.
        discovered = set()
        for name in sorted(os.listdir(_DOCTYPE_DIR)):
            d = os.path.join(_DOCTYPE_DIR, name)
            if not os.path.isdir(d):
                continue
            for fname in sorted(os.listdir(d)):
                if not fname.endswith(".json"):
                    continue
                candidate = os.path.join(d, fname)
                try:
                    with open(candidate, encoding="utf-8") as fh:
                        data = json.load(fh)
                except (json.JSONDecodeError, OSError):
                    continue
                if not isinstance(data, dict) or "fields" not in data:
                    continue
                for fld in data["fields"]:
                    if fld.get("fieldtype") == "Geolocation":
                        doctype_name = data.get("name", name)
                        discovered.add(doctype_name)
                        break
        # EXPECTED_MAP_DOCTYPES should match the discovered set.
        self.assertEqual(
            discovered, EXPECTED_MAP_DOCTYPES,
            f"Geolocation DocType inventory mismatch. "
            f"Discovered: {sorted(discovered)}, expected: {sorted(EXPECTED_MAP_DOCTYPES)}",
        )
        # COORDINATE_DOCS must contain exactly these.
        self.assertEqual(
            set(self.docs.keys()), EXPECTED_MAP_DOCTYPES,
            f"COORDINATE_DOCS keys mismatch. "
            f"Got: {sorted(self.docs.keys())}, expected: {sorted(EXPECTED_MAP_DOCTYPES)}",
        )

    def test_no_unknown_doctypes_in_registry(self):
        """Every key in COORDINATE_DOCS must correspond to a real DocType."""
        for doctype in self.docs:
            with self.subTest(doctype=doctype):
                schema = _load_doctype_schema(doctype)
                self.assertIsNotNone(
                    schema, f"COORDINATE_DOCS has entry for '{doctype}' but no DocType JSON found."
                )


class TestCoordinateDocsSchemaConsistency(unittest.TestCase):
    """Every admin_fields mapping must point to a field that exists in the schema."""

    def setUp(self):
        self.docs = _load_coordinate_docs()

    def test_admin_fields_exist_in_schema(self):
        for doctype, cfg in self.docs.items():
            with self.subTest(doctype=doctype):
                schema = _load_doctype_schema(doctype)
                self.assertIsNotNone(schema, f"Schema not found for {doctype}")
                fieldnames = {fld["fieldname"] for fld in schema.get("fields", [])}
                for chain_key, fieldname in (cfg.get("admin_fields") or {}).items():
                    with self.subTest(doctype=doctype, chain=chain_key):
                        self.assertIn(
                            fieldname, fieldnames,
                            f"COORDINATE_DOCS maps {chain_key}->'{fieldname}' for "
                            f"'{doctype}', but that field does not exist in the schema.",
                        )

    def test_coordinate_fields_exist_in_schema(self):
        for doctype, cfg in self.docs.items():
            with self.subTest(doctype=doctype):
                schema = _load_doctype_schema(doctype)
                self.assertIsNotNone(schema, f"Schema not found for {doctype}")
                fieldnames = {fld["fieldname"] for fld in schema.get("fields", [])}
                for key in ("lat_field", "lon_field", "map_field"):
                    fname = cfg.get(key)
                    with self.subTest(doctype=doctype, field=key):
                        self.assertIn(
                            fname, fieldnames,
                            f"COORDINATE_DOCS declares {key}='{fname}' for "
                            f"'{doctype}', but that field does not exist in the schema.",
                        )

    def test_map_field_is_geolocation(self):
        """The declared map_field must actually be a Geolocation fieldtype."""
        for doctype, cfg in self.docs.items():
            with self.subTest(doctype=doctype):
                schema = _load_doctype_schema(doctype)
                self.assertIsNotNone(schema, f"Schema not found for {doctype}")
                map_field = cfg.get("map_field")
                field = next(
                    (fld for fld in schema.get("fields", []) if fld["fieldname"] == map_field),
                    None,
                )
                self.assertIsNotNone(field, f"Map field '{map_field}' not in {doctype} schema")
                self.assertEqual(
                    field.get("fieldtype"), "Geolocation",
                    f"map_field '{map_field}' in '{doctype}' is {field.get('fieldtype')}, "
                    f"expected Geolocation.",
                )


class TestHierarchyMasterSafeguards(unittest.TestCase):
    """Hierarchy masters must never map their own level as a parent."""

    def setUp(self):
        self.docs = _load_coordinate_docs()

    def test_hierarchy_masters_only_map_ancestors(self):
        """Each hierarchy master's admin_fields keys must be a subset of its ancestors."""
        for doctype in HIERARCHY_MASTER_DOCTYPES:
            with self.subTest(doctype=doctype):
                cfg = self.docs.get(doctype)
                self.assertIsNotNone(cfg, f"'{doctype}' missing from COORDINATE_DOCS")
                admin_keys = set((cfg.get("admin_fields") or {}).keys())
                ancestors = HIERARCHY_ANCESTORS[doctype]
                # No self-level or deeper levels.
                forbidden = {doctype}
                # Governorate's self-level key is 'governorate', District's is 'district', etc.
                self_key = doctype.lower()
                forbidden.add(self_key)
                self.assertEqual(
                    admin_keys, ancestors,
                    f"'{doctype}' admin_fields keys {sorted(admin_keys)} must equal "
                    f"ancestor set {sorted(ancestors)}. Must not include self-level '{self_key}'.",
                )
                for forbidden_key in forbidden:
                    self.assertNotIn(
                        forbidden_key, admin_keys,
                        f"'{doctype}' must not map its own level '{forbidden_key}' as a parent.",
                    )

    def test_content_doctypes_have_full_chain(self):
        """Content DocTypes must map all six administrative levels."""
        full_chain = {"country", "governorate", "district", "municipality", "village", "community"}
        for doctype in CONTENT_DOCTYPES:
            with self.subTest(doctype=doctype):
                cfg = self.docs.get(doctype)
                self.assertIsNotNone(cfg, f"'{doctype}' missing from COORDINATE_DOCS")
                admin_keys = set((cfg.get("admin_fields") or {}).keys())
                # place_name is optional (data field); the six Link levels are required.
                for level in full_chain:
                    self.assertIn(
                        level, admin_keys,
                        f"Content DocType '{doctype}' must map '{level}' in admin_fields.",
                    )

    def test_no_circular_self_reference(self):
        """No DocType should map a field to itself (e.g. governorate->governorate)."""
        for doctype, cfg in self.docs.items():
            with self.subTest(doctype=doctype):
                for chain_key, fieldname in (cfg.get("admin_fields") or {}).items():
                    # The chain_key and fieldname should not both be the doctype's
                    # own level name (case-insensitive).
                    self_level = doctype.lower()
                    if chain_key.lower() == self_level:
                        self.fail(
                            f"'{doctype}' maps chain '{chain_key}' -> '{fieldname}', "
                            f"which is a self-referential administrative link."
                        )


class TestOperationalDeploymentSpecialMapping(unittest.TestCase):
    """Operational Deployment's place_name -> location mapping must be correct."""

    def setUp(self):
        self.docs = _load_coordinate_docs()

    def test_location_mapping(self):
        cfg = self.docs["Operational Deployment"]
        self.assertEqual(
            cfg["admin_fields"].get("place_name"), "location",
            "Operational Deployment must map place_name -> 'location' (its free-text field).",
        )

    def test_linked_place_is_none(self):
        cfg = self.docs["Operational Deployment"]
        self.assertIsNone(
            cfg.get("linked_place_field"),
            "Operational Deployment has no linked Place field (free-text location only).",
        )


class TestClientDefaultCoordsSync(unittest.TestCase):
    """The client-side DEFAULT_COORDS must mirror COORDINATE_DOCS admin_fields."""

    def setUp(self):
        self.docs = _load_coordinate_docs()

    def test_coordinate_map_default_coords_matches(self):
        """coordinate_map.js DEFAULT_COORDS admin_fields must match server config."""
        path = os.path.join(_APP_ROOT, "public", "js", "coordinate_map.js")
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        # Extract the DEFAULT_COORDS object by finding its start and matching braces.
        start = source.index("const DEFAULT_COORDS = {")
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
        # Convert JS object literal to Python by minimal transformation.
        # Keys are unquoted identifiers in JS (lat_field:), which Python
        # would treat as variable names. Quote them with double quotes.
        import re
        block_py = block.replace("const DEFAULT_COORDS = ", "DEFAULT_COORDS = ")
        # Remove JS line comments (// ...) to make the literal valid Python.
        lines = block_py.split("\n")
        cleaned_lines = []
        for line in lines:
            if "//" in line:
                line = line[: line.index("//")]
            cleaned_lines.append(line)
        block_py = "\n".join(cleaned_lines)
        # Quote unquoted JS object keys: identifier: -> "identifier":
        block_py = re.sub(r"(?<!['\"])\b([a-z_][a-z0-9_]*)\s*:", r'"\1":', block_py)
        block_py = block_py.rstrip().rstrip(";")
        # Replace standalone JS `null` with Python `None` (not inside quotes).
        block_py = re.sub(r"(?<!['\"])\bnull\b(?!['\"])", "None", block_py)
        ns: dict = {}
        exec(block_py, ns)
        client_defaults = ns["DEFAULT_COORDS"]
        # Every server-registered doctype must appear in client defaults.
        for doctype, server_cfg in self.docs.items():
            with self.subTest(doctype=doctype):
                self.assertIn(
                    doctype, client_defaults,
                    f"coordinate_map.js DEFAULT_COORDS is missing '{doctype}'.",
                )
                client_admin = client_defaults[doctype].get("admin_fields", {})
                server_admin = server_cfg.get("admin_fields", {})
                self.assertEqual(
                    set(client_admin.keys()), set(server_admin.keys()),
                    f"admin_fields keys differ for '{doctype}': "
                    f"client={sorted(client_admin.keys())}, server={sorted(server_admin.keys())}.",
                )
                for k, v in server_admin.items():
                    self.assertEqual(
                        client_admin.get(k), v,
                        f"admin_fields[{k}] for '{doctype}' differs: "
                        f"client={client_admin.get(k)}, server={v}.",
                    )

    def test_record_meta_fallback_covers_all(self):
        """siraj-record-meta.js COORDINATE_DOCS_FALLBACK must cover all 12."""
        path = os.path.join(_APP_ROOT, "public", "js", "siraj-record-meta.js")
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        for doctype in EXPECTED_MAP_DOCTYPES:
            with self.subTest(doctype=doctype):
                # The fallback uses single-quoted keys.
                self.assertIn(
                    f"'{doctype}'", source,
                    f"siraj-record-meta.js COORDINATE_DOCS_FALLBACK is missing '{doctype}'.",
                )


if __name__ == "__main__":
    unittest.main()
