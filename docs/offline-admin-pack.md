# The bundled offline administrative pack

SIRAJ answers "where is this?" with no network at all: no geocoding service,
no tile provider, no CDN, no PostGIS. The piece that makes that possible on a
*newly installed* site is a small GeoJSON pack that ships inside the app.

* `siraj_research/offline_data/admin_pack_v1/pack.geojson.gz` — 97 polygons,
  ~64 KB gzipped, EPSG:4326 / OGC CRS84.
* `siraj_research/offline_data/admin_pack_v1/manifest.json` — sources,
  licences, counts, gaps, byte size and SHA-256.

Both are built and verified by
[`tools/build_offline_admin_pack.py`](../tools/build_offline_admin_pack.py)
and imported by [`siraj_research/offline_admin.py`](../siraj_research/offline_admin.py).

## What is in it

| Level | Content | Count |
| --- | --- | --- |
| 0 | Country polygons for the six configured countries (IL, PS, EG, IQ, LB, NL) | 6 |
| 1 | Every ISO 3166-2 first-level unit the site seeds as a `Governorate` | 89 |

Level 1 is the *same* administrative concept in every country — governorate
(PS, EG, IQ, LB), district (IL), province (NL). SIRAJ models it as
`Governorate` because that is the unit the Arab region uses; the DocType is
the level, not the name.

The pack stops at level 1 on purpose:

* level 0 and level 1 are what a map click must get right — country and the
  first administrative unit — and they are the units `Governorate`,
  `District` and the reference data are keyed on;
* deeper levels (municipality, locality, neighbourhood) are country-specific,
  change often, and are large. They come from the operator's own imports
  (`bench … siraj-research` import commands, GeoJSON/SHP/GPKG via
  `boundary_import`) and from the configured bounding boxes in
  `country_admin_config` until then.

## Sources and licences

