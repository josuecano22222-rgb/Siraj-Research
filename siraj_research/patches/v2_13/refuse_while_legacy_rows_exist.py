"""Stop the v2.13 upgrade before any other change while legacy relationship rows exist.

This is the first patch of ``[pre_model_sync]``. It only counts rows (see
``legacy_pair_guard``), so a refused upgrade leaves the site exactly as it was:
no other patch and no schema change has run yet. The guard in
``retire_legacy_pair_doctypes`` and ``drop_legacy_pair_tables`` stays in place.
"""

import frappe

from siraj_research.patches.v2_13.legacy_pair_guard import assert_no_legacy_rows


def execute():
	assert_no_legacy_rows("refuse_while_legacy_rows_exist")
	frappe.db.commit()
