# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Hooks that run on `bench --site <site> install-app siraj_research`."""

from __future__ import annotations

import frappe

ROLES = ("SIRAJ Viewer", "SIRAJ Researcher", "SIRAJ Reviewer", "SIRAJ Administrator")


def ensure_default_workflow_state():
	"""Provide the Link target used by SIRAJ DocTypes' default state.

	       Preserve an existing site's Draft state and its settings. This creates only the
	       Link target
	it does not configure or activate a review workflow.
	"""
	if not frappe.db.exists("Workflow State", "Draft"):
		frappe.get_doc(
			{
				"doctype": "Workflow State",
				"workflow_state_name": "Draft",
			}
		).insert(ignore_permissions=True)


def sync_insight_widgets():
	"""Import the dashboard widgets shipped with the app.

	That is the Number Cards, Dashboard Charts and the public Custom HTML
	Block the workspace embeds. Frappe v16 also consumes the app's
	``importable_doctypes`` hook during module sync; this retained
	``after_migrate`` import adds ``force=1`` so an edited widget file is
	reapplied even when its ``modified`` timestamp was not bumped. It may
	reapply shipped JSON over site customizations; review its actual
	before/after effect on a clone before changing or removing it.
	"""
	import glob
	import os

	from frappe.modules.import_file import import_file_by_path

	base = frappe.get_app_path("siraj_research", "siraj_research")
	imported = 0
	for kind in ("number_card", "dashboard_chart", "custom_html_block"):
		for path in sorted(glob.glob(os.path.join(base, kind, "*", "*.json"))):
			try:
				if import_file_by_path(path, force=1, ignore_version=True):
					imported += 1
			except Exception:
				frappe.logger().warning("widget import failed: %s", path, exc_info=True)
	frappe.db.commit()
	print(f"SIRAJ insight widgets: {imported} imported")
	return imported


def sync_app_navigation():
	"""Force-sync the app Dock, Workspaces and Sidebars on migrate.

	Frappe's ordinary Desk import can skip a changed Dock, Workspace or Sidebar
	when the database row has a newer ``modified`` timestamp than its app JSON.
	A navigation release must therefore force-import the app-rooted Dock and all
	shipped Workspaces and Sidebars. The Dock file lives at the app root rather
	than under the module directory. Site/user Dock arrangements remain separate
	Frappe layers and are not overwritten here.
	"""
	import glob
	import os

	from frappe.modules.import_file import import_file_by_path

	base = frappe.get_app_path("siraj_research", "siraj_research")
	imported = 0
	for kind in ("workspace", "sidebar"):
		for path in sorted(glob.glob(os.path.join(base, kind, "*", "*.json"))):
			if import_file_by_path(path, force=1, ignore_version=True):
				imported += 1

	# Dock is app-rooted (unlike module-rooted Workspace and Sidebar exports).
	app_root = frappe.get_app_path("siraj_research")
	for path in sorted(glob.glob(os.path.join(app_root, "dock", "*", "*.json"))):
		if import_file_by_path(path, force=1, ignore_version=True):
			imported += 1

	frappe.db.commit()
	print(f"SIRAJ app navigation: {imported} Dock/Workspace/Sidebar records imported")
	return imported


def after_install():
	"""Create roles, default workflow state and additive reference data."""
	for role in ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc(
				{
					"doctype": "Role",
					"role_name": role,
					"desk_access": 1,
				}
			).insert(ignore_permissions=True)

	ensure_default_workflow_state()
	# Master data is additive and rerunnable; do not seed synthetic demos.
	from siraj_research.setup.master_data import seed_master_data

	print("SIRAJ reference data:", seed_master_data())


# Admin-hierarchy DocTypes whose name is derived from their ``code`` field.
HIERARCHY_AUTONAME_DOCTYPHS = ("Governorate", "District", "Municipality", "Village", "Community")


def ensure_hierarchy_autoname():
	"""Align the admin-hierarchy DocTypes' ``autoname`` with the on-disk JSON.

	Frappe's DocType sync does **not** update ``autoname`` for DocTypes that
	already exist in the database -- ``autoname`` is only applied at first
	creation. Sites created before the hierarchy JSON shipped
	``autoname: field:code`` therefore keep the default ``field:name``, so
	inserting a hierarchy record that carries ``code`` but no ``name`` throws
	"<Doctype> Name is required" at ``set_new_name`` (the root cause of the
	``test_23`` seeding failure). This idempotent migrate hook sets
	``autoname = field:code`` for the five hierarchy DocTypes so the DB
	matches the JSON. Safe to re-run; no-op once aligned.
	"""
	changed = []
	for dt in HIERARCHY_AUTONAME_DOCTYPHS:
		if not frappe.db.exists("DocType", dt):
			continue
		if (frappe.get_meta(dt).autoname or "") != "field:code":
			frappe.db.set_value("DocType", dt, "autoname", "field:code")
			frappe.clear_cache(doctype=dt)
			changed.append(dt)
	if changed:
		frappe.db.commit()
		print("SIRAJ hierarchy autoname set to field:code:", ", ".join(changed))
	return changed


