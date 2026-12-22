#!/usr/bin/env python3
"""Do two sites of a bench hold the same records? For a restored backup, for example.

	cd ~/frappe-bench/sites
	../env/bin/python ../apps/siraj_research/tools/compare_sites.py <site> <other site>

Reads both sites and changes nothing. The sites may use different database engines.
Exit code 1 means that a table differs or is missing.
"""

import hashlib
import sys

import frappe

#: What a site writes by itself: logins, logs, caches and the times of its jobs.
OWN_LIFE = {
	"Access Log", "Activity Log", "Error Log", "Installed Application", "Route History", "Scheduled Job Log",
	"Scheduled Job Type", "Sessions", "User",
}


def tables(site: str) -> dict[str, tuple[int, str]]:
	"""The number of rows and a checksum of every DocType table."""
	frappe.init(site)
	frappe.connect()
	found = {}
	for table in frappe.db.get_tables(cached=False):
		doctype = table.removeprefix("tab")
		if doctype == table or doctype in OWN_LIFE:
			continue
		columns = ", ".join(f"`{column}`" for column in sorted(frappe.db.get_table_columns(doctype)))
		where = "WHERE `field` <> 'modified'" if doctype == "Singles" else ""  # a restore saves System Settings
		stored = frappe.db.sql(f"SELECT {columns} FROM `{table}` {where}")
		rows = sorted(repr([plain(value) for value in row]) for row in stored)
		found[doctype] = len(rows), hashlib.sha256("\n".join(rows).encode()).hexdigest()
	frappe.destroy()
	return found


def plain(value):
	"""The same text for a value whichever driver has read it."""
	if value is None or isinstance(value, str):
		return value
	return float(value) if hasattr(value, "__float__") else str(value)


def main(one: str, other: str) -> int:
	first, second = tables(one), tables(other)
	different = [name for name in sorted(first.keys() | second.keys()) if first.get(name) != second.get(name)]
	for name in different:
		counts = [str(site[name][0]) if name in site else "no table" for site in (first, second)]
		print(f"{name}: {counts[0]} rows in {one}, {counts[1]} in {other}")
	print(f"{len(first) - len(different)} of {len(first)} tables are equal, {sum(rows for rows, _ in first.values())} rows compared")
	return bool(different)


if __name__ == "__main__":
	sys.exit(main(*sys.argv[1:3]) if len(sys.argv) == 3 else __doc__)
