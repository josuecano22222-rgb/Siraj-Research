"""Regression contracts for the Desk page failures reported after v16 rollout."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "siraj_research" / "siraj_research"


def test_explorer_reinstalls_toolbar_on_the_leaflet_lease():
    """The leased Leaflet global may differ from the one present at bundle eval."""
    source = (APP / "page" / "siraj_explorer" / "siraj_explorer.js").read_text(encoding="utf-8")
    lease = source.index("const L = lease.leaflet;")
    install = source.index("window.SirajMapToolbar.install(L)", lease)
    guard = source.index("typeof L.control.sirajToolbar !== 'function'", lease)
    construct = source.index("L.map(this.canvas[0]", lease)
    assert lease < install < guard < construct
    assert "throw new Error('SIRAJ map toolbar did not install on leased Leaflet '" in source


def test_diagnostics_scopes_ui_to_its_mounted_page_and_avoids_duplicate_runs():
    source = (APP / "page" / "siraj_diagnostics" / "siraj_diagnostics.js").read_text(encoding="utf-8")
    assert "runSirajDiagnostics(page.main && page.main[0])" in source
    assert "root.querySelector('#siraj-diag-table tbody')" in source
    assert "if (running) return;" in source
    assert "if (!res || !det) return false;" in source
    assert "document.addEventListener('DOMContentLoaded', runAll)" not in source