GROUP_MEMBER_ROLE = "Group Member"
APP_ADMIN_ROLE = "SIRAJ Administrator"
OFFICIAL_ROLE = "SIRAJ Official"
OFFICIAL_ROLE_PROFILE = "SIRAJ Official"
DATA_GROUPS = ("GD", "GC")
SECTION_USERS = {
	"GD": ("GD1", "GD2", "GD3", "GD4", "GD5"),
	"GC": ("GC1", "GC2", "GC3", "GC4", "GC5"),
}


def setup(password: str, commit: bool = True):
	"""Idempotently provision isolated SIRAJ sections and native permissions.

	``commit`` is disabled by the integration tests so setup remains inside
	Frappe's test transaction. Normal ``bench execute`` calls should keep the
	default so all provisioned users are immediately available.

	Run with::

	    bench --site SITE execute siraj_research.setup.install.setup \
	        --kwargs '{"password": "a-strong-password"}'
	"""
	if not password:
		frappe.throw("A non-empty password is required")

	for role in (GROUP_MEMBER_ROLE, APP_ADMIN_ROLE, OFFICIAL_ROLE):
		if not frappe.db.exists("Role", role):
			frappe.get_doc(
				{"doctype": "Role", "role_name": role, "desk_access": 1}
			).insert(ignore_permissions=True)

	# Assign this profile to supervisors who must see both GD and GC. The
	# Official role bypasses row isolation; SIRAJ Administrator supplies all
	# application permissions without granting Frappe System Manager access.
	if frappe.db.exists("Role Profile", OFFICIAL_ROLE_PROFILE):
		profile = frappe.get_doc("Role Profile", OFFICIAL_ROLE_PROFILE)
		profile.set("roles", [])
	else:
		profile = frappe.get_doc(
			{"doctype": "Role Profile", "role_profile": OFFICIAL_ROLE_PROFILE}
		)
	for role in (GROUP_MEMBER_ROLE, APP_ADMIN_ROLE, OFFICIAL_ROLE):
		profile.append("roles", {"role": role})
	if profile.is_new():
		profile.insert(ignore_permissions=True)
	else:
		profile.save(ignore_permissions=True)

	for group in DATA_GROUPS:
		if not frappe.db.exists("Data Group", group):
			frappe.get_doc(
				{"doctype": "Data Group", "group_name": group}
			).insert(ignore_permissions=True)

	for group, names in SECTION_USERS.items():
		for display_name in names:
			email = f"{display_name.lower()}@example.com"
			if not frappe.db.exists("User", email):
				user = frappe.get_doc(
					{
						"doctype": "User",
						"email": email,
						"username": display_name.lower(),
						"first_name": display_name,
						"enabled": 1,
						"user_type": "System User",
						"send_welcome_email": 0,
						"new_password": password,
						"roles": [{"role": GROUP_MEMBER_ROLE}, {"role": APP_ADMIN_ROLE}],
					}
				).insert(ignore_permissions=True)
			else:
				user = frappe.get_doc("User", email)
				user.username = display_name.lower()
				user.enabled = 1
				user.user_type = "System User"
				user.new_password = password
				assigned_roles = {row.role for row in user.roles}
				for role in (GROUP_MEMBER_ROLE, APP_ADMIN_ROLE):
					if role not in assigned_roles:
						user.append("roles", {"role": role})
				user.save(ignore_permissions=True)

			if not frappe.db.exists(
				"User Permission",
				{"user": email, "allow": "Data Group", "for_value": group},
			):
				frappe.get_doc(
					{
						"doctype": "User Permission",
						"user": email,
						"allow": "Data Group",
						"for_value": group,
						"apply_to_all_doctypes": 1,
					}
				).insert(ignore_permissions=True)

	# Sharing can bypass User Permissions; these settings complete the boundary.
	frappe.db.set_single_value("System Settings", "disable_document_sharing", 1)
	frappe.db.set_single_value("System Settings", "apply_strict_user_permissions", 0)
	frappe.clear_cache()
	if commit:
		frappe.db.commit()
	return {"groups": len(DATA_GROUPS), "users": sum(map(len, SECTION_USERS.values()))}


