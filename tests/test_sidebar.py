"""Sidebar integrity: the v16 desk shell is curated, resolvable and ordered.

Frappe v16 builds the desk's left sidebar from a ``Sidebar`` document shipped by
the app as JSON at ``<module>/sidebar/<name>/<name>.json``. Without one, the
module's sidebar is computed from whatever the module happens to hold, which
puts seventy-odd DocTypes in alphabetical order. This suite pins the curated
shell: every item must resolve, sections must be well formed, nothing
technical (child tables) may leak in, and the shell must agree with the
workspace about the order of the registry's front doors.

These checks run pure-Python so a broken sidebar fails CI instead of a site.
"""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research" / "siraj_research"
SIDEBAR_PATH = APP / "sidebar" / "siraj_research" / "siraj_research.json"
WORKSPACE_PATH = APP / "workspace" / "siraj_research" / "siraj_research.json"

LINK_TYPES = {"DocType", "Page", "Report", "Workspace", "Dashboard", "URL"}
ITEM_TYPES = {"Link", "Section Break"}
ICON_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
# Sidebar labels are data, not prose: English only, translated at render time.
ARABIC = re.compile(r"[\u0600-\u06FF]")
CATALOGUE = ROOT / "siraj_research" / "translations" / "ar.csv"


def _sidebar() -> dict:
    return json.loads(SIDEBAR_PATH.read_text(encoding="utf-8"))


def _items() -> list[dict]:
    return _sidebar().get("items") or []


def _links() -> list[dict]:
    return [item for item in _items() if item.get("type") == "Link"]


def _sections() -> list[dict]:
    return [item for item in _items() if item.get("type") == "Section Break"]


def _doctypes() -> dict[str, dict]:
    found = {}
    for path in (APP / "doctype").glob("*/*.json"):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if doc.get("doctype") == "DocType" and doc.get("name"):
            found[doc["name"]] = doc
    return found


def _module_names(kind: str) -> set[str]:
    names = set()
    for path in (APP / kind).glob("*/*.json"):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if doc.get("name"):
            names.add(doc["name"])
    return names


def _workspace_links() -> list[dict]:
    workspace = json.loads(WORKSPACE_PATH.read_text(encoding="utf-8"))
    return workspace.get("links") or []


def test_sidebar_ships_where_v16_imports_it():
    """`model/sync.py` walks `<module>/sidebar/<scrub(name)>/<scrub(name)>.json`."""
    assert SIDEBAR_PATH.is_file(), "the app ships no Sidebar document"
    doc = _sidebar()
    assert doc["doctype"] == "Sidebar"
    assert doc["name"] == doc["title"] == "Siraj Research", "v16 names the shell after its title"
    assert doc["module"] == "Siraj Research"
    assert doc["app"] == "siraj_research"
    assert doc["standard"] == 1, "standard means an app file backs this row"
    assert ICON_NAME.match(doc["header_icon"]), doc["header_icon"]
    assert SIDEBAR_PATH.parent.name == "siraj_research"
    assert SIDEBAR_PATH.name == "siraj_research.json"


def test_child_tables_never_appear_in_the_sidebar():
    """Child tables have no list or tree route of their own; a link would 404."""
    tables = {name for name, doc in _doctypes().items() if doc.get("istable")}
    exposed = sorted(
        item["link_to"]
        for item in _links()
        if item.get("link_type") == "DocType" and item["link_to"] in tables
    )
    assert not exposed, f"child tables cannot be sidebar destinations: {exposed}"


def test_every_link_resolves_to_a_shipped_record():
    doctypes = _doctypes()
    pages = _module_names("page")
    reports = _module_names("report")
    workspace = json.loads(WORKSPACE_PATH.read_text(encoding="utf-8"))["name"]

    for item in _links():
        label = item.get("label")
        assert label, item
        assert item.get("link_type") in LINK_TYPES, f"{label}: unknown link_type {item.get('link_type')!r}"
        assert item.get("link_to"), f"{label}: empty link_to"
        if item["link_type"] == "DocType":
            assert item["link_to"] in doctypes, f"{label}: no shipped DocType named {item['link_to']!r}"
        elif item["link_type"] == "Page":
            assert item["link_to"] in pages, f"{label}: no shipped Page named {item['link_to']!r}"
        elif item["link_type"] == "Report":
            assert item["link_to"] in reports, f"{label}: no shipped Report named {item['link_to']!r}"
        elif item["link_type"] == "Workspace":
            assert item["link_to"] == workspace, f"{label}: unknown Workspace {item['link_to']!r}"


