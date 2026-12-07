# SIRAJ v2.4.1 — the map answers in both directions

**Tag:** `v2.4.1` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.4.1`

v2.4.0 gave the map geography to resolve against. It resolved a click into a
chain — country, governorate, district — and filled the form. The other
direction was missing: selecting "Ramallah and al-Bireh" left the map where it
was. A map that only answers one direction is not a spatial interface; it is a
lookup box with a picture next to it.

v2.4.1 closes it. Select a unit, and the map fits that unit, frames it, and
says how big it is.

## What changed

### `siraj_research/api/geo_extent.py` — selection → extent

`admin_extent(pcode=… | doctype=…, name=…)` returns:

```json
{"found": true, "pcode": "PS-RBH", "level": 1,
 "name_en": "Ramallah and al-Bireh",
 "bbox": [34.85, 31.83, 35.30, 32.10],
 "center": [31.96, 35.08], "zoom": 11,
 "source": "admin_boundary",
 "span": {"width_km": 42.5, "height_km": 30.1}}
```

It answers from what the site already stores, in order of trust:

| # | Source | `source` |
| --- | --- | --- |
| 1 | `Admin Boundary` bbox columns of the **active** dataset | `admin_boundary` |
| 2 | the same from another dataset | `admin_boundary_other` |
| 3 | the selected document's own `bbox` | `record_bbox` |
| 4 | the seeded governorate registry bbox | `governorate_bbox` |
| 5 | the bundled Natural Earth country polygon | `natural_earth` |

A unit with no geometry anywhere returns `found: false` **with a reason** — the
UI says so instead of inventing a box around the country. No shapely, no
pyproj, no PostGIS, no network: bboxes are columns the importers already write.

### The zoom is real Web-Mercator, computed on the server

`zoom_for_bbox()` uses the pixel geometry `map.fitBounds` uses (256 px tiles,
Mercator `y`), evaluates longitude and latitude separately and takes the
tighter term, then clamps to 3–15:

| Unit | bbox span | zoom |
| --- | --- | --- |
| Palestine | 1.7° × 4.0° | 7 |
| Ramallah and al-Bireh | 0.45° × 0.27° | 11 |
| a town-sized box | 0.03° × 0.03° | 14–15 |

That means the answer is available before a browser exists — cacheable,
unit-tested against the pixel arithmetic itself, and identical on every
client. `tests/test_geo_extent.py` asserts one degree at the equator at zoom
`z` is `256·2^z/360` pixels, so a refactor cannot quietly shift every zoom by
a level.

### In the form map

* Picking a value in an administrative **Link** field fits the map to that
  unit, draws a dashed highlight and reports *Showing Ramallah and al-Bireh.
  Extent 42.5 × 30.1 km.*
* **Geography → Zoom to unit** does the same for whatever is currently
  selected (the deepest filled level wins).
* **A map click never zooms.** Resolution fills the chain programmatically,
  and `applyAdminChain` is now wrapped in a suppression counter, so a
  programmatic fill cannot hijack the viewport. Only a user gesture focuses an
  extent.

## Verification

Local gate:

```
$ PYTHONPATH=. python -m pytest tests/ -q
812 passed, 414 subtests passed
$ node tests/test_map_extent_wiring.js
Passed: 21, Failed: 0
$ node tests/test_country_visibility.js
Passed: 66, Failed: 0
$ node tests/test_country_index.js
Passed: 47, Failed: 0
```

On the target bench:

```bash
bench --site site1.local execute siraj_research.api.geo_extent.admin_extent \
  --kwargs "{'pcode': 'PS-RBH'}"
```

Expect `found: true`, `level: 1`, `source: "admin_boundary"`, `zoom: 11`.
Then `PS` → `level: 0`, `zoom: 7`; `PS-BTH` → `found: true`,
`source: "governorate_bbox"` (a documented pack gap); `PS-XXX` →
`found: false`, `reason: "no_geometry_for_code"`.

In the browser: pick a governorate in an administrative field, watch the map
fit; click elsewhere on the map and confirm the chain refills **without** the
map moving. Both behaviours are required — one without the other is the bug
this release fixes.

## Upgrading

```bash
cd ~/frappe-bench
bench --site site1.local migrate
bench build --app siraj_research
bench --site site1.local clear-cache
```

No new endpoint needs seeding and no schema changed; the extent endpoint reads
rows v2.4.0's `install-offline-pack` already wrote.

## Compatibility

Frappe v15 and v16. `shapely` remains the only optional-by-feature dependency,
and this module does not need it at all.