# --- P0b: read-only schema-drift diagnostic -------------------------------
#
# DocTypes whose live schema is compared against the on-disk app JSON. The
# five admin-hierarchy DocTypes (whose autoname is field:code and which
# commonly carry site-added Custom Fields) plus the core entity/record
# DocTypes. Run via:
#
#     bench --site <site> execute siraj_research.setup.install.report_schema_drift
#
DRIFT_DOCTYPHS = (
	"Governorate",
	"District",
	"Municipality",
	"Village",
	"Community",
	"Person",
	"Institution",
	"Place",
	"Siraj Event",
	"Military Unit",
	"Relationship",
)


def _doctype_json(doctype):
	"""Read a DocType's on-disk app JSON. Returns a dict, or None if absent."""
	import json
	import os

	snake = doctype.replace(" ", "_").lower()
	base = frappe.get_app_path("siraj_research", "siraj_research")
	path = os.path.join(base, "doctype", snake, snake + ".json")
	if not os.path.isfile(path):
		return None
	with open(path, encoding="utf-8") as fh:
		return json.load(fh)


def report_schema_drift(doctypes=DRIFT_DOCTYPHS):
	"""Read-only schema-drift diagnostic. Returns a dict of findings; writes nothing.

	For each DocType, compares the live meta + Custom Fields + autoname
	against the on-disk app JSON and reports:

	- ``custom_fields``: Custom Field names not defined in the JSON.
	- ``required_not_in_json``: live fields that are mandatory/reqd but not
	  defined in the JSON (site-added required fields the seed does not know).
	- ``autoname_drift``: live ``autoname`` differs from the JSON's autoname.
	- ``json_autoname`` / ``live_autoname``: the values compared.

	This exists so drift on a site that carries manual customization or stale
	DocType definitions is *visible* rather than papered over by a seeder
	guessing placeholder values. It performs no writes.
	"""
	findings = {}
	for dt in doctypes:
		json_meta = _doctype_json(dt)
		json_fields = {}
		json_autoname = None
		if json_meta:
			json_autoname = json_meta.get("autoname")
			for f in json_meta.get("fields", []):
				json_fields[f.get("fieldname")] = f

		# Live meta (guard: a missing DocType raises in frappe.get_meta).
		live_meta = None
		try:
			live_meta = frappe.get_meta(dt)
		except Exception:
			live_meta = None
		live_autoname = live_meta.autoname if live_meta else None
		live_fields = {}
		if live_meta:
			# Meta exposes fields via the ``.fields`` attribute (a list of
			# dict-style DocField rows), not a ``get_fields()`` method.
			for f in live_meta.fields:
				fname = f.get("fieldname")
				if fname:
					live_fields[fname] = f

		# Custom Fields (site-added rows) not present in the app JSON.
		custom_fields = []
		try:
			cf_rows = frappe.db.get_all(
				"Custom Field",
				{"dt": dt},
				"fieldname, fieldtype, label, mandatory, reqd",
			)
		except Exception:
			cf_rows = []
		for row in cf_rows:
			fname = row.get("fieldname")
			if fname and fname not in json_fields:
				custom_fields.append(fname)

		# Required (mandatory/reqd) live fields not defined in the app JSON.
		# ``meta.fields`` rows are dict-style, so read via ``.get``.
		required_not_in_json = []
		for fname, f in live_fields.items():
			if (f.get("mandatory") or f.get("reqd")) and fname not in json_fields:
				required_not_in_json.append(fname)

		autoname_drift = bool(json_autoname) and (live_autoname or "") != (json_autoname or "")
		findings[dt] = {
			"custom_fields": sorted(custom_fields),
			"required_not_in_json": sorted(required_not_in_json),
			"autoname_drift": autoname_drift,
			"json_autoname": json_autoname,
			"live_autoname": live_autoname,
			"json_field_count": len(json_fields),
			"live_field_count": len(live_fields),
		}

	# Human-readable bench output (stdout only; no DB writes).
	for dt, info in findings.items():
		flags = []
		if info["custom_fields"]:
			flags.append("custom_fields=" + ",".join(info["custom_fields"]))
		if info["required_not_in_json"]:
			flags.append("required_not_in_json=" + ",".join(info["required_not_in_json"]))
		if info["autoname_drift"]:
			flags.append(
				f"autoname_drift (json={info['json_autoname']!r} live={info['live_autoname']!r})"
			)
		status = "DRIFT: " + "; ".join(flags) if flags else "OK"
		print(f"[siraj schema-drift] {dt}: {status}")
	return findings
