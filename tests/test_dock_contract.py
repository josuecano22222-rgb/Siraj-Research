"""The Frappe v16 app Dock selects Siraj's contextual Sidebar.

Dock positioning (Pinned/Floating) is a native per-user Frappe Desk setting;
the app should supply the dock contents, not override that preference.
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research"
DOCK_PATH = APP / "dock" / "siraj_research" / "siraj_research.json"
SIDEBAR_PATH = APP / "siraj_research" / "sidebar" / "siraj_research" / "siraj_research.json"


def test_app_dock_opens_the_contextual_sidebar():
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    sidebar = json.loads(SIDEBAR_PATH.read_text(encoding="utf-8"))

    assert dock["doctype"] == "Dock"
    assert dock["standard"] == 1 and dock["app"] == "siraj_research"
    assert len(dock["items"]) == 1
    item = dock["items"][0]
    assert item["link_type"] == "Sidebar"
    assert item["link_to"] == sidebar["name"]
    assert item["title"] == "SIRAJ Research"
    assert item["icon"]


def test_app_dock_leaves_pinned_or_floating_mode_to_the_user():
    """Dock location is per-user Frappe UX, not an app-level content option."""
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    assert "dock_mode" not in dock
    assert all("dock_mode" not in item for item in dock["items"])
