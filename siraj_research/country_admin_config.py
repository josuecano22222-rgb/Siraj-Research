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
* **Honest fallback.** A country without an explicit entry gets the levels its
  bundled reference data populates. A country with no bundled records shows
  only the Country level. No hierarchy is invented for either.

Each level entry has:

* ``id`` — stable internal identifier (e.g. ``"governorate"``).
* ``label_en`` / ``label_ar`` — display labels.
* ``doctype`` — the DocType that stores this level's records.
* ``field`` — the Link field name on content DocTypes.
* ``parent`` — the ``id`` of the parent level (``None`` for country).
* ``resolvable`` — whether coordinate-based resolution can identify records
  for this level (depends on available boundary data).
* ``boundary_level`` — the level of the unit in SIRAJ, which is that of its
  DocType (0 = Country … 5 = Community) and of its ``Admin Boundary`` rows. It
  is not the position in the country: a Dutch municipality lies directly below
  the province, and is level 3. ``None`` means that there are no polygons.

The ``field`` values on content DocTypes are the chain keys consumed by
``COORDINATE_DOCS.admin_fields`` in ``record_icons.py``.
"""

from __future__ import annotations

import copy
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Reference-data catalogue (the evidence a default hierarchy is derived from)
# ---------------------------------------------------------------------------

REFERENCE_DIR = Path(__file__).with_name("setup") / "reference_data"

#: Reference files → the level they populate.
CATALOGUE_FILES: tuple[tuple[str, int | None], ...] = (
    ("governorates.json", 1),
    ("districts.json", 2),
    ("admin_units.json", None),  # carries its own "level" key
)

UNIT_LEVELS = {"municipality": 3, "village": 4, "community": 5}


@lru_cache(maxsize=1)
def catalogued() -> dict[str, dict[int, int]]:
    """``{country: {level: count}}`` from the reference data that ships here."""
    counts: dict[str, dict[int, int]] = {}
    for filename, fixed_level in CATALOGUE_FILES:
        path = REFERENCE_DIR / filename
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for row in rows:
            if fixed_level is None:
                level = UNIT_LEVELS.get(str(row.get("level") or "").lower())
            else:
                level = fixed_level
            if not level:
                continue
            code = row.get("country") or row.get("code") or ""
            country = str(code).strip().upper()[:2]
            if not country:
                continue
            counts.setdefault(country, {})
            counts[country][level] = counts[country].get(level, 0) + 1
    return counts


#: Boundary level → (id, DocType, Link field, English label, Arabic label)
#: for a level derived from the catalogue. Labels are the defaults the
#: explicit entries use.
_CATALOGUE_LEVELS: dict[int, tuple[str, str, str, str, str]] = {
    1: ("governorate", "Governorate", "governorate", "Governorate", "المحافظة"),
    2: ("district", "District", "district", "District", "المنطقة"),
    3: ("municipality", "Municipality", "municipality", "Municipality", "البلدية"),
    4: ("village", "Village", "village", "Village", "القرية"),
    5: ("community", "Community", "community", "Community", "المجتمع"),
}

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
             "resolvable": True, "boundary_level": 3},
            {"id": "village", "label_en": "Village", "label_ar": "القرية",
             "doctype": "Village", "field": "village", "parent": "municipality",
             "resolvable": True, "boundary_level": 4},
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
             "resolvable": True, "boundary_level": 3},
        ],
    },
}

# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Country identity index (name/alias/code → ISO 3166-1 alpha-2)
# ---------------------------------------------------------------------------
#
# A country on a SIRAJ record is a *Link to Frappe's Country DocType*, whose
# records are named with human-readable labels ("Israel", "Palestinian
# Territory, Occupied", "United States").  Every consumer of the country —
# field visibility, label localisation, the resolver's admin_fields filter,
# the map — needs the ISO alpha-2 code, and every consumer must agree.
#
# Fabricating a code from the first two letters of a name (the historical
# behaviour) is not merely "lossy": it silently maps most of the world onto
# *wrong* countries ("United States" → "UN", "Germany" → "GE" = Georgia,
# "Switzerland" → "SW").  Unknown countries must stay unknown, because
# "unknown" is what tells the form "do not hide anything".
#
# The index therefore has three layers, later layers winning:
#   1. the bundled ISO 3166-1 dataset (249 countries: en/ar labels + ISO3),
#   2. aliases for names Frappe / CLDR / users actually type,
#   3. this site's own ``Country`` table (the only authoritative source for
#      the exact strings stored on records).

_REFERENCE_COUNTRIES_PATH = Path(__file__).parent / "setup" / "reference_data" / "countries.json"

#: Extra names that are not the canonical ISO label but are used by Frappe's
#: Country fixtures, CLDR, UN documents, or plain users.  Keys are alpha-2.
COUNTRY_ALIASES: dict[str, tuple[str, ...]] = {
    "PS": ("Palestinian Territory, Occupied", "Occupied Palestinian Territory",
           "Palestinian Territories", "State of Palestine", "Palestine",
           "West Bank", "Gaza Strip", "فلسطين"),
    "IL": ("Israel", "Israel/Palestine", "إسرائيل"),
    "US": ("United States", "United States of America", "USA", "U.S.A.",
           "United States Minor Outlying Islands"),
    "GB": ("United Kingdom", "Great Britain", "Britain", "UK", "England",
           "Scotland", "Wales", "Northern Ireland"),
    "NL": ("Netherlands", "The Netherlands", "Holland"),
    "AE": ("United Arab Emirates", "UAE"),
    "KR": ("South Korea", "Republic of Korea"),
    "KP": ("North Korea", "Democratic People's Republic of Korea"),
    "RU": ("Russia", "Russian Federation"),
    "IR": ("Iran", "Islamic Republic of Iran"),
    "SY": ("Syria", "Syrian Arab Republic"),
    "EG": ("Egypt", "Arab Republic of Egypt"),
    "IQ": ("Iraq", "Republic of Iraq"),
    "LB": ("Lebanon", "Lebanese Republic"),
    "TR": ("Turkey", "Türkiye", "Turkiye"),
    "CZ": ("Czechia", "Czech Republic"),
    "CI": ("Côte d'Ivoire", "Ivory Coast"),
    "CD": ("DR Congo", "Democratic Republic of the Congo", "Congo, Democratic Republic"),
    "CG": ("Republic of the Congo", "Congo"),
    "VA": ("Vatican City", "Holy See"),
    "BO": ("Bolivia", "Plurinational State of Bolivia"),
    "VE": ("Venezuela", "Bolivarian Republic of Venezuela"),
    "TZ": ("Tanzania", "United Republic of Tanzania"),
    "MD": ("Moldova", "Republic of Moldova"),
    "LA": ("Laos", "Lao People's Democratic Republic"),
    "BN": ("Brunei", "Brunei Darussalam"),
    "VN": ("Vietnam", "Viet Nam"),
    "MK": ("North Macedonia", "Macedonia"),
    "SZ": ("Eswatini", "Swaziland"),
    "CV": ("Cabo Verde", "Cape Verde"),
    "MM": ("Myanmar", "Burma"),
    "TL": ("Timor-Leste", "East Timor"),
    "XK": ("Kosovo", "Republic of Kosovo"),
}

_INDEX_CACHE: dict[str, Any] = {}


def _fold(value: Any) -> str:
    """Return a match key: lowercase, accent-free, punctuation-free."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("\u2019", "'").replace("\u2013", "-").replace("\u2014", "-")
    text = text.lower()
    # Keep Latin, digits and the Arabic block; everything else is a separator.
    text = re.sub(r"[^a-z0-9\u0600-\u06ff]+", " ", text)
    return " ".join(text.split())


