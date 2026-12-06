# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Country-driven administrative geography configuration.

This is the **single canonical source of truth** for which administrative
levels apply to each country. Both the server (resolver, hierarchy linking,
form-fill) and the client (field visibility, labels, coordinate resolution)
consume this configuration.

Design principles
-----------------

* **Data-driven, not code-driven.** Adding a country or changing its
  administrative structure is a data edit here, not a code change.
* **Stable internal identifiers** (``id``) are separate from display labels
  (``label_en`` / ``label_ar``). Translations never change identifiers.
* **Existing DocTypes serve as generic containers.** A country's level maps
  to an existing DocType (Governorate, District, Municipality, Village,
  Community) with a country-specific label. No new DocTypes are created
  merely to accommodate terminology.
* **Field mapping is explicit.** Each level maps to the Link field name on
  content DocTypes (Person, Institution, Place, etc.). A country that lacks
  a governorate-equivalent simply does not configure that level, and the
  corresponding field is hidden on content forms.
* **Honest fallback.** Countries without a configuration entry show only the
  Country level. No fabricated default hierarchy is applied.

Each level entry has:

* ``id`` — stable internal identifier (e.g. ``"governorate"``).
* ``label_en`` / ``label_ar`` — display labels.
* ``doctype`` — the DocType that stores this level's records.
* ``field`` — the Link field name on content DocTypes.
* ``parent`` — the ``id`` of the parent level (``None`` for country).
* ``resolvable`` — whether coordinate-based resolution can identify records
  for this level (depends on available boundary data).
* ``boundary_level`` — the numeric level in the boundary dataset that
  corresponds to this administrative level (0 = country, 1 = first
  subdivision, etc.). ``None`` means the level is not represented in the
  boundary dataset.

