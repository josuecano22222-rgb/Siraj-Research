"""Where MariaDB and PostgreSQL need an answer that Frappe does not give.

Frappe's database API hides most differences: quoting, LIKE, IFNULL, column types.
What remains is answered here once, so that no other module asks for the engine.
``docs/databases.md`` has the rules and the reasons.
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from urllib.parse import unquote

try:
	import frappe
except ImportError:  # pragma: no cover - tests without a bench
	frappe = None

#: Rows per statement: MariaDB dropped the connection (error 2013) over one of 1,000.
INSERT_CHUNK = 100
#: Reasons that ``insert_rows`` names; the number of refused rows is always exact.
SHOWN_PROBLEMS = 10


@contextmanager
def all_or_nothing() -> Iterator[None]:
	"""Undo what the block wrote if it fails, and let the exception pass.

	After a failed statement PostgreSQL refuses every other one until something is
	rolled back, and a commit then silently stores nothing. Code that goes on after an
	error of the database needs this around the part that may fail. The block must not
	commit.
	"""
	name = f"siraj_{secrets.token_hex(6)}"
	frappe.db.savepoint(name)
	try:
		yield
	except Exception:
		frappe.db.rollback(save_point=name)
		frappe.db.release_savepoint(name)
		raise
	frappe.db.release_savepoint(name)


def insert_rows(
	doctype: str, columns: list[str], rows: Sequence[Sequence[Any]], *, commit: bool = True
) -> tuple[int, list[str]]:
	"""Store rows without their documents; a name that exists already stays as it is.

	Returns how many rows are stored and why some are not. A row that the database
	cannot hold costs only itself, and both engines refuse the same ones. Frappe's
	``ignore_duplicates`` is not used: on MariaDB it is ``INSERT IGNORE``, which also
	cuts a long text and changes a number that is too large, without a word.
	"""
	limits, never_null = _column_rules(doctype, columns)
	key = columns.index("name")
	stored, problems, fitting = 0, [], []
	for row in rows:
		row = [0 if value is None and index in never_null else value for index, value in enumerate(row)]
		long = next((i for i, limit in limits.items() if row[i] is not None and len(str(row[i])) > limit), None)
		if long is None:
			fitting.append(row)
		else:
			problems.append(f"{row[key]}: {columns[long]} has more than {limits[long]} characters")
	for start in range(0, len(fitting), INSERT_CHUNK):
		chunk = {row[key]: row for row in reversed(fitting[start:start + INSERT_CHUNK])}  # the first of a name
		present = set(frappe.get_all(doctype, filters={"name": ["in", list(chunk)]}, pluck="name", limit_page_length=0))
		new = [row for name, row in reversed(chunk.items()) if name not in present]
		refused = 0
		try:
			with all_or_nothing():
				frappe.db.bulk_insert(doctype, columns, new)
		except Exception:
			for row in new:
				try:
					with all_or_nothing():
						frappe.db.bulk_insert(doctype, columns, [row])
				except Exception as exc:
					refused += 1
					problems.append(f"{row[key]}: {exc}")
		stored += len(fitting[start:start + INSERT_CHUNK]) - refused
		if commit:
			frappe.db.commit()
	return stored, [problem[:200] for problem in problems[:SHOWN_PROBLEMS]]


def _column_rules(doctype: str, columns: list[str]) -> tuple[dict[int, int], set[int]]:
	"""The longest text of each text column, and the columns that refuse NULL."""
	from frappe.database.schema import NOT_NULL_TYPES

	meta = frappe.get_meta(doctype)
	fields = {index: meta.get_field(column) for index, column in enumerate(columns)}
	limits = {columns.index("name"): frappe.db.VARCHAR_LEN}
	for index, field in fields.items():
		if field and _column_type(field) == "varchar":
			limits[index] = int(field.length or frappe.db.VARCHAR_LEN)
	never_null = {index for index, field in fields.items() if field and field.fieldtype in NOT_NULL_TYPES}
	return limits, never_null | {columns.index(column) for column in ("docstatus", "idx") if column in columns}


def _column_type(field) -> str:
	return frappe.db.type_map.get(field.fieldtype, ("",))[0]


def index_like_mariadb(doctypes: Sequence[str]) -> list[str]:
	"""Give the tables of these DocTypes on PostgreSQL the indexes they have on MariaDB.

	Frappe names an index after its field, but on PostgreSQL a name exists only once
	per site: just one of the tables with a ``data_group`` got its index. Child tables
	get none for their parent, and no table gets one for the date by which its list is
	sorted.
	"""
	if frappe.db.db_type != "postgres":
		return []
	present = set(
		frappe.db.sql(
			"""SELECT t.relname, a.attname
			FROM pg_index i
			JOIN pg_class t ON t.oid = i.indrelid
			JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = i.indkey[0]
			WHERE t.relnamespace = current_schema()::regnamespace AND i.indpred IS NULL"""
		)
	)
	created = []
	for doctype in doctypes:
		meta = frappe.get_meta(doctype)
		wanted = [
			field.fieldname
			for field in meta.fields
			if field.search_index and _column_type(field) not in ("", "text", "json")
		]
		wanted.append("parent" if meta.istable else "creation")
		if meta.sort_field == "modified" and not meta.istable:
			wanted.append("modified")
		for column in dict.fromkeys(wanted):
			if (f"tab{doctype}", column) not in present:
				name = _index_name(f"tab{doctype}", column, "index")
				frappe.db.add_index(doctype, [column], index_name=name)
				created.append(name)
		created += _unique_in_any_case(meta)
	return created


def _unique_in_any_case(meta) -> list[str]:
	"""Refuse a name or a unique value that differs from another one only in case.

	MariaDB does that by itself; PostgreSQL would store "Azraq" beside "azraq". Frappe
	recognizes a violation as on MariaDB, because it goes by the end of the index name.
	An index that existing records contradict is left out and reported.
	"""
	table, created = f"tab{meta.name}", []
	columns = {"name": "pkey"} if (meta.autoname or "").startswith("field:") else {}
	columns |= {field.fieldname: "key" for field in meta.fields if field.unique and _column_type(field) == "varchar"}
	for column, ending in columns.items():
		index = _index_name(table, "lower", column, ending)
		if frappe.db.has_index(table, index):
			continue
		if alike := frappe.db.sql(
			f"""SELECT string_agg("name", ', ' ORDER BY "name") FROM "{table}" WHERE "{column}" IS NOT NULL
			GROUP BY lower("{column}") HAVING count(*) > 1 ORDER BY 1 LIMIT 5""",
			pluck=True,
		):
			print(f"SIRAJ: the {column} of these {meta.name} records differs only in case: {'; '.join(alike)}. "
			      "Correct or merge them, then run migrate again.")
			continue
		frappe.db.sql_ddl(f'CREATE UNIQUE INDEX "{index}" ON "{table}" (lower("{column}"))')
		created.append(index)
	return created


def this_schema() -> str | None:
	"""SQL for the site's own schema in ``information_schema``; None for an engine without one."""
	return {"mariadb": "DATABASE()", "postgres": "current_schema()"}.get(frappe.db.db_type)


