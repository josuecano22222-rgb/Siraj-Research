# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Merge the countries that earlier versions added beside Frappe's own on PostgreSQL.

They looked for the code "TR" where Frappe stores "tr", found nothing and added a
second Turkey. A code that two countries had then counted as ambiguous, so the
provinces of both were left out; the patch adds them.
"""

import frappe
from frappe.model.rename_doc import rename_doc

from siraj_research.countries import stored_code
from siraj_research.patches.v2_13 import backfill_governorate_admin_level
from siraj_research.setup.master_data import _load, seed_geography


def execute():
	added = {row["label_en"]: stored_code(row["code"]) for row in _load("countries.json")}
	countries = dict(frappe.get_all("Country", fields=["name", "code"], limit_page_length=0, as_list=True))
	own = {code: name for name, code in countries.items() if code == stored_code(code)}
	merged = []
	for name, code in countries.items():
		if code == stored_code(code) or added.get(name) != stored_code(code):
			continue
		if original := own.get(stored_code(code)):
			rename_doc("Country", name, original, force=True, merge=True, show_alert=False, rebuild_search=False)
			merged.append(name)
		else:
			frappe.db.set_value("Country", name, "code", stored_code(code), update_modified=False)
	if merged:
		print(f"SIRAJ: merged {len(merged)} duplicate countries into Frappe's own: {', '.join(merged)}")
		# Existing governorates from before admin_level existed hold 0. Seeding a level-2 child
		# under such a parent is refused by the validator, so the levels are filled first.
		# The backfill patch runs again later; it is idempotent.
		backfill_governorate_admin_level.execute()
		print("SIRAJ: added what was left out because of them:", seed_geography()["created"])