def test_sections_are_well_formed():
    for item in _items():
        assert item.get("type") in ITEM_TYPES, f"unknown item type: {item.get('type')!r}"
        assert item.get("hidden") == 0, f"a shipped sidebar item must not be hidden: {item.get('label')!r}"

    default_open = {section["label"]: section for section in _sections()}
    labels = [section["label"] for section in _sections()]
    assert len(labels) == len(set(labels)), f"duplicate section labels: {labels}"

    for section in _sections():
        assert ICON_NAME.match(section.get("icon") or ""), f"{section['label']}: bad icon"
        assert section.get("collapsible") == 1 and section.get("indent") == 1, section["label"]
        assert section.get("child") == 0, section["label"]

    # every section owns at least one link, and every link after the pinned
    # top-level entries belongs to a section
    current = None
    counts = dict.fromkeys(labels, 0)
    for item in _items():
        if item.get("type") == "Section Break":
            current = item["label"]
        elif current:
            counts[current] += 1
            assert item.get("child") == 1, f"{item['label']}: rows under a section are child rows"
            assert item.get("indent") == 0, f"{item['label']}: a child row is not itself indented"
    empty = [label for label, count in counts.items() if count == 0]
    assert not empty, f"sections with no links: {empty}"

    # the registry is the app's front door: it must not start collapsed
    registry = next(iter(default_open))
    assert default_open[registry].get("keep_closed") == 0, "the first section opens by default"


def test_no_duplicate_destinations_or_labels():
    seen, duplicates = set(), []
    for item in _links():
        key = (item.get("link_type"), item.get("link_to"))
        if key in seen:
            duplicates.append(key)
        seen.add(key)
    assert not duplicates, f"duplicate sidebar destinations: {duplicates}"

    labels = [item["label"] for item in _links()]
    duplicates = sorted({label for label in labels if labels.count(label) > 1})
    assert not duplicates, f"duplicate sidebar labels: {duplicates}"


def test_home_explorer_and_diagnostics_lead_the_shell():
    labels = [item.get("label") for item in _items()[:3]]
    assert labels == ["Home", "SIRAJ Explorer", "SIRAJ Diagnostics"], labels
    assert _items()[0]["link_type"] == "Workspace"
    assert _items()[1]["link_type"] == _items()[2]["link_type"] == "Page"
    for item in _items()[:3]:
        assert item.get("icon"), f"{item['label']}: top-level entries carry an icon"


def test_registry_order_matches_the_workspace():
    """The shell and the workspace must not disagree about the registry's order."""
    workspace = _workspace_links()
    break_index = next(i for i, row in enumerate(workspace) if row.get("type") == "Card Break")
    workspace_order = []
    for row in workspace[break_index + 1 :]:
        if row.get("type") == "Card Break":
            break
        if row.get("link_type") == "DocType":
            workspace_order.append(row["link_to"])
    registry = next(section["label"] for section in _sections())
    sidebar_order, inside = [], False
    for item in _items():
        if item.get("type") == "Section Break":
            if inside:
                break
            inside = item["label"] == registry
            continue
        if inside and item.get("link_type") == "DocType":
            sidebar_order.append(item["link_to"])
    assert sidebar_order == workspace_order, (
        f"registry order drifted from the workspace: {sidebar_order} != {workspace_order}"
    )


def test_singles_and_core_navigation_are_reachable():
    singles = {name for name, doc in _doctypes().items() if doc.get("issingle")}
    linked = {item["link_to"] for item in _links()}
    assert singles <= linked, f"settings pages missing from the sidebar: {sorted(singles - linked)}"
    assert {"Person", "Institution", "Place", "Siraj Event", "Relationship", "Source"} <= linked


def test_sidebar_links_are_a_subset_of_the_workspace_links():
    """A DocType reaches the sidebar only after the workspace already lists it."""
    workspace = {
        (row.get("link_type"), row.get("link_to"))
        for row in _workspace_links()
        if row.get("type") == "Link"
    }
    orphans = sorted(
        key
        for key in ((item.get("link_type"), item.get("link_to")) for item in _links())
        if key[0] in {"DocType", "Report"} and key not in workspace
    )
    assert not orphans, f"sidebar destinations the workspace does not list: {orphans}"


def _catalogue_sources() -> set[str]:
    return {
        line.split(",", 1)[0]
        for line in CATALOGUE.read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    }


def test_labels_are_single_language_data_not_bilingual_prose():
    """Frappe translates labels through its catalogue; the data stays English.

    `Sidebar Item.label` is a plain `Data` column and the desk template prints it
    verbatim, so a label carrying both languages would show both to every user in
    every locale. The Arabic belongs in `translations/ar.csv`, applied at render
    (see `public/js/siraj-nav-i18n.js`).
    """
    offending = [item["label"] for item in _items() if ARABIC.search(item["label"] or "") or " · " in item["label"]]
    assert not offending, f"labels must be English only; Arabic belongs in ar.csv: {offending}"


def test_every_label_is_translatable_from_the_catalogue():
    """Each label the desk renders must exist in `translations/ar.csv`."""
    catalogue = _catalogue_sources()
    missing = sorted({item["label"] for item in _items() if item.get("label") not in catalogue})
    assert not missing, (
        "sidebar labels missing from translations/ar.csv (add the Arabic there, not in the JSON): "
        + ", ".join(repr(label) for label in missing)
    )