| Layer | Source | Licence |
| --- | --- | --- |
| Level 0 | Natural Earth 1:10m `admin_0_countries` | Public domain |
| Level 1 | OpenStreetMap administrative boundaries, exported per ISO 3166-2 code by [`hyperknot/country-levels-export`](https://github.com/hyperknot/country-levels-export) (`geojson/medium/iso2/<CC>/<ISO3166-2>.geojson`) | ODbL 1.0, © OpenStreetMap contributors |

`Boundary Dataset.source` is a **120-character** Data field, so the dataset row
carries the short form ("Natural Earth 1:10m (public domain) + OpenStreetMap
via country-levels-export (ODbL 1.0)") and the full attribution above goes into
`import_log` (Long Text). Frappe refuses an over-long value *before* the
insert, which is how v2.4.0 shipped a pack that could not be imported; every
value written to a length-limited column now passes through `_fit` and is
asserted against the DocType in `tests/test_offline_admin.py`.

Both are recorded in `manifest.json`, copied onto the `Boundary Dataset`
(`source`, `license_id`, `version_tag`, `url`) and written into the dataset's
`import_log`, so attribution travels with the data. The `Boundary Dataset`
uses the free-text licence `Other (see notes)` because the pack mixes a public
domain layer with an ODbL layer; the exact split is in the manifest.

## Coverage

Israel and Palestine are **complete**: 6 of 6 Israeli districts and 16 of 16
Palestinian governorates, including Bethlehem (`PS-BTH`) and Jerusalem
(`PS-JEM`) which the OSM export does not publish at this level.

## The three remaining gaps

`manifest.json → gaps` lists the units that have **no polygon** in any bundled
source:

| P-code | Unit | Why |
| --- | --- | --- |
| `IQ-KR` | Kurdistan Region | Exported as a region, not as a governorate |
| `NL-BQ1` | Bonaire | Caribbean Netherlands, outside the NE country polygon |
| `NL-BQ2` | Saba | Caribbean Netherlands, outside the NE country polygon |

These are not silently lost. A click inside one still resolves the country and
then the governorate through the configured bounding boxes
(`provenance: "governorate_bbox"`), and the UI reports the level as
bounding-box derived rather than polygon derived. An operator can replace them
at any time by importing a better local dataset — the pack never wins over a
better local dataset, it only fills the gap *below* it.

## Supplementing a country (PS)

The OSM export ships 14 of the 16 Palestinian governorates. Rather than top the
layer up — which would leave slivers wherever two generalisations disagree by a
few hundred metres — the **whole** level-1 layer for that country is replaced
from one coherent source:

```bash
python tools/build_offline_admin_pack.py \
    --supplement /path/to/PSE_ADM2.geojson \
    --supplement-country PS \
    --supplement-source geoboundaries:gbOpen-ADM2
```

* Source: geoBoundaries `gbOpen` ADM2 for PSE (OCHA COD-derived), **CC-BY-4.0**,
  attributed in `manifest.json → sources` and in the admin UI.
* Names come from the app's own `setup/reference_data/governorates.json`, so the
  pack cannot drift from the `Governorate` rows the site seeds — and the Arabic
  names stay Arabic.
* The pass is offline and deterministic: no downloads, no geometry other than
  the supplied file, `bytes`/`sha256` recomputed, `gaps` updated.

Result: 16/16 units, zero pairwise overlap inside PS, union 6 013 km² against
the known ~6 020 km² of the occupied Palestinian territory.

### East Jerusalem is a dual claim, not a hole

The P-coded Jerusalem governorate excludes the annexed municipal area (the OCHA
convention), while the OSM Israeli Jerusalem district covers it. So the Old City
resolves to `IL`/`IL-JM`, and Al-Ram resolves to **both** — `IL-JM` and
`PS-JEM` each contain the point. SIRAJ reports that honestly: the smaller
(finer) polygon becomes primary and every rival containing polygon is listed in
`candidates` with `contains: true`, with `ambiguous: true` and the
`boundary_ambiguity` warning. No claim is silently erased.

## Naming rule

`name_ar` holds **Arabic script or nothing**. OSM frequently has no
`name:ar` for a subdivision, and filling the gap with the local name puts
Hebrew in the Arabic field of Israeli districts and Dutch in Dutch provinces.
The pack therefore stores an empty `name_ar` when the source has no Arabic,
and the UI falls back to `name_en` (every consumer reads `name_ar || name_en`;
the field is optional on `Admin Boundary`).

To re-apply the rule to an already-built pack, without touching the network or
any geometry:

```bash
python tools/build_offline_admin_pack.py --renormalize
```

It re-serialises through the same deterministic writer and recomputes
`bytes`/`sha256`, so `manifest.json` keeps describing the file it ships with,
and it is idempotent (a second run clears nothing).

## Requirements

| Library | Needed for | Needed by the pack? |
| --- | --- | --- |
| `shapely` | WKB decode, STRtrees, point-in-polygon, areas, browser-package packing | **yes** |
| `pyproj` | reprojecting uploaded shapefiles in other CRSs | no |
| `pyogrio` or `fiona` | reading SHP/GPKG files | no |

`./env/bin/pip install shapely` is the entire requirement for resolving points
and exporting the offline index. `pyproj` plus an OGR reader are only needed
when an operator imports a boundary file. Before v2.4.6 the read paths demanded
all three, which made a shapely-only bench export an empty package and fail
every click with a misleading "missing geospatial libs: pyproj,pyogrio".

## Importing it

Nothing is downloaded and nothing is uploaded. On the bench:

```bash
# 1. import + activate + rebuild the browser package
bench --site site1.local siraj-research install-offline-pack

# 2. verify
bench --site site1.local siraj-research offline-pack-status
```

or, without the CLI, the same functions via `execute`:

```bash
bench --site site1.local execute siraj_research.offline_admin.import_pack \
  --kwargs "{'activate': 1, 'export': 1}"
bench --site site1.local execute siraj_research.offline_admin.status
```

`install-offline-pack` accepts `--no-activate`, `--no-export` and `--force`.

### What the import does

1. Verifies the pack against its manifest (hash, count, rings, validity).
   A corrupt pack is refused before a single row is written.
2. Creates or updates the `Boundary Dataset` `SIRAJ-OFFLINE-ADMIN`
   (`level 0`, status `Running` → `Complete`, `version_tag` = pack hash,
   `feature_count` = written polygons).
3. Upserts one `Admin Boundary` per feature through the same
   `geo_import._upsert_admin_boundary` contract the upload importer uses —
   same WKB/GeoJSON storage, same `Governorate` link on level 1, same
   `index_version` bump that invalidates the resolver's STRtree caches.
4. Activates the dataset in `Geo Settings` (unless `--no-activate`) — unless
   a better local dataset is already active; the import never overrides an
   active dataset that is *not* the pack when `activate=0`.
5. Rebuilds `public/data/geo-package.json` (unless `--no-export`), so the
   browser worker index carries country **and** first-level polygons and a
   map click is answered locally in milliseconds.

The import is idempotent and cheap to re-run: when
`version_tag == manifest.sha256[:16]`, `import_status == Complete` and
`feature_count` matches, it returns `{"skipped": "up_to_date"}` and writes
nothing. `--force` re-imports.

### Verification

`offline-pack-status` prints:

```json
{
  "pack": "siraj-offline-admin-1",
  "pack_sha256": "ba7861ae…",
  "pack_ok": true,
  "coverage": {"IL": {"level1_polygons": 6, "missing": [], "complete": true},
               "PS": {"level1_polygons": 16, "missing": [], "complete": true}},
  "dataset": {"import_status": "Complete", "feature_count": 97, "index_version": 3},
  "active_boundary": "SIRAJ-OFFLINE-ADMIN",
  "rows": 97
}
```

Then click a point on any map and confirm the chain fills: Ramallah →
Palestine → Ramallah; Tel Aviv → Israel → Tel Aviv; Cairo → Egypt → Cairo.
`rows` must equal `feature_count`; a lower `rows` means a partial import —
re-run with `--force` and check the bench log.

## Areas: why `area_m2` is a bigint

`Admin Boundary.area_m2` stores square metres as a **`Long Int`** (64-bit).
Frappe's `Float` is `decimal(21,9)` in MariaDB, which tops out at
`999,999,999,999.999999999` m² — exactly one million km². Egypt is 1,006,261
km², so the first row of the pack import failed with
`Out of range value for column 'area_m2'` and nothing was written. Areas are
now always whole square metres (`round()`, since a fraction of a m² is noise
at this scale), and the import reads the live column type first: on a bench
that has not migrated yet, a value above the ceiling is stored as `NULL` and
reported in `area_overflow` — never truncated, because "Egypt = 1,000,000 km²"
would be a lie, and never rounded up into an overlap. The exact value is
always in the pack (`area_km2` per feature) and in the manifest.

## Why this shape

* **Deterministic file.** Coordinates rounded to 1e-5° (~1 m), features sorted
  by P-code, gzip `mtime=0`, JSON with sorted keys: two builds from the same
  sources are byte-identical, so the SHA-256 in the manifest is a real
  fingerprint. `tests/test_offline_admin.py` asserts the file's bytes match
  the manifest, so a hand-edited pack fails the suite.
* **The pack is generated from the app, not beside it.** The build script
  reads `country_admin_config.COUNTRY_ADMIN_CONFIG` and
  `setup/reference_data/governorates.json` to decide *which* units must be
  present, so the pack cannot drift from what the site seeds. Adding a country
  to the configuration and rebuilding produces the new polygons.
* **Shapely repairs, never invents.** OSM rings self-intersect; `make_valid()`
  may return a `GeometryCollection`, so the builder walks it recursively and
  keeps the polygonal parts only. Invalid geometry is dropped and reported,
  never silently replaced by a bounding box.
* **Area is computed correctly.** `shapely` measures in degrees; the pack's
  `area_km2` and the `Admin Boundary.area_m2` use an equirectangular
  correction with `cos(latitude)`, so Egypt reports 1.006 M km², not 0.74 M.
* **No new runtime dependency.** `shapely` (already required for polygon
  import) is the only extra; `pyproj`, `pyogrio`, `rtree`, PostGIS and Node
  geo-libraries are all optional here.

## Rebuilding the pack (maintainers)

```bash
pip install shapely
git clone --depth 1 --filter=blob:none --sparse \
  https://github.com/hyperknot/country-levels-export /tmp/hk
git -C /tmp/hk sparse-checkout set geojson/medium/iso2

python tools/build_offline_admin_pack.py \
  --country-source /tmp/nev/geojson/ne_10m_admin_0_countries.geojson \
  --adm1-dir /tmp/hk/geojson/medium/iso2 \
  --generated 2026-12-03

PYTHONPATH=. python -m pytest tests/test_offline_admin.py -q
```

(Get the Natural Earth file from <https://github.com/nvkelso/natural-earth-vector>
`geojson/ne_10m_admin_0_countries.geojson`.) Commit the regenerated pack and
manifest together with any `country_admin_config` change that caused it.
