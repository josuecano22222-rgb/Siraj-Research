# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Pure-Python tests for the Person phone-table and name-component helpers.

No frappe, no bench, no DB: these exercise the pure helper modules
``siraj_research.utils.phone`` and ``siraj_research.utils.name_parts`` so the
normalization, matching and name-composition contracts are locked before any
DocType or controller is wired in.

Covers the approved design contract in
``docs/decisions/person-phone-and-name-design.md``:
A. phone normalization, duplicate detection, single-primary, suffix matching.
B. name composition, Arabic search normalization.
"""

from __future__ import annotations

import pytest

from siraj_research.utils.name_parts import (
    compose_full_name,
    normalise_arabic,
)
from siraj_research.utils.phone import (
    find_duplicate_normalized,
    normalize_phone,
    phone_matches,
    validate_single_primary,
)

# ---------------------------------------------------------------------------
# B. Name composition
# ---------------------------------------------------------------------------

class TestComposeFullName:
    def test_all_parts_joined_with_single_spaces(self):
        assert compose_full_name("A", "B", "C", "D") == "A B C D"

    def test_gaps_are_skipped_not_double_spaced(self):
        assert compose_full_name("A", "", "C", None) == "A C"
        assert compose_full_name("A", None, None, "D") == "A D"

    def test_only_last_part(self):
        assert compose_full_name("", "", "", "D") == "D"

    def test_extra_spaces_collapsed(self):
        assert compose_full_name("  A  ", "B", "  C ", "D") == "A B C D"

    def test_all_blank_returns_empty(self):
        assert compose_full_name("", None, "   ") == ""

    def test_none_parts_returns_empty(self):
        assert compose_full_name() == ""

    def test_arabic_and_english_composed_independently(self):
        assert compose_full_name("أحمد", "علي") == "أحمد علي"
        assert compose_full_name("Ahmed", "Ali") == "Ahmed Ali"
        # Mixed scripts in one call still join correctly.
        assert compose_full_name("أحمد", "Ahmed") == "أحمد Ahmed"


class TestNormaliseArabic:
    def test_alef_variants_unified(self):
        assert normalise_arabic("أحمد") == normalise_arabic("إحمد") == "احمد"
        assert normalise_arabic("آحـمد") == "احمد"

    def test_taa_marbuta_to_ha(self):
        assert normalise_arabic("غزة") == "غزه"

    def test_alef_maqsura_to_ya(self):
        assert normalise_arabic("علي") == normalise_arabic("عـلي") == "علي"
        # ى (alef maqsura) -> ي
        assert normalise_arabic("مصطفى") == "مصطفي"

    def test_tashkeel_stripped(self):
        assert normalise_arabic("أحمدَ") == "احمد"

    def test_tatweel_stripped(self):
        assert normalise_arabic("أحمــد") == "احمد"

    def test_whitespace_collapsed_and_stripped(self):
        assert normalise_arabic("  أحمد   علي  ") == "احمد علي"

    def test_none_returns_empty(self):
        assert normalise_arabic(None) == ""

    def test_folded_forms_match(self):
        # Different spellings of the same name must fold to one key.
        assert normalise_arabic("غزة") == normalise_arabic("غزه")
        assert normalise_arabic("مصطفى") == normalise_arabic("مصطفي")


# ---------------------------------------------------------------------------
# A. Phone normalization
# ---------------------------------------------------------------------------

class TestNormalizePhone:
    def test_spaces_stripped(self):
        assert normalize_phone("970 59 123 4567") == "970591234567"

    def test_dashes_stripped(self):
        assert normalize_phone("970-591-234567") == "970591234567"

    def test_parentheses_stripped(self):
        assert normalize_phone("(970) 591 234567") == "970591234567"

    def test_leading_plus_kept(self):
        assert normalize_phone("+970 59 123 4567") == "+970591234567"

    def test_leading_00_converted_to_plus(self):
        assert normalize_phone("00970591234567") == "+970591234567"

    def test_leading_zero_kept_when_not_00(self):
        assert normalize_phone("0591234567") == "0591234567"

    def test_letters_rejected(self):
        assert normalize_phone("abc123") is None
        assert normalize_phone("970abc") is None

    def test_empty_and_blank_rejected(self):
        assert normalize_phone("") is None
        assert normalize_phone("   ") is None
        assert normalize_phone(None) is None

    def test_plus_only_rejected(self):
        assert normalize_phone("+") is None

    def test_00_only_rejected(self):
        assert normalize_phone("00") is None


class TestPhoneMatches:
    STORED = "+970591234567"

    def test_full_normalized_equality(self):
        assert phone_matches("+970 59 123 4567", self.STORED) is True

    def test_suffix_match_local_format(self):
        assert phone_matches("0591234567", self.STORED) is True

    def test_suffix_match_digits_only(self):
        assert phone_matches("970591234567", self.STORED) is True

    def test_no_match_different_number(self):
        assert phone_matches("970591999999", self.STORED) is False

    def test_invalid_query_no_match(self):
        assert phone_matches("abc", self.STORED) is False
        assert phone_matches("", self.STORED) is False

    def test_empty_stored_no_match(self):
        assert phone_matches("970591234567", "") is False

    def test_known_cross_country_collision(self):
        """Documented false match: the last-9-digit suffix ignores the country
        prefix, so a number from one country can match a different country's
        number that happens to share the same 9-digit tail.

        ``+970591234567`` (Palestine) and ``+966591234567`` (Saudi Arabia)
        share the suffix ``591234567`` and therefore match each other under
        the suffix rule, even though they are different numbers in different
        countries. This is the documented, accepted trade-off — behaviour is
        intentionally unchanged.
        """
        stored_ps = "+970591234567"
        query_sa = "+966591234567"
        assert phone_matches(query_sa, stored_ps) is True
        assert normalize_phone(query_sa) == "+966591234567"
        assert normalize_phone(stored_ps) == "+970591234567"
        # Full equality does NOT match (they are genuinely different numbers).
        assert (normalize_phone(query_sa) == stored_ps) is False


class TestDuplicateDetection:
    def test_duplicate_normalized_detected(self):
        # Two different formats of the same number normalize to one value.
        rows = [
            {"normalized_number": "+970 59 123 4567"},
            {"normalized_number": "+970591234567"},
        ]
        dups = find_duplicate_normalized(rows)
        assert dups == {"+970591234567"}

    def test_no_duplicate(self):
        rows = [
            {"normalized_number": "+970591234567"},
            {"normalized_number": "+962791234567"},
        ]
        assert find_duplicate_normalized(rows) == set()

    def test_empty_rows(self):
        assert find_duplicate_normalized([]) == set()


class TestSinglePrimary:
    def test_zero_primary_ok(self):
        ok, _ = validate_single_primary([])
        assert ok is True

    def test_one_primary_ok(self):
        ok, _ = validate_single_primary([{"is_primary": 1}])
        assert ok is True

    def test_multiple_primary_rejected(self):
        ok, count = validate_single_primary(
            [{"is_primary": 1}, {"is_primary": 1}]
        )
        assert ok is False
        # A count, never a pre-baked English sentence: the controller owns
        # the wording so the error lands in the user's language.
        assert count == 2
        assert isinstance(count, int)

    def test_single_row_no_primary_not_guessed(self):
        # Exactly one row, none primary -> leave as-is, do not guess.
        ok, _ = validate_single_primary([{"is_primary": 0}])
        assert ok is True


# ---------------------------------------------------------------------------
# Regression: Frappe v15 aborts DocType sync when search_fields exceeds the
# 140-character property limit (_validate_length in frappe/model/document.py).
# A too-long string aborts bench migrate mid-sync, so the Person schema never
# reaches the DB and every Person-touching test fails. Static guard here.
# ---------------------------------------------------------------------------

import json
from pathlib import Path

_PERSON_JSON = (
    Path(__file__).resolve().parent.parent
    / "siraj_research"
    / "siraj_research"
    / "doctype"
    / "person"
    / "person.json"
)


class TestPersonSearchFieldsLength:
    def test_search_fields_is_a_string(self):
        doc = json.loads(_PERSON_JSON.read_text(encoding="utf-8"))
        assert isinstance(doc["search_fields"], str)

    def test_search_fields_within_frappe_v15_length_limit(self):
        doc = json.loads(_PERSON_JSON.read_text(encoding="utf-8"))
        assert len(doc["search_fields"]) <= 140
