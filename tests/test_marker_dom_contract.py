"""Leaflet marker elements must be produced, judged and cleaned up correctly.

Two DOM contracts keep the map honest, and both are easy to break by accident:

1. **Judging.** Leaflet's default marker is an ``<img class="leaflet-marker-icon">``;
   SIRAJ pins are ``divIcon``s. The diagnostics page therefore treats an image
   marker *inside a SIRAJ map* as a defect. It must not treat one found anywhere
   else in the desk as a defect of the page being looked at: Frappe keeps visited
   pages mounted, and other widgets use Leaflet too. The 2026-12-04 run failed
   this row with "1 visible img marker(s): <img src="(empty)"> in no map
   container", which — having no ``.leaflet-container`` ancestor — cannot be a
   pin of ours; the check was blaming the current page for another map's litter.

2. **Cleanup.** A Leaflet marker only ever lives inside ``.leaflet-container``,
   so an image marker outside every container is the leftover of a map torn down
   without ``map.remove()``. ``siraj-compat.js`` sweeps those (recording them in
   ``window.__sirajSweptMarkers`` so the diagnostics page can still report what
   was removed) instead of leaving broken images in the desk.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIAGNOSTICS = ROOT / "siraj_research/siraj_research/page/siraj_diagnostics/siraj_diagnostics.js"
COMPAT = ROOT / "siraj_research/public/js/siraj-compat.js"


def _read(path: Path) -> str:
    assert path.exists(), f"{path} is missing"
    return path.read_text(encoding="utf-8")


def test_image_marker_check_is_scoped_to_siraj_maps():
    source = _read(DIAGNOSTICS)
    assert "inside a SIRAJ map" in source, (
        "the check label must say what is actually being judged, so a red row "
        "does not read as 'this page rendered a broken pin'"
    )
    assert "const hosts = '.siraj-explorer, .sx-canvas, [data-siraj-map]'" in source, (
        "the verdict must be limited to map containers this app owns"
    )
    assert "img.closest(hosts)" in source, "the scoping has to be applied per element"
    # A marker outside every SIRAJ map is reported, not failed.
    assert re.search(r"if \(imgs\.length\) return setRes\(tr, ?true", source), (
        "image markers outside our maps must be reported as a pass with a trace"
    )
    assert "window.__sirajSweptMarkers" in source, (
        "the row should still say how many orphans the compat layer removed"
    )


def test_compat_sweeps_orphaned_markers_and_records_them():
    source = _read(COMPAT)
    assert "function sweepOrphanImageMarkers()" in source, "the sweeper is missing"
    assert "img.closest('.leaflet-container')" in source, (
        "the sweeper must leave every marker that lives in a real map alone"
    )
    assert "window.__sirajSweptMarkers" in source, (
        "swept elements must be recorded so the diagnostics page can report them"
    )
    assert "sweepOrphanImageMarkers();" in source.split("function maintainLeafletGlobals")[1], (
        "the sweeper has to run from the same poll as the icon defaults, or it "
        "never runs on a page without a map"
    )


def test_no_image_marker_is_ever_hand_built():
    """Our code must let Leaflet place markers, not build the element itself.

    The class name legitimately appears in CSS text, in selectors and in the
    sweeper's comparison, so this only flags two real hazards: an ``<img>`` tag
    written out with the class, and an element constructor doing it.
    """

    def strip_comments(source: str) -> str:
        source = re.sub(r"/\*.*?\*/", "", source, flags=re.S)
        return re.sub(r"(?m)//[^\n]*", "", source)

    # A literal only becomes DOM through one of these sinks.
    sinks = re.compile(
        r"innerHTML|insertAdjacentHTML|document\.write|html\s*:|"
        r"createElement|DomUtil\.create|classList\.add"
    )

    offenders = []
    for path in sorted((ROOT / "siraj_research").rglob("*.js")):
        if "/vendor/" in str(path) or "/dist/" in str(path):
            continue
        text = strip_comments(path.read_text(encoding="utf-8"))
        for number, line in enumerate(text.splitlines(), start=1):
            if "leaflet-marker-icon" not in line or not sinks.search(line):
                continue
            offenders.append(f"{path.relative_to(ROOT)}:{number}: builds the element")

    assert not offenders, (
        "Leaflet owns marker elements; hand-building one puts it outside a map "
        f"pane, which is exactly the orphan this contract exists to prevent: {offenders}"
    )
