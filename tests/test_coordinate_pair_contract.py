"""One shared pair contract for every coordinate consumer (sentinel regression).

Each case is a defect class found in the sentinel audit: per-field fills of a
stored zero, `or 0` writes, `is not None` reads of a (0, 0) sentinel, and a
copied centroid moved by a non-usable value.
"""

import pytest

from siraj_research.utils.coordinates import map_point, pair_state, usable_pair


@pytest.mark.parametrize(
	("lat", "lon", "origin", "state"),
	[
		(None, None, False, "unset"),
		("", "  ", False, "unset"),
		(0, 0, False, "unset"),
		(0.0, 0.0, False, "unset"),
		(0, 0, True, "usable"),
		(0.0, 12.5, False, "usable"),  # a single zero is a real coordinate
		(51.5, 0, False, "usable"),
		(33.3, 44.4, False, "usable"),
		(None, 5.0, False, "partial"),
		(5.0, "", False, "partial"),
		(91.0, 10.0, False, "invalid"),
		("abc", 1.0, False, "invalid"),
		(float("nan"), 1.0, False, "invalid"),
	],
)
def test_pair_state(lat, lon, origin, state):
	assert pair_state(lat, lon, origin_confirmed=origin) == state


def test_usable_pair_is_the_only_point_source():
	assert usable_pair(0, 0) is None
	assert usable_pair(0, 0, origin_confirmed=True) == (0.0, 0.0)
	assert usable_pair(0.0, 12.5) == (0.0, 12.5)
	assert usable_pair(None, 5.0) is None  # never half a pair
	assert usable_pair(95, 5) is None


def test_map_point_agrees_with_usable_pair_on_every_case():
	cases = [(0, 0, False), (0, 0, True), (0.0, 12.5, False), (None, 5, False), (91, 10, False), (33.3, 44.4, False)]
	for lat, lon, origin in cases:
		assert map_point(lat, lon, origin_confirmed=origin) == usable_pair(lat, lon, origin_confirmed=origin)
