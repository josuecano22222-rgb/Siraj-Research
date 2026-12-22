# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Delete the offline map package that earlier versions wrote into the app.

Anyone could download it from /assets without a login, and the sites of a bench
overwrote each other's. It is now private to each site and built on request.
"""

from pathlib import Path

import frappe


def execute():
	Path(frappe.get_app_path("siraj_research", "public", "data", "geo-package.json")).unlink(missing_ok=True)
