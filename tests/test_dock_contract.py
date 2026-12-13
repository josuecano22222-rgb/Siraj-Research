"""Frappe v16 app Dock entries select contextual Sidebar records."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research"
DOCK_PATH = APP / "dock" / "siraj_research" / "siraj_research.json"
SIDEBAR_DIR = APP / "siraj_research" / "sidebar" / "siraj_research"


def test_app_dock_selects_each_contextual_sidebar():
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    assert dock["doctype"] == "Dock"
    assert dock["standard"] == 1 and dock["app"] == "siraj_research"
    assert len(dock["items"]) == 7
    sidebars = {json.loads(path.read_text(encoding="utf-8"))["name"]: json.loads(path.read_text(encoding="utf-8")) for path in SIDEBAR_DIR.glob("*.json")}
    assert {item["link_to"] for item in dock["items"]} <= set(sidebars)
    for item in dock["items"]:
        sidebar = sidebars[item["link_to"]]
        assert item["link_type"] == "Sidebar"
        assert item["title"] in sidebar["title"]
        assert item["icon"] and sidebar["module"] == "Siraj Research"


def test_app_dock_leaves_pinned_or_floating_mode_to_the_user():
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    assert "dock_mode" not in dock
    assert all("dock_mode" not in item for item in dock["items"])
    assert all(item.get("link_type") != "Section" for item in dock["items"])
