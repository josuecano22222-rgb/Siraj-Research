# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Country-driven resolution chain behavior tests.

Pure-Python tests (no Frappe site, no bench) that verify:

* ``normalise_chain`` filters entries to only country-configured levels.
* ``chain_rows`` produces correct rows for country-filtered entries.
* ``build_admin_chain`` filters boundary levels per country.
* Unknown countries get country-only behaviour — never full hierarchy.
* ``field_values`` maps only country-applicable fields.
* ``_build_levels`` returns only country-configured display rows.

Run with:
    pytest siraj_research/tests/test_country_resolution_chain.py
"""

from __future__ import annotations

import unittest

from siraj_research.country_admin_config import (
    get_applicable_fields,
    get_country_levels,
)


class TestNormaliseChainCountryFiltering(unittest.TestCase):
    """normalise_chain must process only country-configured levels."""

    @classmethod
    def setUpClass(cls):
        import sys
        import types
        # Mock frappe for pure-Python tests.
        fake = types.ModuleType("frappe")
        fake.whitelist = lambda *a, **kw: (lambda f: f)
        sys.modules.setdefault("frappe", fake)

        from siraj_research.geo_hierarchy import normalise_chain
        cls.normalise_chain = staticmethod(normalise_chain)

    def test_nl_filters_to_three_levels(self):
        """NL: only country, governorate, municipality are processed."""
        raw_chain = {
            "country": {"pcode": "NL", "name_en": "Netherlands", "name_ar": None},
            "governorate": {"pcode": "NL-NH", "name_en": "Noord-Holland", "name_ar": None},
            "municipality": {"pcode": "NL-NH-AMS", "name_en": "Amsterdam", "name_ar": None},
            "district": {"pcode": "NL-X", "name_en": "ShouldBeIgnored", "name_ar": None},
            "village": {"pcode": "NL-Y", "name_en": "ShouldBeIgnored", "name_ar": None},
            "community": {"pcode": "NL-Z", "name_en": "ShouldBeIgnored", "name_ar": None},
        }
        entries, gaps = self.normalise_chain(raw_chain, None, country_code="NL")
        entry_keys = set(entries.keys())
        self.assertEqual(entry_keys, {"country", "governorate", "municipality"})
        # No gaps for levels that don't exist in the country.
        gap_keys = {g["field"] for g in gaps}
        self.assertNotIn("district", gap_keys)
        self.assertNotIn("village", gap_keys)
        self.assertNotIn("community", gap_keys)

    def test_il_keeps_all_six_levels(self):
        """IL: all six levels are configured, all processed."""
        raw_chain = {
            "country": {"pcode": "IL", "name_en": "Israel", "name_ar": None},
            "governorate": {"pcode": "IL-TA", "name_en": "Tel Aviv", "name_ar": None},
            "district": {"pcode": "IL-TA-D", "name_en": "Tel Aviv District", "name_ar": None},
            "municipality": {"pcode": "IL-TA-M", "name_en": "Tel Aviv Municipality", "name_ar": None},
            "village": {"pcode": "IL-TA-V", "name_en": "Some Village", "name_ar": None},
            "community": {"pcode": "IL-TA-Q", "name_en": "Some Community", "name_ar": None},
        }
        entries, _gaps = self.normalise_chain(raw_chain, None, country_code="IL")
        self.assertEqual(set(entries.keys()),
                         {"country", "governorate", "district",
                          "municipality", "village", "community"})

    def test_unknown_country_only_country(self):
        """Unknown country: only country is processed, even if chain has all levels."""
        raw_chain = {
            "country": {"pcode": "XX", "name_en": "Somewhere", "name_ar": None},
            "governorate": {"pcode": "XX-G", "name_en": "Gov", "name_ar": None},
            "district": {"pcode": "XX-D", "name_en": "Dist", "name_ar": None},
        }
        entries, gaps = self.normalise_chain(raw_chain, None, country_code="XX")
        self.assertEqual(set(entries.keys()), {"country"})
        # No gaps — the other levels simply don't apply.
        self.assertEqual(gaps, [])

    def test_no_country_code_processes_all(self):
        """No country code: legacy behaviour — all levels processed."""
        raw_chain = {
            "country": {"pcode": "IL", "name_en": "Israel", "name_ar": None},
            "governorate": {"pcode": "IL-TA", "name_en": "Tel Aviv", "name_ar": None},
        }
        entries, _gaps = self.normalise_chain(raw_chain, None, country_code=None)
        self.assertIn("country", entries)
        self.assertIn("governorate", entries)


class TestChainRowsCountryFiltering(unittest.TestCase):
    """chain_rows must produce rows only for country-filtered entries."""

    @classmethod
    def setUpClass(cls):
        import sys
        import types
        fake = types.ModuleType("frappe")
        fake.whitelist = lambda *a, **kw: (lambda f: f)
        sys.modules.setdefault("frappe", fake)

        from siraj_research.geo_hierarchy import chain_rows, normalise_chain
        cls.normalise_chain = staticmethod(normalise_chain)
        cls.chain_rows = staticmethod(chain_rows)

    def test_nl_chain_rows_have_two_entries(self):
        """NL produces two hierarchy rows (governorate, municipality)."""
        raw_chain = {
            "country": {"pcode": "NL", "name_en": "Netherlands", "name_ar": None},
            "governorate": {"pcode": "NL-NH", "name_en": "Noord-Holland", "name_ar": None},
            "municipality": {"pcode": "NL-NH-AMS", "name_en": "Amsterdam", "name_ar": None},
        }
        entries, _ = self.normalise_chain(raw_chain, None, country_code="NL")
        rows = self.chain_rows(entries, country_code="NL")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["field"], "governorate")
        self.assertEqual(rows[1]["field"], "municipality")
        # parent_field must chain correctly.
        self.assertEqual(rows[0]["parent_field"], "country")
        self.assertEqual(rows[1]["parent_field"], "governorate")

    def test_il_chain_rows_have_five_entries(self):
        """IL produces five hierarchy rows (all except country)."""
        raw_chain = {
            "country": {"pcode": "IL", "name_en": "Israel", "name_ar": None},
            "governorate": {"pcode": "IL-TA", "name_en": "Tel Aviv", "name_ar": None},
            "district": {"pcode": "IL-TA-D", "name_en": "Tel Aviv District", "name_ar": None},
            "municipality": {"pcode": "IL-TA-M", "name_en": "Tel Aviv Municipality", "name_ar": None},
            "village": {"pcode": "IL-TA-V", "name_en": "Some Village", "name_ar": None},
            "community": {"pcode": "IL-TA-Q", "name_en": "Some Community", "name_ar": None},
        }
        entries, _ = self.normalise_chain(raw_chain, None, country_code="IL")
        rows = self.chain_rows(entries, country_code="IL")
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[-1]["field"], "community")


class TestBuildAdminChainCountryFiltering(unittest.TestCase):
    """build_admin_chain must filter to country-configured boundary levels."""

    @classmethod
    def setUpClass(cls):
        import sys
        import types
        # geo_resolve imports geo_import which needs frappe at module level.
        if "frappe" not in sys.modules:
            fake = types.ModuleType("frappe")
            fake.whitelist = lambda *a, **kw: (lambda f: f)
            fake.PermissionError = type("PermissionError", (Exception,), {})
            fake.has_permission = lambda *a, **kw: True
            fake.throw = lambda *a, **kw: None
            sys.modules["frappe"] = fake

        from siraj_research.api.geo_resolve import build_admin_chain
        cls.build_admin_chain = staticmethod(build_admin_chain)

    def _make_best_by_level(self, levels_present):
        """Create a fake best_by_level dict for the given level numbers."""
        best = {}
        labels = {0: "NL", 1: "Noord-Holland", 2: "Amsterdam",
                  3: "SomeDistrict", 4: "SomeVillage", 5: "SomeCommunity"}
        for lvl in levels_present:
            best[lvl] = {
                "level": lvl, "pcode": f"NL-{lvl}",
                "name_en": labels.get(lvl, "Unknown"), "name_ar": None,
                "parent_pcode": f"NL-{lvl-1}" if lvl > 0 else None,
            }
        return best

    def test_nl_filters_out_district_village_community(self):
        """NL: levels 3, 4, 5 are not configured and must be omitted."""
        best = self._make_best_by_level([0, 1, 2, 3, 4, 5])
        by_pcode = {f"NL-{lvl}": best[lvl] for lvl in best}
        chain = self.build_admin_chain(best, by_pcode, country_code="NL")
        self.assertIn("country", chain)
        self.assertIn("governorate", chain)
        self.assertIn("municipality", chain)
        self.assertNotIn("district", chain)
        self.assertNotIn("village", chain)
        self.assertNotIn("community", chain)

    def test_il_includes_all_six_levels(self):
        """IL: all six levels are configured and should be included."""
        best = self._make_best_by_level([0, 1, 2, 3, 4, 5])
        by_pcode = {f"NL-{lvl}": best[lvl] for lvl in best}
        chain = self.build_admin_chain(best, by_pcode, country_code="IL")
        for key in ("country", "governorate", "district",
                    "municipality", "village", "community"):
            self.assertIn(key, chain)

    def test_unknown_country_only_country(self):
        """Unknown country: only country appears in the chain."""
        best = self._make_best_by_level([0, 1, 2])
        by_pcode = {f"NL-{lvl}": best[lvl] for lvl in best}
        chain = self.build_admin_chain(best, by_pcode, country_code="ZZ")
        self.assertIn("country", chain)
        self.assertNotIn("governorate", chain)

    def test_no_country_code_includes_all(self):
        """No country code: legacy behaviour — all levels included."""
        best = self._make_best_by_level([0, 1, 2, 3])
        by_pcode = {f"NL-{lvl}": best[lvl] for lvl in best}
        chain = self.build_admin_chain(best, by_pcode, country_code=None)
        self.assertIn("country", chain)
        self.assertIn("governorate", chain)
        self.assertIn("district", chain)


class TestApplicableFieldsIntegration(unittest.TestCase):
    """get_applicable_fields must correctly filter admin_fields per country."""

    def test_place_name_always_included(self):
        """place_name is a special key, always passed through."""
        admin_fields = {
            "country": "country", "governorate": "governorate",
            "district": "district", "place_name": "place_name",
        }
        result = get_applicable_fields("NL", admin_fields)
        self.assertIn("place_name", result)
        self.assertIn("country", result)
        self.assertIn("governorate", result)
        self.assertNotIn("district", result)

    def test_no_country_config_only_country(self):
        """Unknown country only keeps country and place_name."""
        admin_fields = {
            "country": "country", "governorate": "governorate",
            "district": "district", "place_name": "place_name",
        }
        result = get_applicable_fields("ZZ", admin_fields)
        self.assertEqual(set(result.keys()), {"country", "place_name"})

    def test_lebanon_drops_village_community(self):
        """LB: no village or community levels."""
        admin_fields = {
            "country": "country", "governorate": "governorate",
            "district": "district", "municipality": "municipality",
            "village": "village", "community": "community",
        }
        result = get_applicable_fields("LB", admin_fields)
        self.assertIn("municipality", result)
        self.assertNotIn("village", result)
        self.assertNotIn("community", result)


class TestBuildLevelsLabelLookup(unittest.TestCase):
    """_build_levels must not crash on label lookup for configured countries.

    Regression test for a KeyError that occurred when get_level_labels
    returned {"label_en": ..., "label_ar": ...} but _build_levels tried
    to access keys ["en"] and ["ar"].
    """

    @classmethod
    def setUpClass(cls):
        import sys
        import types
        fake = types.ModuleType("frappe")
        fake.whitelist = lambda *a, **kw: (lambda f: f)
        sys.modules.setdefault("frappe", fake)

    def _make_linked(self, country_code):
        """Build a minimal linked dict with hierarchy rows."""
        levels = []
        for l in get_country_levels(country_code):
            levels.append({
                "field": l["id"],
                "name_en": f"{l['id']}-en",
                "name_ar": f"{l['id']}-ar",
                "pcode": f"{l['id']}-pc",
                "confidence": "high",
                "source": "test",
                "status": "resolved",
            })
        return {"hierarchy": levels, "gaps": []}

    def test_build_levels_il_no_crash(self):
        """IL (6 levels) must produce rows with correct labels."""
        from siraj_research.geo_hierarchy_ui import _build_levels
        linked = self._make_linked("IL")
        levels = _build_levels(linked, country_code="IL")
        # Should return 6 rows (all IL levels are configured)
        self.assertEqual(len(levels), 6)
        # Check that labels are strings (not missing)
        for row in levels:
            self.assertIn("label", row)
            self.assertIsInstance(row["label"], str)
            self.assertTrue(len(row["label"]) > 0)

    def test_build_levels_nl_filters_and_labels(self):
        """NL (3 levels) must filter to 3 rows with correct labels."""
        from siraj_research.geo_hierarchy_ui import _build_levels
        linked = self._make_linked("NL")
        levels = _build_levels(linked, country_code="NL")
        # NL has 3 levels: country, governorate, municipality
        self.assertEqual(len(levels), 3)
        fields = [r["field"] for r in levels]
        self.assertEqual(fields, ["country", "governorate", "municipality"])
        for row in levels:
            self.assertIn("label", row)
            self.assertIsInstance(row["label"], str)

    def test_build_levels_unknown_country_no_crash(self):
        """Unknown country must return country-only row without crashing."""
        from siraj_research.geo_hierarchy_ui import _build_levels
        linked = self._make_linked("ZZ")
        levels = _build_levels(linked, country_code="ZZ")
        # Fallback: country only
        self.assertEqual(len(levels), 1)
        self.assertEqual(levels[0]["field"], "country")
        self.assertIn("label", levels[0])

    def test_build_levels_no_country_code(self):
        """No country_code must return all LEVEL_META rows without crashing."""
        from siraj_research.geo_hierarchy_ui import _build_levels
        linked = self._make_linked("IL")
        levels = _build_levels(linked, country_code=None)
        # No country_code → all default levels
        self.assertGreater(len(levels), 1)
        for row in levels:
            self.assertIn("label", row)


if __name__ == "__main__":
    unittest.main()
