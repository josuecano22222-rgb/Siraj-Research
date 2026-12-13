"""Frappe-native navigation contract: app Dock -> contextual Sidebars -> Workspaces."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research" / "siraj_research"
SIDEBAR_DIR = APP / "sidebar" / "siraj_research"
WORKSPACE_DIR = APP / "workspace" / "siraj_research"
DOCK = json.loads((ROOT / "siraj_research/dock/siraj_research/siraj_research.json").read_text(encoding="utf-8"))
CATALOGUE = ROOT / "siraj_research" / "translations" / "ar.csv"


def records(folder):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def test_each_dock_area_has_an_independent_same_module_sidebar_and_workspace():
    sidebars = {s["name"]: s for s in records(SIDEBAR_DIR)}
    workspaces = {w["name"]: w for w in records(WORKSPACE_DIR)}
    assert len(DOCK["items"]) == 7
    sidebars = {key: sidebars[key] for key in {item["link_to"] for item in DOCK["items"]}}
    assert len(sidebars) == 7
    for item in DOCK["items"]:
        sidebar = sidebars[item["link_to"]]
        assert sidebar["doctype"] == "Sidebar" and sidebar["standard"] == 1
        assert sidebar["module"] == "Siraj Research"
        links = [r for r in sidebar["items"] if r["type"] == "Link"]
        home = next(r for r in links if r.get("label") == "Home")
        assert home["link_type"] == "Workspace" and home["link_to"] == "Siraj Research"
        area = next(r for r in links if r.get("link_to") == sidebar["title"])
        assert area["link_type"] == "Workspace" and area["link_to"] in workspaces


def test_contextual_sidebars_expose_only_valid_destinations():
    doctypes = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in (APP / "doctype").glob("*/*.json")}
    reports = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in (APP / "report").glob("*/*.json")}
    workspaces = {w["name"] for w in records(WORKSPACE_DIR)}
    all_links = []
    for sidebar in records(SIDEBAR_DIR):
        assert sidebar["name"] == sidebar["title"]
        for item in sidebar["items"]:
            if item["type"] == "Section Break":
                assert item.get("collapsible") == 1 and item.get("indent") == 1
                continue
            assert item["type"] == "Link" and item["link_to"]
            all_links.append((item["link_type"], item["link_to"]))
            if item["link_type"] == "DocType": assert item["link_to"] in doctypes
            if item["link_type"] == "Report": assert item["link_to"] in reports
            if item["link_type"] == "Workspace": assert item["link_to"] in workspaces
    assert all_links


def test_navigation_labels_are_english_and_translatable():
    translations = {line.split(',', 1)[0] for line in CATALOGUE.read_text(encoding="utf-8").splitlines() if line and not line.startswith('#')}
    arabic = re.compile(r"[\u0600-\u06FF]")
    missing = []
    for sidebar in records(SIDEBAR_DIR):
        for item in sidebar["items"]:
            label = item.get("label", "")
            assert not arabic.search(label), label
            if label and label not in translations: missing.append(label)
    assert not missing, f"missing Arabic translation source rows: {sorted(set(missing))}"


def test_home_is_distinct_from_module_area_navigation():
    home = json.loads((WORKSPACE_DIR / "siraj_research.json").read_text(encoding="utf-8"))
    assert home["name"] == "Siraj Research" and home["shortcuts"] and home["charts"]
    assert all(item["link_to"] != home["name"] for item in DOCK["items"])
