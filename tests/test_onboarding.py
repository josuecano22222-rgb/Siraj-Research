"""The onboarding configuration's contract, checked against the shipped files.

Three loops, three storage scopes (see docs/onboarding-setup.md):

* the Module Onboarding checklist is site-wide and its steps must be reachable
  by every role the onboarding is shown to;
* a Form Tour is on-demand coaching, attached to a Create Entry step and
  reopenable from the form menu; form tours store no completion (only UI tours
  use `User.onboarding_status`);
* step completion is derived by Frappe v16, so a required step must be an
  action the server can verify (Create Entry / validated Update Settings),
  never a click-through.

These checks run pure-Python in CI, before `bench migrate` imports the records.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research"
MODULE = APP / "siraj_research"
MODULE_NAME = "Siraj Research"
ONBOARDING_NAME = "SIRAJ Research Setup"

REQUIRED = {
	"Create your first Source",
	"Add a Place",
	"Register a Person",
	"Add an organization",
	"Add an event",
}
OPTIONAL = {
	"Set up your geography and settings",
	"Review data quality",
}
# Kept as shipped records so existing sites lose no data and a later release can
# re-surface them; they are deliberately not in the checklist (deprecate by
# unmapping, never by renaming — a rename orphans site progress).
DEPRECATED = {
	"Open the SIRAJ workspace",
	"Configure SIRAJ Settings",
	"Configure Geo Settings",
	"Import a geographic dataset",
	"Add a military unit",
	"Add a relationship",
	"Set up imports and supporting data",
	"Try the map search",
}
DATA_ROLES = {"SIRAJ Researcher", "SIRAJ Reviewer", "SIRAJ Administrator", "System Manager"}


def _records(kind: str) -> dict[str, dict]:
	found = {}
	for path in (MODULE / kind).glob("*/*.json"):
		doc = json.loads(path.read_text(encoding="utf-8"))
		if doc.get("name"):
			found[doc["name"]] = doc
	return found


def _onboarding() -> dict:
	return _records("module_onboarding")[ONBOARDING_NAME]


def _steps() -> dict[str, dict]:
	return _records("onboarding_step")


def _tours() -> dict[str, dict]:
	return _records("form_tour")


def _doctypes() -> dict[str, dict]:
	found = {}
	for path in (MODULE / "doctype").glob("*/*.json"):
		doc = json.loads(path.read_text(encoding="utf-8"))
		if doc.get("doctype") == "DocType" and doc.get("name"):
			found[doc["name"]] = doc
	return found


def _fields(doctype: str) -> dict[str, dict]:
	return {f["fieldname"]: f for f in _doctypes()[doctype].get("fields", [])}


def _has_role_permission(doctype: str, role: str, perm_type: str) -> bool:
	rows = [row for row in _doctypes()[doctype].get("permissions", []) if row.get("role") == role]
	return any(bool(row.get(perm_type)) for row in rows)


def _mapped() -> list[dict]:
	return _onboarding()["steps"]


def _step(name: str) -> dict:
	return _steps()[name]


# ------------------------------------------------------------------ checklist


def test_checklist_is_focused_and_references_shipped_steps():
	mapped = _mapped()
	assert 4 <= len(mapped) <= 7, f"a module checklist should hold 4-7 steps, not {len(mapped)}"
	names = [row["step"] for row in mapped]
	assert len(names) == len(set(names)), f"duplicate steps in the checklist: {names}"
	assert [row["idx"] for row in mapped] == list(range(1, len(mapped) + 1))
	assert set(names) <= set(_steps()), f"checklist names unknown steps: {set(names) - set(_steps())}"
	assert all(row.get("is_optional") in (0, 1) for row in mapped)


def test_required_steps_are_the_first_real_records():
	mapped = {row["step"]: row["is_optional"] for row in _mapped()}
	required = {name for name, optional in mapped.items() if not optional}
	optional = {name for name, optional in mapped.items() if optional}
	assert required == REQUIRED, required
	assert optional == OPTIONAL, optional


def test_deprecated_steps_stay_shipped_but_unmapped():
	mapped = {row["step"] for row in _mapped()}
	steps = _steps()
	assert DEPRECATED <= set(steps), f"deprecated records were deleted: {DEPRECATED - set(steps)}"
	assert mapped.isdisjoint(DEPRECATED)


def test_step_names_are_stable_ids_matching_their_titles():
	# Onboarding Step and Form Tour autoname by prompt/title: the name is the
	# link target and the progress key, so it must not drift from the title.
	for name, step in _steps().items():
		assert step["title"] == name
	for name, tour in _tours().items():
		assert tour["title"] == name


def test_standard_records_sit_where_the_module_walk_looks():
	"""`frappe.model.sync` reads `<doctype>/<folder>/<folder>.json` only."""
	for kind in ("onboarding_step", "module_onboarding", "form_tour"):
		paths = list((MODULE / kind).glob("*/*.json"))
		assert paths, f"no {kind} records shipped"
		for path in paths:
			assert path.stem == path.parent.name, (
				f"{path} is invisible to the module walk: the file must match its folder"
			)
			doc = json.loads(path.read_text(encoding="utf-8"))
			assert doc["doctype"] == {
				"onboarding_step": "Onboarding Step",
				"module_onboarding": "Module Onboarding",
				"form_tour": "Form Tour",
			}[kind]


# ------------------------------------------------------------------ roles


def test_read_only_role_is_not_shown_a_checklist_it_cannot_finish():
	roles = {row["role"] for row in _onboarding().get("allow_roles") or []}
	assert "SIRAJ Viewer" not in roles, (
		"SIRAJ Viewer has read-only permissions; every required step would be unreachable"
	)
	assert {"SIRAJ Researcher", "SIRAJ Reviewer", "SIRAJ Administrator"} <= roles
	assert roles <= DATA_ROLES


def test_every_allowed_role_can_perform_every_required_step():
	"""The panel must not be a dead end for any role allowed to see it."""
	roles = {row["role"] for row in _onboarding().get("allow_roles") or []} - {"System Manager"}
	assert roles, "allow_roles is empty"
	for name in REQUIRED:
		step = _step(name)
		doctype = step["reference_document"]
		perm = "create" if step["action"] == "Create Entry" else "write"
		for role in sorted(roles):
			assert _has_role_permission(doctype, role, perm), (
				f"{role} cannot {perm} {doctype}, but {name!r} is required"
			)


# ------------------------------------------------------------------ completion


def test_required_steps_can_be_verified_by_the_server():
	for name in REQUIRED:
		step = _step(name)
		assert step["action"] in {"Create Entry", "Update Settings"}, (
			f"{name!r} is required but {step['action']!r} only completes on click"
		)
		if step["action"] == "Create Entry":
			assert _doctypes()[step["reference_document"]].get("issingle") in (None, 0)
			assert step.get("show_full_form") == 1, f"{name!r} must open the full form for its tour"
			assert step.get("show_form_tour") == 1, f"{name!r} must offer its form tour"
			assert step.get("form_tour")


def test_click_through_steps_are_optional():
	for row in _mapped():
		step = _step(row["step"])
		if step["action"] in {"Go to Page", "View Report"}:
			assert row["is_optional"] == 1, (
				f"{row['step']!r} completes on open, so it must not gate completion"
			)


def test_validated_settings_step_names_a_real_single_field():
	step = _step("Set up your geography and settings")
	assert step["action"] == "Update Settings"
	meta = _doctypes()[step["reference_document"]]
	assert meta.get("issingle") == 1
	assert step.get("validate_action") == 1
	assert step.get("field") in _fields(step["reference_document"])
	# "%" is Frappe's "any non-empty value": the dataset exists, whatever its name.
	assert step.get("value_to_validate") == "%"


def test_quality_review_points_at_a_shipped_report():
	step = _step("Review data quality")
	reports = {
		doc["name"]
		for path in (MODULE / "report").glob("*/*.json")
		for doc in [json.loads(path.read_text(encoding="utf-8"))]
	}
	assert step["reference_report"] in reports


# ------------------------------------------------------------------ form tours


def test_every_create_entry_step_ships_its_tour():
	tours = _tours()
	referenced = set()
	for row in _mapped():
		step = _step(row["step"])
		if step["action"] != "Create Entry":
			continue
		tour_name = step["form_tour"]
		assert tour_name in tours, f"{row['step']!r} links a missing Form Tour: {tour_name!r}"
		tour = tours[tour_name]
		assert tour["reference_doctype"] == step["reference_document"]
		assert tour["is_standard"] == 1
		assert tour["module"] == MODULE_NAME
		assert 3 <= len(tour["steps"]) <= 6, f"{tour_name!r} has {len(tour['steps'])} steps"
		referenced.add(tour_name)
	assert referenced == set(tours), f"unreferenced Form Tours: {set(tours) - referenced}"


def test_tour_steps_target_real_fields_and_carry_coaching_text():
	for name, tour in _tours().items():
		fields = _fields(tour["reference_doctype"])
		seen = set()
		for idx, row in enumerate(tour["steps"], start=1):
			assert row["idx"] == idx
			assert row["title"].strip() and row["description"].strip(), f"{name}: empty step"
			fieldname = row["fieldname"]
			assert fieldname in fields, f"{name}: {fieldname!r} is not a field of {tour['reference_doctype']}"
			field = fields[fieldname]
			assert row["label"] == field.get("label"), (
				f"{name}: label drift for {fieldname} ({row['label']!r} != {field.get('label')!r})"
			)
			assert row["fieldtype"] == field["fieldtype"], f"{name}: fieldtype drift for {fieldname}"
			assert not row.get("is_table_field"), f"{name}: avoid child-table steps without a bridge"
			assert fieldname not in seen, f"{name}: duplicate field {fieldname}"
			seen.add(fieldname)
		assert tour.get("save_on_complete") == 1, f"{name}: the tour should end in a save"
		assert tour.get("first_document") == 0 and tour.get("ui_tour") == 0


def test_form_menu_mapping_matches_the_shipped_tours():
	source = (APP / "public" / "js" / "form_tours.js").read_text(encoding="utf-8")
	block = source.split("const FORM_TOURS = {", 1)[1].split("};", 1)[0]
	js_map = {doctype: tour for doctype, tour in re.findall(r'("?[\w ]+"?)\s*:\s*"([^"]+)"', block)}
	js_map = {k.strip('"'): v for k, v in js_map.items()}
	expected = {
		_step(name)["reference_document"]: _step(name)["form_tour"]
		for name in REQUIRED
		if _step(name)["action"] == "Create Entry"
	}
	assert js_map == expected


def test_hooks_load_the_menu_script_on_every_tour_form():
	hooks = (APP / "hooks.py").read_text(encoding="utf-8")
	loop = hooks.split("for _tour_doctype in", 1)[1].split("# DocType Class", 1)[0]
	assert "public/js/form_tours.js" in loop
	doctypes = {
		_step(name)["reference_document"] for name in REQUIRED if _step(name)["action"] == "Create Entry"
	}
	for doctype in doctypes:
		assert f'"{doctype}"' in loop, f"hooks.py does not load the tour menu on {doctype}"


# ------------------------------------------------------------- version shape


def test_module_onboarding_carries_only_v16_fields():
	"""v16 dropped the v15 text fields; an unknown key would not be imported."""
	assert not {
		"documentation_url",
		"subtitle",
		"success_message",
	} & set(_onboarding()), "v16 Module Onboarding has no documentation_url/subtitle/success_message"


# ------------------------------------------------------------ floating panel


def _workspace_blocks() -> list[dict]:
	path = MODULE / "workspace" / "siraj_research" / "siraj_research.json"
	workspace = json.loads(path.read_text(encoding="utf-8"))
	content = workspace["content"]
	return json.loads(content) if isinstance(content, str) else content


def test_floating_panel_is_configured_for_the_shipped_onboarding():
	config = (APP / "public" / "js" / "siraj-onboarding-config.js").read_text(encoding="utf-8")
	assert f'onboarding: "{ONBOARDING_NAME}"' in config
	assert 'workspace: "siraj-research"' in config
	workspace = json.loads(
		(MODULE / "workspace" / "siraj_research" / "siraj_research.json").read_text(encoding="utf-8")
	)
	assert workspace["module_onboarding"] == ONBOARDING_NAME
	assert not any(block["type"] == "onboarding" for block in _workspace_blocks()), (
		"the floating panel replaces the workspace block; both would render two checklists"
	)


def test_floating_panel_ships_through_the_bundle_and_the_hook():
	bundle = (APP / "public" / "js" / "siraj.bundle.js").read_text(encoding="utf-8")
	assert "siraj-onboarding-config.js" in bundle
	panel = APP / "public" / "js" / "siraj-onboarding-panel.js"
	assert panel.exists(), "the reusable panel component must ship"
	source = panel.read_text(encoding="utf-8")
	for surface in ("SirajOnboardingPanel", "SirajOnboardingTour", "SirajOnboarding.start"):
		assert surface in source
	hooks = (APP / "hooks.py").read_text(encoding="utf-8")
	assert "siraj-onboarding.css" in hooks
	assert (APP / "public" / "css" / "siraj-onboarding.css").exists()


def test_panel_reads_records_and_uses_frappes_step_endpoint():
	api = (APP / "api" / "onboarding.py").read_text(encoding="utf-8")
	# Rules and tours stay records; the panel API is not a second source of truth.
	assert "get_step_details" in api
	assert "update_onboarding_step" in api
	assert "def get_onboarding" in api and "def skip_all" in api
	panel = (APP / "public" / "js" / "siraj-onboarding-panel.js").read_text(encoding="utf-8")
	assert "siraj_research.api.onboarding.get_onboarding" in panel
	assert "frappe.desk.desktop.update_onboarding_step" in panel
