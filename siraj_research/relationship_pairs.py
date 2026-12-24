# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Authoritative endpoint policy for every Relationship Type.

``setup/reference_data/relationship_pairs.json`` is the reviewed registry: for
each Relationship Type ``code`` it lists the allowed ``(subject, object)``
DocType pairs. Seeding (``setup.master_data``) and the v2_13 patch both call
``apply_registry`` so a fresh install and an upgraded site get the same rows.

Rules enforced by ``validate_registry`` (pure, unit-tested):

- every endpoint is one of the ``Relationship`` subject/object kinds;
- a symmetric type's pairs are closed under swap (§3.2 of the decision doc);
- an inverse type's pairs are the swap of its partner's pairs;
- every code in the registry is a Relationship Type code in ``lookups.json``.

``apply_registry`` only fills types whose allowed-pair table is empty. It never
rewrites a row an administrator has customised.
"""

from __future__ import annotations

import json
from pathlib import Path

REGISTRY_PATH = Path(__file__).resolve().parent / "setup" / "reference_data" / "relationship_pairs.json"
LOOKUPS_PATH = Path(__file__).resolve().parent / "setup" / "reference_data" / "lookups.json"

# Mirrors the subject_type / object_type options of the Relationship DocType.
ENDPOINT_DOCTYPES = (
    "Person",
    "Institution",
    "Place",
    "Siraj Event",
    "Source",
    "Military Unit",
    "Operational Deployment",
    "Training Exercise",
    "Mission",
)


def load_registry(path: Path = REGISTRY_PATH) -> dict[str, list[tuple[str, str]]]:
    data = json.loads(path.read_text(encoding="utf-8"))["pairs"]
    return {code: [tuple(pair) for pair in pairs] for code, pairs in data.items()}


def load_lookup_meta(path: Path = LOOKUPS_PATH) -> dict[str, dict]:
    """Return ``{code: meta}`` for the relationship_type domain in lookups.json."""
    rows = json.loads(path.read_text(encoding="utf-8"))["domains"]["relationship_type"]
    return {row[0]: (row[4] or {}) for row in rows}


def validate_registry(
    registry: dict[str, list[tuple[str, str]]],
    lookup_meta: dict[str, dict],
) -> list[str]:
    """Return a list of problems; an empty list means the registry is valid."""
    problems: list[str] = []
    for code, pairs in registry.items():
        if code not in lookup_meta:
            problems.append(f"{code}: not a relationship_type code in lookups.json")
        if not pairs:
            problems.append(f"{code}: no allowed pairs")
        if len(set(pairs)) != len(pairs):
            problems.append(f"{code}: duplicate pair")
        for subject, obj in pairs:
            for kind in (subject, obj):
                if kind not in ENDPOINT_DOCTYPES:
                    problems.append(f"{code}: {kind!r} is not an endpoint DocType")
    for code in lookup_meta:
        if code not in registry:
            problems.append(f"{code}: missing from the pair registry")
    for code, meta in lookup_meta.items():
        pairs = set(registry.get(code, []))
        if meta.get("symmetric"):
            swapped = {(b, a) for a, b in pairs}
            if swapped != pairs:
                problems.append(f"{code}: symmetric type pairs are not closed under swap")
        inverse = meta.get("inverse")
        if inverse and inverse in registry:
            if {(b, a) for a, b in pairs} != set(registry[inverse]):
                problems.append(f"{code}: pairs are not the swap of inverse {inverse}")
    return problems


def apply_registry(*, dry_run: bool = False, frappe_module=None) -> dict[str, list[str]]:
    """Fill the allowed-pair table of each Relationship Type that has none.

    ``frappe_module`` lets the seeder pass the module it runs under (tests stub it).

    Returns ``{"filled": [...], "kept": [...], "unregistered": [...]}`` with type
    names. ``kept`` lists types already configured (left untouched);
    ``unregistered`` lists empty types with no registry entry, which the
    controller will keep refusing until someone configures them.
    """
    if frappe_module is None:
        import frappe as frappe_module
    frappe = frappe_module

    registry = load_registry()
    problems = validate_registry(registry, load_lookup_meta())
    if problems:
        raise frappe.ValidationError("Invalid relationship pair registry: " + "; ".join(problems))

    result: dict[str, list[str]] = {"filled": [], "kept": [], "unregistered": []}
    for rt in frappe.get_all("Relationship Type", fields=["name", "code"]):
        existing = frappe.db.count(
            "Relationship Type Allowed Pair",
            {"parenttype": "Relationship Type", "parent": rt.name},
        )
        if existing:
            result["kept"].append(rt.name)
            continue
        pairs = registry.get(rt.code or "")
        if not pairs:
            result["unregistered"].append(rt.name)
            continue
        result["filled"].append(rt.name)
        if dry_run:
            continue
        doc = frappe.get_doc("Relationship Type", rt.name)
        for subject, obj in pairs:
            doc.append("allowed_pairs", {"subject_doctype": subject, "object_doctype": obj})
        doc.save(ignore_permissions=True)
    return result
