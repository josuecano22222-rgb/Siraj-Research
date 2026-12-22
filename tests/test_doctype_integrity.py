"""
Static DocType integrity test — runs without a site.

Validates:
  1. Every DocType JSON parses and has required keys.
  2. Table/Table MultiSelect fields point to an existing DocType with istable=1.
     (Frappe omits istable, issingle and custom from an exported file when they are 0.)
  3. Link options that are SIRAJ DocTypes exist (core Frappe DocTypes allowed).
  4. links[] entries reference existing DocTypes; link_fieldname is a Link back to parent.
  5. Standard (non-custom) DocTypes do not set default_print_format.
  6. __init__.py and the controller .py exist, with a correctly-cased class.
  7. field_order lists every field exactly once, and no field is defined twice.
  8. Permission rows are ones the Role Permission Manager accepts.
"""
import ast
import json
import unittest
from pathlib import Path

DOCTYPES_ROOT = Path(__file__).resolve().parents[1] / "siraj_research" / "siraj_research" / "doctype"
CORE_DOCTYPES = {
    "User", "Country", "File", "Workflow State", "Language", "Role", "Print Format",
    "DocType", "Module Def", "Customize Form", "Report", "Version", "Error Log",
    "Prepared Report",
}


def load_all_doctypes():
    dts = {}
    for p in sorted(DOCTYPES_ROOT.iterdir()):
        if not p.is_dir():
            continue
        jf = p / f"{p.name}.json"
        if not jf.exists():
            continue
        dts[p.name] = json.loads(jf.read_text())
    return dts


class TestDocTypeIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dts_by_dir = load_all_doctypes()
        cls.dts_by_name = {d["name"]: (dir_name, d) for dir_name, d in cls.dts_by_dir.items()}

    def _iter_doctypes(self):
        yield from self.dts_by_dir.items()

    def test_01_json_parses_and_required_keys(self):
        required = {"doctype", "name", "module", "fields"}
        for _dir_name, d in self._iter_doctypes():
            with self.subTest(doctype=d["name"]):
                for k in required:
                    self.assertIn(k, d, f"missing key {k!r}")

    def test_02_istable_issingle_are_ints(self):
        for _dir_name, d in self._iter_doctypes():
            with self.subTest(doctype=d["name"]):
                self.assertIn(d.get("istable", 0), (0, 1), "istable must be 0 or 1")
                self.assertIn(d.get("issingle", 0), (0, 1), "issingle must be 0 or 1")

    def test_03_no_default_print_format_on_standard(self):
        for _dir_name, d in self._iter_doctypes():
            with self.subTest(doctype=d["name"]):
                if not d.get("custom"):
                    self.assertNotIn("default_print_format", d,
                        "standard DocType must not set default_print_format (use Print Format + Property Setter)")

    def test_04_table_options_exist_and_point_to_child_table(self):
        for _dir_name, d in self._iter_doctypes():
            for f in d.get("fields", []):
                if f["fieldtype"] not in ("Table", "Table MultiSelect"):
                    continue
                opt = f.get("options", "")
                with self.subTest(doctype=d["name"], field=f["fieldname"]):
                    self.assertTrue(opt, "Table field has no options")
                    self.assertIn(opt, self.dts_by_name, f"Table target {opt!r} not found")
                    _, target = self.dts_by_name[opt]
                    self.assertEqual(target.get("istable"), 1, f"Table target {opt} must be a child table")

    def test_05_link_options_for_siraj_doctypes_resolve(self):
        for _dir_name, d in self._iter_doctypes():
            for f in d.get("fields", []):
                if f["fieldtype"] != "Link":
                    continue
                opt = f.get("options", "")
                if not opt or opt in CORE_DOCTYPES:
                    continue
                with self.subTest(doctype=d["name"], field=f["fieldname"]):
                    self.assertIn(opt, self.dts_by_name, f"Link target {opt!r} not found")

    def test_06_links_entries_valid(self):
        for _dir_name, d in self._iter_doctypes():
            for l in d.get("links", []):
                ld = l.get("link_doctype", "")
                lfn = l.get("link_fieldname", "")
                with self.subTest(doctype=d["name"], link=ld):
                    self.assertIn(ld, self.dts_by_name, f"links: target DocType {ld!r} not found")
                    _, child = self.dts_by_name[ld]
                    back = [bf for bf in child["fields"] if bf.get("fieldname") == lfn]
                    self.assertTrue(back, f"links: field {lfn!r} not found on {ld}")
                    self.assertEqual(back[0]["fieldtype"], "Link",
                        f"links: {ld}.{lfn} must be a Link field")
                    self.assertEqual(back[0].get("options"), d["name"],
                        f"links: {ld}.{lfn} must Link back to {d['name']}, got {back[0].get('options')!r}")

    def test_07_field_order_matches_fields(self):
        for _dir_name, d in self._iter_doctypes():
            with self.subTest(doctype=d["name"]):
                # A field defined twice makes Frappe refuse every Custom Field on the DocType.
                self.assertEqual(sorted(f["fieldname"] for f in d["fields"]), sorted(d["field_order"]),
                    "fields and field_order must each list every field exactly once")

    def test_08_controller_exists_and_parses(self):
        for dir_name, d in self._iter_doctypes():
            with self.subTest(doctype=d["name"]):
                init = DOCTYPES_ROOT / dir_name / "__init__.py"
                self.assertTrue(init.exists(), "missing __init__.py")
                py = DOCTYPES_ROOT / dir_name / f"{dir_name}.py"
                self.assertTrue(py.exists(), f"missing controller {dir_name}.py")
                src = py.read_text()
                tree = ast.parse(src)  # must be valid Python
                # Frappe's controller naming: remove spaces/hyphens/apostrophes verbatim, no Title() camel-case
                expected = d["name"].replace(' ','').replace('-','').replace("'","")
                classes = [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
                self.assertIn(expected, classes,
                    f"controller must define class {expected} (have {classes})")

    def test_09_autoname_field_exists(self):
        """When autoname is 'field:xxx' or 'format:...{xxx}...', the referenced field must exist.
        Also rejects 'title_en'-style stale references that break DocType.validate()."""
        import re
        for _dir_name, d in self._iter_doctypes():
            an = d.get("autoname") or ""
            with self.subTest(doctype=d["name"]):
                if not an:
                    continue
                fieldnames = {f["fieldname"] for f in d.get("fields", []) if f.get("fieldname")}
                if an.startswith("field:"):
                    target = an[len("field:"):].strip()
                    self.assertTrue(target, "field: autoname has empty target")
                    self.assertIn(target, fieldnames,
                        f"autoname {an!r} references field {target!r} which does not exist on {d['name']}")
                elif an.startswith("format:"):
                    # Extract {fieldname} placeholders
                    for m in re.finditer(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}", an[len("format:"):]):
                        self.assertIn(m.group(1), fieldnames,
                            f"autoname {an!r} references field {m.group(1)!r} which does not exist")
                elif an.startswith("naming_series:"):
                    self.assertIn("naming_series", fieldnames,
                        "autoname 'naming_series:' requires a 'naming_series' Select field")
                # prompt / hash / ####-style expressions: no static field check

    def test_10_import_permission_is_consistent(self):
        """Frappe rejects any edit in the Role Permission Manager while one row breaks these rules."""
        for _dir_name, d in self._iter_doctypes():
            for row in d.get("permissions", []):
                with self.subTest(doctype=d["name"], role=row.get("role")):
                    if row.get("import"):
                        self.assertTrue(row.get("create"), "import needs create")
                        self.assertTrue(d.get("allow_import"), "the DocType does not allow imports")

    def test_12_administrator_holds_every_right_of_the_other_roles(self):
        """Reports, printing and import once worked for a Viewer but not for the section's administrator."""
        rights = ("read", "write", "create", "delete", "report", "export", "print", "email", "import")
        for _dir_name, d in self._iter_doctypes():
            if d.get("istable") or d.get("issingle"):
                continue
            granted = {}
            for row in d["permissions"]:
                if not row.get("permlevel"):
                    granted.setdefault(row["role"], set()).update(right for right in rights if row.get(right))
            others = set().union(*(granted.get(f"SIRAJ {role}", set()) for role in ("Viewer", "Researcher", "Reviewer")))
            with self.subTest(doctype=d["name"]):
                self.assertFalse(others - granted.get("SIRAJ Administrator", set()))

    def test_13_no_role_may_share_a_record_of_a_data_group(self):
        """A share opens the record to the other section (see permissions.refuse_share)."""
        for _dir_name, d in self._iter_doctypes():
            if any(f["fieldname"] == "data_group" for f in d["fields"]):
                with self.subTest(doctype=d["name"]):
                    self.assertFalse([row["role"] for row in d["permissions"] if row.get("share")])

    def test_11_no_reserved_fieldname(self):
        """A field called ``name`` is cleared before naming reads it, so no record can be created."""
        reserved = {"name", "owner", "creation", "modified", "modified_by", "parent", "idx", "docstatus"}
        for _dir_name, d in self._iter_doctypes():
            with self.subTest(doctype=d["name"]):
                self.assertFalse(reserved & {f["fieldname"] for f in d["fields"]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