def _index_name(*parts: str) -> str:
	"""The parts joined, or a hash of them where PostgreSQL would cut the name after 63 bytes."""
	name = "_".join(parts)
	return name if len(name.encode()) <= 63 else f"{hashlib.sha1(name.encode()).hexdigest()}_{parts[-1]}"


def read_latest_in_request() -> None:
	"""``before_request``: let a request that saves SIRAJ records see the latest data.

	Frappe works at REPEATABLE READ: a transaction keeps seeing what existed when it
	began. If two researchers save at the same moment, PostgreSQL, and MariaDB from
	11.6, stop the second one with an error, even over Frappe's own number series. At
	READ COMMITTED it waits for the first one and then checks its rules against the
	record that this one stored. Frappe runs its automations the same way.
	"""
	request, form = frappe.request, frappe.form_dict
	if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
		return
	names = [*unquote(request.path).split("/"), form.cmd, form.doctype, form.dt]
	for given in (form.doc, form.docs):
		try:
			given = frappe.parse_json(given)
		except ValueError:
			continue  # the endpoint will say so
		documents = given if isinstance(given, list) else [given]
		names.extend(document.get("doctype") for document in documents if isinstance(document, dict))
	_read_latest(names)


def read_latest_in_job(method: str | None = None, kwargs: dict | None = None) -> None:
	"""``before_job``: the same for a background job, such as Frappe's Data Import."""
	kwargs = kwargs or {}
	names = [method, kwargs.get("doctype"), kwargs.get("job_type")]
	if kwargs.get("data_import"):
		names.append(frappe.db.get_value("Data Import", kwargs["data_import"], "reference_doctype"))
	_read_latest(names)


def _read_latest(names: list) -> None:
	"""Leave REPEATABLE READ if one of the names is a method or a DocType of this app."""
	db = frappe.db
	if db.db_type not in ("mariadb", "postgres") or db.transaction_writes:
		return
	names = [name for name in names if name and isinstance(name, str)]
	if not (
		any(name.startswith("siraj_research.") for name in names)
		or db.exists("DocType", {"name": ["in", names], "module": "Siraj Research"})
	):
		return
	scope = "SESSION CHARACTERISTICS AS" if db.db_type == "postgres" else "SESSION"
	db.sql(f"SET {scope} TRANSACTION ISOLATION LEVEL READ COMMITTED")
	db.commit()  # the level counts from the next transaction
