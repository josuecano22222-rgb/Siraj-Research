# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Shared fixture builder for adversarial API & Data Group isolation bench tests.

Provisions isolated users (`GD`, `GC`, unassigned, `SIRAJ Viewer`, `SIRAJ Researcher`,
and `SIRAJ Official`) plus realistic `GC` and `GD` records across core and military
DocTypes, including predictable naming-series IDs (`PER-0001`, `EVT-0001`, `PLC-0001`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import frappe

from siraj_research.api import geo_resolve
from siraj_research.setup.install import ROLES, setup

UNASSIGNED_USER = "unassigned-siraj@example.com"
VIEWER_GD_USER = "viewer-gd@example.com"
RESEARCHER_GD_USER = "researcher-gd@example.com"
REVIEWER_GD_USER = "reviewer-gd@example.com"
ROLE_ONLY_VIEWER_GD_USER = "role-only-viewer-gd@example.com"
ROLE_ONLY_RESEARCHER_GD_USER = "role-only-researcher-gd@example.com"
OFFICIAL_USER = "official-siraj@example.com"
NO_SIRAJ_USER = "desk-only-no-siraj@example.com"
GD_ADMIN_USER = "gd1@example.com"
GC_ADMIN_USER = "gc1@example.com"

ISOLATION_TEST_USERS: tuple[str, ...] = (
	UNASSIGNED_USER,
	VIEWER_GD_USER,
	RESEARCHER_GD_USER,
	REVIEWER_GD_USER,
	ROLE_ONLY_VIEWER_GD_USER,
	ROLE_ONLY_RESEARCHER_GD_USER,
	OFFICIAL_USER,
	NO_SIRAJ_USER,
)

# Signature filters identifying isolation-fixture operational rows across runs
# (both newly created rows in the current run and any stale rows committed by
# earlier runs when offline_bootstrap.prepare_offline_site committed mid-suite).
FIXTURE_ROW_SIGNATURES: tuple[tuple[str, dict], ...] = (
	("Command Appointment", {"role": "Commanding Officer", "assigned_date": "2026-01-01"}),
	("Operational Deployment", {"deployment_name": ["in", ["GC Forward Screen", "GD Active Reassignable Probe"]]}),
	("Relationship", {"description": ["in", ["GC covert command link", "GD public liaison link"]]}),
	(
		"Siraj Event",
		{
			"or_filters": [
				[
					"name",
					"in",
					[
						"GC Classified Briefing",
						"GD Public Convoy",
						"GC Classified Operation",
						"GD Public Ceremony",
					],
				],
				[
					"title_en",
					"in",
					[
						"GC Classified Briefing",
						"GD Public Convoy",
						"GC Classified Operation",
						"GD Public Ceremony",
					],
				],
				[
					"display_name",
					"in",
					[
						"GC Classified Briefing",
						"GD Public Convoy",
						"GC Classified Operation",
						"GD Public Ceremony",
					],
				],
			]
		},
	),
	("Shared Record", {"title": ["in", ["GC Secret Memo", "GD Shared Brief", "GD Researcher Note"]]}),
	(
		"Military Unit",
		{
			"unit_name": [
				"in",
				[
					"GC 991st Recon Battalion",
					"GC 99th Special Brigade",
					"GD 10th Coastal Brigade",
					"GD 11th Reserve Battalion",
					"GD 12th Coastal Battalion",
				],
			]
		},
	),
	("Institution", {"name_en": ["in", ["GC Shadow Directorate", "GD Civic Bureau"]]}),
	("Person", {"name_en": ["in", ["GC Classified Commander", "GD Field Commander"]]}),
	("Place", {"name_en": ["in", ["GC Secret Citadel", "GD Harbor Base", "Orphan Legacy Place"]]}),
	("Source", {"title": ["in", ["GC Eyes-Only Dossier", "GD Public Archive Bulletin"]]}),
	("Boundary Dataset", {"code": "ISO-TEST-BND"}),
)

# Deletion order (children / dependents before parents; Battalion before Brigade).
_TEARDOWN_SEQUENCE: tuple[str, ...] = (
	"Command Appointment",
	"Operational Deployment",
	"Relationship",
	"Siraj Event",
	"Shared Record",
	"Military Unit",
	"Institution",
	"Person",
	"Place",
	"Source",
	"Boundary Dataset",
)

# Canonical registry of every @frappe.whitelist endpoint in siraj_research/.
# Verified against AST discovery by tests/test_whitelist_coverage.py.
ALL_WHITELISTED_ENDPOINTS: tuple[tuple[str, str], ...] = (
	("siraj_research.api.audit", "document_history"),
	("siraj_research.api.boundary_import", "dependencies"),
	("siraj_research.api.charts", "get_chart"),
	("siraj_research.api.listview", "get_group_by_count"),
	("siraj_research.api.onboarding", "get_onboarding"),
	("siraj_research.api.onboarding", "skip_all"),
	("siraj_research.api.civil_catalogue", "coverage"),
	("siraj_research.api.civil_catalogue", "levels"),
	("siraj_research.api.civil_catalogue", "preview"),
	("siraj_research.api.civil_catalogue", "run"),
	("siraj_research.api.boundary_import", "upload_file"),
	("siraj_research.api.boundary_import", "start_import"),
	("siraj_research.api.boundary_import", "status"),
	("siraj_research.api.diagnostics", "build_info"),
	# Read-only panel data. Left on the default GET+POST contract on purpose: the
	# form calls it with frappe.call, which sends POST.
	("siraj_research.api.entity_relationships", "get_entity_relationships"),
	("siraj_research.api.diagnostics", "asset_hashes"),
	("siraj_research.api.entity_profile", "get_entity_profile"),
	("siraj_research.api.geo_package", "current"),
	("siraj_research.api.geo_extent", "admin_extent"),
	("siraj_research.api.geo_extent", "admin_outline"),
	("siraj_research.api.geo_resolve", "sweep_points"),
	("siraj_research.api.geo_resolve", "resolve_point"),
	("siraj_research.api.geo_resolve", "resolve_area"),
	("siraj_research.api.geo_resolve", "resolve_batch"),
	("siraj_research.api.geo_resolve", "invalidate_cache"),
	("siraj_research.api.location_cascade", "resolve_location_chain"),
	("siraj_research.api.map_relations", "get_entity_network"),
	("siraj_research.api.tags", "get_tagged_docs"),
	("siraj_research.api.map_search", "search"),
	("siraj_research.api.map_search", "search_bbox"),
	("siraj_research.api.map_search", "region_children"),
	("siraj_research.api.natural_earth_vector", "catalog"),
	("siraj_research.api.natural_earth_vector", "country_choropleth"),
	("siraj_research.api.natural_earth_vector", "country_profile"),
	("siraj_research.api.natural_earth_vector", "manifest"),
	("siraj_research.api.natural_earth_vector", "index"),
	("siraj_research.api.natural_earth_vector", "layer"),
	("siraj_research.api.natural_earth_vector", "status"),
	("siraj_research.api.natural_earth_vector", "provision"),
	("siraj_research.api.relationship_profile", "get_relationship_profile"),
	("siraj_research.geo_cascade", "cascade"),
	("siraj_research.geo_cascade", "cascade_endpoint"),
	("siraj_research.geo_hierarchy", "resolve_and_link_point"),
	("siraj_research.geo_hierarchy_ui", "hierarchy_for_point"),
	("siraj_research.geo_quality", "quality_report"),
	("siraj_research.local_map", "labels"),
	("siraj_research.local_maps", "available_packs"),
	("siraj_research.local_maps", "tile"),
	("siraj_research.offline_bootstrap", "request_stop"),
	("siraj_research.offline_bootstrap", "clear_stop"),
	("siraj_research.offline_bootstrap", "run_online_setup"),
	("siraj_research.offline_resources", "overview"),
	("siraj_research.offline_resources", "check_connection"),
	("siraj_research.siraj_research.doctype.military_unit.military_unit", "MilitaryUnit.get_descendants"),
	("siraj_research.siraj_research.doctype.person.person", "Person.decompose_name_components"),
	("siraj_research.siraj_research.doctype.natural_earth_vector_pack.natural_earth_vector_pack", "get_catalog_layers"),
	("siraj_research.siraj_research.doctype.natural_earth_vector_pack.natural_earth_vector_pack", "refresh_status"),
	("siraj_research.siraj_research.doctype.natural_earth_vector_pack.natural_earth_vector_pack", "get_provision_status"),
	("siraj_research.siraj_research.doctype.natural_earth_vector_pack.natural_earth_vector_pack", "run_provision"),
	("siraj_research.tile_cache", "active_layer"),
	("siraj_research.tile_cache", "provider"),
	("siraj_research.tile_cache", "cache_stats"),
	("siraj_research.tile_cache", "cache_purge"),
	("siraj_research.tile_cache", "tile"),
	("siraj_research.treeview", "get_children"),
	("siraj_research.visualization", "geographic_data"),
	("siraj_research.visualization", "relationship_data"),
	("siraj_research.visualization", "record_detail"),
	("siraj_research.visualization", "structure_data"),
)

# HTTP-method contract for every registered endpoint. Read-only legacy clients
# may use GET or POST; state-changing handlers are POST-only; existing cacheable
# routes remain GET-only.
GET_ONLY_WHITELISTED_ENDPOINTS: tuple[tuple[str, str], ...] = (
	("siraj_research.api.civil_catalogue", "coverage"),
	("siraj_research.api.civil_catalogue", "levels"),
	("siraj_research.api.geo_package", "current"),
	("siraj_research.api.natural_earth_vector", "catalog"),
	("siraj_research.api.natural_earth_vector", "manifest"),
	("siraj_research.api.natural_earth_vector", "index"),
	("siraj_research.api.natural_earth_vector", "layer"),
	("siraj_research.api.natural_earth_vector", "status"),
	("siraj_research.api.natural_earth_vector", "country_profile"),
	("siraj_research.api.natural_earth_vector", "country_choropleth"),
	("siraj_research.local_map", "labels"),
	("siraj_research.local_maps", "available_packs"),
	("siraj_research.local_maps", "tile"),
	("siraj_research.offline_resources", "overview"),
	("siraj_research.tile_cache", "active_layer"),
	("siraj_research.tile_cache", "provider"),
	("siraj_research.tile_cache", "cache_stats"),
	("siraj_research.tile_cache", "tile"),
)

POST_ONLY_WHITELISTED_ENDPOINTS: tuple[tuple[str, str], ...] = (
	("siraj_research.api.boundary_import", "upload_file"),
	("siraj_research.api.onboarding", "skip_all"),
	("siraj_research.api.civil_catalogue", "preview"),
	("siraj_research.api.civil_catalogue", "run"),
	("siraj_research.api.boundary_import", "start_import"),
	("siraj_research.api.geo_resolve", "invalidate_cache"),
	("siraj_research.api.natural_earth_vector", "provision"),
	("siraj_research.geo_hierarchy", "resolve_and_link_point"),
	("siraj_research.geo_hierarchy_ui", "hierarchy_for_point"),
	("siraj_research.offline_bootstrap", "request_stop"),
	("siraj_research.offline_bootstrap", "clear_stop"),
	("siraj_research.offline_bootstrap", "run_online_setup"),
	("siraj_research.offline_resources", "check_connection"),
	(
		"siraj_research.siraj_research.doctype.natural_earth_vector_pack.natural_earth_vector_pack",
		"refresh_status",
	),
	(
		"siraj_research.siraj_research.doctype.natural_earth_vector_pack.natural_earth_vector_pack",
		"run_provision",
	),
	(
		"siraj_research.siraj_research.doctype.person.person",
		"Person.decompose_name_components",
	),
	("siraj_research.tile_cache", "cache_purge"),
)

SAMPLE_POLYGON_GEOJSON = json.dumps(
	{
		"type": "Polygon",
		"coordinates": [
			[
				[34.44, 31.50],
				[34.48, 31.50],
				[34.48, 31.54],
				[34.44, 31.54],
				[34.44, 31.50],
			]
		],
	}
)


def _ensure_role(role_name: str) -> None:
	if not frappe.db.exists("Role", role_name):
		frappe.get_doc({"doctype": "Role", "role_name": role_name, "desk_access": 1}).insert(
			ignore_permissions=True
		)


def _ensure_user(email: str, first_name: str, roles: tuple[str, ...], data_group: str | None = None) -> str:
	for role in roles:
		_ensure_role(role)
	if frappe.db.exists("User", email):
		frappe.delete_doc("User", email, force=True, ignore_permissions=True)
	for up_name in frappe.get_all("User Permission", filters={"user": email}, pluck="name"):
		frappe.delete_doc("User Permission", up_name, force=True, ignore_permissions=True)

	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": first_name,
			"enabled": 1,
			"user_type": "System User",
			"send_welcome_email": 0,
			"roles": [{"role": role} for role in roles],
		}
	).insert(ignore_permissions=True)

	if data_group:
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user.name,
				"allow": "Data Group",
				"for_value": data_group,
				"apply_to_all_doctypes": 1,
			}
		).insert(ignore_permissions=True)
	return user.name


