"""Panel layout: it must scroll visibly, and the dock must not sit on top of it.

Two layout regressions from the 2026-12-04 screenshot:

1. **A panel that grows instead of scrolling.** ``.sx-app-panel`` is bounded by
   ``max-height: calc(100% - 20px)`` and scrolls, but overlay scrollbars hide
   until the pointer is over them, so the panel read as "cut off with no way
   down". It now declares an explicit thin scrollbar, ``scrollbar-gutter:
   stable`` so the width does not jump as blocks fold, and ``overscroll-behavior:
   contain`` so a wheel at the end of the list does not zoom the map.

2. **Chips floating over the panel.** ``.sx-stats-dock`` was ``position:
   absolute; top:10px; z-index:950`` *inside* the map container — 450 above the
   panel (z-index 500) — so the counts covered the panel's fold controls. The
   Explorer now passes a host and the dock renders as its own row under the
   canvas (``.is-docked``, ``position: static``), inside a ``.sx-map-shell`` so
   it stays in the map's grid cell instead of becoming a second column item.

These are source assertions because the CSS is the product here: a media query
or a flex change can silently drop the scrollbar again.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "siraj_research/public/css/siraj-icons.css"
EXPLORER_CSS = ROOT / "siraj_research/public/css/siraj_explorer.css"
ADVANCED_CSS = ROOT / "siraj_research/public/css/siraj-map-advanced.css"
ADVANCED_JS = ROOT / "siraj_research/public/js/siraj-map-advanced.js"
EXPLORER_JS = ROOT / "siraj_research/siraj_research/page/siraj_explorer/siraj_explorer.js"


def _norm(text: str) -> str:
    """Whitespace-free form: CSS formatting must not decide whether a test passes."""
    return re.sub(r"\s+", "", text)


def _css(path: Path, selector: str) -> str:
    text = path.read_text(encoding="utf-8")
    start = text.index(selector)
    end = text.index("}", start)
    return text[start:end]


def test_panel_is_a_fixed_shell_with_one_scroll_region():
    """The panel must not be a single growing, scrolling block.

    It was: one absolutely positioned box with `overflow:auto` and a sticky
    tools bar inside it. Fully expanded, the tools slid over the first section
    header and the sections spilled out of a box with no definite height. The
    shell is now a flex column with `overflow:hidden`, and `.sx-panel-scroll`
    is the only thing that scrolls.
    """
    panel = _norm(_css(ICONS, ".sx-app-panel {"))
    assert "display:flex" in panel
    assert "flex-direction:column" in panel
    assert "overflow:hidden" in panel, (
        "the shell must clip; scrolling belongs to .sx-panel-scroll"
    )
    assert "max-height:calc(100%-20px)" in panel, (
        "the panel must stay bounded to the canvas, not grow past it"
    )

    scroll = _norm(_css(ICONS, ".sx-panel-scroll {"))
    assert "flex:11auto" in scroll, "the scroll region must take the leftover height"
    assert "min-height:0" in scroll, (
        "without min-height:0 a flex child refuses to shrink and spills out"
    )
    assert "overflow-y:auto" in scroll
    assert "scrollbar-gutter:stable" in scroll, (
        "without a stable gutter the content shifts when the bar appears"
    )
    assert "scrollbar-width:thin" in scroll
    assert ".sx-panel-scroll::-webkit-scrollbar" in ICONS.read_text(encoding="utf-8"), (
        "Chrome-on-Windows and Safari hide overlay scrollbars without this"
    )


def test_fold_controls_live_outside_the_scroll_region():
    """Not sticky: sticky inside the scroller is what let it cover a header."""
    rule = _css(EXPLORER_CSS, ".sx-panel-tools {")
    assert "position: sticky" not in rule, (
        "the tools row must be outside the scroll region, not pinned inside it"
    )
    assert "flex: 0 0 auto" in rule
    js = EXPLORER_JS.read_text(encoding="utf-8")
    assert "const panelScroll = $('<div class=\"sx-panel-scroll\"></div>').appendTo(appPanel)" in js
    assert "Collapse.install(panelScroll[0]" in js, (
        "sections must be installed inside the scroll region"
    )
    for section in ("search", "records", "data"):
        marker = f'data-sx-collapse-id="{section}"></div>\').appendTo(panelScroll)'
        assert marker in js, f"the {section} section must be in the scroll region"


def test_folding_wrapper_never_becomes_a_containing_block():
    """`position: relative` on .sx-collapse moved absolutely placed children.

    The search results menu anchors to `.siraj-map-search`; wrapping a block in
    a positioned element would re-anchor anything absolute inside it, which is
    exactly the kind of overlap this file exists to prevent.
    """
    rule = _css(EXPLORER_CSS, ".sx-collapse {")
    assert "position: relative" not in rule
    assert "min-width: 0" in rule


def test_stats_dock_is_docked_under_the_canvas_not_over_the_panel():
    base = _css(ADVANCED_CSS, ".sx-stats-dock {")
    assert "position: absolute" in base and "z-index: 950" in base, (
        "the in-map form is unchanged for the coordinate map"
    )
    docked = _css(ADVANCED_CSS, ".sx-stats-dock.is-docked {")
    assert "position: static" in docked, (
        "the docked form must leave the map's stacking context entirely"
    )
    assert "z-index: auto" in docked
    assert "width: 100%" in docked


def test_explorer_hands_the_dock_its_own_row():
    js = EXPLORER_JS.read_text(encoding="utf-8")
    assert "statsHost: statsHost[0]" in js, "the Explorer must pass a host"
    assert "sx-map-shell" in js, (
        "canvas and dock share a grid cell; a bare sibling would land in the "
        "details column"
    )
    assert ".sx-map-shell > .sx-canvas" in EXPLORER_CSS.read_text(encoding="utf-8")
    assert "is-docked" in ADVANCED_JS.read_text(encoding="utf-8"), (
        "StatsDock must switch style when it has a host"
    )


def test_the_record_caption_is_not_duplicated_in_the_body():
    js = EXPLORER_JS.read_text(encoding="utf-8")
    assert "const activeFilterBar = $('<div class=\"siraj-filter-bar\"></div>')" in js, (
        "the line was moved into the section header summary; appending it again "
        "costs a row of a panel that has none to spare"
    )
    assert "collapseApi.byId.records.setSummary(activeFilterBar.text())" in js, (
        "the summary must still track the filter state"
    )


def test_record_list_scrolls_with_a_visible_bar():
    """The list the user pointed at: it scrolled, but the bar was invisible.

    `style="max-height:30vh; overflow:auto"` renders an overlay scrollbar that
    only appears while hovering — a truncated list with no affordance. The list
    now carries .sx-scroll, which paints a 10px bar and reserves its gutter.
    """
    js = EXPLORER_JS.read_text(encoding="utf-8")
    assert 'class="sx-scroll sx-record-list-scroll"' in js, (
        "the record list must use the scroll utility, not inline overflow"
    )
    assert "maxHeight:'30vh',overflow:'auto'" not in js, (
        "inline overflow:auto is what produced the invisible bar"
    )

    css = EXPLORER_CSS.read_text(encoding="utf-8")
    assert ".sx-record-list-scroll { max-height: 30vh; }" in css
    assert ":is(.sx-scroll, .sx-record-list, .sx-conn-list, .sx-table-wrap)" in css
    assert ".sx-scroll" in css and "::-webkit-scrollbar" in css
    assert "scrollbar-gutter: stable" in css, (
        "rows must not shift sideways the moment the bar appears"
    )
    assert "overscroll-behavior: contain" in css, (
        "a wheel at the end of the list must not scroll the panel or zoom the map"
    )
