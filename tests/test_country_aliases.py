"""ISO country aliases: indexed only when unambiguous; collisions fail closed."""

import json

import pytest

from siraj_research import country_aliases as ca

COUNTRIES = [
	{"code": "AA", "label_en": "Alpha", "label_ar": "ألف"},
	{"code": "BB", "label_en": "Beta", "label_ar": "باء"},
	{"code": "CC", "label_en": "Gamma", "label_ar": "جيم"},
]


def test_unambiguous_alias_maps_to_its_code():
	index, problems = ca.build_index(COUNTRIES, {"AA": ["Republic of Alpha"]})
	assert index == {"republic of alpha": "AA"} and problems == []


def test_spelling_and_case_do_not_matter():
	index, _ = ca.build_index(COUNTRIES, {"AA": ["  REPUBLIC  of, alpha! "]})
	assert index == {"republic of alpha": "AA"}


def test_an_alias_shared_by_two_codes_is_not_indexed():
	index, problems = ca.build_index(COUNTRIES, {"AA": ["Shared"], "BB": ["Shared"]})
	assert "shared" not in index
	assert problems == [{"alias": "shared", "codes": ["AA", "BB"], "reason": "ambiguous"}]


def test_an_alias_equal_to_another_countrys_label_is_not_indexed():
	index, problems = ca.build_index(COUNTRIES, {"AA": ["Beta"]})
	assert "beta" not in index
	assert problems[0]["reason"] == "label collision"


def test_an_alias_equal_to_its_own_label_is_harmless():
	index, problems = ca.build_index(COUNTRIES, {"AA": ["Alpha"]})
	assert index == {"alpha": "AA"} and problems == []


def test_an_alias_equal_to_an_arabic_label_is_not_indexed():
	index, problems = ca.build_index(COUNTRIES, {"AA": ["باء"]})
	assert index == {}
	assert problems[0]["reason"] == "arabic label collision"


def test_an_alias_for_an_unknown_code_is_ignored():
	index, problems = ca.build_index(COUNTRIES, {"ZZ": ["Nowhere"]})
	assert index == {} and problems == []


def test_empty_alias_is_ignored():
	index, _ = ca.build_index(COUNTRIES, {"AA": ["", "   "]})
	assert index == {}


def test_shipped_data_has_no_problems_and_only_known_codes():
	index, problems = ca.reference_index()
	countries = json.loads(ca.COUNTRIES_FILE.read_text(encoding="utf-8"))
	codes = {row["code"] for row in countries}
	assert problems == ()
	assert set(index.values()) <= codes
	assert len(index) == json.loads(ca.ALIASES_FILE.read_text(encoding="utf-8"))["alias_count"]


def test_shipped_aliases_never_name_a_label_of_another_country():
	countries = json.loads(ca.COUNTRIES_FILE.read_text(encoding="utf-8"))
	aliases = json.loads(ca.ALIASES_FILE.read_text(encoding="utf-8"))["aliases"]
	owner_of_label = {ca.normalise(row["label_en"]): row["code"] for row in countries}
	for code, names in aliases.items():
		for name in names:
			owner = owner_of_label.get(ca.normalise(name))
			assert owner in (None, code), (name, code, owner)


@pytest.mark.parametrize("name, code", [
	("Principality of Andorra", "AD"),
	("republic of ALBANIA", "AL"),
])
def test_known_iso_names_resolve(name, code):
	assert ca.code_for_alias(name) == code


@pytest.mark.parametrize("name", ["", None, "Atlantis", "Kosovo", "XK", "Republic of Kosovo"])
def test_names_without_an_unambiguous_iso_alias_resolve_to_nothing(name):
	assert ca.code_for_alias(name) is None


def test_no_xk_or_kosovo_alias_is_introduced():
	aliases = json.loads(ca.ALIASES_FILE.read_text(encoding="utf-8"))["aliases"]
	assert "XK" not in aliases
	assert not any("kosovo" in ca.normalise(n) for names in aliases.values() for n in names)
