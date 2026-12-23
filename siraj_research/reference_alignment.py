"""Align stored boundary rows with the approved administrative reference.

A boundary row carries the level and parent it was imported with. The approved reference
(``governorates.json``) can later correct those. This module decides, for one row, which
level and parent may be reported as *current*, and whether its polygon may be used at all.

Pure functions, standard library only (tested without a database).

Outcomes
--------
``aligned``            the row already agrees with the reference; used as stored.
``reference_level``    level and parent differ; the approved reference is used. The polygon
                       is unchanged and was not reorganised (Italian, Spanish, Philippine,
                       Dominican, Belgian, Equatorial Guinean and Iraqi provinces).
``historical_geometry`` the country was reorganised after the polygons were drawn. The
                       polygon may identify a stable code but cannot establish the current
                       unit, so it is never returned as a current containment answer.
``unreferenced``       no reference row; used as stored (pack-only units, e.g. Natural Earth).
"""

from __future__ import annotations

from typing import Any

#: Countries whose polygons predate an administrative reorganisation in the reference data.
#: Each entry names the instrument, so the reason is visible in results and reports.
PRE_REORGANISATION: dict[str, str] = {
	"BF": "Décret 2025-1012 (7 Aug 2025) created units and moved or renamed provinces; "
	"the Natural Earth polygons predate it (Art. 2, 3, 6-7)",
}

ALIGNED = "aligned"
REFERENCE_LEVEL = "reference_level"
HISTORICAL_GEOMETRY = "historical_geometry"
UNREFERENCED = "unreferenced"


def align(record: dict[str, Any], reference: dict[str, Any] | None) -> tuple[dict[str, Any], str]:
	"""Return ``(record, outcome)``. ``record`` is a copy; the input is not modified.

	``reference`` is ``{"admin_level": int|None, "parent_pcode": str|None, "country": str}``
	for the same code, or ``None``. ``record`` uses the keys ``pcode``, ``level``,
	``parent_pcode`` and ``country`` (ISO alpha-2 for the country).
	"""
	out = dict(record)
	# The P-code carries the ISO alpha-2 prefix; the ``country`` field is a Country document name.
	pcode = str(out.get("pcode") or "")
	country = pcode.split("-", 1)[0].upper() if "-" in pcode else str(out.get("country") or "").upper()
	if country in PRE_REORGANISATION:
		out["historical_geometry"] = True
		out["reorganisation"] = PRE_REORGANISATION[country]
		return out, HISTORICAL_GEOMETRY
	# Frappe stores an unset Int as 0, so 0 means "no reference level", not level zero.
	if reference is None or not reference.get("admin_level"):
		return out, UNREFERENCED
	want_level = int(reference["admin_level"])
	want_parent = reference.get("parent_pcode") if want_level == 2 else out.get("parent_pcode")
	stored_level = int(out.get("level") or 0)
	if stored_level == want_level and (want_level != 2 or out.get("parent_pcode") == want_parent):
		return out, ALIGNED
	out["level"] = want_level
	out["parent_pcode"] = want_parent
	out["reference_corrected"] = True
	return out, REFERENCE_LEVEL


def partition(records: list[dict[str, Any]], references: dict[str, dict[str, Any]]) -> dict[str, Any]:
	"""Split stored rows into current (usable) and historical, with counts per outcome."""
	usable: list[dict[str, Any]] = []
	historical: list[dict[str, Any]] = []
	counts: dict[str, int] = {}
	for record in records:
		aligned, outcome = align(record, references.get(str(record.get("pcode") or "")))
		counts[outcome] = counts.get(outcome, 0) + 1
		if outcome == HISTORICAL_GEOMETRY:
			historical.append(aligned)
		else:
			usable.append(aligned)
	return {"usable": usable, "historical": historical, "counts": counts}
