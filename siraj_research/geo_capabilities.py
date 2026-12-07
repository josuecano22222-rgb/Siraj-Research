# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Which optional library is required for which capability.

SIRAJ uses three optional geospatial libraries, and they do not all do the
same job:

* **shapely** — geometry itself. Reading stored WKB, building STRtrees,
  point-in-polygon, areas, and therefore *all offline resolution and the
  browser package*. This is the only library the offline map needs.
* **pyproj** — coordinate reference systems. Needed when an operator imports
  a shapefile in another CRS; irrelevant to the bundled pack, which is already
  CRS84.
* **pyogrio** (or **fiona**) — reading OGR datasets: SHP, GPKG, GeoPackage
  zips. Upload imports only.

Conflating them cost a real deploy: `build_package` demanded all three, so a
bench with shapely alone exported an empty browser package and reported
"missing geospatial libs" for a point that shapely could have resolved in
milliseconds. This module keeps the distinction in one frappe-free place so it
can be unit-tested and reused by every caller.
"""
from __future__ import annotations

#: Install lines the UI and error messages can show verbatim.
INSTALL = {
    "shapely": "./env/bin/pip install shapely",
    "pyproj": "./env/bin/pip install pyproj",
    "pyogrio": "./env/bin/pip install pyogrio",
}

GEOMETRY_LIBS = ("shapely",)
UPLOAD_LIBS = ("shapely", "pyproj", "pyogrio")


def geometry_missing(shapely_present: bool) -> list[str]:
    """Libraries missing for polygon resolution and package export."""
    return [] if shapely_present else ["shapely"]


def io_backend_missing(io_backend: str | None) -> list[str]:
    """Libraries missing for reading files (SHP/GPKG)."""
    return [] if io_backend else ["pyogrio (preferred) or fiona"]


def upload_missing(shapely_present: bool, pyproj_present: bool,
                   io_backend: str | None) -> list[str]:
    """Libraries missing for an operator file import (superset of geometry)."""
    missing = geometry_missing(shapely_present)
    if not pyproj_present:
        missing.append("pyproj")
    missing.extend(io_backend_missing(io_backend))
    return missing


def install_hint(missing: list[str]) -> str:
    """A copy-pasteable command that installs whatever is missing."""
    packages = []
    for name in missing:
        if name.startswith("pyogrio"):
            packages.append("pyogrio")
        elif name in ("shapely", "pyproj"):
            packages.append(name)
    if not packages:
        return ""
    return "./env/bin/pip install " + " ".join(dict.fromkeys(packages))


def status(shapely_present: bool, pyproj_present: bool,
           io_backend: str | None) -> dict:
    """Capability report: what works now, what is missing, how to fix it."""
    geometry = geometry_missing(shapely_present)
    upload = upload_missing(shapely_present, pyproj_present, io_backend)
    return {
        "geometry_ok": not geometry,
        "geometry_missing": geometry,
        "upload_ok": not upload,
        "upload_missing": upload,
        "io_backend": io_backend or None,
        "install_hint": install_hint(upload),
        "note": (
            "shapely alone resolves points and exports the offline package; "
            "pyproj and pyogrio/fiona are only needed to import shapefiles."
        ),
    }
