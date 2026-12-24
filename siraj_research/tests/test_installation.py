# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""What a site has after ``install-app``, before anybody runs ``migrate``."""

from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research.setup import install


class TestInstallation(FrappeTestCase):
	def test_a_new_site_has_the_whole_menu(self):
		shipped = {
			"Sidebar": {"SIRAJ Registry", "SIRAJ Military & Operations", "SIRAJ Administrative Geography"},
			"Custom HTML Block": {"SIRAJ Field Guide"},
		}
		for doctype, names in shipped.items():
			for name in names:  # with its entries, or the import would add a second set of them
				frappe.delete_doc(doctype, name, force=True)
		with redirect_stdout(StringIO()), patch("siraj_research.setup.master_data.seed_master_data"):
			install.after_install()
		for doctype, names in shipped.items():
			with self.subTest(doctype):
				self.assertLessEqual(names, set(frappe.get_all(doctype, pluck="name")))
