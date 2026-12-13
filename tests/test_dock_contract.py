"""The SIRAJ Dock is a selector for focused, directly landing Sidebars."""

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


def test_dock_contains_requested_sections_and_each_targets_its_sidebar():
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    assert dock["doctype"] == "Dock"
    assert dock["standard"] == 1 and dock["app"] == "siraj_research"
    assert [item["title"] for item in dock["items"]] == EXPECTED
    sidebars = {json.loads(p.read_text(encoding="utf-8"))["name"] for p in SIDEBAR_DIR.glob("*.json")}
    assert all(item["link_type"] == "Sidebar" for item in dock["items"])
    assert {item["link_to"] for item in dock["items"]} <= sidebars
    assert all(item.get("icon") for item in dock["items"])


def test_dock_does_not_duplicate_its_sections_as_url_or_workspace_items():
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    assert all("dock_mode" not in item for item in dock["items"])
    assert all(item["link_type"] == "Sidebar" for item in dock["items"])