The ``field`` values on content DocTypes are the chain keys consumed by
``COORDINATE_DOCS.admin_fields`` in ``record_icons.py``.
"""

from __future__ import annotations

from typing import Any

# ---------------------------------------------------------------------------
# Canonical country administrative configurations
# ---------------------------------------------------------------------------

COUNTRY_ADMIN_CONFIG: dict[str, dict[str, Any]] = {
    # ----- Israel / Palestine ---------------------------------------------
    # Governorate → District → Municipality → Village → Community
    "IL": {
        "name_en": "Israel",
        "name_ar": "إسرائيل",
        "levels": [
            {"id": "country", "label_en": "Country", "label_ar": "الدولة",
             "doctype": "Country", "field": "country", "parent": None,
             "resolvable": True, "boundary_level": 0},
            {"id": "governorate", "label_en": "Governorate", "label_ar": "المحافظة",
             "doctype": "Governorate", "field": "governorate", "parent": "country",
             "resolvable": True, "boundary_level": 1},
            {"id": "district", "label_en": "District", "label_ar": "المنطقة",
             "doctype": "District", "field": "district", "parent": "governorate",
             "resolvable": True, "boundary_level": 2},
            {"id": "municipality", "label_en": "Municipality", "label_ar": "البلدية",
             "doctype": "Municipality", "field": "municipality", "parent": "district",
             "resolvable": True, "boundary_level": 3},
            {"id": "village", "label_en": "Village", "label_ar": "القرية",
             "doctype": "Village", "field": "village", "parent": "municipality",
             "resolvable": True, "boundary_level": 4},
            {"id": "community", "label_en": "Community", "label_ar": "المجتمع",
             "doctype": "Community", "field": "community", "parent": "village",
             "resolvable": False, "boundary_level": 5},
        ],
    },
    # ----- Palestine ------------------------------------------------------
    # Governorate → Municipality → Village. Palestine's 16 governorates are
    # the first subdivision; there is no separate district tier beneath them
    # (municipalities and village councils sit directly under the governorate),
    # so no district or community level is declared — an undeclared level is
    # hidden rather than filled with something invented.
    "PS": {
        "name_en": "Palestine",
        "name_ar": "فلسطين",
        "levels": [
            {"id": "country", "label_en": "Country", "label_ar": "الدولة",
             "doctype": "Country", "field": "country", "parent": None,
             "resolvable": True, "boundary_level": 0},
            {"id": "governorate", "label_en": "Governorate", "label_ar": "المحافظة",
             "doctype": "Governorate", "field": "governorate", "parent": "country",
             "resolvable": True, "boundary_level": 1},
            {"id": "municipality", "label_en": "Municipality", "label_ar": "البلدية",
             "doctype": "Municipality", "field": "municipality", "parent": "governorate",
             "resolvable": True, "boundary_level": 2},
            {"id": "village", "label_en": "Village", "label_ar": "القرية",
             "doctype": "Village", "field": "village", "parent": "municipality",
             "resolvable": True, "boundary_level": 3},
        ],
    },
    # ----- Egypt ----------------------------------------------------------
    # Governorate → District → City (municipality) → Village
    # No community level in Egypt's administrative structure.
    "EG": {
        "name_en": "Egypt",
        "name_ar": "مصر",
        "levels": [
            {"id": "country", "label_en": "Country", "label_ar": "الدولة",
             "doctype": "Country", "field": "country", "parent": None,
             "resolvable": True, "boundary_level": 0},
            {"id": "governorate", "label_en": "Governorate", "label_ar": "المحافظة",
             "doctype": "Governorate", "field": "governorate", "parent": "country",
             "resolvable": True, "boundary_level": 1},
            {"id": "district", "label_en": "District", "label_ar": "المركز",
             "doctype": "District", "field": "district", "parent": "governorate",
             "resolvable": True, "boundary_level": 2},
            {"id": "municipality", "label_en": "City", "label_ar": "المدينة",
             "doctype": "Municipality", "field": "municipality", "parent": "district",
             "resolvable": True, "boundary_level": 3},
            {"id": "village", "label_en": "Village", "label_ar": "القرية",
             "doctype": "Village", "field": "village", "parent": "municipality",
             "resolvable": True, "boundary_level": 4},
        ],
    },
    # ----- Iraq ----------------------------------------------------------
    # Governorate → District → Sub-district → Village
    # Community level not part of Iraq's structure.
    "IQ": {
        "name_en": "Iraq",
        "name_ar": "العراق",
        "levels": [
            {"id": "country", "label_en": "Country", "label_ar": "الدولة",
             "doctype": "Country", "field": "country", "parent": None,
             "resolvable": True, "boundary_level": 0},
            {"id": "governorate", "label_en": "Governorate", "label_ar": "المحافظة",
             "doctype": "Governorate", "field": "governorate", "parent": "country",
             "resolvable": True, "boundary_level": 1},
            {"id": "district", "label_en": "District", "label_ar": "القضاء",
             "doctype": "District", "field": "district", "parent": "governorate",
             "resolvable": True, "boundary_level": 2},
            {"id": "municipality", "label_en": "Sub-district", "label_ar": "الناحية",
             "doctype": "Municipality", "field": "municipality", "parent": "district",
             "resolvable": True, "boundary_level": 3},
            {"id": "village", "label_en": "Village", "label_ar": "القرية",
             "doctype": "Village", "field": "village", "parent": "municipality",
             "resolvable": True, "boundary_level": 4},
        ],
    },
    # ----- Lebanon -------------------------------------------------------
    # Governorate → District → Municipality
    # No village or community level in Lebanon's structure.
    "LB": {
        "name_en": "Lebanon",
        "name_ar": "لبنان",
        "levels": [
            {"id": "country", "label_en": "Country", "label_ar": "الدولة",
             "doctype": "Country", "field": "country", "parent": None,
             "resolvable": True, "boundary_level": 0},
            {"id": "governorate", "label_en": "Governorate", "label_ar": "المحافظة",
             "doctype": "Governorate", "field": "governorate", "parent": "country",
             "resolvable": True, "boundary_level": 1},
            {"id": "district", "label_en": "District", "label_ar": "القضاء",
             "doctype": "District", "field": "district", "parent": "governorate",
             "resolvable": True, "boundary_level": 2},
            {"id": "municipality", "label_en": "Municipality", "label_ar": "البلدية",
             "doctype": "Municipality", "field": "municipality", "parent": "district",
             "resolvable": True, "boundary_level": 3},
        ],
    },
    # ----- Netherlands ---------------------------------------------------
    # Province → Municipality (no district, village, or community)
    # The Governorate DocType serves as a generic container for "Province".
    "NL": {
        "name_en": "Netherlands",
        "name_ar": "هولندا",
        "levels": [
            {"id": "country", "label_en": "Country", "label_ar": "الدولة",
             "doctype": "Country", "field": "country", "parent": None,
             "resolvable": True, "boundary_level": 0},
            {"id": "governorate", "label_en": "Province", "label_ar": "المقاطعة",
             "doctype": "Governorate", "field": "governorate", "parent": "country",
             "resolvable": True, "boundary_level": 1},
            {"id": "municipality", "label_en": "Municipality", "label_ar": "البلدية",
             "doctype": "Municipality", "field": "municipality", "parent": "governorate",
             "resolvable": True, "boundary_level": 2},
        ],
    },
}

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


# Country name → ISO 3166-1 alpha-2 code mapping.
# Frappe's Country DocType stores full names (e.g. "Israel"), not codes.
# This lets the resolver and client correctly resolve a country selected
# by name to its configured hierarchy.
COUNTRY_NAME_TO_CODE: dict[str, str] = {
    # Israel / Palestine
    "israel": "IL",
    "israel/palestine": "IL",
    "palestine": "IL",
    "palestinian territory, occupied": "IL",
    "state of palestine": "IL",
    # Egypt
    "egypt": "EG",
    "arab republic of egypt": "EG",
    # Iraq
    "iraq": "IQ",
    "republic of iraq": "IQ",
    # Lebanon
    "lebanon": "LB",
    "republic of lebanon": "LB",
    # Netherlands
    "netherlands": "NL",
    "the netherlands": "NL",
    "holland": "NL",
}


def _normalize_code(code: Any) -> str:
    """Normalize a country code or name to uppercase alpha-2 ISO code.

    First checks ``COUNTRY_NAME_TO_CODE`` for known country names.
    If no name match, truncates to the first 2 uppercase characters
    (handles raw 2-letter codes and 3-letter codes).
    """
    raw = str(code or "").strip().lower()
    if not raw:
        return ""
    # Exact name match.
    if raw in COUNTRY_NAME_TO_CODE:
        return COUNTRY_NAME_TO_CODE[raw]
    # Try matching without diacritics / extra punctuation by checking
    # if any configured name is a substring of the input.
    for name, iso in COUNTRY_NAME_TO_CODE.items():
        if name in raw:
            return iso
    # Fallback: assume it's already a code (IL, EG, IQ, LB, NL, US, etc.)
    return raw.upper()[:2]


def get_country_config(country_code: Any) -> dict[str, Any]:
    """Return the administrative configuration for a country.

    Returns a minimal fallback config (country only) for countries that
    have no entry in ``COUNTRY_ADMIN_CONFIG``. This ensures unknown
    countries never get a fabricated default hierarchy.
    """
    code = _normalize_code(country_code)
    cfg = COUNTRY_ADMIN_CONFIG.get(code)
    if cfg is not None:
        return cfg
    # Fallback: country only, no sub-levels.
    return {
        "name_en": code or "Unknown",
        "name_ar": code or "غير معروف",
        "levels": [
            {"id": "country", "label_en": "Country", "label_ar": "الدولة",
             "doctype": "Country", "field": "country", "parent": None,
             "resolvable": True, "boundary_level": 0},
        ],
    }


def get_country_levels(country_code: Any) -> list[dict[str, Any]]:
    """Return the ordered list of level specs for a country."""
    return list(get_country_config(country_code).get("levels") or [])


def get_country_name(country_code: Any) -> str:
    """Return the display name for a country code."""
    cfg = get_country_config(country_code)
    return cfg.get("name_en") or _normalize_code(country_code) or "Unknown"


def get_applicable_fields(country_code: Any, admin_fields: dict | None = None
                          ) -> dict[str, str]:
    """Return the subset of ``admin_fields`` that applies to a country.

    ``admin_fields`` maps chain keys (e.g. ``"governorate"``) to field
    names (e.g. ``"governorate"``) for a content DocType. This function
    filters it to only include levels configured for the given country.

    For a country with no configuration entry, only the ``country``
    field is returned.
    """
    levels = get_country_levels(country_code)
    applicable_ids = {level["id"] for level in levels}
    result: dict[str, str] = {}
    for chain_key, fieldname in (admin_fields or {}).items():
        # "place_name" is a special non-level key (nearest-place label),
        # always pass it through regardless of country config.
        if chain_key == "place_name":
            if fieldname:
                result[chain_key] = fieldname
            continue
        if chain_key in applicable_ids and fieldname:
            result[chain_key] = fieldname
    # Always include country.
    if "country" in (admin_fields or {}):
        result.setdefault("country", admin_fields["country"])
    return result


def get_level_labels(country_code: Any) -> dict[str, dict[str, str]]:
    """Return a mapping of level id → {label_en, label_ar} for a country."""
    result: dict[str, dict[str, str]] = {}
    for level in get_country_levels(country_code):
        result[level["id"]] = {
            "label_en": level.get("label_en", level["id"]),
            "label_ar": level.get("label_ar", level["id"]),
        }
    return result


def get_level_doctype(country_code: Any, level_id: str) -> str | None:
    """Return the DocType name for a given level id in a country."""
    for level in get_country_levels(country_code):
        if level["id"] == level_id:
            return level.get("doctype")
    return None


def get_resolvable_levels(country_code: Any) -> list[dict[str, Any]]:
    """Return only the levels marked as resolvable for a country."""
    return [level for level in get_country_levels(country_code)
            if level.get("resolvable")]


def get_boundary_levels(country_code: Any) -> list[int]:
    """Return the boundary dataset levels for a country, in order."""
    return [level["boundary_level"] for level in get_country_levels(country_code)
            if level.get("boundary_level") is not None]


def is_country_configured(country_code: Any) -> bool:
    """Return True if the country has a dedicated configuration entry."""
    return _normalize_code(country_code) in COUNTRY_ADMIN_CONFIG


def validate_config() -> list[str]:
    """Validate the canonical configuration.

    Returns a list of error messages (empty list means valid). Checks for:
    - Duplicate level ids within a country.
    - Missing required fields in level entries.
    - Invalid parent references.
    - Self-referential levels.
    - Duplicate country codes.
    """
    errors: list[str] = []
    seen_codes: set[str] = set()
    for code, cfg in COUNTRY_ADMIN_CONFIG.items():
        norm = _normalize_code(code)
        if norm in seen_codes:
            errors.append(f"Duplicate country code: {norm}")
        seen_codes.add(norm)
        if not cfg.get("name_en"):
            errors.append(f"{norm}: missing name_en")
        levels = cfg.get("levels") or []
        seen_ids: set[str] = set()
        for level in levels:
            lid = level.get("id")
            if not lid:
                errors.append(f"{norm}: level missing 'id'")
                continue
            if lid in seen_ids:
                errors.append(f"{norm}: duplicate level id '{lid}'")
            seen_ids.add(lid)
            for required in ("label_en", "doctype", "field", "parent",
                             "resolvable", "boundary_level"):
                if required not in level:
                    errors.append(f"{norm}/{lid}: missing '{required}'")
            parent = level.get("parent")
            if parent is not None and parent == lid:
                errors.append(f"{norm}/{lid}: self-referential parent")
            if parent is not None and parent not in seen_ids:
                # Parent might be defined later in the list (order doesn't
                # matter for validation, but must exist).
                parent_ids = {l.get("id") for l in levels}
                if parent not in parent_ids:
                    errors.append(f"{norm}/{lid}: unknown parent '{parent}'")
        # Country level must be present and have no parent.
        country_levels = [l for l in levels if l.get("id") == "country"]
        if len(country_levels) != 1:
            errors.append(f"{norm}: expected exactly one 'country' level, found {len(country_levels)}")
        elif country_levels[0].get("parent") is not None:
            errors.append(f"{norm}/country: country level must have parent=None")
    return errors
