"""Dock shortcuts land directly on the selected SIRAJ surface."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research"
DOCK_PATH = APP / "dock" / "siraj_research" / "siraj_research.json"
WORKSPACE_DIR = APP / "siraj_research" / "workspace" / "siraj_research"
EXPECTED = [
    "Home", "SIRAJ Explorer", "SIRAJ Diagnostics", "Registry",
    "Administrative Geography", "Spatial Data", "Military & Operations",
    "Reference Data", "Access & Governance", "Configuration", "Insights",
]


def test_dock_contains_requested_shortcuts_and_direct_targets_in_order():
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    assert dock["doctype"] == "Dock"
    assert dock["standard"] == 1 and dock["app"] == "siraj_research"
    assert [item["title"] for item in dock["items"]] == EXPECTED
    workspace_names = {json.loads(path.read_text(encoding="utf-8"))["name"] for path in WORKSPACE_DIR.glob("*.json")}
    for item in dock["items"]:
        assert item["icon"]
    assert dock["items"][0]["link_type"] == "Workspace"
    assert dock["items"][0]["link_to"] == "Siraj Research"
    assert dock["items"][1]["link_type"] == "URL"
    assert dock["items"][1]["url"] == "/desk/siraj-research/siraj-explorer"
    assert dock["items"][2]["link_type"] == "URL"
    assert dock["items"][2]["url"] == "/desk/siraj-research/siraj-diagnostics"
    for item in dock["items"][3:]:
        assert item["link_type"] == "Workspace"
        assert item["link_to"] == "SIRAJ " + item["title"]
        assert item["link_to"] in workspace_names


def test_dock_does_not_invent_sections_or_override_user_position():
    dock = json.loads(DOCK_PATH.read_text(encoding="utf-8"))
    assert "dock_mode" not in dock
    assert all("dock_mode" not in item for item in dock["items"])
    assert all(item["link_type"] in {"Workspace", "URL"} for item in dock["items"])
