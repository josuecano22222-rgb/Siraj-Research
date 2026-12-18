# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Static hygiene pins for the A-16..A-19 controller-hook findings.

These run in pure Python (no bench) and pin the shape of the hooks so the
defects found in the step-4 audit cannot silently return:

* A-17 — ``Place.validate`` ran ``validate_admin_chain()`` twice and
  ``MilitaryUnit.validate`` ran ``validate_parent()`` twice, doubling the
  query/walk cost of every save of those DocTypes.
* A-19 — ``PersonMarriage.PROBLEM_MESSAGES`` applied ``_()`` at module
  import time (locale ``en``), so non-English sessions always received the
  English sentences; the raise sites joined the pre-translated strings.
* A-18 — ``guards.before_migrate``'s operator message hardcoded a stale
  session branch (``arena/528970d5-siraj-research``) for
  ``git reset --hard``, sending operators to a checkout that could still be
  older than the database and re-triggering the very refusal.

Live behaviour (the A-16 fail-open chain fix) is covered by
``test_23_place_admin_chain_rejects_unverifiable_parent`` in the Bench suite.
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCTYPES = ROOT / "siraj_research" / "siraj_research" / "doctype"


def _validate_calls(path: Path, method: str) -> list[str]:
	"""Return the ``self.<name>`` calls made directly inside ``<method>``."""
	tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
	for node in ast.walk(tree):
		if isinstance(node, ast.FunctionDef) and node.name == method:
			return [
				call.value.func.attr
				for call in node.body
				if isinstance(call, ast.Expr)
				and isinstance(call.value, ast.Call)
				and isinstance(call.value.func, ast.Attribute)
				and isinstance(call.value.func.value, ast.Name)
				and call.value.func.value.id == "self"
			]
	raise AssertionError(f"{path.name} has no {method}")


def test_place_validate_runs_admin_chain_exactly_once():
	"""A-17: the duplicated validate_admin_chain() call must not return."""
	calls = _validate_calls(DOCTYPES / "place" / "place.py", "validate")
	assert calls.count("validate_admin_chain") == 1, calls
	assert "promote_parent_group" in calls


def test_military_unit_validate_runs_parent_check_exactly_once():
	"""A-17: the duplicated validate_parent() call must not return."""
	calls = _validate_calls(DOCTYPES / "military_unit" / "military_unit.py", "validate")
	assert calls.count("validate_parent") == 1, calls


def test_marriage_problem_messages_are_translated_at_raise_time():
	"""A-19: no module-level ``_()`` — msgids must stay untranslated until raised."""
	path = DOCTYPES / "person_marriage" / "person_marriage.py"
	tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
	module_level_translations = [
		node.lineno
		for stmt in tree.body
		if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
		for node in ast.walk(stmt)
		if isinstance(node, ast.Call)
		and isinstance(node.func, ast.Name)
		and node.func.id == "_"
	]
	assert module_level_translations == [], module_level_translations
	# The dict stores plain msgids; the raise site wraps them with ``_()``.
	assign = next(
		node
		for node in tree.body
		if isinstance(node, ast.Assign)
		and any(getattr(t, "id", "") == "PROBLEM_MESSAGES" for t in node.targets)
	)
	assert all(isinstance(v, ast.Constant) for v in assign.value.values)


def test_guards_refusal_message_has_no_stale_branch():
	"""A-18: the downgrade refusal must not hardcode a session branch name."""
	source = (ROOT / "siraj_research" / "guards.py").read_text(encoding="utf-8")
	assert "arena/" not in source
	assert "git reset --hard" in source
