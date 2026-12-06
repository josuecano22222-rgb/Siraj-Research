# Offline pack for one region — Israel / Palestine

Everything here runs on the bench that will go offline. It assumes the app is
already on the release commit (`bench --site <site> execute
siraj_research.api.diagnostics.build_info` reports `2026-12-03.v2.3.0`).

The region is already the default: `DEFAULT_BBOX = (29.4, 34.2, 33.4, 35.9)` in
`siraj_research/offline_bootstrap.py` is Israel + Palestine (Golan to Eilat,
Mediterranean to the Jordan Valley, including the West Bank and Gaza). When
`Admin Boundary` holds rows for the dataset, `dataset_bbox()` narrows to the
actual boundary extent instead.

## 0. Pick the real site name

`bench --site frappe.com` fails with *"404 Not Found: frappe.com does not
exist"* — that string is a placeholder in older docs. Use the site from your
bench's `sites/` directory. On the reference bench that is `site1.local`:

```bash
ls ~/frappe-bench/sites | grep -v assets
bench --site site1.local execute siraj_research.api.diagnostics.build_info
```

## 1. Confirm the region's data is present

Tiles are only half of "the region is loaded". The boundaries are what the
hierarchy, the pins and the offline package are built from:

```bash
echo 'import frappe
print(frappe.db.sql("""select dataset, count(*) n from `tabAdmin Boundary`
                       group by dataset order by n desc""", as_dict=True))' \
  | bench --site site1.local console
```

Look for a row with `dataset = "OSM-IL-PS"`. If the table is empty for Israel /
Palestine, import the boundary set first (`Geo Settings → Boundary Dataset`, or
`siraj_research.boundary_import`); otherwise `sync_boundary_hierarchy` has
nothing to materialise and the site will have tiles but no places.

## 2. Know the ceiling before starting

The bootstrap clamps `max_zoom` to **14**. That is not a bug to work around: for
this bounding box the tile pyramid is

| zoom | tiles per layer | cumulative per layer | four layers (cumulative) |
| --- | ---: | ---: | ---: |
| 10 | 84 | 138 | 552 |
| 11 | 297 | 435 | 1 740 |
| 12 | 1 080 | 1 515 | 6 060 |
| 13 | 4 212 | 5 727 | 22 908 |
| 14 | 16 770 | 22 497 | 89 988 |
| 15 | 66 768 | 89 265 | 357 060 |
| 16 | 265 905 | 355 170 | 1 420 680 |

The numbers match the live log exactly (`zoom 11: 297 tiles`, `zoom 12: 1 080`),
which is how you know the bbox really is Israel/Palestine and not the world.
`max_zoom: 19` in a command line is silently clamped to 14 — and 19 would be
~17 million tiles per layer, i.e. months of downloading.

Deep zoom still works: the client now sets `maxNativeZoom` to the deepest zoom
actually on disk (`active_layer().maxNativeZoom`), so Leaflet upscales the z14
tiles when the user zooms to 19 instead of requesting tiles that were never
downloaded and painting blank squares.

## 3. Download in stages, without locking yet

`--kwargs` is evaluated as **Python**, not parsed as JSON: `False`, `True` and
`None` with capital letters. `"lock": false` fails with
`NameError: name 'false' is not defined` before the function is even called —
the failure is in `bench execute`, not in the app.

Run one stage at a time. Each stage is short, so a dropped MariaDB connection
cannot take the whole run with it, and cached tiles are skipped on the next
call. Keep `lock` off until the coverage is what you want — locking sets
`allow_tile_fetch = 0` and no later download will work.

```bash
cd ~/frappe-bench

# ~0.6 h for the coarse pyramid (z0-11, all four layers)
bench --site site1.local execute siraj_research.offline_bootstrap.prepare_offline_site \
  --kwargs '{"dataset": "OSM-IL-PS", "max_zoom": 11, "lock": False}'

# + city level (z12)
bench --site site1.local execute siraj_research.offline_bootstrap.prepare_offline_site \
  --kwargs '{"dataset": "OSM-IL-PS", "max_zoom": 12, "lock": False}'

# + neighbourhood level (z13)
bench --site site1.local execute siraj_research.offline_bootstrap.prepare_offline_site \
  --kwargs '{"dataset": "OSM-IL-PS", "max_zoom": 13, "lock": False}'

# + street level (z14) — ~90k tiles for four layers, the practical ceiling
bench --site site1.local execute siraj_research.offline_bootstrap.prepare_offline_site \
  --kwargs '{"dataset": "OSM-IL-PS", "max_zoom": 14, "lock": False}'
```

Each stage prints `Layer <name> zoom <z>: done (n written, n cached, n failed)`.
Watch it from another shell:

```bash
tail -f ~/frappe-bench/logs/web.log | grep -i "SIRAJ offline"
```

If a stage ends with `FAILED: OperationalError: (2006, 'Server has gone away')`,
re-run the same command: tiles already on disk are counted as `cached` and the
run picks up where it stopped. Since 2.3.0 the status write reconnects on its
own, so the run no longer leaves `bootstrap_running` stuck at 1.

