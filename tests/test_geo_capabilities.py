# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Capability split between shapely, pyproj and pyogrio.

A real bench with *only* shapely installed exported an empty browser package
and failed every point resolution with
``server missing geospatial libs: pyproj,pyogrio (preferred) or fiona`` — for a
code path that reads stored WKB and does point-in-polygon, i.e. shapely's whole
job. `pyproj` is for other CRSs and `pyogrio`/`fiona` for reading SHP/GPKG
files; neither is needed to resolve a click or to pack the offline index.

These tests pin the split, and the wiring: the read paths must ask
``geometry_ok``, while the upload path keeps the strict ``deps_ok``.
"""

from pathlib import Path

import pytest

from siraj_research import geo_capabilities as caps

ROOT = Path(__file__).resolve().parents[1]


def _source(relative: str) -> str:
    return (ROOT / relative).read_text(encoding="utf-8")


# -- the matrix --------------------------------------------------------------

def test_geometry_needs_only_shapely():
    assert caps.geometry_missing(True) == []
    assert caps.geometry_missing(False) == ["shapely"]


def test_io_backend_is_an_alternative_not_a_conjunction():
    assert caps.io_backend_missing("pyogrio") == []
    assert caps.io_backend_missing("fiona") == []
    assert caps.io_backend_missing(None) == ["pyogrio (preferred) or fiona"]


def test_upload_needs_all_three():
    assert caps.upload_missing(True, True, "pyogrio") == []
    assert caps.upload_missing(True, False, "pyogrio") == ["pyproj"]
    assert caps.upload_missing(True, True, None) == ["pyogrio (preferred) or fiona"]
    assert caps.upload_missing(False, False, None) == [
        "shapely", "pyproj", "pyogrio (preferred) or fiona"]


@pytest.mark.parametrize("shapely_present", [True, False])
@pytest.mark.parametrize("pyproj_present", [True, False])
@pytest.mark.parametrize("backend", ["pyogrio", "fiona", None])
def test_upload_requirement_is_a_superset_of_geometry(shapely_present, pyproj_present, backend):
    """Whatever geometry needs, an upload needs too — never the reverse."""
    geometry = set(caps.geometry_missing(shapely_present))
    upload = set(caps.upload_missing(shapely_present, pyproj_present, backend))
    assert geometry <= upload


# -- hints and status --------------------------------------------------------

def test_install_hint_is_copy_pasteable_and_deduplicated():
    assert caps.install_hint([]) == ""
    assert caps.install_hint(["pyproj"]) == "./env/bin/pip install pyproj"
    hint = caps.install_hint(["shapely", "pyproj", "pyogrio (preferred) or fiona"])
    assert hint == "./env/bin/pip install shapely pyproj pyogrio"
    assert hint.count("pyogrio") == 1


def test_status_reports_both_capabilities():
    report = caps.status(shapely_present=True, pyproj_present=False, io_backend=None)
    assert report["geometry_ok"] is True
    assert report["geometry_missing"] == []
    assert report["upload_ok"] is False
    assert report["upload_missing"] == ["pyproj", "pyogrio (preferred) or fiona"]
    assert report["io_backend"] is None
    assert report["install_hint"] == "./env/bin/pip install pyproj pyogrio"
    assert "shapely alone" in report["note"]

    full = caps.status(True, True, "pyogrio")
    assert full["geometry_ok"] and full["upload_ok"]
    assert full["install_hint"] == ""
    assert full["io_backend"] == "pyogrio"


# -- wiring ------------------------------------------------------------------

def test_geo_import_exposes_both_questions():
    source = _source("siraj_research/geo_import.py")
    assert "def geometry_ok()" in source
    assert "geometry_missing(shapely is not None)" in source
    assert "def deps_ok()" in source
    assert "upload_missing(shapely is not None, pyproj is not None, _IO_BACKEND)" in source


def test_the_read_paths_ask_for_geometry_not_for_uploads():
    """Resolution, export and hierarchy sync must not demand pyproj/pyogrio."""
    package = _source("siraj_research/api/geo_package.py")
    resolve = _source("siraj_research/api/geo_resolve.py")
    hierarchy = _source("siraj_research/geo_hierarchy.py")

    for name, source in (("geo_package", package), ("geo_resolve", resolve),
                         ("geo_hierarchy", hierarchy)):
        assert "geometry_ok" in source, name
        # the strict gate may only appear inside the upload pipeline
        assert "deps_ok(" not in source, f"{name} still gates on the upload stack"


def test_missing_shapely_degrades_instead_of_failing():
    """Without shapely the bbox/NE chain must still answer the click."""
    resolve = _source("siraj_research/api/geo_resolve.py")
    start = resolve.index("ok, missing = geometry_ok()")
    block = resolve[start:start + 900]
    assert "_data_free_chain(result, lat, lon, cfg)" in block
    assert "missing_geometry_lib" in block
    assert "install_hint(missing)" in block


def test_exports_name_the_install_command():
    package = _source("siraj_research/api/geo_package.py")
    assert '"install": install_hint(missing)' in package


def test_upload_pipeline_keeps_the_strict_gate():
    """Importing a shapefile does need pyproj + an OGR reader."""
    importer = _source("siraj_research/geo_import.py")
    start = importer.index("def import_boundary_job")
    block = importer[start:start + 2000]
    assert "ok, missing = deps_ok()" in block
    assert "pip install pyogrio shapely pyproj" in block


def test_boundary_import_reports_capabilities():
    source = _source("siraj_research/api/boundary_import.py")
    assert "capability_status(shapely is not None, pyproj is not None, _IO_BACKEND)" in source
    assert '{"ok": ok, "missing": missing, **report}' in source


def test_boundary_import_only_imports_names_geo_import_defines():
    importer = _source("siraj_research/geo_import.py")
    source = _source("siraj_research/api/boundary_import.py")
    for name in ("_IO_BACKEND", "pyproj", "shapely", "deps_ok"):
        assert f"{name} = " in importer or f"def {name}(" in importer, name
    assert "from siraj_research.geo_import import _IO_BACKEND, pyproj, shapely" in source


def test_missing_list_still_names_all_three():
    """`_MISSING` predates the split; keep it complete for older callers."""
    importer = _source("siraj_research/geo_import.py")
    for name in ("shapely", "pyproj", "pyogrio (preferred) or fiona"):
        assert f'_MISSING.append("{name}")' in importer


def test_the_strict_gate_has_exactly_two_callers():
    """One importer, one capability report -- nothing else demands pyproj."""
    hits = []
    for path in ROOT.joinpath("siraj_research").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "deps_ok()" in text:
            hits.append(str(path.relative_to(ROOT)))
    assert sorted(hits) == [
        "siraj_research/api/boundary_import.py",
        "siraj_research/geo_import.py",
    ], hits
