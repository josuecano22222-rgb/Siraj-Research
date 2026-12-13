"""Frappe v16 Dock shortcuts select contextual Sidebars for the SIRAJ app."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research"
DOCK_PATH = APP / "dock" / "siraj_research" / "siraj_research.json"
SIDEBAR_DIR = APP / "siraj_research" / "sidebar" / "siraj_research"
EXPECTED = [
    "Home", "SIRAJ Explorer", "SIRAJ Diagnostics", "Registry",
    "Administrative Geography", "Spatial Data", "Military & Operations",
    "Reference Data", "Access & Governance", "Configuration", "Insights",
]


def test_dock_contains_requested_shortcuts_in_order_and_selects_sidebars():
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    assert dock["doctype"] == "Dock"
    assert dock["standard"] == 1 and dock["app"] == "siraj_research"
    assert [item["title"] for item in dock["items"]] == EXPECTED
    sidebars = {json.loads(path.read_text(encoding="utf-8"))["name"]: json.loads(path.read_text(encoding="utf-8")) for path in SIDEBAR_DIR.glob("*.json")}
    for item in dock["items"]:
        assert item["link_type"] == "Sidebar"
        assert item["link_to"] in sidebars
        sidebar = sidebars[item["link_to"]]
        assert sidebar["title"] == sidebar["name"]
        assert item["icon"] and sidebar["module"] == "Siraj Research"


def test_dock_does_not_invent_sections_or_override_user_position():
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    assert "dock_mode" not in dock
    assert all("dock_mode" not in item for item in dock["items"])
    assert all(item["link_type"] == "Sidebar" for item in dock["items"])
