"""Install source reference values without overwriting site-managed records.

This module is intentionally not a whitelisted API. It runs after installation
or explicitly through ``bench execute``. All writes use Frappe documents.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path

import frappe

from siraj_research.countries import country_by_code, stored_code

DATA = Path(__file__).parent / "reference_data"
DOMAIN_TYPES = {
	"authentication_level": "Authentication Level",
	"documentation_level": "Documentation Level",
	"person_status": "Person Status",
	"person_classification": "Person Classification",
	"place_type": "Place Type",
	"institution_type": "Institution Type",
	"institution_subcategory": "Institution Subcategory",
	"relationship_type": "Relationship Type",
	"source_type": "Source Type",
	"source_reliability": "Source Reliability",
	"event_type": "Event Type",
	"governance_system": "Governance System",
	"person_category": "Person Category",
	"military_service_status": "Military Service Status",
	"military_branch": "Military Branch",
	"leadership_quality": "Leadership Quality",
	"leadership_level": "Leadership Level",
}
# Original color tokens translated into valid Frappe Color values.
COLORS = {
	"gray": "#6b7280",
	"slate": "#64748b",
	"amber": "#d97706",
	"orange": "#ea580c",
	"red": "#dc2626",
	"rose": "#e11d48",
	"blue": "#2563eb",
	"indigo": "#4f46e5",
	"violet": "#7c3aed",
	"green": "#16a34a",
	"teal": "#0d9488",
}
STATES = ("Draft", "In Review", "Verified", "Published", "Needs Update", "Disputed", "Archived", "Rejected")


def _load(filename):
	return json.loads((DATA / filename).read_text(encoding="utf-8"))


class SeedReport:
	def __init__(self):
		self.created = Counter()
		self.existing = Counter()
		self.skipped = Counter()
		self.examples = []

	def skip(self, doctype, code, reason):
		self.skipped[doctype] += 1
		if len(self.examples) < 25:
			self.examples.append({"doctype": doctype, "code": code, "reason": reason})

	def result(self):
		return {
			"created": dict(self.created),
			"existing": dict(self.existing),
			"skipped": dict(self.skipped),
			"skip_examples": self.examples,
		}


def _insert(doctype, values, report, flags=None):
	doc = frappe.get_doc({"doctype": doctype, **values})
	for key, value in (flags or {}).items():
		doc.flags[key] = value
	doc.insert(ignore_permissions=True)
	report.created[doctype] += 1
	return doc


def _seed_lookups(data, report):
	for domain, doctype in DOMAIN_TYPES.items():
		resolved, created = {}, {}
		for code, label_en, label_ar, order, meta, color in data["domains"][domain]:
			name = frappe.db.exists(doctype, {"code": code})
			if name:
				resolved[code] = name
				report.existing[doctype] += 1
				continue
			# Name is derived from label_en. Do not overwrite or associate an
			# existing record that has a different code with this source value.
			if frappe.db.exists(doctype, label_en):
				report.skip(doctype, code, "name already belongs to a different code")
				continue
			values = {
				"code": code,
				"label_en": label_en,
				"label_ar": label_ar,
				"sort_order": order,
				"disabled": 0,
				"is_system": int(domain not in ("leadership_quality", "leadership_level")),
			}
			if color in COLORS:
				values["color"] = COLORS[color]
			if domain == "relationship_type":
				values["is_symmetric"] = int(bool((meta or {}).get("symmetric")))
			doc = _insert(doctype, values, report)
			resolved[code] = doc.name
			created[code] = (doc, meta or {})
		# A Link cannot be validated until the inverse has been inserted.
		# Only touch rows created in this run, never an existing customised row.
		if domain == "relationship_type":
			for code, (doc, meta) in created.items():
				inverse = meta.get("inverse")
				if inverse and resolved.get(inverse):
					doc.inverse_type = resolved[inverse]
					doc.save(ignore_permissions=True)
				elif inverse:
					report.skip(doctype, code, "inverse type could not be resolved")


def _seed_workflow_states(report):
	for name in STATES:
		if frappe.db.exists("Workflow State", name):
			report.existing["Workflow State"] += 1
		else:
			_insert("Workflow State", {"workflow_state_name": name}, report)


REFERENCE_DATASET = "SIRAJ-REFERENCE"


def _seed_countries(report):
    """Ensure the native Frappe Country list covers our reference codes."""
    for row in _load("countries.json"):
        code = str(row.get("code") or "").upper()
        label = row.get("label_en") or code
        if not code:
            continue
        if country_by_code(code):
            report.existing["Country"] += 1
            continue
        if frappe.db.exists("Country", label):
            # Keep a site-created country that happens to share the label.
            report.skip("Country", code, "label belongs to an existing Country")
            continue
        _insert("Country", {"country_name": label, "code": stored_code(code)}, report)


def _ensure_reference_dataset():
    if not frappe.db.exists("Boundary Dataset", REFERENCE_DATASET):
        doc = frappe.new_doc("Boundary Dataset")
        doc.code = REFERENCE_DATASET
        doc.label_en = "SIRAJ curated administrative reference"
        doc.label_ar = "المرجع الإداري المنسّق في سراج"
        doc.source = "SIRAJ reference_data/*.json"
        doc.license_id = "Other (see notes)"
        # One reference batch spans every level; `level` is mandatory on the
        # dataset DocType, so record it as the country-level anchor (0).
        doc.level = 0
        doc.import_status = "Complete"
        doc.import_progress = 100
        doc.feature_count = sum(len(_load(name)) for name in (
            "governorates.json", "districts.json", "admin_units.json"))
        doc.insert(ignore_permissions=True)
    return REFERENCE_DATASET


def _country_index(report):
	groups = defaultdict(list)
	for row in frappe.get_all("Country", fields=["name", "code"], limit_page_length=0):
		if row.get("code"):
			groups[str(row["code"]).upper()].append(row["name"])
	# An ambiguous ISO code is not resolved by guessing a country.
	return {code: names[0] for code, names in groups.items() if len(names) == 1}


def _existing_geo(doctype, parent_field):
	rows = frappe.get_all(doctype, fields=["name", "code", parent_field], limit_page_length=0)
	result = defaultdict(list)
	for row in rows:
		if row.get("code"):
			result[str(row["code"]).casefold()].append(row)
	return result


def _seed_geo_level(doctype, parent_field, rows, parent_map, report):
	existing = _existing_geo(doctype, parent_field)
	resolved = {}
	for row in rows:
		code, parent_code = row["code"], row["parent"]
		parent = parent_map.get(parent_code)
		if not parent:
			report.skip(doctype, code, "parent is missing or ambiguous: " + parent_code)
			continue
		matches = existing.get(code.casefold(), [])
		if matches:
			if len(matches) != 1 or matches[0].get(parent_field) != parent["name"]:
				report.skip(doctype, code, "existing record has a conflicting parent or code")
				continue
			name = matches[0]["name"]
			report.existing[doctype] += 1
		else:
			# Frappe names these geographic DocTypes by code.
			if frappe.db.exists(doctype, code):
				report.skip(doctype, code, "name already exists with a different code")
				continue
			values = {
				"code": code,
				"label_en": row["label_en"],
				"label_ar": row["label_ar"],
				"sort_order": int(row.get("sort") or 100),
				"disabled": 0,
				"is_system": 0,
				"pcode": code,
				"source_kind": "Imported",
				"source_dataset": REFERENCE_DATASET,
				parent_field: parent["name"],
			}
			if row.get("type"):
				values["admin_level_type"] = row["type"]
			flags = None
			if doctype == "Governorate":
				# Depth is machine-readable; unresolved rows carry no level, only a note.
				values["admin_level"] = row.get("admin_level")
				values["level_note"] = row.get("level_note")
				if row.get("parent_pcode"):
					values["parent_pcode"] = row["parent_pcode"]
				if row.get("admin_level") is None:
					flags = {"allow_unresolved_level": True}
			# Fetch-from fields are normally populated by the form; populate
			# them explicitly for server-side inserts without changing a parent.
			values.update(parent.get("ancestors", {}))
			doc = _insert(doctype, values, report, flags)
			name = doc.name
			existing[code.casefold()].append({"name": name, "code": code, parent_field: parent["name"]})
		resolved[code] = {
			"name": name,
			"ancestors": {**parent.get("ancestors", {}), parent_field: parent["name"]},
		}
	return resolved


def _seed_geography(data, report):
	_seed_countries(report)
	_ensure_reference_dataset()
	country_map = {code: {"name": name, "ancestors": {}} for code, name in _country_index(report).items()}
	# Level 1 before level 2: a level-2 row validates against its level-1 parent.
	governorates = sorted(_load("governorates.json"), key=lambda g: g.get("admin_level") or 0)
	governorates = [{**g, "parent": g["country"]} for g in governorates]
	gov_map = _seed_geo_level("Governorate", "country", governorates, country_map, report)
	districts = [
		{"code": code, "parent": parent, "label_en": en, "label_ar": ar, "sort": order}
		for code, parent, en, ar, order in data["legacy_districts"]
	]
	districts.extend({**d, "parent": d["governorate"]} for d in _load("districts.json"))
	dist_map = _seed_geo_level("District", "governorate", districts, gov_map, report)
	admin = _load("admin_units.json")
	municipalities = [row for row in admin if row["level"] == "municipality"]
	villages = [row for row in admin if row["level"] == "village"]
	communities = [row for row in admin if row["level"] == "community"]
	# A municipality lies in a district or, where a country has none, directly in
	# its governorate.
	in_district = [row for row in municipalities if row["parent"] not in gov_map]
	in_governorate = [row for row in municipalities if row["parent"] in gov_map]
	muni_map = _seed_geo_level("Municipality", "district", in_district, dist_map, report)
	muni_map |= _seed_geo_level("Municipality", "governorate", in_governorate, gov_map, report)
	village_map = _seed_geo_level("Village", "municipality", villages, muni_map, report)
	_seed_geo_level("Community", "village", communities, village_map, report)


# Telecom Provider master vocabulary. The list is intentionally empty: no
# carrier list is guessed or seeded for a region. Values are supplied by the
# operator (via the list view, an import, or the seeder below) so the
# vocabulary matches the deployment's actual region. The seeder mechanism is
# kept so an operator can drop a sourced list here and it will be added
# idempotently on the next master-data run.
TELECOM_PROVIDERS = ()


def _seed_telecom_providers(report):
    """Ensure the operator-supplied telecom providers exist (idempotent).

    With an empty TELECOM_PROVIDERS this is a no-op. Populate the list with
    sourced carrier names to seed them; each entry is
    (code, name, label_ar, sort_order, description_en, description_ar).
    """
    for code, name, label_ar, order, desc_en, desc_ar in TELECOM_PROVIDERS:
        if frappe.db.exists("Telecom Provider", {"code": code}):
            report.existing["Telecom Provider"] += 1
            continue
        if frappe.db.exists("Telecom Provider", name):
            # Keep a site-created provider that happens to share the label.
            report.skip("Telecom Provider", code, "name belongs to an existing provider")
            continue
        _insert("Telecom Provider", {
            "label_en": name,
            "label_ar": label_ar,
            "code": code,
            "description_en": desc_en,
            "description_ar": desc_ar,
            "sort_order": order,
            "disabled": 0,
            "is_system": 1,
        }, report)


def seed_geography():
	"""Add missing countries and their divisions; existing records stay as they are."""
	report = SeedReport()
	_seed_geography(_load("lookups.json"), report)
	return report.result()


def _seed_relationship_policy(report):
	"""Fill the endpoint policy of every Relationship Type that has none (see relationship_pairs)."""
	from siraj_research.relationship_pairs import apply_registry

	result = apply_registry(frappe_module=frappe)
	report.created["Relationship Type (endpoint policy)"] += len(result["filled"])
	for name in result["unregistered"]:
		report.skip("Relationship Type", name, "no allowed-pair registry entry; type refuses links")


def seed_master_data():
	"""Add missing original reference values; return a report for operators.

	No commits, destructive updates, fictional samples, or permission bypassing
	endpoints. Frappe controls the surrounding install/bench transaction.
	"""
	data = _load("lookups.json")
	report = SeedReport()
	_seed_workflow_states(report)
	_seed_lookups(data, report)
	_seed_relationship_policy(report)
	_seed_telecom_providers(report)
	_seed_geography(data, report)
	result = report.result()
	if result["skipped"]:
		print("SIRAJ master data: some entries were skipped; inspect the following report:", result)
	return result