def _reference_countries() -> list[dict[str, str]]:
    """Load the bundled ISO 3166-1 dataset as ``[{code, en, ar, iso3}]``."""
    try:
        rows = json.loads(_REFERENCE_COUNTRIES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out: list[dict[str, str]] = []
    for row in rows or []:
        code = str(row.get("code") or "").strip().upper()
        if len(code) != 2:
            continue
        out.append({
            "code": code,
            "en": str(row.get("label_en") or code),
            "ar": str(row.get("label_ar") or ""),
            "iso3": str(row.get("iso3") or ""),
        })
    return out


def _site_country_rows() -> list[tuple[str, str]]:
    """Return ``(name, iso2)`` pairs from this site's Country table.

    Frappe stores the country *label* as the record name and the ISO code in
    the ``code`` field, so this is the only place that knows what a record's
    ``country`` value will literally be.  Returns an empty list outside a
    site / during install.
    """
    try:
        import frappe  # local import: this module is imported by pure-python tests

        get_all = getattr(frappe, "get_all", None)
        if get_all is None or getattr(frappe, "db", None) is None:
            return []
        if getattr(getattr(frappe, "local", None), "site", None) is None:
            return []
        rows = get_all("Country", fields=["name", "code"], limit_page_length=0)
    except Exception:
        return []
    pairs: list[tuple[str, str]] = []
    for row in rows or []:
        code = str((row.get("code") if isinstance(row, dict) else None) or "").strip().upper()
        name = (row.get("name") if isinstance(row, dict) else None) or ""
        if len(code) == 2 and name:
            pairs.append((name, code))
    return pairs


def _build_country_index(site_rows: list[tuple[str, str]]) -> dict[str, dict]:
    names: dict[str, str] = {}
    by_code: dict[str, dict[str, str]] = {}

    def add(name: Any, code: str) -> None:
        key = _fold(name)
        if key and len(code) == 2:
            names.setdefault(key, code)

    # Layer 1: the bundled ISO 3166-1 dataset (English label, Arabic label,
    # ISO alpha-2 and ISO alpha-3 all resolve).
    for row in _reference_countries():
        code = row["code"]
        by_code[code] = {"en": row["en"], "ar": row["ar"]}
        add(row["en"], code)
        add(row["ar"], code)
        add(row["iso3"], code)
        add(code, code)
    # Layer 2a: configured countries declare their own names, which win.
    for code, cfg in COUNTRY_ADMIN_CONFIG.items():
        by_code.setdefault(code, {})
        by_code[code].setdefault("en", cfg.get("name_en") or code)
        by_code[code].setdefault("ar", cfg.get("name_ar") or "")
        names[_fold(cfg.get("name_en"))] = code
        add(cfg.get("name_ar"), code)
    # Layer 2b: aliases win over anything derived.
    for code, variants in COUNTRY_ALIASES.items():
        by_code.setdefault(code, {"en": variants[0], "ar": ""})
        for variant in variants:
            names[_fold(variant)] = code
    # Layer 3: this site's Country table wins over everything.
    for name, code in site_rows:
        names[_fold(name)] = code
        by_code.setdefault(code, {"en": name, "ar": ""})
    names.pop("", None)
    return {"names": names, "by_code": by_code}


def _current_site() -> str | None:
    """Return the site this process is serving, or None outside a site."""
    try:
        import frappe

        return getattr(getattr(frappe, "local", None), "site", None)
    except Exception:
        return None


def _probed_site_rows() -> list[tuple[str, str]]:
    """Read the Country table at most once per site, not once per lookup.

    ``normalize_country_code`` is called for every record the resolver
    touches, so the table must never be queried per call.
    """
    site = _current_site()
    if _INDEX_CACHE.get("probed_site") == site and "site_rows" in _INDEX_CACHE:
        return _INDEX_CACHE["site_rows"]
    rows = _site_country_rows()
    _INDEX_CACHE["probed_site"] = site
    _INDEX_CACHE["site_rows"] = rows
    return rows


def country_index(use_cache: bool = True) -> dict[str, dict]:
    """Return ``{"names": {folded name|code → iso2}, "by_code": {iso2 → labels}}``.

    The index is cached per process.  It is rebuilt when the process starts
    serving a different site, so a worker that booted without a site never
    serves a site-blind index, and the site's Country table is read once per
    site rather than once per lookup.
    """
    site = _current_site()
    if use_cache:
        cached = _INDEX_CACHE.get("index")
        if cached is not None and _INDEX_CACHE.get("index_site") == site:
            return cached
    index = _build_country_index(_probed_site_rows())
    _INDEX_CACHE["index"] = index
    _INDEX_CACHE["index_site"] = site
    return index


def clear_country_index_cache() -> None:
    """Drop the cached index (call after installing/migrating Country rows)."""
    _INDEX_CACHE.clear()


def normalize_country_code(value: Any) -> str:
    """Return the ISO alpha-2 code for a country name or code, or ``""``.

    Matching order: exact folded name / ISO2 / ISO3, then the longest
    whole-word alias contained in the input (so "State of Palestine (PS)"
    resolves while "Niger" never matches inside "Nigeria").

    Returns an empty string when the value cannot be identified — callers
    must treat that as "unknown", never as "some country".
    """
    raw = str(value or "").strip()
    if not raw:
        return ""
    index = country_index()
    names: dict[str, str] = index["names"]
    key = _fold(raw)
    if not key:
        return ""
    if key in names:
        return names[key]
    padded = f" {key} "
    best_code = ""
    best_len = 0
    for alias, code in names.items():
        if len(alias) > best_len and f" {alias} " in padded:
            best_code, best_len = code, len(alias)
    return best_code


def _normalize_code(code: Any) -> str:
    """Backwards-compatible alias of :func:`normalize_country_code`."""
    return normalize_country_code(code)


#: Derived name → ISO2 map, kept for callers that introspect it.
#: Built lazily so importing this module never touches the filesystem twice.
COUNTRY_NAME_TO_CODE: dict[str, str] = {}


def _country_name_map() -> dict[str, str]:
    """Return (and memoise) the full name → ISO2 map."""
    if not COUNTRY_NAME_TO_CODE:
        COUNTRY_NAME_TO_CODE.update(country_index()["names"])
    return COUNTRY_NAME_TO_CODE


@lru_cache(maxsize=512)
def _catalogue_config(code: str) -> dict[str, Any] | None:
    """Default hierarchy for a country with no explicit entry, from the catalogue.

    The levels are the ones the reference data populates for this country,
    in chain order, each parented on the nearest shallower level present.
    A level the data does not populate is not declared: it stays hidden.
    The catalogue is evidence of structure, so a country whose records carry
    districts gets a district level, and one whose records stop at the
    governorate gets only that level.
    """
    present = set(catalogued().get(code) or {})
    # The civil pack carries the records of a country's levels too (Dominican
    # Republic has no catalogued district, yet its Province level holds 32
    # records). Any level with records in either source is part of the
    # structure, otherwise the civil import would drop it.
    from siraj_research.civil_catalogue import countries as civil_countries

    civil = civil_countries().get(code) or {}
    present |= {int(k) for k, v in (civil.get("counts") or {}).items() if int(v or 0) > 0}
    if not present:
        return None
    # The country's own name for each level (Japan: Prefecture) is the label,
    # because the civil importer matches source level names against declared
    # labels. Only where the vocabulary says nothing does the SIRAJ default
    # ("Governorate", "District", …) apply. The Arabic default is used only
    # with the English default, so no Arabic institution name is invented.
    names = {int(k): v for k, v in (civil.get("levels") or {}).items()}
    levels: list[dict[str, Any]] = [{
        "id": "country", "label_en": "Country", "label_ar": "الدولة",
        "doctype": "Country", "field": "country", "parent": None,
        "resolvable": True, "boundary_level": 0,
    }]
    for number in sorted(present):
        spec = _CATALOGUE_LEVELS.get(number)
        if spec is None:
            continue
        level_id, doctype, field, default_en, default_ar = spec
        label_en = names.get(number) or default_en
        label_ar = default_ar if label_en == default_en else label_en
        levels.append({
            "id": level_id, "label_en": label_en, "label_ar": label_ar,
            "doctype": doctype, "field": field, "parent": levels[-1]["id"],
            # Coordinate resolution needs polygons; communities have none in
            # the bundled data (same convention as the explicit entries).
            "resolvable": level_id != "community", "boundary_level": number,
        })
    labels = country_index()["by_code"].get(code) or {}
    return {
        "code": code,
        "name_en": labels.get("en") or code,
        "name_ar": labels.get("ar") or code,
        "configured": True,
        "source": "reference-data",
        "levels": levels,
    }


def get_country_config(country_code: Any) -> dict[str, Any]:
    """Return the administrative configuration for a country.

    Resolution order: an explicit ``COUNTRY_ADMIN_CONFIG`` entry; otherwise
    the hierarchy the bundled reference data populates for the country;
    otherwise a country-only fallback. The fallback is reached only by
    countries that have no reference records at all, so an unknown country
    never gets a fabricated hierarchy.
    """
    code = _normalize_code(country_code)
    cfg = COUNTRY_ADMIN_CONFIG.get(code)
    if cfg is not None:
        return cfg
    derived = _catalogue_config(code) if code else None
    if derived is not None:
        return copy.deepcopy(derived)
    # Fallback: country only, no sub-levels.  ``configured`` is False so every
    # consumer can tell "no hierarchy declared" from "hierarchy with one level"
    # — the form layer relies on it to never hide anything for such countries.
    labels = (country_index()["by_code"].get(code) if code else None) or {}
    return {
        "code": code or None,
        "name_en": labels.get("en") or code or "Unknown",
        "name_ar": labels.get("ar") or code or "غير معروف",
        "configured": False,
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


def _declared(cfg: dict[str, Any]) -> bool:
    """Explicit entries declare their levels; the fallback is marked unconfigured."""
    return bool(cfg.get("configured", True))


def configured_country_codes() -> list[str]:
    """Every ISO code whose levels are declared, explicit or catalogued."""
    codes = set(COUNTRY_ADMIN_CONFIG) | set(catalogued())
    return sorted(code for code in codes if _declared(get_country_config(code)))


def configured_country_code(country: Any) -> str | None:
    """ISO code of a country (name or code) whose levels are declared, else None.

    ``None`` means "do not filter": a country with no declared levels (no
    explicit entry and no reference records) keeps every administrative level.
    """
    code = normalize_country_code(country)
    if not code:
        return None
    return code if _declared(get_country_config(code)) else None


def is_country_configured(country_code: Any) -> bool:
    """Return True if the country declares its administrative levels."""
    return configured_country_code(country_code) is not None


#: Level of each container DocType, the same in every country.
DOCTYPE_LEVELS = {"Country": 0, "Governorate": 1, "District": 2, "Municipality": 3, "Village": 4, "Community": 5}


def validate_config() -> list[str]:
    """Validate the canonical configuration.

    Returns a list of error messages (empty list means valid). Checks for:
    - A ``boundary_level`` that is not the level of the DocType.
    - Duplicate level ids within a country.
    - Missing required fields in level entries.
    - Invalid parent references.
    - Self-referential levels.
    - Duplicate country codes.
    """
    errors: list[str] = []
    seen_codes: set[str] = set()
    entries: dict[str, dict[str, Any]] = dict(COUNTRY_ADMIN_CONFIG)
    for code in configured_country_codes():
        entries.setdefault(code, get_country_config(code))
    for code, cfg in entries.items():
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
            if level.get("boundary_level") not in (None, DOCTYPE_LEVELS.get(level.get("doctype"))):
                errors.append(f"{norm}/{lid}: boundary_level does not match {level.get('doctype')}")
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
