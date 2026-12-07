# SIRAJ v2.4.6 — shapely alone is enough

**Tag:** `v2.4.6` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.4.6`

The pack imported cleanly on the reference bench — `Complete`, 95 rows, active,
extents answered from real polygons (`PS-RBH`, `PS`, `IL-TA`) — and then the
browser package refused to build:

```json
"export": {"written": false, "error": "missing_dependencies",
           "missing": ["pyproj", "pyogrio (preferred) or fiona"]}
```

and every click answered

```
{"warnings": ["country_from_natural_earth"], "on_land": false,
 "error": "server missing geospatial libs: pyproj,pyogrio (preferred) or fiona"}
```

Neither is true. Packing the package **reads stored WKB**; resolving a point
**builds an STRtree and tests containment**. Both are shapely's job. `pyproj`
is for other coordinate systems and `pyogrio`/`fiona` for reading SHP/GPKG
files — neither is involved in answering a click or exporting the offline
index. One `deps_ok()` gate served the upload importer and the read paths, and
the read paths lost.

## Fixed

* **The gate is split in two.** `geo_import.geometry_ok()` (shapely) guards
  point resolution, package export and hierarchy sync;
  `geo_import.deps_ok()` (shapely + pyproj + OGR reader) stays on the upload
  importer, where all three really are required.
* **A failed geometry gate degrades instead of disappearing.** Before, the
  branch returned the country plus an error and skipped the configured
  bounding boxes — so Ramallah lost `PS-RBH` the moment a dataset became
  active. It now takes the same path as "no active dataset": country and
  governorate from bounding boxes, a `missing_geometry_lib` warning, and an
  install hint.
* **Errors name the command.** `./env/bin/pip install shapely` (or the full
  upload set) rather than a bare list of module names.

## Added

* **`siraj_research/geo_capabilities.py`** — frappe-free, so it is testable:
  `geometry_missing`, `io_backend_missing`, `upload_missing`, `install_hint`,
  `status`. Upload requirements are asserted to be a **superset** of geometry
  requirements across the entire presence matrix.
* **`tests/test_geo_capabilities.py`** (23 tests): the matrix, the superset
  invariant, hint deduplication, the capability report, and the wiring —
  resolution/export/hierarchy ask `geometry_ok`, the upload importer keeps
  `deps_ok`, and the shapely-less branch calls `_data_free_chain`.
* `boundary_import.dependencies()` reports both capabilities
  (`geometry_ok`, `upload_ok`, `install_hint`) alongside the legacy keys, so
  the admin UI can say "you can resolve and export; install pyproj+pyogrio
  only when you import a file".

## Deploy

No schema change this time; `migrate` optional, `build` + `restart` needed.

```bash
cd ~/frappe-bench
SITE=site1.local
APP=~/frappe-bench/apps/siraj_research
TAG=v2.4.6

cd "$APP"
REMOTE=$(git remote | head -1)
git fetch --tags "$REMOTE"
git checkout "$TAG"
grep -n '__version__' siraj_research/__init__.py       # "2.4.6"

cd ~/frappe-bench
bench build --app siraj_research
bench --site "$SITE" clear-cache
bench restart

bench --site "$SITE" siraj-research install-offline-pack
bench --site "$SITE" siraj-research offline-pack-status
```

`install-offline-pack` will answer `{"skipped": "up_to_date"}` **and still
export** — that is the intended path: the pack is already imported, and the
export is what was missing. Expect:

```json
{"skipped": "up_to_date", "dataset": "SIRAJ-OFFLINE-ADMIN",
 "export": {"written": true, "polygons": 95, "places": 0,
            "etag": "SIRAJ-OFFLINE-ADMIN:1.2", "path": "…/public/data/geo-package.json"}}
```

If `export.written` is still false it will now say exactly why
(`empty_package`, `import_in_progress`, or a missing `shapely` with the pip
command).

## Gate

```
$ PYTHONPATH=. python -m pytest tests/ -q
848 passed, 414 subtests passed
$ node tests/test_map_extent_wiring.js   → 21 passed, 0 failed
$ node tests/test_country_visibility.js  → 66 passed, 0 failed
$ node tests/test_country_index.js       → 47 passed, 0 failed
```
