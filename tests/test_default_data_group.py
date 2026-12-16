"""A-30 pins: the single fixed default Data Group (schema, stamp, boot, UI).

Pure source/JSON assertions — no bench, no database. The live behaviour
(the patch flagging the oldest group, search_link ordering by the new
sort_field) is exercised by the migration and the Desk itself.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCTYPE_DIR = ROOT / "siraj_research" / "siraj_research" / "doctype" / "data_group"


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_data_group_schema_carries_the_default_flag_and_sorts_it_first():
    """The flag exists and every Data Group list/search/filter puts it first.

    ``sort_field`` must stay a SINGLE bare field: the Desk list's
    ``SortSelector.get_sql_string()`` wraps the whole meta ``sort_field`` in
    backticks, so a comma multi-sort like ``is_default desc, modified desc``
    reaches the query engine as ```tabData Group`.`is_default desc, modified
    desc` desc``, which the engine comma-splits into an unclosed term and
    rejects with ``Order By has invalid backtick notation: `tabData
    Group`.`is_default`` (live defect, 2026-12-15). Direction comes from the
    DocType's ``sort_order`` (DESC) instead.
    """
    doc = json.loads((DOCTYPE_DIR / "data_group.json").read_text(encoding="utf-8"))
    field = next(f for f in doc["fields"] if f.get("fieldname") == "is_default")
    assert field["fieldtype"] == "Check"
    assert "is_default" in doc["field_order"]
    assert doc["sort_field"] == "is_default", (
        "single bare field only: a comma/direction breaks the v16 list SortSelector"
    )
    assert doc["sort_order"] == "DESC", "flagged default must sort first"


def test_no_doctype_declares_a_multi_or_directed_sort_field():
    """Regression: no DocType sort_field may contain a comma, space, or direction.

    ``base_list.js`` passes ``meta.sort_field`` verbatim as the list's
    ``sort_by``; ``SortSelector.get_sql_string()`` backtick-wraps it whole, and
    the query engine then fails on the comma-split unclosed term. Every sort
    field in this app must be a single bare identifier (direction lives in the
    DocType's ``sort_order``).
    """
    import re

    doctype_dir = ROOT / "siraj_research" / "siraj_research" / "doctype"
    offenders = []
    for path in sorted(doctype_dir.glob("*/*.json")):
        if path.name.endswith("_dashboard.json") or path.name.endswith("_number_card.json"):
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        sort_field = doc.get("sort_field")
        if sort_field and not re.fullmatch(r"\w+", str(sort_field)):
            offenders.append(f"{path.parent.name}: {sort_field!r}")
    assert not offenders, (
        "sort_field must be a single bare fieldname (v16 list SortSelector breaks on multi): "
        + "; ".join(offenders)
    )


def test_data_group_controller_keeps_exactly_one_default():
    """Flagging a group clears the others; an unflagged first save flags itself."""
    src = _read("siraj_research/siraj_research/doctype/data_group/data_group.py")
    assert "def validate" in src
    assert '"is_default", 0, update_modified=False' in src, "flagging must clear the others"
    assert 'frappe.db.exists("Data Group", {"is_default": 1})' in src, (
        "a group saved with no default anywhere must become the default"
    )


def test_stamp_fills_the_default_and_members_fall_back_to_it():
    """No insert can validate with a blank source once a default exists."""
    src = _read("siraj_research/permissions.py")
    assert "def get_default_data_group" in src
    start = src.index("def stamp_and_lock_data_group")
    end = src.index("def _collect_scoped_link_targets")
    stamp = src[start:end]
    assert "get_default_data_group()" in stamp, "stamp must consult the default"
    assert "get_user_data_group() or get_default_data_group()" in stamp, (
        "members without a User Permission fall back to the default"
    )
    assert 'frappe.db.get_value(DATA_GROUP_DOCTYPE, {"is_default": 1}, "name")' in src


def test_boot_ships_the_default_to_every_desk_page():
    """Forms and the Explorer dialog read frappe.boot instead of fetching."""
    src = _read("siraj_research/record_icons.py")
    assert "siraj_default_data_group" in src
    assert "get_default_data_group" in src
    # Fail-soft: pure/stub environments have no frappe runtime or table.
    assert "bootinfo.siraj_default_data_group = \"\"" in src


def test_forms_never_offer_a_group_picker_and_prefill_the_default():
    """Read-only is constant (no Official exception) and new records pre-fill."""
    src = _read("siraj_research/public/js/data_group_scope.js")
    assert 'frm.set_df_property("data_group", "read_only", true)' in src
    assert "isOfficial && frm.is_new()" not in src, "the Official picker exception is gone"
    assert "siraj_default_data_group" in src
    assert "frm.refresh_field(\"data_group\")" in src


def test_explorer_dialog_falls_back_to_the_boot_default():
    """The read-only dialog field is never left blank (subject, else default)."""
    src = _read("siraj_research/siraj_research/page/siraj_explorer/siraj_explorer.js")
    assert "frappe.boot && frappe.boot.siraj_default_data_group" in src
    assert "let g = '';" in src, "the subject group is still tried first (HD-4)"


def test_patch_flags_the_default_after_model_sync():
    """`bench migrate` establishes a default even on a fresh site."""
    patches = _read("siraj_research/patches.txt")
    post = patches.split("[post_model_sync]", 1)[1]
    assert "siraj_research.patches.v2_3.set_default_data_group" in post
    patch = _read("siraj_research/patches/v2_3/set_default_data_group.py")
    assert 'frappe.db.exists("Data Group", {"is_default": 1})' in patch
    assert 'order_by="creation asc"' in patch


def test_no_new_whitelisted_endpoint_was_added():
    """The default ships through boot; no registry/server.yml churn."""
    src = _read("siraj_research/permissions.py")
    assert "whitelist" not in src, "get_default_data_group must stay internal"


def test_ensure_default_patch_creates_and_adopts_on_groupless_sites():
    """A-32: a site with zero Data Groups still gets a working default.

    The relationship dialog's read-only field fills from the boot default
    (or the subject's group), and HD-4 rejects blank link targets, so the
    patch must create the default when none exists and adopt every blank
    scoped row — without touching HD-4 itself.
    """
    src = _read("siraj_research/patches/v2_3/ensure_default_data_group.py")
    assert "def execute" in src
    assert '"group_name": "Default"' in src, "zero-row sites get a created default"
    assert '"is_default": 1' in src, "the created group is the flagged default"
    assert "SCOPED_DOCTYPES" in src, "backfill iterates the registry, not a copy"
    assert "has_column" in src, "skip DocTypes without the column"
    assert "IFNULL(data_group, '')=''" in src, "adopt blank rows only"
    assert "validate_same_data_group_links" not in src, "HD-4 must not be weakened"

    patches = _read("siraj_research/patches.txt")
    lines = [
        ln.strip()
        for ln in patches.splitlines()
        if ln.strip() and not ln.startswith("[")
    ]
    ensure = "siraj_research.patches.v2_3.ensure_default_data_group"
    flag = "siraj_research.patches.v2_3.set_default_data_group"
    assert ensure in patches, "the A-32 patch must be registered"
    assert lines.index(flag) < lines.index(ensure), "runs after the flagging patch"
