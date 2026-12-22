"""The rules of docs/databases.md that a machine can check: one app for MariaDB and PostgreSQL.

They look at the source on purpose. A query that only one engine understands fails on
the other one only when somebody calls it, and no test calls every query.
"""

import ast
import json
import re
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "siraj_research"
#: The compatibility layer, the only module that may treat the engines differently.
LAYER = APP / "database.py"
#: Drops a table on the two engines on which that was tried, and refuses any other.
ASKS_FOR_THE_ENGINE = {LAYER, APP / "patches/v2_2/drop_research_event_table.py", APP / "setup/coordinate_audit.py"}

#: Words that one of the engines does not know, and what replaces them.
FOREIGN = {
	r"\bIFNULL\s*\(": "COALESCE", r"\bDATABASE\s*\(\)|\bcurrent_schema\b": "database.this_schema()",
	r"\bSHOW\s+(INDEX|COLUMNS|TABLES|VARIABLES)\b": "frappe.db.get_table_columns, has_index",
	r"\bON\s+DUPLICATE\s+KEY\b|\bINSERT\s+IGNORE\b|\bREPLACE\s+INTO\b|\bON\s+CONFLICT\b": "database.insert_rows",
	r"\bGROUP_CONCAT\b|\bSTRING_AGG\b": "Python", r"\bREGEXP\b|\bRLIKE\b|\bILIKE\b": "LIKE",
	r"\b(DATE_FORMAT|STR_TO_DATE|DATEDIFF|DATE_ADD|DATE_SUB|TO_CHAR|UNIX_TIMESTAMP)\s*\(": "Python",
	r"\b(FORCE|USE)\s+INDEX\b|\bSTRAIGHT_JOIN\b": "nothing", r"::\s*[a-z]+\b": "CAST(… AS …)",
	r"\bRAND\s*\(|\bRANDOM\s*\(": "Python", r"\bJSON_\w+\s*\(|->>": "Python",
}


def modules():
	return [path for path in sorted(APP.rglob("*.py")) if "tests" not in path.parts and not path.name.startswith("test_")]


def texts(path):
	"""Every text of a module that is not a docstring: a condition may reach its query through a variable."""
	tree = ast.parse(path.read_text(encoding="utf-8"))
	docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
	for node in ast.walk(tree):
		if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
			yield node.lineno, node.value


def test_only_the_layer_asks_for_the_engine():
	asking = {path for path in modules() if re.search(r"\bdb_type\b|\bdb_schema\b|\bmultisql\b", path.read_text(encoding="utf-8"))}
	assert asking <= ASKS_FOR_THE_ENGINE


def test_raw_sql_is_understood_by_both_engines():
	faults = [
		f"{path.relative_to(APP)}:{line} {found[0]!r}: use {instead}"
		for path in modules() if path != LAYER
		for line, text in texts(path)
		for word, instead in FOREIGN.items() if (found := re.search(word, text, re.IGNORECASE))
	]
	assert not faults, "\n".join(faults)


@pytest.mark.parametrize("word", ["IFNULL(a, 0)", "INSERT IGNORE INTO x", "a::text", "x ILIKE 'a'", "SHOW INDEX FROM x"])
def test_the_search_finds_what_it_is_for(word):
	assert any(re.search(pattern, f"SELECT {word} FROM y", re.IGNORECASE) for pattern in FOREIGN)


def test_nothing_inserts_rows_past_the_layer():
	"""``ignore_duplicates`` changes values silently on MariaDB, and an empty ``idx`` fails on PostgreSQL."""
	assert [path for path in modules() if ".bulk_insert(" in path.read_text(encoding="utf-8")] == [LAYER]


def test_no_doctype_has_link_filters():
	"""Frappe reads that property back from PostgreSQL as a list and then expects text."""
	with_filters = [
		f"{path.stem}: {field['fieldname']}"
		for path in sorted(APP.glob("siraj_research/doctype/*/*.json"))
		for field in json.loads(path.read_text(encoding="utf-8")).get("fields", []) if field.get("link_filters")
	]
	assert not with_filters, "use public/js/siraj-link-filters.js"
