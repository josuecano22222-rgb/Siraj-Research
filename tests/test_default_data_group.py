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

    ``search_link`` and list views order by the DocType's ``sort_field``, so
    ``is_default desc, modified desc`` is what moves the default to the top
    of an expanded link dropdown instead of the bottom.
    """
    doc = json.loads((DOCTYPE_DIR / "data_group.json").read_text(encoding="utf-8"))
    field = next(f for f in doc["fields"] if f.get("fieldname") == "is_default")
    assert field["fieldtype"] == "Check"
    assert "is_default" in doc["field_order"]
    assert doc["sort_field"] == "is_default desc, modified desc"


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
