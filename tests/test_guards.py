# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""A checkout older than the database must not be allowed to migrate it."""

import ast
import importlib
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def migrate(monkeypatch):
	def migrate(checkout, site, **conf):
		"""Run the hook of ``checkout`` on a site that ``site`` migrated last."""

		def throw(message, exception):
			raise exception(message)

		def get_value(doctype, filters, field):
			assert (doctype, filters, field) == (
				"Installed Application", {"app_name": "siraj_research"}, "app_version")
			return site

		frappe = types.ModuleType("frappe")
		frappe.ValidationError = ValueError
		frappe.conf, frappe.throw = conf, throw
		frappe.db = types.SimpleNamespace(get_value=get_value)
		monkeypatch.setitem(sys.modules, "frappe", frappe)
		sys.modules.pop("siraj_research.guards", None)
		guards = importlib.import_module("siraj_research.guards")
		monkeypatch.setattr(guards, "__version__", checkout)
		guards.before_migrate()

	return migrate


@pytest.mark.parametrize("checkout, site", [
	("2.14.0", "2.14.0"),
	("2.14.0", "2.13.0"),
	("2.14.0", "2.9.10"),
	("2.14.0", None),
	("2.14.0", "UNVERSIONED"),
])
def test_an_upgrade_or_a_repeated_migrate_passes(migrate, checkout, site):
	migrate(checkout, site)


def test_an_older_checkout_is_stopped_and_told_what_to_do(migrate):
	with pytest.raises(ValueError) as stopped:
		migrate("2.2.0", "2.10.1")
	message = str(stopped.value)
	assert "2.2.0" in message and "2.10.1" in message
	assert "Nothing has been changed" in message
	assert "git reset --hard" in message
	assert "allow_siraj_downgrade 1" in message


def test_the_refusal_has_a_documented_way_out(migrate):
	migrate("2.2.0", "2.10.1", allow_siraj_downgrade=1)


def test_the_hook_is_wired_before_the_schema_sync():
	tree = ast.parse((ROOT / "siraj_research" / "hooks.py").read_text(encoding="utf-8"))
	hooks = {node.targets[0].id: node.value for node in tree.body
	         if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)}
	assert ast.literal_eval(hooks["before_migrate"]) == "siraj_research.guards.before_migrate"
