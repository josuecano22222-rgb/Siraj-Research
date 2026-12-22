# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Refuse to migrate a site that a newer version of this app has written.

Old code would shrink columns that hold larger values by now, and it lacks the
newer patches and permission rules. On 2026-12-03 a bench was switched to a
branch of the 2.2.0 era while its site was on 2.9.1. The migrate then tried to
turn ``tabAdmin Boundary.area_m2`` (a bigint with square metres) back into
``decimal(21,9)`` and stopped with MySQL error 1264.

Frappe records the version of every app at the end of a migrate, so this compares
versions. Leftover columns say nothing about age: Frappe never drops the column
of a removed field.
"""

from __future__ import annotations

import re

import frappe

from siraj_research import __version__


def _parts(version: str) -> tuple[int, ...]:
	return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def before_migrate() -> None:
	"""Stop a downgrade. Runs before any DocType is synced, so nothing has changed yet."""
	if frappe.conf.get("allow_siraj_downgrade"):
		return
	stored = frappe.db.get_value("Installed Application", {"app_name": "siraj_research"}, "app_version") or ""
	if _parts(stored) <= _parts(__version__):
		return
	frappe.throw(
		f"This checkout is older than the database it is migrating: the site was last migrated by "
		f"siraj_research {stored}, and this checkout is {__version__}.\n\n"
		"Nothing has been changed. Put the app directory on the release the site was built with, then "
		"migrate again:\n\n"
		"  cd ~/frappe-bench/apps/siraj_research\n"
		"  REMOTE=$(git remote | head -1)\n"
		'  git fetch "$REMOTE"\n'
		"  git status --short            # must be empty\n"
		'  git reset --hard "$REMOTE/main"   # or the release branch this site was built from\n'
		"  grep -n '__version__' siraj_research/__init__.py\n\n"
		"If you really mean to migrate backwards, record that decision first:\n\n"
		"  bench --site <site> set-config allow_siraj_downgrade 1",
		frappe.ValidationError,
	)
