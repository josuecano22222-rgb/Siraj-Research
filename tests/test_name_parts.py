# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Pure-Python tests for name composition and decomposition.

No frappe, no bench, no DB: these exercise the pure helper module
``siraj_research.utils.name_parts`` so the compose / decompose contract is
locked before any DocType or controller is wired in.

Covers the approved design contract in
``docs/decisions/person-phone-and-name-design.md``:

* **Compose** joins first/second/third/last into a full name.
* **Decompose** is the reverse: it splits a full name back across those
  four fields by a configurable strategy, with honorific stripping and
  Arabic patronymic handling as advanced features.
* **Round-trip**: compose(decompose(x)) == x for plain names.
"""

from __future__ import annotations

import pytest

from siraj_research.utils.name_parts import (
    compose_full_name,
    decompose_full_name,
    normalise_arabic,
)

# ---------------------------------------------------------------------------
# Compose (the forward direction, the inverse of decompose)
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


# ---------------------------------------------------------------------------
# Decompose: the reverse direction
# ---------------------------------------------------------------------------

class TestDecomposeBasics:
    def test_empty_and_blank_return_all_empty(self):
        for value in (None, "", "   ", "\t\n"):
            result = decompose_full_name(value)
            assert result == {
                "first_name": "", "second_name": "", "third_name": "", "last_name": "",
            }

    def test_single_token_goes_to_first_name(self):
        result = decompose_full_name("Ahmed")
        assert result["first_name"] == "Ahmed"
        assert result["second_name"] == ""
        assert result["third_name"] == ""
        assert result["last_name"] == ""

    def test_two_tokens_first_and_last(self):
        result = decompose_full_name("Ahmed Nasser")
        assert result == {
            "first_name": "Ahmed", "second_name": "", "third_name": "", "last_name": "Nasser",
        }

    def test_three_tokens_first_second_last(self):
        result = decompose_full_name("Ahmed Kamil Nasser")
        assert result == {
            "first_name": "Ahmed", "second_name": "Kamil", "third_name": "", "last_name": "Nasser",
        }

    def test_four_tokens_fill_all_slots(self):
        result = decompose_full_name("Ahmed Kamil Riad Nasser")
        assert result == {
            "first_name": "Ahmed", "second_name": "Kamil",
            "third_name": "Riad", "last_name": "Nasser",
        }

    def test_whitespace_normalized_before_split(self):
        # Leading/trailing and double spaces must not create empty tokens.
        result = decompose_full_name("  Ahmed   Kamil   Nasser  ")
        assert result == {
            "first_name": "Ahmed", "second_name": "Kamil",
            "third_name": "", "last_name": "Nasser",
        }


class TestDecomposeEdgesStrategy:
    def test_edges_default_is_edges(self):
        # strategy defaults to "edges"
        result = decompose_full_name("A B C D E")
        assert result["first_name"] == "A"
        assert result["last_name"] == "E"
        assert result["second_name"] == "B"
        assert result["third_name"] == "C D"

    def test_five_tokens_excess_middle_joined_into_third(self):
        result = decompose_full_name("A B C D E")
        # first=A, last=E, middle=[B,C,D] -> second=B, third="C D"
        assert result == {
            "first_name": "A", "second_name": "B", "third_name": "C D", "last_name": "E",
        }

    def test_six_tokens(self):
        result = decompose_full_name("A B C D E F")
        assert result["first_name"] == "A"
        assert result["last_name"] == "F"
        assert result["second_name"] == "B"
        assert result["third_name"] == "C D E"


class TestDecomposeSequentialStrategy:
    def test_sequential_fills_in_order(self):
        result = decompose_full_name("A B C D", strategy="sequential")
        assert result == {
            "first_name": "A", "second_name": "B",
            "third_name": "C", "last_name": "D",
        }

    def test_sequential_two_tokens(self):
        result = decompose_full_name("A B", strategy="sequential")
        assert result == {
            "first_name": "A", "second_name": "B", "third_name": "", "last_name": "",
        }

    def test_sequential_overflow_joins_last(self):
        # More than 4 tokens: the tail beyond the 4th joins into last_name.
        result = decompose_full_name("A B C D E F", strategy="sequential")
        assert result == {
            "first_name": "A", "second_name": "B",
            "third_name": "C", "last_name": "D E F",
        }

    def test_sequential_single_token(self):
        result = decompose_full_name("A", strategy="sequential")
        assert result == {
            "first_name": "A", "second_name": "", "third_name": "", "last_name": "",
        }


class TestDecomposeHonorifics:
    def test_english_honorifics_stripped(self):
        result = decompose_full_name("Dr. Ahmed Nasser")
        assert result["first_name"] == "Ahmed"
        assert result["last_name"] == "Nasser"
        # "Dr." must not appear anywhere.
        assert "Dr" not in " ".join(result.values())

    def test_multiple_english_honorifics(self):
        result = decompose_full_name("Prof. Dr. Ahmed Kamil Nasser")
        assert result["first_name"] == "Ahmed"
        assert result["second_name"] == "Kamil"
        assert result["last_name"] == "Nasser"

    def test_arabic_honorifics_stripped(self):
        # "الدكتور" (Doctor) leading.
        result = decompose_full_name("الدكتور أحمد ناصر")
        assert result["first_name"] == "أحمد"
        assert result["last_name"] == "ناصر"

    def test_arabic_honorifics_with_tashkeel(self):
        # Tashkeel on the title must still match after folding.
        result = decompose_full_name("السُّيد أَحْمَد نَاصِر")
        assert result["first_name"] == "أَحْمَد"
        assert result["last_name"] == "نَاصِر"

    def test_honorific_only_returns_empty(self):
        # A title with no actual name parts yields empty fields.
        result = decompose_full_name("Dr.")
        assert result == {
            "first_name": "", "second_name": "", "third_name": "", "last_name": "",
        }

    def test_strip_honorifics_false_keeps_them(self):
        result = decompose_full_name("Dr. Ahmed Nasser", strip_honorifics=False)
        assert result["first_name"] == "Dr."
        assert result["last_name"] == "Nasser"

    def test_definite_article_not_treated_as_honorific(self):
        # "ال" is part of names, not a title — it must survive.
        result = decompose_full_name("أحمد القرشي")
        assert result["first_name"] == "أحمد"
        assert result["last_name"] == "القرشي"


class TestDecomposePatronymics:
    def test_arabic_patronymic_bin_glued(self):
        # "أحمد بن علي" -> first=أحمد, last="بن علي" (glued, not split).
        result = decompose_full_name("أحمد بن علي")
        assert result["first_name"] == "أحمد"
        assert result["last_name"] == "بن علي"
        assert result["second_name"] == ""

    def test_arabic_patronymic_three_tokens(self):
        result = decompose_full_name("أحمد بن علي القرشي")
        assert result["first_name"] == "أحمد"
        assert result["second_name"] == "بن علي"
        assert result["last_name"] == "القرشي"

    def test_arabic_ibn_variant(self):
        result = decompose_full_name("علي ابن عمرو")
        assert result["first_name"] == "علي"
        assert result["last_name"] == "ابن عمرو"

    def test_arabic_bint_variant(self):
        result = decompose_full_name("فاطمة بنت عمر")
        assert result["first_name"] == "فاطمة"
        assert result["last_name"] == "بنت عمر"

    def test_trailing_patronymic_dropped(self):
        # A connector with nothing to attach to is dropped.
        result = decompose_full_name("أحمد بن")
        assert result["first_name"] == "أحمد"
        assert result["last_name"] == ""


class TestDecomposeRoundTrip:
    """compose(decompose(x)) == x for plain space-separated names."""

    def _round_trip(self, name, **kwargs):
        parts = decompose_full_name(name, **kwargs)
        return compose_full_name(
            parts["first_name"], parts["second_name"],
            parts["third_name"], parts["last_name"],
        )

    @pytest.mark.parametrize("name", [
        "Ahmed",
        "Ahmed Nasser",
        "Ahmed Kamil Nasser",
        "Ahmed Kamil Riad Nasser",
        "John Paul Michael Smith",
        "أحمد",
        "أحمد ناصر",
        "أحمد كاميل ناصر",
    ])
    def test_round_trip_edges(self, name):
        assert self._round_trip(name, strategy="edges") == name

    @pytest.mark.parametrize("name", [
        "Ahmed",
        "Ahmed Nasser",
        "Ahmed Kamil Nasser",
        "Ahmed Kamil Riad Nasser",
    ])
    def test_round_trip_sequential(self, name):
        assert self._round_trip(name, strategy="sequential") == name


class TestDecomposeValidation:
    def test_unknown_strategy_raises(self):
        with pytest.raises(ValueError, match="unknown decompose strategy"):
            decompose_full_name("Ahmed Nasser", strategy="bogus")

    def test_result_has_exactly_four_keys(self):
        result = decompose_full_name("Ahmed Nasser")
        assert set(result) == {"first_name", "second_name", "third_name", "last_name"}


# ---------------------------------------------------------------------------
# normalise_arabic (matching helper, re-exported here for completeness)
# ---------------------------------------------------------------------------

class TestNormaliseArabic:
    def test_alef_variants_unified(self):
        assert normalise_arabic("أحمد") == normalise_arabic("إحمد") == "احمد"

    def test_taa_marbuta_to_ha(self):
        assert normalise_arabic("غزة") == "غزه"

    def test_tashkeel_stripped(self):
        assert normalise_arabic("أَحْمَد") == "احمد"

    def test_none_returns_empty(self):
        assert normalise_arabic(None) == ""