def _ensure_vocab(doctype: str, code: str, extra: dict | None = None) -> str:
	label_en = f"Test {code}"
	if frappe.db.exists(doctype, label_en):
		return label_en
	if frappe.db.exists(doctype, code):
		return code
	payload = {
		"doctype": doctype,
		"code": code,
		"label_en": label_en,
		"label_ar": f"اختبار {code}",
	}
	if extra:
		payload.update(extra)
	doc = frappe.get_doc(payload).insert(ignore_permissions=True)
	return doc.name


def _ensure_unit_classification(classification_name: str = "ISO Infantry") -> str:
	if frappe.db.exists("Unit Classification", classification_name):
		return classification_name
	doc = frappe.get_doc(
		{
			"doctype": "Unit Classification",
			"classification_name": classification_name,
			"category": "Combat",
		}
	).insert(ignore_permissions=True)
	return doc.name


def _insert_predictable_or_regular(payload: dict, predictable_name: str | None = None):
	# Normal naming_series insert on a fresh scratch site naturally assigns
	# PLC-0001 / PER-0001 / EVT-0001 while advancing tabSeries cleanly (whereas
	# set_name= skips tabSeries and causes the next insert to collide).
	del predictable_name
	return frappe.get_doc(payload).insert(ignore_permissions=True)


