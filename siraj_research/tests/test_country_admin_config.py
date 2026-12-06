# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Country-driven administrative geography configuration tests.

Pure-Python tests (no Frappe site, no bench) that verify:

* ``COUNTRY_ADMIN_CONFIG`` is internally consistent (no duplicate ids,
  valid parents, no self-references).
* ``get_country_config`` returns the correct level count and ordering
  for each configured country.
* ``get_country_config`` returns a country-only fallback for unconfigured
  countries — never the full existing hierarchy.
* ``get_applicable_fields`` filters an ``admin_fields`` mapping to only
  the country's configured levels.
* ``get_level_labels`` returns bilingual labels for each configured level.
* ``get_boundary_levels`` returns only the resolvable levels.
* ``validate_config`` catches structural errors.

Run with:
    pytest siraj_research/tests/test_country_admin_config.py
"""

from __future__ import annotations

import unittest

from siraj_research.country_admin_config import (
    COUNTRY_ADMIN_CONFIG,
    get_boundary_levels,
    get_country_config,
    get_country_levels,
    get_level_doctype,
    get_level_labels,
    get_resolvable_levels,
    is_country_configured,
    validate_config,
)


class TestConfigValidity(unittest.TestCase):
    """Structural validation of the canonical country config."""

    def test_validate_config_no_errors(self):
        """The shipped config must pass structural validation."""
        errors = validate_config()
        self.assertEqual(errors, [], f"Config errors: {errors}")

    def test_all_countries_have_country_level(self):
        """Every country must start with a country level."""
        for code, cfg in COUNTRY_ADMIN_CONFIG.items():
            levels = cfg["levels"]
            self.assertTrue(levels, f"{code} has no levels")
            self.assertEqual(levels[0]["id"], "country",
                             f"{code} first level must be 'country'")

    def test_level_ids_are_unique_per_country(self):
        """No duplicate level ids within any country."""
        for code, cfg in COUNTRY_ADMIN_CONFIG.items():
            ids = [l["id"] for l in cfg["levels"]]
            self.assertEqual(len(ids), len(set(ids)),
                             f"{code} has duplicate level ids: {ids}")

    def test_levels_have_required_keys(self):
        """Each level entry must carry all required fields."""
        required = {"id", "label_en", "doctype", "field", "parent",
                    "resolvable", "boundary_level"}
        for code, cfg in COUNTRY_ADMIN_CONFIG.items():
            for level in cfg["levels"]:
                missing = required - set(level.keys())
                self.assertFalse(missing,
                                 f"{code} level {level.get('id')} missing keys: {missing}")


class TestCountryLevelCounts(unittest.TestCase):
    """Each country must declare the correct number of levels."""

    def test_israel_has_six_levels(self):
        """IL: country → governorate → district → municipality → village → community."""
        levels = [l["id"] for l in get_country_levels("IL")]
        self.assertEqual(len(levels), 6)
        self.assertEqual(levels,
                         ["country", "governorate", "district",
                          "municipality", "village", "community"])

    def test_egypt_has_five_levels(self):
        """EG: country → governorate → district → municipality → village."""
        levels = [l["id"] for l in get_country_levels("EG")]
        self.assertEqual(len(levels), 5)
        self.assertEqual(levels,
                         ["country", "governorate", "district",
                          "municipality", "village"])
        self.assertNotIn("community", levels)

    def test_iraq_has_five_levels(self):
        """IQ: country → governorate → district → municipality → village."""
        levels = [l["id"] for l in get_country_levels("IQ")]
        self.assertEqual(len(levels), 5)
        self.assertEqual(levels,
                         ["country", "governorate", "district",
                          "municipality", "village"])
        self.assertNotIn("community", levels)

    def test_lebanon_has_four_levels(self):
        """LB: country → governorate → district → municipality."""
        levels = [l["id"] for l in get_country_levels("LB")]
        self.assertEqual(len(levels), 4)
        self.assertEqual(levels,
                         ["country", "governorate", "district",
                          "municipality"])

    def test_palestine_has_four_levels(self):
        """PS: country → governorate → municipality → village (no district tier)."""
        levels = [l["id"] for l in get_country_levels("PS")]
        self.assertEqual(levels, ["country", "governorate", "municipality", "village"])
        self.assertNotIn("district", levels)

    def test_netherlands_has_three_levels(self):
        """NL: country → governorate → municipality."""
        levels = [l["id"] for l in get_country_levels("NL")]
        self.assertEqual(len(levels), 3)
        self.assertEqual(levels, ["country", "governorate", "municipality"])


class TestUnknownCountryFallback(unittest.TestCase):
    """Unconfigured countries must never get the full existing hierarchy."""

    def test_unknown_country_returns_country_only(self):
        """An unconfigured country gets a country-only fallback."""
        cfg = get_country_config("ZZ")
        levels = cfg["levels"]
        self.assertEqual(len(levels), 1)
        self.assertEqual(levels[0]["id"], "country")
        # The fallback must not carry any additional levels.
        self.assertNotIn("governorate", [l["id"] for l in levels])
        self.assertNotIn("district", [l["id"] for l in levels])

    def test_unknown_country_not_configured(self):
        """is_country_configured returns False for unknown codes."""
        self.assertFalse(is_country_configured("ZZ"))
        self.assertFalse(is_country_configured("XX"))
        self.assertFalse(is_country_configured(""))
        self.assertFalse(is_country_configured(None))

    def test_none_code_returns_country_only(self):
        """A None country code gets the country-only fallback."""
        cfg = get_country_config(None)
        self.assertEqual(len(cfg["levels"]), 1)
        self.assertEqual(cfg["levels"][0]["id"], "country")


class TestApplicableFields(unittest.TestCase):
    """get_applicable_fields must filter to country-configured levels."""

    def test_full_chain_for_israel(self):
        """IL gets all six chain keys plus place_name."""
        from siraj_research.country_admin_config import get_applicable_fields
        admin_fields = {
            "country": "country", "governorate": "governorate",
            "district": "district", "municipality": "municipality",
            "village": "village", "community": "community",
            "place_name": "place_name",
        }
        result = get_applicable_fields("IL", admin_fields)
        self.assertEqual(set(result.keys()),
                         set(admin_fields.keys()))

    def test_filtered_for_netherlands(self):
        """NL drops district/village/community from admin_fields."""
        admin_fields = {
            "country": "country", "governorate": "governorate",
            "district": "district", "municipality": "municipality",
            "village": "village", "community": "community",
            "place_name": "place_name",
        }
        from siraj_research.country_admin_config import get_applicable_fields
        result = get_applicable_fields("NL", admin_fields)
        self.assertIn("country", result)
        self.assertIn("governorate", result)
        self.assertIn("municipality", result)
        self.assertNotIn("district", result)
        self.assertNotIn("village", result)
        self.assertNotIn("community", result)

    def test_unknown_country_only_country(self):
        """Unknown country only keeps the country key."""
        admin_fields = {
            "country": "country", "governorate": "governorate",
            "district": "district",
        }
        from siraj_research.country_admin_config import get_applicable_fields
        result = get_applicable_fields("ZZ", admin_fields)
        self.assertEqual(set(result.keys()), {"country"})


class TestLevelLabels(unittest.TestCase):
    """Country-specific labels must be exposed correctly."""

    def test_israel_labels(self):
        labels = get_level_labels("IL")
        self.assertIn("governorate", labels)
        self.assertIn("municipality", labels)
        self.assertIn("community", labels)

    def test_netherlands_labels(self):
        labels = get_level_labels("NL")
        self.assertIn("governorate", labels)
        self.assertIn("municipality", labels)
        self.assertNotIn("district", labels)
        self.assertNotIn("village", labels)

    def test_netherlands_governorate_labelled_as_province(self):
        """NL Governorate level is labelled 'Province'."""
        labels = get_level_labels("NL")
        gov_label = labels["governorate"]["label_en"]
        self.assertEqual(gov_label, "Province")


class TestResolvableLevels(unittest.TestCase):
    """get_resolvable_levels returns the levels marked as resolvable."""

    def test_il_has_five_resolvable_levels(self):
        """IL: community is not resolvable, so 5 of 6 levels are."""
        resolvable = get_resolvable_levels("IL")
        self.assertEqual(len(resolvable), 5)
        resolvable_ids = [l["id"] for l in resolvable]
        self.assertIn("governorate", resolvable_ids)
        self.assertNotIn("community", resolvable_ids)

    def test_nl_has_three_resolvable_levels(self):
        """NL: all 3 levels (country, governorate, municipality) are resolvable."""
        resolvable = get_resolvable_levels("NL")
        self.assertEqual(len(resolvable), 3)
        resolvable_ids = [l["id"] for l in resolvable]
        self.assertIn("governorate", resolvable_ids)
        self.assertIn("municipality", resolvable_ids)


class TestBoundaryLevels(unittest.TestCase):
    """get_boundary_levels returns the boundary dataset level numbers."""

    def test_boundary_levels_match_resolvable_count(self):
        """Each level with a boundary_level is either resolvable or not.

        Community in IL has a boundary_level (5) but is not resolvable —
        it's a gap-fill level. So boundary count >= resolvable count.
        """
        for code in COUNTRY_ADMIN_CONFIG:
            boundary = get_boundary_levels(code)
            resolvable = get_resolvable_levels(code)
            self.assertGreaterEqual(len(boundary), len(resolvable),
                                    f"{code} boundary levels >= resolvable count")

    def test_boundary_levels_are_sequential(self):
        """Boundary level numbers start at 0 and increase by 1."""
        for code in COUNTRY_ADMIN_CONFIG:
            boundary = get_boundary_levels(code)
            self.assertEqual(boundary, list(range(len(boundary))),
                             f"{code} boundary levels must be sequential from 0")


class TestLevelDoctype(unittest.TestCase):
    """get_level_doctype returns the correct DocType for each level."""

    def test_country_doctype(self):
        for code in COUNTRY_ADMIN_CONFIG:
            dt = get_level_doctype(code, "country")
            self.assertEqual(dt, "Country")

    def test_governorate_doctype(self):
        for code in COUNTRY_ADMIN_CONFIG:
            dt = get_level_doctype(code, "governorate")
            self.assertEqual(dt, "Governorate")

    def test_unknown_level_returns_none(self):
        dt = get_level_doctype("IL", "nonexistent")
        self.assertIsNone(dt)


class TestLevelParentReferences(unittest.TestCase):
    """Parent references must point to existing levels."""

    def test_no_self_parent(self):
        """No level should reference itself as parent."""
        for code, cfg in COUNTRY_ADMIN_CONFIG.items():
            for level in cfg["levels"]:
                if level["id"] == "country":
                    self.assertIsNone(level.get("parent"),
                                      f"{code}/country should have no parent")
                    continue
                self.assertIsNotNone(level.get("parent"),
                                     f"{code}/{level['id']} missing parent")
                self.assertNotEqual(level["parent"], level["id"],
                                    f"{code}/{level['id']} self-references")

    def test_parent_exists_in_chain(self):
        """Each level's parent must be a level that appears earlier."""
        for code, cfg in COUNTRY_ADMIN_CONFIG.items():
            level_ids = [l["id"] for l in cfg["levels"]]
            for level in cfg["levels"]:
                if level["id"] == "country":
                    self.assertIsNone(level["parent"])
                    continue
                parent_id = level["parent"]
                self.assertIn(parent_id, level_ids,
                              f"{code}/{level['id']} parent '{parent_id}' not in chain")
                # Parent must appear before the child.
                self.assertLess(level_ids.index(parent_id),
                                level_ids.index(level["id"]),
                                f"{code}/{level['id']} parent comes after child")


