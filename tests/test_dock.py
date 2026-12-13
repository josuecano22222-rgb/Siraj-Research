"""The v16 dock: the app's rail in the desk.

Frappe v16.65 reads an app's navigation from a `Dock` document shipped at the
*app* root — `<app>/dock/<app>/<app>.json`. The dock is the rail the desk draws
beside the sidebar, and `docked_apps()` only returns apps that ship a record (or
that the site has arranged), so an app without one is absent from the rail even
when it ships workspaces and a sidebar.

This suite pins that file and the two hooks that make it reachable: the app
screen route (v16 serves the desk at `/desk`) and `importable_doctypes` (how the
field-guide custom block reaches a site).
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research"
MODULE = APP / "siraj_research"
DOCK_PATH = APP / "dock" / "siraj_research" / "siraj_research.json"
HOOKS_PATH = APP / "hooks.py"

ICON_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LINK_TYPES = {"Sidebar", "Workspace", "URL"}


def _dock() -> dict:
    return json.loads(DOCK_PATH.read_text(encoding="utf-8"))


def _hook_values() -> dict[str, object]:
    """Literal values of the hooks this suite checks, without importing hooks."""
    tree = ast.parse(HOOKS_PATH.read_text(encoding="utf-8"))
    wanted = {"add_to_apps_screen", "importable_doctypes"}
    values: dict[str, object] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id in wanted:
                values[target.id] = ast.literal_eval(node.value)
    return values


def _shipped_names(kind: str) -> set[str]:
    names = set()
    for path in (MODULE / kind).glob("*/*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("name"):
            names.add(doc["name"])
    return names


def test_the_dock_ships_where_v16_imports_it():
    assert DOCK_PATH.is_file(), "the app ships no Dock document"
    assert DOCK_PATH.parent.name == "siraj_research"
    assert DOCK_PATH.name == "siraj_research.json"
    dock = _dock()
    assert dock["doctype"] == "Dock"
    assert dock["name"] == dock["app"] == "siraj_research"
    assert dock["standard"] == 1, "standard means an app file backs this record"
    assert dock["user"] == "", "the app layer is the site layer, not a user's own"
    assert dock.get("mount_on") in (None, ""), "this app is a rail host, not a pin on another rail"


def test_every_dock_entry_opens_something_real():
    dock = _dock()
    sidebars = _shipped_names("sidebar")
    workspaces = _shipped_names("workspace")
    seen = set()
    assert dock.get("items"), "a dock with no entries renders no rail"
    for row in dock["items"]:
        assert row.get("added") == 0 and row.get("hidden") == 0, row
        assert row.get("title"), f"a standard row needs a title of its own: {row}"
        assert row.get("icon") and ICON_NAME.match(row["icon"]), row
        assert row.get("link_type") in LINK_TYPES, row

        if row["link_type"] == "Sidebar":
            assert row.get("link_to") in sidebars, row
            key = (row["link_type"], row["link_to"])
        elif row["link_type"] == "Workspace":
            assert row.get("link_to") in workspaces, row
            key = (row["link_type"], row["link_to"])
        else:
            assert row.get("url"), row
            key = (row["link_type"], row["url"])
        assert key not in seen, f"duplicate dock destination: {key}"
        seen.add(key)


def test_app_dock_is_force_imported_from_its_app_root_file():
    source = (APP / "setup" / "install.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "sync_app_navigation")
    constants = {node.value for node in ast.walk(function) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    assert "dock" in constants
    assert any(
        isinstance(node, ast.Call)
        and getattr(node.func, "attr", getattr(node.func, "id", "")) == "get_app_path"
        and any(isinstance(arg, ast.Constant) and arg.value == "siraj_research" for arg in node.args)
        for node in ast.walk(function)
    ), "Dock lives at the app root, unlike module-rooted Workspace and Sidebar exports"
    assert any(
        isinstance(node, ast.Call)
        and getattr(node.func, "id", "") == "import_file_by_path"
        and any(keyword.arg == "force" for keyword in node.keywords)
        for node in ast.walk(function)
    ), "force-import the Dock so a stale standard row cannot leave users with the old one-entry rail"


def test_home_dock_entry_lands_on_the_home_workspace():
    first = _dock()["items"][0]
    assert first["link_type"] == "Sidebar"
    assert first["link_to"] == "SIRAJ Home Navigation"
    assert first["title"] == "Home"
    sidebar = json.loads((MODULE / "sidebar" / "siraj_research" / "siraj_home_navigation.json").read_text(encoding="utf-8"))
    assert sidebar["items"][0]["link_type"] == "Workspace"
    assert sidebar["items"][0]["link_to"] == "Siraj Research"


def test_every_non_home_dock_entry_lands_on_its_own_shortcut_not_home():
    for dock_item in _dock()["items"][1:]:
        sidebar = json.loads((MODULE / "sidebar" / "siraj_research" / (dock_item["link_to"].lower().replace("&", "and").replace(" ", "_") + ".json")).read_text(encoding="utf-8"))
        first = next(row for row in sidebar["items"] if row["type"] == "Link")
        assert first["link_type"] != "Workspace" or first["link_to"] != "Siraj Research"
        if dock_item["title"] in {"SIRAJ Explorer", "SIRAJ Diagnostics"}:
            assert first["link_type"] == "Page"


def test_apps_screen_uses_the_v16_desk_route():
    hooks = _hook_values()
    apps = hooks["add_to_apps_screen"]
    assert isinstance(apps, list) and apps
    entry = apps[0]
    assert entry["name"] == "siraj_research"
    assert entry["title"] == "Siraj Research"
    assert entry["route"].startswith("/desk/"), (
        "v16 serves the desk at /desk; /app is only a compatibility redirect"
    )
    assert entry["route"] == "/desk/siraj-research"
    assert entry["logo"] == "/assets/siraj_research/images/siraj-app-mark.png"
    assert (APP / "public" / "images" / "siraj-app-mark.png").is_file()


def test_importable_doctypes_carry_the_workspace_content():
    doctypes = _hook_values()["importable_doctypes"]
    assert isinstance(doctypes, list)
    assert {"Number Card", "Dashboard Chart", "Custom HTML Block"} <= set(doctypes), (
        "the workspace's widgets and field guide must reach a site through module sync"
    )


def test_field_guide_is_reachable_from_the_workspace_and_the_hook():
    workspace = json.loads(
        (MODULE / "workspace" / "siraj_research" / "siraj_research.json").read_text(
            encoding="utf-8"
        )
    )
    rows = workspace.get("custom_blocks") or []
    assert rows, "the workspace renders no custom block"
    shipped = _shipped_names("custom_html_block")
    for row in rows:
        assert row["custom_block_name"] in shipped
    assert "Custom HTML Block" in _hook_values()["importable_doctypes"]
