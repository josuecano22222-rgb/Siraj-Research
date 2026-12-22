# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""What to *call* an administrative level, per country.

The app's own taxonomy is Palestinian: level 1 is a Governorate, level 2 a
District. That is correct inside the configured countries and wrong almost
everywhere else — Tokyo is a Prefecture, an Algerian wilaya is a Wilaya, a
Ukrainian oblast is an Oblast. The world layer identifies such units; it must
not mislabel them, and it must not create records to hold a label.

This module supplies the vocabulary only. Its data file
(``offline_data/admin_level_names_v1.json``) holds 194 countries' level names,
derived from Open Admin Data (https://openadmindata.org, CC BY 4.0) — names
only: no identifiers, no coordinates, no geometry. Nothing is fetched at
runtime; the file ships with the app.

Resolution order, in one place:

1. a level the country's registered configuration defines → its ``label_en``
   (this is the hierarchy the operator actually maintains);
2. the reference vocabulary (Japan → Prefecture);
3. a neutral ``Admin level N`` — never a wrong institutional name.

The ``source`` is returned alongside so a caller can show, audit or translate
the difference.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from siraj_research.country_admin_config import get_country_config

DATA_FILE = Path(__file__).with_name("offline_data") / "admin_level_names_v1.json"

COUNTRY_LEVEL = "Country"


@lru_cache(maxsize=1)
def _data() -> dict[str, Any]:
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # a missing table degrades, never breaks a click
        return {"meta": {}, "countries": {}}


def attribution() -> str:
    """The credit line CC BY 4.0 requires wherever the names are shown."""
    return _data().get("meta", {}).get("attribution") or ""


def entry(country_code: Any) -> dict[str, Any] | None:
    if not country_code:
        return None
    return _data().get("countries", {}).get(str(country_code).strip().upper())


def reference_label(country_code: Any, level: int) -> str | None:
    """The reference name of level N in that country, or None."""
    found = entry(country_code)
    levels = (found or {}).get("levels") or []
    if level < 1 or level > len(levels):
        return None
    label = levels[level - 1]
    return label or None


def _registered_label(country_code: Any, level: int) -> str | None:
    cfg = get_country_config(country_code)
    if cfg.get("source") == "reference-data":
        # A default derived from the reference vocabulary is not a registered
        # label; it is the vocabulary itself, and must report as such.
        return None
    for cfg_level in cfg.get("levels") or []:
        if cfg_level.get("boundary_level") == level and cfg_level.get("label_en"):
            return cfg_level["label_en"]
    return None


def level_label(country_code: Any, level: int) -> tuple[str, str]:
    """Return ``(label, source)`` for level ``level`` of ``country_code``.

    ``source`` is one of ``registered``, ``reference`` or ``generic``.
    """
    try:
        level = int(level)
    except (TypeError, ValueError):
        return COUNTRY_LEVEL, "generic"
    if level == 0:
        return COUNTRY_LEVEL, "registered"
    registered = _registered_label(country_code, level)
    if registered:
        return registered, "registered"
    reference = reference_label(country_code, level)
    if reference:
        return reference, "reference"
    return f"Admin level {level}", "generic"
