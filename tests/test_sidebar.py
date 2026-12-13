"""SIRAJ module Sidebar and direct Dock destinations."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP_ROOT = ROOT / "siraj_research"
APP = APP_ROOT / "siraj_research"
SIDEBAR_DIR = APP / "sidebar" / "siraj_research"
WORKSPACE_DIR = APP / "workspace" / "siraj_research"
DOCK = json.loads((APP_ROOT / "dock/siraj_research/siraj_research.json").read_text(encoding="utf-8"))
CATALOGUE = APP_ROOT / "translations" / "ar.csv"


def records(folder):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def test_module_sidebar_is_shipped_and_links_to_real_records():
    sidebars = records(SIDEBAR_DIR)
    assert len(sidebars) == 1
    sidebar = sidebars[0]
    assert sidebar["doctype"] == "Sidebar" and sidebar["standard"] == 1
    assert sidebar["name"] == sidebar["title"] == sidebar["module"] == "Siraj Research"
    doctypes = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in (APP / "doctype").glob("*/*.json")}
    pages = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in (APP / "page").glob("*/*.json")}
    workspaces = {w["name"] for w in records(WORKSPACE_DIR)}
    for item in sidebar["items"]:
        if item["type"] == "Section Break":
            assert item.get("collapsible") == 1 and item.get("indent") == 1
            continue
        assert item["type"] == "Link" and item["link_to"]
        if item["link_type"] == "DocType": assert item["link_to"] in doctypes or item["link_to"] == "Country"
        elif item["link_type"] == "Page": assert item["link_to"] in pages
        elif item["link_type"] == "Workspace": assert item["link_to"] in workspaces
        elif item["link_type"] == "Report": assert (APP / "report").exists()
        else: assert False, f"unsupported Sidebar link type: {item['link_type']}"


def test_dock_workspace_entries_open_selected_workspace_not_home():
    workspaces = {w["name"]: w for w in records(WORKSPACE_DIR)}
    for item in DOCK["items"]:
        if item["link_type"] == "Workspace":
            workspace = workspaces[item["link_to"]]
            assert workspace["module"] == "Siraj Research"
            assert item["link_to"] == "Siraj Research" or item["link_to"].startswith("SIRAJ ")
    assert [item["link_to"] for item in DOCK["items"] if item["link_type"] == "Workspace"][0] == "Siraj Research"
    assert all(item["link_type"] != "Sidebar" for item in DOCK["items"]), (
        "Sidebar links open the module's landing route; Workspace/URL entries land directly"
    )


def test_page_shortcuts_point_directly_to_the_requested_pages():
    by_title = {item["title"]: item for item in DOCK["items"]}
    for title, page in (("SIRAJ Explorer", "siraj-explorer"), ("SIRAJ Diagnostics", "siraj-diagnostics")):
        item = by_title[title]
        assert item["link_type"] == "URL"
        assert item["url"] == f"/desk/siraj-research/{page}"


def test_sidebar_labels_are_english_and_translatable():
    translations = {line.split(',', 1)[0] for line in CATALOGUE.read_text(encoding="utf-8").splitlines() if line and not line.startswith('#')}
    arabic = re.compile(r"[\u0600-\u06FF]")
    labels = [r.get("label", "") for sidebar in records(SIDEBAR_DIR) for r in sidebar["items"]]
    assert all(not arabic.search(label) for label in labels)
    missing = sorted({label for label in labels if label and label not in translations})
    assert not missing, f"missing Arabic translations: {missing}"


def test_home_is_the_comprehensive_dashboard_target():
    home = json.loads((WORKSPACE_DIR / "siraj_research.json").read_text(encoding="utf-8"))
    assert home["name"] == "Siraj Research" and home["shortcuts"] and home["charts"]
    linked = {r["link_to"] for r in home["links"] if r.get("type") == "Link" and r.get("link_type") == "DocType"}
    actual = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in (APP / "doctype").glob("*/*.json")}
    assert actual <= linked