def find_isolation_fixture_rows() -> dict[str, list[str]]:
	"""Return any isolation-fixture rows currently present in the database."""
	found: dict[str, list[str]] = {}
	for doctype, filters in FIXTURE_ROW_SIGNATURES:
		if not frappe.db.exists("DocType", doctype):
			continue
		if "or_filters" in filters:
			names = sorted(
				frappe.get_all(
					doctype,
					or_filters=filters["or_filters"],
					pluck="name",
					limit_page_length=0,
				)
			)
		else:
			names = sorted(frappe.get_all(doctype, filters=filters, pluck="name", limit_page_length=0))
		if names:
			found[doctype] = names
	return found


def teardown_isolation_world(
	world: dict | None = None,
	upload_paths: list[str] | None = None,
	*,
	commit: bool = False,
) -> dict[str, list[str]]:
	"""Delete every fixture row and test user created by build_isolation_world (or earlier runs).

	Safe to register via ``cls.addClassCleanup(...)`` BEFORE ``build_isolation_world()``
	so even a partial failure mid-``setUpClass`` or an inner ``frappe.db.commit()``
	inside ``prepare_offline_site`` leaves zero stale rows on the site.
	"""
	frappe.set_user("Administrator")
	cleanup_isolation_caches(upload_paths)

	by_doctype: dict[str, set[str]] = {dt: set() for dt in _TEARDOWN_SEQUENCE}
	for doctype, names in find_isolation_fixture_rows().items():
		by_doctype.setdefault(doctype, set()).update(names)

	if isinstance(world, dict):
		key_to_doctype = {
			"appointment": "Command Appointment",
			"deployment": "Operational Deployment",
			"rel": "Relationship",
			"siraj_event": "Siraj Event",
			"shared": "Shared Record",
			"child_unit": "Military Unit",
			"unit": "Military Unit",
			"inst": "Institution",
			"person": "Person",
			"place": "Place",
			"source": "Source",
		}
		for side in ("gc", "gd"):
			group_map = world.get(side) or {}
			for key, dt in key_to_doctype.items():
				val = group_map.get(key)
				if val:
					by_doctype.setdefault(dt, set()).add(val)

		# Also catch any Command Appointment / Operational Deployment / Relationship rows pointing to fixture records.
		unit_names = sorted(by_doctype.get("Military Unit") or ())
		if unit_names:
			by_doctype["Command Appointment"].update(
				frappe.get_all("Command Appointment", filters={"unit": ["in", unit_names]}, pluck="name", limit_page_length=0)
			)
			by_doctype["Operational Deployment"].update(
				frappe.get_all("Operational Deployment", filters={"unit": ["in", unit_names]}, pluck="name", limit_page_length=0)
			)
		person_names = sorted(by_doctype.get("Person") or ())
		if person_names:
			by_doctype["Relationship"].update(
				frappe.get_all("Relationship", filters={"subject": ["in", person_names]}, pluck="name", limit_page_length=0)
			)
			by_doctype["Relationship"].update(
				frappe.get_all("Relationship", filters={"object": ["in", person_names]}, pluck="name", limit_page_length=0)
			)

	removed: dict[str, list[str]] = {}
	for doctype in _TEARDOWN_SEQUENCE:
		names = sorted(by_doctype.get(doctype) or ())
		if not names or not frappe.db.exists("DocType", doctype):
			continue
		if doctype == "Military Unit":
			# Delete child units (those with parent_unit set) before parent brigades,
			# and clear current_deployment pointers first so MilitaryUnit.on_trash never blocks.
			for n in names:
				if frappe.db.exists("Military Unit", n):
					frappe.db.set_value("Military Unit", n, "current_deployment", None, update_modified=False)
			names.sort(
				key=lambda n: 0 if frappe.db.get_value("Military Unit", n, "parent_unit") else 1
			)
		for name in names:
			if frappe.db.exists(doctype, name):
				frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
				removed.setdefault(doctype, []).append(name)

	# Clean temporary probe lookups / users created by tests.
	if frappe.db.exists("Person Category", "ISO-PROBE-CATEGORY"):
		frappe.delete_doc("Person Category", "ISO-PROBE-CATEGORY", force=True, ignore_permissions=True)
	for email in ISOLATION_TEST_USERS:
		for up_name in frappe.get_all("User Permission", filters={"user": email}, pluck="name", limit_page_length=0):
			frappe.delete_doc("User Permission", up_name, force=True, ignore_permissions=True)
		if frappe.db.exists("User", email):
			frappe.delete_doc("User", email, force=True, ignore_permissions=True)

	frappe.clear_cache()
	if commit:
		frappe.db.commit()
	return removed


