"""The zero-coordinate sentinel: each stored pair gets exactly one category."""

import pytest

from siraj_research.utils.coordinate_sentinel import classify_record, pair_kind


@pytest.mark.parametrize(
	("lat", "lon", "kind"),
	[
		(None, 1.0, "null"),
		(1.0, None, "null"),
		(91, 0, "out_of_range"),
		(0, -181, "out_of_range"),
		(0, 0, "zero_pair"),
		(0, 12.5, "one_zero"),
		(51.5, 0, "one_zero"),
		(-33.9, 151.2, "valid_nonzero"),
	],
)
def test_pair_kind(lat, lon, kind):
	assert pair_kind(lat, lon) == kind


def test_zero_governorate_at_map_levels_is_a_missing_required_point():
	assert classify_record("Governorate", 1, 0, 0) == "placeholder_zero_missing_required"
	assert classify_record("Governorate", 2, 0, 0) == "placeholder_zero_missing_required"


def test_unlevelled_zero_governorate_is_pending_not_missing():
	assert classify_record("Governorate", 0, 0, 0) == "unlevelled_record_classification_pending"
	assert classify_record("Governorate", None, 0, 0) == "unlevelled_record_classification_pending"


def test_district_zero_is_not_required_by_the_current_policy():
	assert classify_record("District", None, 0, 0) == "placeholder_zero_not_required_by_current_policy"


def test_real_nonzero_pair_is_unverified_not_valid_by_default():
	assert classify_record("Governorate", 1, 33.3, 44.4) == "legitimate_but_unverified_coordinate"


def test_out_of_range_is_invalid_whatever_the_level():
	assert classify_record("Governorate", 1, 95, 10) == "invalid_coordinate"
