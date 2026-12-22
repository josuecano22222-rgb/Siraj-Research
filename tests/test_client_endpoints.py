"""Every server method named in client code must exist and be whitelisted.

Frappe answers a wrong path with HTTP 417, and only once the button is clicked.
Two forms shipped that way: every action of the Natural Earth Vector Pack named
a module that does not exist, and "Decompose full name" on Person addressed a
document method by a dotted path, which only ``frm.call`` can reach.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research"
CALL = re.compile(r"""['"](siraj_research(?:\.\w+)+)['"]""")
PREFIX = re.compile(r"""(?:const|let|var)\s+(\w+)\s*=\s*['"](siraj_research(?:\.\w+)+)['"]""")


def client_files():
	for path in sorted(APP.rglob("*.js")):
		if not {"vendor", "node_modules"} & set(path.parts) and ".test." not in path.name:
			yield path


def is_whitelisted(dotted):
	module, _, function = dotted.rpartition(".")
	source = ROOT / (module.replace(".", "/") + ".py")
	if not source.is_file():
		return False
	for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
		if isinstance(node, ast.FunctionDef) and node.name == function:
			if any("whitelist" in ast.unparse(decorator) for decorator in node.decorator_list):
				return True
		# ``cascade = frappe.whitelist(...)(cascade)``
		if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == function:
			if "whitelist" in ast.unparse(node.value):
				return True
	return False


def referenced_methods(text):
	prefixes = dict(PREFIX.findall(text))
	for variable, prefix in prefixes.items():
		for suffix in re.findall(r"\$\{" + variable + r"\}\.(\w+)", text) + re.findall(
			r"\b" + variable + r"\s*\+\s*['\"]\.?(\w+)['\"]", text
		):
			yield f"{prefix.rstrip('.')}.{suffix}"
	for dotted in CALL.findall(text):
		if dotted not in prefixes.values():
			yield dotted


CALLS = sorted(
	{(str(path.relative_to(APP)), dotted) for path in client_files()
	 for dotted in referenced_methods(path.read_text(encoding="utf-8"))}
)


def test_the_scan_finds_the_client_calls():
	assert len(CALLS) > 30


@pytest.mark.parametrize(("path", "dotted"), CALLS)
def test_client_calls_an_existing_whitelisted_function(path, dotted):
	assert is_whitelisted(dotted), f"{path} calls {dotted}, which is not a whitelisted module function"
