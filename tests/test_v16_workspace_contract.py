"""The workspace's contract with the Frappe v16.65 desk.

The desk treats a workspace as data: a list of blocks in `content`, one row
per widget in the matching child table, and a row in `links` for every card.
A block whose name does not match a row renders nothing; a quick list whose
filter names a field the DocType does not have renders an error; a chart whose
`group_by_based_on` is stale draws nothing. None of that raises on import — it
is discovered by the first person who opens the page.

These checks run pure-Python in CI against the *shipped* files, so the page is
validated before `bench migrate` ever imports it. The reference shapes are
taken from Frappe v16.65.0:

  frappe/desk/doctype/workspace/workspace.json           (fields, types)
  frappe/public/js/frappe/views/workspace/blocks/*.js    (block names, cols)
  frappe/desk/doctype/workspace_quick_list/*.json        (filter, label)
  frappe/desk/doctype/workspace_custom_block/*.json      (label, name)
  frappe/desk/doctype/workspace_link/workspace_link.json (icon, description,
                                                          link_count)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research"
MODULE = APP / "siraj_research"
WS_PATH = MODULE / "workspace" / "siraj_research" / "siraj_research.json"

ICON_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

# `frappe/public/js/frappe/views/workspace/blocks/index.js` registers exactly
# these block types. A typo is silently dropped by the editor at render time.
BLOCK_TYPES = {
    "card",
    "chart",
    "custom_block",
    "header",
    "number_card",
    "onboarding",
    "paragraph",
    "quick_list",
    "shortcut",
    "spacer",
}

# Blocks that name a widget row, and the data key that carries the name.
WIDGET_BLOCKS = {
    "card": "card_name",
    "chart": "chart_name",
    "custom_block": "custom_block_name",
    "number_card": "number_card_name",
    "onboarding": "onboarding_name",
    "quick_list": "quick_list_name",
    "shortcut": "shortcut_name",
}

# The v16.65 `Workspace.indicator_color` Select options.
INDICATOR_COLORS = {
    "green", "cyan", "blue", "orange", "yellow", "gray", "grey", "red",
    "pink", "darkgrey", "purple", "light-blue",
}

# The item types a v16 sidebar may offer a site or user when it narrows them.
KNOWN_ITEM_TYPES = {
    "DocType", "Page", "Report", "Workspace", "Dashboard", "URL",
    "Section", "Spacer", "View",
}

SIRAJ_ROLES = {
    "SIRAJ Viewer",
    "SIRAJ Researcher",
    "SIRAJ Reviewer",
    "SIRAJ Administrator",
}


def _workspace() -> dict:
    return json.loads(WS_PATH.read_text(encoding="utf-8"))


def _workspaces() -> list[dict]:
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted((MODULE / "workspace").glob("*/*.json"))]


def _blocks(workspace: dict) -> list[dict]:
    content = workspace.get("content")
    assert isinstance(content, str), "v16 requires `content` to be a JSON string"
    blocks = json.loads(content)
    assert isinstance(blocks, list), "v16 throws unless `content` parses to a list"
    return blocks


def _doctypes() -> dict[str, dict]:
    found = {}
    for path in (MODULE / "doctype").glob("*/*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("doctype") == "DocType" and doc.get("name"):
            found[doc["name"]] = doc
    return found


def _fields(doctype: str) -> dict[str, dict]:
    return {f["fieldname"]: f for f in _doctypes()[doctype].get("fields", [])}


def _module_records(kind: str) -> dict[str, dict]:
    records = {}
    for path in (MODULE / kind).glob("*/*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("name"):
            records[doc["name"]] = doc
    return records


def _parse_filters(raw: str | None) -> list[list]:
    if raw in (None, "", "[]"):
        return []
    parsed = json.loads(raw)
    assert isinstance(parsed, list), f"filters are not a list: {raw!r}"
    return parsed


def _assert_filters_resolve(doctype: str, raw: str | None, where: str) -> None:
    fields = _fields(doctype)
    for row in _parse_filters(raw):
        assert isinstance(row, list) and len(row) == 4, f"{where}: {row!r} is not [doctype, field, op, value]"
        target, fieldname, _operator, _value = row
        assert target == doctype, f"{where}: filter targets {target!r}, not {doctype!r}"
        assert fieldname in fields, f"{where}: {doctype} has no field {fieldname!r}"


# ------------------------------------------------------------------ metadata

def test_workspace_carries_the_v16_metadata():
    workspace = _workspace()
    assert workspace["doctype"] == "Workspace"
    assert workspace["type"] == "Workspace"
    assert workspace["standard"] == 1, "a shipped workspace is standard: it is app content"
    assert workspace["public"] == 1
    assert workspace["is_hidden"] == 0
    assert workspace["for_user"] == ""
    assert workspace["module"] == "Siraj Research"
    assert workspace["icon"] and ICON_NAME.match(workspace["icon"])
    assert workspace["indicator_color"] in INDICATOR_COLORS
    assert workspace["sequence_id"] > 0
    assert workspace["link_type"] in {"DocType", "Page", "Report"}
    assert isinstance(workspace.get("roles"), list)


def test_functional_workspaces_are_standard_and_have_importable_paths():
    expected = {
        "Siraj Research", "Registry", "Events", "Geography", "Operations",
        "Reference Data", "Administration", "Insights", "Research Operations",
    }
    pages = _workspaces()
    assert {page["name"] for page in pages} == expected
    for path in (MODULE / "workspace").glob("*/*.json"):
        page = json.loads(path.read_text(encoding="utf-8"))
        assert page["doctype"] == "Workspace" and page["standard"] == 1
        assert page["public"] == 1 and page["module"] == "Siraj Research"
        assert path.parent.name == path.stem == re.sub(r"[^a-z0-9]+", "_", page["name"].lower()).strip("_")


def test_workspace_changes_are_force_synced_after_migrate():
    """Existing Desk rows may have a newer DB modified timestamp than shipped JSON."""
    import ast

    source = (APP / "setup" / "install.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "sync_app_navigation")
    constants = {node.value for node in ast.walk(function) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    assert {"workspace", "sidebar"} <= constants
    assert any(isinstance(node, ast.Call) and getattr(node.func, "id", "") == "import_file_by_path" and any(k.arg == "force" for k in node.keywords) for node in ast.walk(function))
    hooks = (APP / "hooks.py").read_text(encoding="utf-8")
    assert '"siraj_research.setup.install.sync_app_navigation"' in hooks


def test_insights_workspace_surfaces_real_reports_metrics_and_all_charts():
    """The analytics hub offers direct report launches and complete coverage."""
    insights = next(page for page in _workspaces() if page["name"] == "Insights")
    reports = _module_records("report")
    cards = _module_records("number_card")
    charts = _module_records("dashboard_chart")

    report_shortcuts = [row for row in insights.get("shortcuts") or [] if row["type"] == "Report"]
    assert {row["link_to"] for row in report_shortcuts} == {
        "Entity Relationship Graph", "Data Quality & Verification Summary", "Military Force Structure"
    }
    for row in report_shortcuts:
        assert row["link_to"] in reports
        assert row.get("icon") and ICON_NAME.match(row["icon"])

    expected_metrics = {
        "Total Institutions", "Total Relationships", "Total Military Units",
        "Total Admin Boundaries", "Total Gazetteer Places", "Total Boundary Datasets",
    }
    assert {row["number_card_name"] for row in insights["number_cards"]} == expected_metrics
    assert expected_metrics <= cards.keys()
    assert {row["chart_name"] for row in insights["charts"]} == charts.keys()


def test_workspace_links_its_module_onboarding():
    workspace = _workspace()
    name = workspace.get("module_onboarding")
    assert name == "SIRAJ Research Setup"
    shipped = _module_records("module_onboarding")
    assert name in shipped, "module_onboarding must name a shipped Module Onboarding"
    assert shipped[name]["module"] == "Siraj Research"


def test_onboarding_marks_advanced_steps_optional():
    shipped = _module_records("module_onboarding")["SIRAJ Research Setup"]
    steps = {row["step"]: row for row in shipped["steps"]}
    assert len(steps) == len(shipped["steps"]), "duplicate steps in the onboarding"
    for row in shipped["steps"]:
        assert row.get("is_optional") in (0, 1)

    required = {name for name, row in steps.items() if not row["is_optional"]}
    optional = {name for name, row in steps.items() if row["is_optional"]}
    # Core setup must hold completion; advanced capabilities must not.
    assert {
        "Open the SIRAJ workspace",
        "Configure SIRAJ Settings",
        "Configure Geo Settings",
        "Register a Person",
        "Create your first Source",
        "Add an organization",
        "Add an event",
        "Add a Place",
    } <= required
    assert {
        "Add a military unit",
        "Add a relationship",
        "Set up imports and supporting data",
        "Try the map search",
        "Review data quality",
    } <= optional


# -------------------------------------------------------------------- blocks

def test_every_block_is_a_known_v16_block_with_a_valid_grid_span():
    for workspace in _workspaces():
        seen = set()
        for block in _blocks(workspace):
            assert block.get("type") in BLOCK_TYPES, f"{workspace['name']}: unknown block {block.get('type')!r}"
            data = block.get("data")
            assert isinstance(data, dict), block
            block_id = block.get("id")
            assert block_id and block_id not in seen, f"{workspace['name']}: duplicate/empty block id {block_id!r}"
            seen.add(block_id)
            col = data.get("col")
            assert isinstance(col, int) and 1 <= col <= 12, f"{block_id}: col {col!r}"

def test_widget_rows_fill_the_twelve_column_grid():
    """No content row may overflow the 12-column grid on any functional page."""
    for workspace in _workspaces():
        used = 0
        for block in _blocks(workspace):
            col = (block.get("data") or {})["col"]
            if col == 12:
                used = 0
                continue
            used += col
            assert used <= 12, f"{workspace['name']}/{block.get('id')}: row overflows"
            if used == 12:
                used = 0

def test_every_content_block_renders_a_shipped_widget():
    number_cards = set(_module_records("number_card"))
    charts = set(_module_records("dashboard_chart"))
    onboardings = set(_module_records("module_onboarding"))
    for workspace in _workspaces():
        records = {
            "shortcut": {row["label"] for row in workspace.get("shortcuts") or []},
            "number_card": number_cards,
            "chart": charts,
            "quick_list": {row["label"] for row in workspace.get("quick_lists") or []},
            "custom_block": {row["label"] for row in workspace.get("custom_blocks") or []},
            "onboarding": onboardings,
            "card": {row["label"] for row in workspace.get("links") or [] if row.get("type") == "Card Break"},
        }
        for block in _blocks(workspace):
            typ = block["type"]
            key = WIDGET_BLOCKS.get(typ)
            if key:
                assert key in block["data"], f"{workspace['name']}/{block['id']}: {key} missing"
                assert block["data"][key] in records[typ], f"{workspace['name']}/{block['id']}: unresolved {typ} {block['data'][key]!r}"

def test_every_widget_row_is_rendered_once():
    keys = {"shortcut":"shortcut_name","number_card":"number_card_name","chart":"chart_name","quick_list":"quick_list_name","custom_block":"custom_block_name","card":"card_name"}
    for workspace in _workspaces():
        rendered = {typ: [] for typ in keys}
        for block in _blocks(workspace):
            typ = block["type"]
            if typ in keys:
                rendered[typ].append(block["data"][keys[typ]])
        rows = {
            "shortcut":[r["label"] for r in workspace.get("shortcuts") or []],
            "number_card":[r["number_card_name"] for r in workspace.get("number_cards") or []],
            "chart":[r["chart_name"] for r in workspace.get("charts") or []],
            "quick_list":[r["label"] for r in workspace.get("quick_lists") or []],
            "custom_block":[r["label"] for r in workspace.get("custom_blocks") or []],
            "card":[r["label"] for r in workspace.get("links") or [] if r.get("type") == "Card Break"],
        }
        for typ, expected in rows.items():
            assert sorted(rendered[typ]) == sorted(expected), f"{workspace['name']} {typ}: rendered {rendered[typ]} != rows {expected}"

def test_homepage_is_an_operational_overview_not_the_full_catalogue():
    workspace = _workspace()
    types = [block["type"] for block in _blocks(workspace)]
    assert {"header", "paragraph", "onboarding", "shortcut", "number_card", "custom_block"} <= set(types)
    assert "quick_list" not in types and "card" not in types, "large queues and catalogue cards belong on functional pages"
    assert len(workspace.get("shortcuts") or []) <= 8
    assert len(workspace.get("number_cards") or []) <= 8

def test_quick_lists_resolve_their_doctype_and_filter_fields():
    doctypes = _doctypes()
    for workspace in _workspaces():
        labels = set()
        for row in workspace.get("quick_lists") or []:
            label = row["label"]
            assert label and label not in labels, f"{workspace['name']}: duplicate quick list {label!r}"
            labels.add(label)
            assert row["document_type"] in doctypes, row
            _assert_filters_resolve(row["document_type"], row.get("quick_list_filter"), label)

def test_shortcuts_carry_icons_and_a_resolvable_count_filter():
    workspace = _workspace()
    doctypes = _doctypes()
    labels = set()
    for row in workspace.get("shortcuts") or []:
        label = row["label"]
        assert label and label not in labels, f"duplicate shortcut label: {label!r}"
        labels.add(label)
        assert row.get("icon") and ICON_NAME.match(row["icon"]), row
        assert row["type"] in {"DocType", "Report", "Page", "Dashboard", "URL"}
        if row["type"] == "DocType":
            assert row["link_to"] in doctypes, row
            # The desk shows `count` and applies the same filters on click.
            assert "stats_filter" in row, f"{label}: a DocType shortcut needs stats_filter"
            _assert_filters_resolve(row["link_to"], row["stats_filter"], label)
            assert row.get("doc_view") in {
                None, "", "List", "Report Builder", "Dashboard", "Tree",
                "New", "Calendar", "Kanban", "Image",
            }, row


def test_operational_backlog_cards_match_their_action_queues():
    home = _workspace()
    queues = next(page for page in _workspaces() if page["name"] == "Research Operations")
    cards = _module_records("number_card")
    quick_lists = {row["label"]: row for row in queues.get("quick_lists") or []}
    expected = {
        "Events Missing a Place": ("Siraj Event", '[["Siraj Event","place","is","not set"]]', "Events without a place"),
        "Datasets In Flight": ("Boundary Dataset", '[["Boundary Dataset","import_status","in",["Pending","Queued","Running"]]]', "Datasets in flight"),
    }
    card_refs = {row["number_card_name"] for row in home.get("number_cards") or []}
    for label, (doctype, filters, queue_label) in expected.items():
        card = cards[label]
        assert label in card_refs
        assert card["document_type"] == doctype and card["filters_json"] == filters
        assert card["show_percentage_stats"] == 0
        assert quick_lists[queue_label]["document_type"] == doctype
        assert quick_lists[queue_label]["quick_list_filter"] == filters
    assert not queues.get("number_cards"), "do not duplicate home backlog indicators in the queue hub"

def test_number_cards_resolve_and_filter_real_fields():
    cards = _module_records("number_card")
    doctypes = _doctypes()
    home = _workspace()
    assert {row["number_card_name"] for row in home.get("number_cards") or []} == {
        "Persons in Review", "Sources to Assess", "Events Missing a Place", "Datasets In Flight",
        "Total Persons", "Total Places", "Total Events", "Total Sources",
    }
    for workspace in _workspaces():
        for row in workspace.get("number_cards") or []:
            name = row["number_card_name"]
            assert name in cards, name
            card = cards[name]
            assert card["document_type"] in doctypes, name
            assert card["function"] in {"Count", "Sum", "Average", "Minimum", "Maximum"}
            assert card.get("is_standard") == 1 and card.get("module") == "Siraj Research"
            _assert_filters_resolve(card["document_type"], card.get("filters_json"), name)

def test_charts_group_by_a_real_field_and_ship_as_standard():
    charts = _module_records("dashboard_chart")
    doctypes = _doctypes()
    for workspace in _workspaces():
        for row in workspace.get("charts") or []:
            name = row["chart_name"]
            assert name in charts, name
            chart = charts[name]
            assert chart["document_type"] in doctypes, name
            assert chart.get("is_standard") == 1 and chart.get("module") == "Siraj Research"
            assert chart.get("empty_state_message"), f"{name}: add the v16 empty state message"
            if chart["chart_type"] == "Group By":
                assert chart.get("group_by_based_on") in _fields(chart["document_type"]), name
            _assert_filters_resolve(chart["document_type"], chart.get("filters_json"), name)

def test_custom_blocks_ship_as_bilingual_app_content():
    workspace = _workspace()
    shipped = _module_records("custom_html_block")
    assert shipped, "no Custom HTML Block shipped under the module"
    referenced = {row["custom_block_name"]: row for row in workspace.get("custom_blocks") or []}
    assert referenced, "the workspace renders no custom block"
    for block_name, row in referenced.items():
        assert block_name in shipped, f"workspace names an unshipped block: {block_name!r}"
        assert row["label"] == block_name, "v16 matches the row by label, not by name"
        block = shipped[block_name]
        assert block.get("private") == 0, "a shared workspace block must not be private"
        roles = {r["role"] for r in block.get("roles") or []}
        assert SIRAJ_ROLES <= roles, f"{block_name}: SIRAJ roles missing: {SIRAJ_ROLES - roles}"
        assert "System Manager" in roles or "Administrator" in roles
        assert block.get("html", "").strip(), block_name
        assert not re.search(r"[\u0600-\u06FF]", block["html"]), "HTML source should not mix Arabic into the English source"
        assert re.search(r"[A-Za-z]{3,}", block["html"]), "the block must carry English source text"
        assert 'data-siraj-i18n=' in block["html"]
        assert "__(source)" in block.get("script", ""), "field-guide text must use Frappe locale translations"
        assert block.get("style", "").strip(), "the shadow DOM needs its own stylesheet"


# -------------------------------------------------------------------- links

def test_every_card_break_describes_itself_and_counts_its_links():
    for workspace in _workspaces():
        links = workspace.get("links") or []
        seen = 0
        while seen < len(links):
            card = links[seen]
            assert card["type"] == "Card Break", (workspace["name"], card)
            assert card.get("description"), f"{card['label']}: a card needs a description"
            assert card.get("icon") and ICON_NAME.match(card["icon"]), card["label"]
            count = 0
            while seen + 1 + count < len(links) and links[seen + 1 + count]["type"] == "Link":
                count += 1
            assert card.get("link_count") == count, f"{card['label']}: expected {count} links"
            seen += count + 1

def test_icon_names_are_lower_case_lucide_style():
    icons = []
    for workspace in _workspaces():
        if workspace.get("icon"):
            icons.append(workspace["icon"])
        icons.extend(row["icon"] for row in workspace.get("shortcuts") or [] if row.get("icon"))
        icons.extend(row["icon"] for row in workspace.get("links") or [] if row.get("icon"))
    for icon in icons:
        assert ICON_NAME.match(icon), f"not a lucide icon name: {icon!r}"

def test_sidebar_declares_the_item_types_it_offers_and_its_editors():
    sidebar = json.loads(
        (MODULE / "sidebar" / "siraj_research" / "siraj_research.json").read_text(encoding="utf-8")
    )
    allowed = {row["item_type"] for row in sidebar.get("allowed_item_types") or []}
    assert allowed, "v16 narrows what layers may add through allowed_item_types"
    assert allowed <= KNOWN_ITEM_TYPES, allowed
    assert {"DocType", "Page", "Report", "Workspace"} <= allowed
    assert "View" not in allowed, "this sidebar ships no View rows"
    for item in sidebar["items"]:
        if item.get("type") == "Link":
            assert item["link_type"] in allowed, (
                f"{item['label']}: {item['link_type']} is not an allowed item type"
            )
    editors = {row["role"] for row in sidebar.get("editor_roles") or []}
    assert "SIRAJ Administrator" in editors


def test_after_migrate_sync_covers_every_widget_the_page_embeds():
    """A widget file edited without a newer `modified` needs the force import.

    Module sync skips a file whose timestamp did not move; the after-migrate
    hook re-imports the widget families with `force=1`. If the page embeds a
    Custom HTML Block but that hook only knows cards and charts, fixing the
    block requires a timestamp bump that is easy to forget.
    """
    import ast

    source = (APP / "setup" / "install.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    kinds = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.For) and isinstance(node.iter, ast.Tuple):
            names = {e.value for e in node.iter.elts if isinstance(e, ast.Constant)}
            if "number_card" in names:
                kinds = names
    assert {"number_card", "dashboard_chart", "custom_html_block"} <= kinds, kinds


def test_widget_rows_are_found_by_the_label_the_block_names():
    """The desk matches a block to its row by `label`, not by the record name.

    `Block.make()` compares `obj.label` with the block's `*_name`, so a row whose
    label drifted from its record name renders an empty block while every name
    still resolves. Blank is safe only where the server falls back to the name.
    """
    workspace = _workspace()
    for row in workspace.get("number_cards") or []:
        label = row.get("label")
        assert label in ("", None, row["number_card_name"]), row
    for row in workspace.get("charts") or []:
        label = row.get("label")
        assert label in ("", None, row["chart_name"]), row
    for row in workspace.get("custom_blocks") or []:
        assert row.get("label") == row["custom_block_name"], row
