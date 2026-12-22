"""Parent/child cascading for the six-level administrative hierarchy.

The pure helpers in this module are deliberately Frappe-free so the cascade
contract can be tested without a bench. The Frappe wrapper is a thin adapter
that reads the same hierarchy DocTypes the Link fields point at. It never
creates records and never calls an external service: everything comes from
the local bench, which is what "offline" means for Desk forms.

Two flows are supported:

* **Downward** — a Country is chosen, so the Governorate dropdown (and every
  deeper dropdown) is restricted to children of that Country, and the form
  offers the units of the next level that the country has.
* **Upward** — a Community/Village/Municipality is chosen, so Country,
  Governorate, District and Municipality/Village are read from that record's
  own Link fields and returned for auto-population.

Missing levels stay missing. A record with no Governorate never gets a made-up
one just to make the form look complete.
"""
from __future__ import annotations

from typing import Any

try:  # pragma: no cover - exercised inside a bench
    import frappe
except Exception:  # pragma: no cover - pure-Python tests
    frappe = None  # type: ignore[assignment]

from siraj_research.country_admin_config import configured_country_code, get_country_levels
from siraj_research.geo_hierarchy import LEVELS, field_to_level, level_spec

FIELDS = tuple(str(spec["field"]) for spec in LEVELS)
#: Options in one answer. A form shows a few of them; its Link fields search all.
MAX_OPTIONS = 50


def option_from_row(field: str, row: dict[str, Any]) -> dict[str, Any]:
    """Normalise a Frappe row (or offline polygon) into a Link option."""
    row = dict(row or {})
    name = str(row.get("name") or row.get("value") or row.get("pcode") or "").strip()
    label_en = str(row.get("label_en") or row.get("name_en") or "").strip()
    label_ar = str(row.get("label_ar") or row.get("name_ar") or "").strip()
    if field == "country":
        label_en = label_en or str(row.get("country_name") or "").strip()
    label = label_en or label_ar or name
    return {
        "value": name,
        "label": label,
        "label_ar": label_ar or label_en,
        "label_en": label_en or label,
        "code": str(row.get("code") or "").strip(),
        "pcode": str(row.get("pcode") or "").strip(),
        "doctype": str(level_spec(field_to_level(field))["doctype"]),
    }


def ancestor_filters(field: str, values: dict[str, Any]) -> dict[str, Any]:
    """Return the Link-query filters for ``field`` from ancestor values."""
    index = field_to_level(field)
    if index <= 0:
        return {}
    filters: dict[str, Any] = {}
    for spec in LEVELS[1:index + 1]:
        parent = str(spec["parent"])
        value = values.get(parent)
        if value not in (None, "", False):
            filters[parent] = value
    return filters


def chain_from_record(field: str, name: Any, record: dict[str, Any]) -> dict[str, dict]:
    """Build the complete ancestor chain from a selected row's own fields.

    ``record`` may be a Frappe document serialised as a dict. Values already
    present on the record win; ``parent_pcode`` is *not* invented as a Link
    value, it is only kept as provenance/code information.
    """
    record = dict(record or {})
    index = field_to_level(field)
    chain: dict[str, dict] = {}
    if index < 0:
        return chain
    chain[field] = {
        **option_from_row(field, {**record, "name": name or record.get("name")}),
        "value": name or record.get("name") or "",
    }
    for spec in reversed(LEVELS[:index]):
        parent_field = str(spec["field"])
        value = record.get(parent_field)
        row = {"name": value} if value else {}
        chain[parent_field] = option_from_row(parent_field, row)
        chain[parent_field]["value"] = value or ""
    return chain


def merge_chain(*chains: dict[str, dict]) -> dict[str, dict]:
    """Prefer the most specific chain entry for each level."""
    merged: dict[str, dict] = {}
    for chain in chains:
        for field, value in (chain or {}).items():
            if value and value.get("value"):
                merged[field] = dict(value)
            elif field not in merged:
                merged[field] = dict(value or {})
    return merged


