"""Frappe v16 Dock sections map to non-overlapping, focused Sidebars."""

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
EXPECTED = [
    "Home", "SIRAJ Explorer", "SIRAJ Diagnostics", "Registry",
    "Administrative Geography", "Spatial Data", "Military & Operations",
    "Reference Data", "Access & Governance", "Configuration", "Insights",
]


def records(folder):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def test_each_dock_section_selects_its_own_sidebar_and_direct_landing():
    sidebars = {s["name"]: s for s in records(SIDEBAR_DIR)}
    assert [item["title"] for item in DOCK["items"]] == EXPECTED
    assert all(item["link_type"] == "Sidebar" for item in DOCK["items"])
    for dock_item in DOCK["items"]:
        sidebar = sidebars[dock_item["link_to"]]
        assert sidebar["doctype"] == "Sidebar" and sidebar["standard"] == 1
        assert sidebar["module"] == "Siraj Research"
        links = [r for r in sidebar["items"] if r["type"] == "Link"]
        assert links, dock_item["title"]
        section_labels = [r["label"] for r in sidebar["items"] if r["type"] == "Section Break"]
        assert len(section_labels) == len(set(section_labels))
        assert not set(section_labels) & set(EXPECTED), "Do not repeat Dock section names inside the Sidebar."
        current_section = None
        for row in sidebar["items"]:
            if row["type"] == "Section Break":
                current_section = row["label"]
                assert row.get("collapsible") == 1 and row.get("indent") == 1
            elif current_section:
                assert row.get("child") == 1 and row.get("link_type") in {"DocType", "Report"}
        if dock_item["title"] == "Home":
            assert len(links) == 1
            assert links[0]["link_type"] == "Workspace" and links[0]["link_to"] == "Siraj Research"
        elif dock_item["title"] in {"SIRAJ Explorer", "SIRAJ Diagnostics"}:
            assert len(links) == 1 and links[0]["link_type"] == "Page"
            assert links[0]["link_to"] == {"SIRAJ Explorer":"siraj-explorer","SIRAJ Diagnostics":"siraj-diagnostics"}[dock_item["title"]]
        else:
            assert links[0]["link_type"] in {"DocType", "Report"}, (
                "Selecting a section should land on its own first data destination, not Home."
            )


def test_functional_sidebar_shortcuts_are_disjoint_and_cover_navigable_doctypes():
    actual = {}
    child_tables = set()
    for path in (APP / "doctype").glob("*/*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("istable"):
            child_tables.add(doc["name"])
        else:
            actual[doc["name"]] = doc
    seen = []
    for sidebar in records(SIDEBAR_DIR):
        for item in sidebar["items"]:
            if item.get("link_type") == "DocType":
                assert item["link_to"] in actual or item["link_to"] == "Country"
                assert item["link_to"] not in child_tables, f"child table exposed as standalone shortcut: {item['link_to']}"
                seen.append(item["link_to"])
    assert len(seen) == len(set(seen)), f"record shortcuts duplicated across Dock sections: {seen}"
    assert set(seen) == set(actual) | {"Country"}, f"Sidebar coverage gap: {sorted((set(actual) | {'Country'}) - set(seen))}"


def test_reports_belong_only_to_insights_sidebar():
    sidebars = {s["name"]: s for s in records(SIDEBAR_DIR)}
    insight = sidebars["SIRAJ Insights"]
    linked = [r["link_to"] for r in insight["items"] if r.get("link_type") == "Report"]
    reports = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in (APP / "report").glob("*/*.json")}
    assert set(linked) == reports
    assert len(linked) == len(reports)


def test_home_has_its_own_dashboard_shortcuts_and_other_shortcuts_stay_in_bars():
    home = json.loads((WORKSPACE_DIR / "siraj_research.json").read_text(encoding="utf-8"))
    assert home["shortcuts"] and home["charts"]
    assert home["links"] == [], "domain sections and DocType catalogue belong in their Dock Sidebars"


def test_sidebar_labels_are_english_and_translatable():
    translations = {line.split(',', 1)[0] for line in CATALOGUE.read_text(encoding="utf-8").splitlines() if line and not line.startswith('#')}
    arabic = re.compile(r"[\u0600-\u06FF]")
    labels = [r.get("label", "") for sidebar in records(SIDEBAR_DIR) for r in sidebar["items"]]
    assert all(not arabic.search(label) for label in labels)
    missing = sorted({label for label in labels if label and label not in translations})
    assert not missing, f"missing Arabic translations: {missing}"