class TestConfigCompleteness(unittest.TestCase):
    """The config must cover all five countries with real-world datasets."""

    def test_six_countries_configured(self):
        # PS was missing, which silently reduced Palestine to country-only:
        # get_applicable_fields("PS", …) dropped governorate before the
        # resolver could ever attempt it.
        self.assertEqual(len(COUNTRY_ADMIN_CONFIG), 6)

    def test_expected_countries(self):
        expected = {"IL", "PS", "EG", "IQ", "LB", "NL"}
        self.assertEqual(set(COUNTRY_ADMIN_CONFIG.keys()), expected)

    def test_all_countries_configured_flag(self):
        for code in COUNTRY_ADMIN_CONFIG:
            self.assertTrue(is_country_configured(code),
                            f"{code} should be configured")


class TestCountryNameNormalization(unittest.TestCase):
    """Country names from the Country DocType must normalize to ISO codes.

    Regression test for the "everything after Country disappears" defect:
    full country names were truncated to their first two characters, which
    produced *wrong* codes for most of the world ("United States" → "UN",
    "Germany" → "GE" = Georgia, "Switzerland" → "SW") and mapped every
    Palestine label onto "IL".  A wrong code looks exactly like "this
    country has no administrative levels", which the form layer then
    rendered by hiding the whole administrative block.

    Names now resolve through the country identity index (bundled ISO
    dataset + aliases + the site's Country table); anything that cannot be
    identified returns "" instead of a guess.
    """

    def test_israel_name_maps_to_il(self):
        from siraj_research.country_admin_config import _normalize_code
        self.assertEqual(_normalize_code("Israel"), "IL")

    def test_palestine_name_maps_to_ps(self):
        from siraj_research.country_admin_config import _normalize_code
        for label in ("Palestinian Territory, Occupied",
                      "Occupied Palestinian Territory",
                      "State of Palestine", "Palestine", "فلسطين"):
            self.assertEqual(_normalize_code(label), "PS", label)

    def test_egypt_name_maps_to_eg(self):
        from siraj_research.country_admin_config import _normalize_code
        self.assertEqual(_normalize_code("Egypt"), "EG")

    def test_iraq_name_maps_to_iq(self):
        from siraj_research.country_admin_config import _normalize_code
        self.assertEqual(_normalize_code("Iraq"), "IQ")

    def test_lebanon_name_maps_to_lb(self):
        from siraj_research.country_admin_config import _normalize_code
        self.assertEqual(_normalize_code("Lebanon"), "LB")

    def test_netherlands_name_maps_to_nl(self):
        from siraj_research.country_admin_config import _normalize_code
        self.assertEqual(_normalize_code("Netherlands"), "NL")

    def test_raw_code_still_works(self):
        from siraj_research.country_admin_config import _normalize_code
        self.assertEqual(_normalize_code("IL"), "IL")
        self.assertEqual(_normalize_code("il"), "IL")
        self.assertEqual(_normalize_code("EG"), "EG")

    def test_unknown_country_is_not_guessed(self):
        from siraj_research.country_admin_config import _normalize_code
        self.assertEqual(_normalize_code("United States"), "US")
        self.assertEqual(_normalize_code(""), "")
        # Nothing is fabricated from the spelling: these are *not* countries,
        # and "Germany" isn't "GE" (Georgia) any more than "Chad" is "CH".
        for value in ("Atlantis", "Narnia", "  "):
            self.assertEqual(_normalize_code(value), "", value)

    def test_major_countries_resolve_to_iso2(self):
        from siraj_research.country_admin_config import _normalize_code
        expected = {
            "United States of America": "US",
            "United Kingdom": "GB",
            "Germany": "DE",
            "France": "FR",
            "Switzerland": "CH",
            "Spain": "ES",
            "China": "CN",
            "Japan": "JP",
            "Brazil": "BR",
            "India": "IN",
            "Australia": "AU",
            "Canada": "CA",
            "South Africa": "ZA",
            "Nigeria": "NG",
            "Niger": "NE",
            "Türkiye": "TR",
            "Côte d'Ivoire": "CI",
            "Kosovo": "XK",
        }
        for name, code in expected.items():
            self.assertEqual(_normalize_code(name), code, name)

    def test_name_maps_to_correct_config(self):
        from siraj_research.country_admin_config import (
            _normalize_code,
            get_country_config,
        )
        # Full name should resolve to the correct configured hierarchy.
        for name, expected_code, expected_levels in [
            ("Israel", "IL", 6),
            ("Palestinian Territory, Occupied", "PS", 4),
            ("Egypt", "EG", 5),
            ("Iraq", "IQ", 5),
            ("Lebanon", "LB", 4),
            ("Netherlands", "NL", 3),
        ]:
            code = _normalize_code(name)
            self.assertEqual(code, expected_code)
            cfg = get_country_config(name)
            self.assertEqual(len(cfg["levels"]), expected_levels,
                             f"{name} should resolve to {expected_levels} levels")


if __name__ == "__main__":
    unittest.main()