def chain_from_filters(values: dict[str, Any]) -> dict[str, dict]:
    """Build display entries from ancestor values already on a form."""
    return {
        field: {"value": values.get(field) or "", **option_from_row(field, {"name": values.get(field)})}
        for field in FIELDS
    }


def visible_chain(chain: dict[str, dict]) -> list[dict]:
    """Return the chain in Country → Community order, omitting empty gaps."""
    rows = []
    for field in FIELDS:
        row = dict(chain.get(field) or {})
        if row.get("value"):
            rows.append({"field": field, **row})
    return rows


def next_field(chain: dict[str, dict]) -> str | None:
    """The level below the deepest chosen one, among those that the country has."""
    chosen = [field for field in FIELDS if (chain.get(field) or {}).get("value")]
    if not chosen:
        return FIELDS[0]
    code = configured_country_code((chain.get("country") or {}).get("value"))
    levels = {level["id"] for level in get_country_levels(code)} if code else set(FIELDS)
    return next((field for field in FIELDS[FIELDS.index(chosen[-1]) + 1:] if field in levels), None)


def _fetch_options(field: str, filters: dict[str, Any]) -> tuple[list[dict], int]:
    """The first ``MAX_OPTIONS`` units below the chosen ones, and how many there are."""
    doctype = str(level_spec(field_to_level(field))["doctype"])
    meta = frappe.get_meta(doctype)
    names = ("code", "pcode", "label_en", "label_ar", "country_name")
    rows = frappe.get_list(doctype, filters=filters, limit=MAX_OPTIONS,
                           fields=["name", *(name for name in names if meta.has_field(name))],
                           order_by="country_name asc" if field == "country" else "label_en asc")
    return [option_from_row(field, row) for row in rows], frappe.db.count(doctype, filters)


def cascade(field: str, value: Any = None, **values: Any) -> dict:
    """Return the ancestor chain of a selection, and the units that can follow it.

    ``value`` is the value of ``field`` itself. ``values`` may carry any of
    the other five levels (e.g. ``country="IL"``). ``options`` are Link targets
    for ``next_field``; ``total`` counts them all, also those beyond the limit.
    """
    if frappe is not None and not frappe.has_permission("Place", "read"):
        frappe.throw("Not permitted to read hierarchy data.", frappe.PermissionError)
    field = str(field or "")
    if field not in FIELDS:
        return {"error": f"Unknown hierarchy field: {field}", "chain": {}, "options": []}
    chain = chain_from_filters({key: val for key, val in values.items() if key in FIELDS})
    if value not in (None, "", False):
        record: dict[str, Any] = {"name": value}
        doctype = str(level_spec(field_to_level(field))["doctype"])
        if frappe is not None and frappe.db.exists(doctype, value):
            record = frappe.get_doc(doctype, value).as_dict()
        chain = merge_chain(chain, chain_from_record(field, value, record))
    chosen = {key: row.get("value") for key, row in chain.items()}
    following = next_field(chain)
    options, total = [], 0
    if following and frappe is not None:
        options, total = _fetch_options(following, ancestor_filters(following, chosen))
    return {
        "field": field,
        "value": value or "",
        "chain": chain,
        "chain_list": visible_chain(chain),
        "filters": ancestor_filters(field, chosen),
        "next_field": following,
        "options": options,
        "total": total,
        "source": "local-bench",
    }


if frappe is not None:  # pragma: no cover - bench only
    # The Desk client calls this exact path, so the primary function must be
    # whitelisted (an alias would not make the undecorated name callable).
    cascade = frappe.whitelist(methods=["GET", "POST"])(cascade)

    @frappe.whitelist(methods=["GET", "POST"])
    def cascade_endpoint(field, value=None, **values):
        """Backwards-compatible alias for newer clients."""
        if not frappe.has_permission("Place", "read"):
            frappe.throw("Not permitted to read hierarchy data.", frappe.PermissionError)
        return cascade(field, value, **values)