def build_isolation_world(state: dict | None = None) -> dict:
	"""Create users + GC/GD records cleanly, sweeping any stale fixture rows first."""
	frappe.set_user("Administrator")
	preexisting_stale = teardown_isolation_world(commit=False)
	for role in ROLES:
		_ensure_role(role)
	if not frappe.db.exists("Workflow State", "Draft"):
		frappe.get_doc({"doctype": "Workflow State", "workflow_state_name": "Draft"}).insert(
			ignore_permissions=True
		)
	setup("Isolation-Suite-Password-2026!", commit=False)

	_ensure_user(UNASSIGNED_USER, "Unassigned Researcher", ("Group Member", "SIRAJ Researcher"), data_group=None)
	_ensure_user(VIEWER_GD_USER, "Viewer GD", ("Group Member", "SIRAJ Viewer"), data_group="GD")
	_ensure_user(RESEARCHER_GD_USER, "Researcher GD", ("Group Member", "SIRAJ Researcher"), data_group="GD")
	_ensure_user(REVIEWER_GD_USER, "Reviewer GD", ("Group Member", "SIRAJ Reviewer"), data_group="GD")
	_ensure_user(ROLE_ONLY_VIEWER_GD_USER, "Role Only Viewer GD", ("SIRAJ Viewer",), data_group="GD")
	_ensure_user(ROLE_ONLY_RESEARCHER_GD_USER, "Role Only Researcher GD", ("SIRAJ Researcher",), data_group="GD")
	_ensure_user(
		OFFICIAL_USER,
		"Official Supervisor",
		("Group Member", "SIRAJ Administrator", "SIRAJ Official"),
		data_group=None,
	)
	_ensure_user(NO_SIRAJ_USER, "Plain Desk User", (), data_group=None)

	place_type = _ensure_vocab("Place Type", "ISO_CITY")
	inst_type = _ensure_vocab("Institution Type", "ISO_ORG")
	event_type = _ensure_vocab("Event Type", "ISO_INCIDENT")
	source_type = _ensure_vocab("Source Type", "ISO_REPORT")
	rel_type = _ensure_vocab("Relationship Type", "ISO_AFFILIATED", {"is_symmetric": 1})
	# Test-only policy: every endpoint pair, so the isolation graph can link any
	# record kinds. Reset on every run so a leftover site cannot keep stale rows.
	from siraj_research.relationship_pairs import ENDPOINT_DOCTYPES

	_rt_doc = frappe.get_doc("Relationship Type", rel_type)
	_rt_doc.set("allowed_pairs", [])
	for _s in ENDPOINT_DOCTYPES:
		for _o in ENDPOINT_DOCTYPES:
			_rt_doc.append("allowed_pairs", {"subject_doctype": _s, "object_doctype": _o})
	_rt_doc.save(ignore_permissions=True)
	unit_class = _ensure_unit_classification()
	dep_type = "Operational"

	if not frappe.db.exists("Boundary Dataset", "ISO-TEST-BND"):
		frappe.get_doc(
			{
				"doctype": "Boundary Dataset",
				"code": "ISO-TEST-BND",
				"label_en": "Isolation Boundary Pack",
				"source": "custom",
				"license_id": "CC-BY-4.0",
				"level": 1,
			}
		).insert(ignore_permissions=True)

	geo_settings = frappe.get_single("Geo Settings")
	geo_settings.allow_tile_fetch = 0
	geo_settings.online_geocoder_enabled = 0
	geo_settings.save(ignore_permissions=True)

	gc_place = _insert_predictable_or_regular(
		{
			"doctype": "Place",
			"name_ar": "موقع سري جيم",
			"name_en": "GC Secret Citadel",
			"place_type": place_type,
			"is_group": 1,
			"latitude": 31.5123,
			"longitude": 34.4567,
			"geocoding_method": "manual",
			"data_group": "GC",
		},
		predictable_name="PLC-0001",
	)
	gd_place = frappe.get_doc(
		{
			"doctype": "Place",
			"name_ar": "موقع دال العام",
			"name_en": "GD Harbor Base",
			"place_type": place_type,
			"is_group": 1,
			"latitude": 31.5223,
			"longitude": 34.4667,
			"geocoding_method": "manual",
			"data_group": "GD",
		}
	).insert(ignore_permissions=True)

	gc_person = _insert_predictable_or_regular(
		{
			"doctype": "Person",
			"name_ar": "شخصية سرية جيم",
			"name_en": "GC Classified Commander",
			"category": "Military",
			"birthplace": gc_place.name,
			"researcher_notes": "GC-ONLY-SENSITIVE-NOTE",
			"latitude": 31.5130,
			"longitude": 34.4570,
			"geocoding_method": "manual",
			"data_group": "GC",
		},
		predictable_name="PER-0001",
	)
	gc_person_edit = frappe.get_doc("Person", gc_person.name)
	gc_person_edit.name_variants = "GC-AUDIT-SECRET-VARIANT"
	gc_person_edit.save(ignore_permissions=True, ignore_version=False)

	gd_person = frappe.get_doc(
		{
			"doctype": "Person",
			"name_ar": "شخصية دال",
			"name_en": "GD Field Commander",
			"category": "Military",
			"birthplace": gd_place.name,
			"researcher_notes": "GD-INTERNAL-SENSITIVE-NOTE",
			"siblings": [
				{
					"sibling_name": "GD Sibling Alpha",
					"personal_id_number": "GD-SIBLING-PERMLEVEL1-ID",
				}
			],
			"latitude": 31.5230,
			"longitude": 34.4670,
			"geocoding_method": "manual",
			"data_group": "GD",
		}
	).insert(ignore_permissions=True)

	gc_inst = frappe.get_doc(
		{
			"doctype": "Institution",
			"name_ar": "مؤسسة جيم السرية",
			"name_en": "GC Shadow Directorate",
			"institution_type": inst_type,
			"place": gc_place.name,
			"data_group": "GC",
		}
	).insert(ignore_permissions=True)
	gd_inst = frappe.get_doc(
		{
			"doctype": "Institution",
			"name_ar": "مؤسسة دال",
			"name_en": "GD Civic Bureau",
			"institution_type": inst_type,
			"place": gd_place.name,
			"data_group": "GD",
		}
	).insert(ignore_permissions=True)

	gc_source = frappe.get_doc(
		{
			"doctype": "Source",
			"title": "GC Eyes-Only Dossier",
			"source_type": source_type,
			"data_group": "GC",
		}
	).insert(ignore_permissions=True)
	gd_source = frappe.get_doc(
		{
			"doctype": "Source",
			"title": "GD Public Archive Bulletin",
			"source_type": source_type,
			"data_group": "GD",
		}
	).insert(ignore_permissions=True)

	gc_unit = frappe.get_doc(
		{
			"doctype": "Military Unit",
			"unit_name": "GC 99th Special Brigade",
			"echelon": "Brigade",
			"is_group": 1,
			"classification": unit_class,
			"commander": gc_person.name,
			"linked_place": gc_place.name,
			"latitude": 31.5140,
			"longitude": 34.4580,
			"geocoding_method": "manual",
			"data_group": "GC",
		}
	).insert(ignore_permissions=True)
	gc_child_unit = frappe.get_doc(
		{
			"doctype": "Military Unit",
			"unit_name": "GC 991st Recon Battalion",
			"echelon": "Battalion",
			"parent_unit": gc_unit.name,
			"classification": unit_class,
			"data_group": "GC",
		}
	).insert(ignore_permissions=True)
	gd_unit = frappe.get_doc(
		{
			"doctype": "Military Unit",
			"unit_name": "GD 10th Coastal Brigade",
			"echelon": "Brigade",
			"is_group": 1,
			"classification": unit_class,
			"commander": gd_person.name,
			"linked_place": gd_place.name,
			"latitude": 31.5240,
			"longitude": 34.4680,
			"geocoding_method": "manual",
			"data_group": "GD",
		}
	).insert(ignore_permissions=True)

	gc_deployment = frappe.get_doc(
		{
			"doctype": "Operational Deployment",
			"deployment_name": "GC Forward Screen",
			"unit": gc_unit.name,
			"deployment_type": dep_type,
			"status": "Active",
			"is_current": 1,
			"start_date": "2026-01-10",
			"data_group": "GC",
		}
	).insert(ignore_permissions=True)
	gc_appointment = frappe.get_doc(
		{
			"doctype": "Command Appointment",
			"unit": gc_unit.name,
			"commander": gc_person.name,
			"role": "Commanding Officer",
			"assigned_date": "2026-01-01",
			"is_current": 1,
			"data_group": "GC",
		}
	).insert(ignore_permissions=True)

	gc_siraj_event = _insert_predictable_or_regular(
		{
			"doctype": "Siraj Event",
			"title_ar": "حدث سري جيم",
			"title_en": "GC Classified Briefing",
			"event_type": event_type,
			"place": gc_place.name,
			"latitude": 31.5150,
			"longitude": 34.4590,
			"geocoding_method": "manual",
			"workflow_state": "Draft",
			"data_group": "GC",
		},
		predictable_name="EVT-0001",
	)
	gd_siraj_event = frappe.get_doc(
		{
			"doctype": "Siraj Event",
			"title_ar": "قافلة عامة دال",
			"title_en": "GD Public Convoy",
			"event_type": event_type,
			"place": gd_place.name,
			"researcher_notes": "GD-EVT-REVIEWER-ONLY-NOTE",
			"workflow_state": "Draft",
			"data_group": "GD",
		}
	).insert(ignore_permissions=True)

	gc_rel = frappe.get_doc(
		{
			"doctype": "Relationship",
			"relationship_type": rel_type,
			"subject_type": "Person",
			"subject": gc_person.name,
			"object_type": "Institution",
			"object": gc_inst.name,
			"primary_source": gc_source.name,
			"description": "GC covert command link",
			"data_group": "GC",
		}
	).insert(ignore_permissions=True)
	gd_rel = frappe.get_doc(
		{
			"doctype": "Relationship",
			"relationship_type": rel_type,
			"subject_type": "Person",
			"subject": gd_person.name,
			"object_type": "Institution",
			"object": gd_inst.name,
			"description": "GD public liaison link",
			"researcher_notes": "GD-REL-REVIEWER-ONLY-NOTE",
			"data_group": "GD",
		}
	).insert(ignore_permissions=True)

	gc_shared = frappe.get_doc(
		{"doctype": "Shared Record", "title": "GC Secret Memo", "details": "GC eyes only", "data_group": "GC"}
	).insert(ignore_permissions=True)
	gd_shared = frappe.get_doc(
		{"doctype": "Shared Record", "title": "GD Shared Brief", "details": "GD team brief", "data_group": "GD"}
	).insert(ignore_permissions=True)

	frappe.clear_cache()
	result = {
		"preexisting_stale": preexisting_stale,
		"vocab": {
			"place_type": place_type,
			"inst_type": inst_type,
			"event_type": event_type,
			"source_type": source_type,
			"rel_type": rel_type,
			"unit_class": unit_class,
			"dep_type": dep_type,
		},
		"gc": {
			"place": gc_place.name,
			"person": gc_person.name,
			"inst": gc_inst.name,
			"source": gc_source.name,
			"unit": gc_unit.name,
			"child_unit": gc_child_unit.name,
			"deployment": gc_deployment.name,
			"appointment": gc_appointment.name,
			"siraj_event": gc_siraj_event.name,
			"rel": gc_rel.name,
			"shared": gc_shared.name,
		},
		"gd": {
			"place": gd_place.name,
			"person": gd_person.name,
			"inst": gd_inst.name,
			"source": gd_source.name,
			"unit": gd_unit.name,
			"siraj_event": gd_siraj_event.name,
			"rel": gd_rel.name,
			"shared": gd_shared.name,
		},
	}
	if isinstance(state, dict):
		state.update(result)
	return result


def cleanup_isolation_caches(upload_paths: list[str] | None = None) -> None:
	"""Reset in-memory caches and remove any temporary files written by tests."""
	frappe.set_user("Administrator")
	geo_resolve._CACHE.clear()
	geo_resolve._COORD_CACHE.clear()
	for raw_path in upload_paths or []:
		try:
			if raw_path and os.path.isfile(raw_path):
				Path(raw_path).unlink(missing_ok=True)
		except OSError:
			pass
	frappe.clear_cache()
