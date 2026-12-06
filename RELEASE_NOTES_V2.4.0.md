# SIRAJ v2.4.0 — offline administrative geography out of the box

**Tag:** `v2.4.0` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.4.0`

A fresh site now knows where it is. Before this release, a map click on a new
installation resolved the country from a vector test and then stopped: the
governorate needed boundary rows, and boundary rows needed an operator to
upload a shapefile. Now 64 KB of verified geography ships inside the app, is
imported into the same tables the rest of SIRAJ already reads, and answers a
click in milliseconds — with no internet, no geocoding service, no PostGIS and
nothing to upload.

## What changed

### 1. A deterministic pack, generated from the app

`siraj_research/offline_data/admin_pack_v1/`

| | |
| --- | --- |
| Features | 95 — 6 country polygons + 89 ISO 3166-2 first-level units |
| Countries | IL, PS, EG, IQ, LB, NL (every country with a configured hierarchy) |
| Size | 63 735 B gzipped |
| SHA-256 | `65f493a8c9632478c61af0a16bdcb29e14f8292ff739c373f32b1098ba6137af` |
| CRS | OGC CRS84 (lon/lat), coordinates rounded to 1e-5° (~1 m) |
| Sources | Natural Earth 1:10m admin-0 (public domain) + OpenStreetMap via `country-levels-export` (ODbL 1.0) |

`tools/build_offline_admin_pack.py` builds it and reads
`country_admin_config.COUNTRY_ADMIN_CONFIG` plus
`setup/reference_data/governorates.json` to decide which units must be
present, so the pack can never drift from what the site seeds. Features are
sorted, coordinates rounded and the gzip stream is written with `mtime=0`:
two builds from the same sources are byte-identical, and the manifest hash is
therefore a real fingerprint rather than a timestamp.

Geometry is repaired, not invented: self-intersecting OSM rings go through
`make_valid()`, and because that can return a `GeometryCollection` the builder
walks it recursively and keeps the polygonal parts, dropping and reporting
anything unusable.

### 2. An importer that reuses the existing contract

`bench --site site1.local siraj-research install-offline-pack`

Creates or updates the `Boundary Dataset` `SIRAJ-OFFLINE-ADMIN` and upserts one
`Admin Boundary` per feature through `geo_import._upsert_admin_boundary` — the
same WKB/GeoJSON storage, the same `Governorate` link on level 1 and the same
`index_version` bump that invalidates the resolver's STRtree caches. Then it
activates the dataset, rebuilds `public/data/geo-package.json` for the browser
worker, and writes the sources, licences and hash into the dataset's
`import_log` so attribution travels with the data.

It verifies the pack against its manifest before writing a row, records
`Running`/`Complete`/`Failed` honestly, and is idempotent: re-running against
an already-imported pack returns `{"skipped": "up_to_date"}` and touches
nothing.

### 3. A click that answers immediately

`resolveAndApply` in `coordinate_map.js` applied a hard-coded 350 ms debounce to
every resolution — including a deliberate click on the map. The debounce is
right for typing and toolbar spam, and wrong for "identify this point": a map
click and the map picker now pass `delay: 0`, so the chain begins filling on
the next tick.

## The five documented gaps

| P-code | Unit | Resolution today |
| --- | --- | --- |
| `PS-BTH` | Bethlehem | configured bounding box (`provenance: "governorate_bbox"`) |
| `PS-JEM` | Jerusalem | configured bounding box |
| `IQ-KR` | Kurdistan Region | configured bounding box |
| `NL-BQ1` | Bonaire | configured bounding box |
| `NL-BQ2` | Saba | configured bounding box |

They are listed in the manifest, reported by `offline-pack-status`, and
asserted by the test suite, so a *new* gap fails CI instead of shipping
quietly. Replacing them is a data task: OCHA's COD-AB for oPt carries
authoritative `PS-BTH`/`PS-JEM` and, once imported as the active dataset,
takes precedence over the pack.

## Verification

Local gate (this repository):

```
$ PYTHONPATH=. python -m pytest tests/test_offline_admin.py -q
28 passed
$ python -m pytest tests/ -q
796 passed, 414 subtests passed
$ node tests/test_country_visibility.js   → 66 checks, 0 failed
$ node tests/test_country_index.js        → 47 checks, 0 failed
```

On the target bench:

```bash
bench --site site1.local siraj-research install-offline-pack
bench --site site1.local siraj-research offline-pack-status
```

Expect `pack_ok: true`, `dataset.import_status: "Complete"`,
`dataset.feature_count: 95`, `rows: 95`, `active_boundary:
"SIRAJ-OFFLINE-ADMIN"` and coverage `IL` 6/6, `PS` 14/16 (`PS-BTH`,
`PS-JEM`), `EG` 27/27, `LB` 8/8, `IQ` 18/19, `NL` 16/18. Then click Ramallah
on any map: the status line reads *Resolved to Ramallah and al-Bireh* and the
country/governorate fields fill without a network request. Toggle the browser
to offline and click again — the result must not change.

## Upgrading

```bash
cd ~/frappe-bench
bench --site site1.local migrate
bench build --app siraj_research
bench --site site1.local clear-cache
bench --site site1.local siraj-research install-offline-pack
```

`migrate` is enough for the DocType schema (no schema change in this
release); the last command is the one that loads the geography. Nothing is
downloaded at any step.

## Compatibility

* Frappe v15 and v16; `shapely` is the only additional requirement, and
  polygon import already required it. `pyproj`, `pyogrio`, `rtree` and PostGIS
  remain optional.
* The pack is additive: it never overrides an active boundary dataset, and
  imported operator data always wins because it is imported *after* the pack
  and carries a higher level of detail.
