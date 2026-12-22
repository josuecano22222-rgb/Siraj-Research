# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Give every Relationship Type its reviewed endpoint policy.

Before this patch, types on upgraded sites had no ``Relationship Type Allowed
Pair`` rows, and the controller accepted any endpoints for them. The registry in
``setup/reference_data/relationship_pairs.json`` is applied here. Only empty
types are filled, so administrator-customised rows are never overwritten.

Idempotent: a second run fills nothing. Copies no row from any legacy pair
DocType (those are removed by retire_legacy_pair_doctypes and
drop_legacy_pair_tables, which run first).
"""

import frappe

from siraj_research.relationship_pairs import apply_registry


def execute():
	result = apply_registry()
	print(
		f"seed_relationship_allowed_pairs: filled={len(result['filled'])} "
		f"kept={len(result['kept'])} unregistered={result['unregistered']}"
	)
