"""App Dock to contextual Sidebar contracts for the requested SIRAJ shortcuts."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research" / "siraj_research"
SIDEBAR_DIR = APP / "sidebar" / "siraj_research"
WORKSPACE_DIR = APP / "workspace" / "siraj_research"
DOCK = json.loads((ROOT / "siraj_research/dock/siraj_research/siraj_research.json").read_text(encoding="utf-8"))
CATALOGUE = ROOT / "siraj_research" / "translations" / "ar.csv"
EXPECTED = [
    "Home", "SIRAJ Explorer", "SIRAJ Diagnostics", "Registry",
    "Administrative Geography", "Spatial Data", "Military & Operations",
    "Reference Data", "Access & Governance", "Configuration", "Insights",
]


def records(folder):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def test_requested_dock_items_each_open_their_own_contextual_sidebar():
    sidebars = {s["name"]: s for s in records(SIDEBAR_DIR)}
    workspaces = {w["name"] for w in records(WORKSPACE_DIR)}
    assert [i["title"] for i in DOCK["items"]] == EXPECTED
    for dock_item in DOCK["items"]:
        sidebar = sidebars[dock_item["link_to"]]
        assert sidebar["doctype"] == "Sidebar" and sidebar["standard"] == 1
        assert sidebar["module"] == "Siraj Research"
        links = [r for r in sidebar["items"] if r["type"] == "Link"]
        assert links[0]["link_type"] == "Workspace" and links[0]["link_to"] == "Siraj Research"
        if dock_item["title"] in {"Home", "SIRAJ Explorer", "SIRAJ Diagnostics"}:
            expected_type = "Workspace" if dock_item["title"] == "Home" else "Page"
            expected_target = "Siraj Research" if expected_type == "Workspace" else {
                "SIRAJ Explorer": "siraj-explorer", "SIRAJ Diagnostics": "siraj-diagnostics"
            }[dock_item["title"]]
            assert any(r["link_type"] == expected_type and r["link_to"] == expected_target for r in links)
        else:
            area_workspace = next(r for r in links if r["link_type"] == "Workspace" and r["link_to"] != "Siraj Research")
            assert area_workspace["link_to"] in workspaces


def test_contextual_sidebars_expose_only_valid_destinations():
    doctypes = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in (APP / "doctype").glob("*/*.json")}
    reports = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in (APP / "report").glob("*/*.json")}
    pages = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in (APP / "page").glob("*/*.json")}
    workspaces = {w["name"] for w in records(WORKSPACE_DIR)}
    for sidebar in records(SIDEBAR_DIR):
        assert sidebar["name"] == sidebar["title"]
        for item in sidebar["items"]:
            if item["type"] == "Section Break":
                assert item.get("collapsible") == 1 and item.get("indent") == 1
                continue
            assert item["type"] == "Link" and item["link_to"]
            if item["link_type"] == "DocType":
                assert item["link_to"] in doctypes or item["link_to"] == "Country"
            elif item["link_type"] == "Report": assert item["link_to"] in reports
            elif item["link_type"] == "Page": assert item["link_to"] in pages
            elif item["link_type"] == "Workspace": assert item["link_to"] in workspaces
            else: assert False, f"unsupported sidebar link type: {item['link_type']}"


def test_sidebar_labels_are_english_and_translatable():
    translations = {line.split(',', 1)[0] for line in CATALOGUE.read_text(encoding="utf-8").splitlines() if line and not line.startswith('#')}
    arabic = re.compile(r"[\u0600-\u06FF]")
    missing = []
    for sidebar in records(SIDEBAR_DIR):
        for item in sidebar["items"]:
            label = item.get("label", "")
            assert not arabic.search(label), label
            if label and label not in translations: missing.append(label)
    assert not missing, f"missing Arabic translation source rows: {sorted(set(missing))}"


def test_home_dashboard_remains_distinct_and_each_side_panel_has_content():
    home = json.loads((WORKSPACE_DIR / "siraj_research.json").read_text(encoding="utf-8"))
    assert home["name"] == "Siraj Research" and home["shortcuts"] and home["charts"]
    for dock_item in DOCK["items"]:
        sidebar = next(s for s in records(SIDEBAR_DIR) if s["name"] == dock_item["link_to"])
        assert any(row.get("type") == "Link" for row in sidebar["items"])