Aerial imagery is much heavier per tile than standard. If the pack must stay
small, cache standard to 14 and leave aerial/hybrid at 12 by disabling them in
**Geo Settings** before the later stages.

## 4. Lock, then verify coverage

After the last stage, finish the remaining stages and lock:

```bash
bench --site site1.local execute siraj_research.offline_bootstrap.prepare_offline_site \
  --kwargs '{"dataset": "OSM-IL-PS", "max_zoom": 14, "wheels": False, "lock": true}'
```

Verification, in order:

```bash
# a) what the client will be told
bench --site site1.local execute siraj_research.tile_cache.active_layer

# b) tiles on disk, per zoom, for the default layer
du -sh ~/frappe-bench/sites/site1.local/private/siraj_tile_cache/standard/*/14 2>/dev/null
ls ~/frappe-bench/sites/site1.local/private/siraj_tile_cache/standard/base/ | sort -n | tail -3

# c) size + count as the app reports it
bench --site site1.local execute siraj_research.tile_cache.cache_stats
```

`active_layer` reports two different things on purpose:

| field | online (`allow_tile_fetch = 1`) | locked offline |
| --- | --- | --- |
| `maxZoom` | catalog depth (19) | catalog depth (19) |
| `cachedMaxZoom` | deepest tile on disk | deepest tile on disk |
| `maxNativeZoom` | 19 — the server fills gaps on request | the packed depth (14) |
| `packedMaxZoom` | `null` | the manifest's depth, or `null` if unknown |
| `offline` | `false` | `true` |

A sparse cache is *not* a pack: browsing the map online leaves single tiles at
zoom 16, and a `maxNativeZoom` of 16 there would be a lie that shows up as blank
squares the moment the site goes offline. That is why the bootstrap writes
`private/offline-cache/pack-manifest.json` — recording only zooms that
downloaded with zero failures — and why a locked site falls back to the
bootstrap's own ceiling (14) when no manifest exists.

In the browser, on the site with the network off:

1. `/app/siraj-explorer` → the region renders from the local pack (no requests
   leave the host; the diagnostics page's third-party-tile row stays PASS).
2. Zoom to 19 over Jerusalem, Gaza and Tel Aviv: tiles stay sharp up to 14 and
   upscale above it, with no blank squares and no 404s in the console.
3. Open a record with a map (coordinate field) and a list **Map View**: both
   use the same cached layer and the same `maxNativeZoom`.
4. `/app/siraj-diagnostics` → all stamp rows PASS, tile rows PASS.

## 5. What is deliberately not downloaded

* Zooms above 14 — see the pyramid above.
* Layers disabled in **Geo Settings** (aerial/hybrid are off by default on a
  fresh site; the bootstrap enables shared basemaps first, then honours the
  flags).
* Tiles outside the bbox: the pack is the region, not the planet. Panning out
  of Israel/Palestine offline shows the Natural Earth fallback polygons, which
  ship with the app.

## 6. A world pack, and why it is bounded

There is no single command that downloads "the whole world" at usable detail,
because the numbers are not close:

| target | tiles per layer | four layers | disk at ~15 KB/tile | realistic |
| --- | ---: | ---: | ---: | --- |
| world z0–6 | 5 461 | 21 844 | ~0.3 GB | under an hour |
| world z0–7 | 21 845 | 87 380 | ~1.3 GB | a few hours |
| world z0–8 | 87 381 | 349 524 | ~5 GB | about a day |
| world z0–10 | 1 398 101 | 5 592 404 | ~84 GB | weeks |
| world z0–12 | 22 369 621 | 89 478 484 | ~1.3 TB | months |
| world z0–14 | 357 913 941 | 1 431 655 764 | ~21 TB | not a thing |

A world overview (z0–6, ~5 500 tiles per layer) is genuinely useful as a
backdrop: countries, coastlines, city labels — enough to see where you are when
panning out of the region pack, at a fraction of a percent of the disk.

```bash
bench --site site1.local execute siraj_research.offline_bootstrap.prepare_offline_site \
  --kwargs '{"world": True, "max_zoom": 6, "wheels": False, "lock": False}'
```

Notes:

- `world=True` uses Web Mercator's full extent (`WORLD_BBOX`) and skips the
  hierarchy stage, which is boundary-driven and meaningless for a tile pack.
  The manifest records `"dataset": "WORLD"` so the pack is self-describing.
- `bbox=[lat_min, lon_min, lat_max, lon_max]` works the same way for any
  rectangle that is not a dataset — a country group, a corridor, a city.
- A run is refused when it would exceed **250 000 tiles per layer**
  (`MAX_TILE_BUDGET`). World to 8 passes; world to 9 needs
  `"allow_huge": True` and a free couple of days. The refusal happens before
  anything downloads and before `bootstrap_running` is set, so a typo cannot
  leave a half-started multi-day run behind.
- Tiles from the world pack and the region pack share one cache: the region
  tiles win at their zooms, the world tiles fill everything else. `active_layer`
  reports the packed depth of the layer as a whole, so pack the region first if
  you want street detail inside it.
- Providers rate-limit. A world z0–8 pass is hundreds of thousands of requests
  against OpenStreetMap or Esri; expect throttling, and treat `failed` counts as
  retryable rather than fatal.
