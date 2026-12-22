"""What the tests need to know about the database, in the same form for both engines."""

import re

import frappe


def indexes(doctype: str) -> set[tuple[str, ...]]:
	"""The columns of every index of a table, in order; expressions as PostgreSQL writes them."""
	if frappe.db.db_type == "postgres":
		definitions = frappe.db.sql(
			"SELECT indexdef FROM pg_indexes WHERE schemaname = current_schema() AND tablename = %s",
			f"tab{doctype}", pluck=True,
		)
		return {
			tuple(column.strip().strip('"') for column in re.search(r"USING \w+ \((.*)\)$", definition)[1].split(","))
			for definition in definitions
		}
	columns = {}
	for row in frappe.db.sql(f"SHOW INDEX FROM `tab{doctype}`", as_dict=True):
		columns.setdefault(row.Key_name, {})[row.Seq_in_index] = row.Column_name
	return {tuple(name for _, name in sorted(positions.items())) for positions in columns.values()}


def isolation_level() -> str:
	"""What the next transaction of this connection sees of the others."""
	if frappe.db.db_type == "postgres":
		return frappe.db.sql("SHOW transaction_isolation")[0][0].upper()
	return frappe.db.sql("SHOW VARIABLES LIKE 't%_isolation'")[0][1].replace("-", " ")
