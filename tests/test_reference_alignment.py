"""Stored boundary rows versus the approved reference (pure, no database)."""

import pytest

from siraj_research import reference_alignment as ra


def rec(pcode, level, parent, country):
	return {"pcode": pcode, "level": level, "parent_pcode": parent, "country": country}


def test_agreeing_row_is_used_as_stored():
	out, outcome = ra.align(rec("IT-AL", 2, "IT-21", "IT"), {"admin_level": 2, "parent_pcode": "IT-21"})
	assert outcome == ra.ALIGNED and out["level"] == 2 and "reference_corrected" not in out


def test_pre_reorganisation_province_is_reference_level_not_stored_level():
	# Pack: level 1 under the country. Approved reference: level 2 under a region.
	out, outcome = ra.align(rec("IT-AL", 1, "IT", "IT"), {"admin_level": 2, "parent_pcode": "IT-21"})
	assert outcome == ra.REFERENCE_LEVEL
	assert out["level"] == 2 and out["parent_pcode"] == "IT-21" and out["reference_corrected"]


def test_level_one_row_keeps_country_parent():
	out, outcome = ra.align(rec("PH-14", 1, "PH", "PH"), {"admin_level": 1, "parent_pcode": None})
	assert outcome == ra.ALIGNED and out["parent_pcode"] == "PH"


def test_burkina_faso_is_historical_whatever_the_reference_says():
	# A BF polygon can identify a stable code but must not answer for the current unit.
	out, outcome = ra.align(rec("BF-SOM", 1, "BF", "BF"), {"admin_level": 2, "parent_pcode": "BF-RSUM"})
	assert outcome == ra.HISTORICAL_GEOMETRY
	assert out["historical_geometry"] and "Décret 2025-1012" in out["reorganisation"]


def test_unreferenced_row_is_kept_as_stored():
	out, outcome = ra.align(rec("AI-X01", 1, "AI", "AI"), None)
	assert outcome == ra.UNREFERENCED and out["level"] == 1


def test_input_is_not_mutated():
	source = rec("IT-AL", 1, "IT", "IT")
	ra.align(source, {"admin_level": 2, "parent_pcode": "IT-21"})
	assert source == rec("IT-AL", 1, "IT", "IT")


def test_partition_keeps_historical_rows_out_of_the_usable_set():
	records = [
		rec("IT-AL", 1, "IT", "IT"),
		rec("BF-SOM", 1, "BF", "BF"),
		rec("AI-X01", 1, "AI", "AI"),
	]
	refs = {
		"IT-AL": {"admin_level": 2, "parent_pcode": "IT-21"},
		"BF-SOM": {"admin_level": 2, "parent_pcode": "BF-RSUM"},
	}
	result = ra.partition(records, refs)
	assert [r["pcode"] for r in result["usable"]] == ["IT-AL", "AI-X01"]
	assert [r["pcode"] for r in result["historical"]] == ["BF-SOM"]
	assert result["counts"] == {ra.REFERENCE_LEVEL: 1, ra.HISTORICAL_GEOMETRY: 1, ra.UNREFERENCED: 1}


@pytest.mark.parametrize("country", sorted(ra.PRE_REORGANISATION))
def test_every_pre_reorganisation_country_documents_its_instrument(country):
	assert ra.PRE_REORGANISATION[country].strip()


def test_country_comes_from_the_pcode_not_the_country_document_name():
	# Stored country is a Country document name ("Burkina Faso"), not the ISO code.
	_, outcome = ra.align(
		rec("BF-SOM", 1, "BF", "Burkina Faso"), {"admin_level": 2, "parent_pcode": "BF-RSUM"}
	)
	assert outcome == ra.HISTORICAL_GEOMETRY


def test_unset_reference_level_zero_is_not_level_zero():
	# Frappe returns 0 for an unset Int; that must not be read as a reference level.
	_, outcome = ra.align(rec("ID-JW", 1, "ID", "Indonesia"), {"admin_level": 0, "parent_pcode": None})
	assert outcome == ra.UNREFERENCED
