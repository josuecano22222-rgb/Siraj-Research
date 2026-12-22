# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Pure-Python tests for the Relationship pair helper.

These exercise `siraj_research.utils.relationship_rules` with no frappe
dependency, so they run in the sandbox and pin the consolidation rules from
`docs/decisions/relationship-consolidation.md` §3.2 before the
`Relationship` controller and child-table schema land.
"""

from __future__ import annotations

from siraj_research.utils.relationship_rules import pair_allowed

# The 14 association DocTypes map to this default allowed-pair set (doc §3.3).
DEFAULT_PAIRS = [
    ("Siraj Event", "Person"),
    ("Siraj Event", "Institution"),
    ("Siraj Event", "Place"),
    ("Siraj Event", "Military Unit"),
    ("Person", "Siraj Event"),
    ("Person", "Institution"),
    ("Person", "Place"),
    ("Person", "Military Unit"),
    ("Institution", "Siraj Event"),
    ("Institution", "Place"),
    ("Institution", "Military Unit"),
    ("Military Unit", "Siraj Event"),
    ("Military Unit", "Institution"),
    ("Military Unit", "Place"),
]


class TestPairAllowed:
	def test_directed_exact_row_required(self):
		# A directed type only accepts the exact ordered row.
		assert pair_allowed(DEFAULT_PAIRS, "Person", "Institution", symmetric=False)
		assert not pair_allowed(DEFAULT_PAIRS, "Institution", "Person", symmetric=False)

	def test_directed_missing_pair_rejected(self):
		# (Place, Person) is not in the set.
		assert not pair_allowed(DEFAULT_PAIRS, "Place", "Person", symmetric=False)

	def test_symmetric_accepts_either_orientation(self):
		# A symmetric type accepts (A, B) if either orientation is present.
		assert pair_allowed(DEFAULT_PAIRS, "Person", "Institution", symmetric=True)
		assert pair_allowed(DEFAULT_PAIRS, "Institution", "Person", symmetric=True)

	def test_symmetric_rejects_absent_pair(self):
		assert not pair_allowed(DEFAULT_PAIRS, "Source", "Person", symmetric=True)

	def test_empty_allowed_set_rejects_everything(self):
		assert not pair_allowed([], "Person", "Institution", symmetric=False)
		assert not pair_allowed([], "Person", "Institution", symmetric=True)
