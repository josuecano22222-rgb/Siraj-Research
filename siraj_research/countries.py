"""Find Country documents by their ISO code or their name.

Frappe stores ``Country.code`` in lower case, while the data of this app writes
the codes as ISO 3166 does. MariaDB compares text without regard to case and
finds one by the other; PostgreSQL does not. Look a country up here, never with a
filter of its own.
"""

from __future__ import annotations

import re

from siraj_research.country_aliases import code_for_alias

try:
	import frappe
except ImportError:  # pragma: no cover - tests without a bench
	frappe = None


def stored_code(code) -> str:
	"""``code`` as ``Country.code`` holds it."""
	return str(code or "").strip().lower()


def country_by_code(code, *, for_update: bool = False) -> str | None:
	"""The name of the Country with this ISO alpha-2 code."""
	code = stored_code(code)
	return frappe.db.get_value("Country", {"code": code}, "name", for_update=for_update) if code else None


def country_by_name(name) -> str | None:
	"""The name of the Country called this, written in upper or lower case."""
	name = str(name or "").strip()
	if not name:
		return None
	pattern = re.sub(r"([\\%_])", r"\\\1", name)
	found = frappe.db.exists("Country", name) or frappe.db.get_value("Country", {"name": ["like", pattern]}, "name")
	if found:
		return found
	# An ISO name or spelling of a country finds that country's own Country document.
	# Ambiguous or colliding aliases are not indexed (country_aliases), so they find nothing.
	code = code_for_alias(name)
	return country_by_code(code) if code else None


def new_country(country_name: str, code):
	"""An unsaved Country document whose code others can find."""
	return frappe.get_doc({"doctype": "Country", "country_name": country_name, "code": stored_code(code)})
