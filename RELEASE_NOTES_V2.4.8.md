# SIRAJ v2.4.8 — Arabic means Arabic

**Tag:** `v2.4.8` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.4.8`

v2.4.7 closed the deployment: `asset.readable: true`, `port 80 → 200
bytes=191496`, Ramallah → `PS` + `PS-RBH`, Tel Aviv → `IL` + `IL-TA`, both
`on_land: true` with `provenance: ["polygon_containment"]` and **no warnings**.
Real polygons, offline, shapely only.

Reading that output closely showed one wrong *value*:

```json
"governorate": {"pcode": "IL-TA", "name_en": "Tel Aviv District",
                "name_ar": "מחוז תל אביב"}
```

`name_ar` is a Hebrew name. The pack's level-1 chain was
`name:ar → localname`, so every subdivision OSM has no Arabic translation for
got its local name in the Arabic field — `IL-TA` in Hebrew, `NL-BQ3` in Dutch.
In an Arabic UI that is what the operator sees.

## Fixed

- **`name_ar` now holds Arabic script or nothing.** The field is optional on
  `Admin Boundary` and every consumer already reads `name_ar || name_en`, so an
  empty value degrades to the English name instead of mislabelling a Hebrew or
  Dutch one. Only two values in the whole pack were affected.
- **The shipped pack is repaired in place, offline.**
  `python tools/build_offline_admin_pack.py --renormalize` re-applies the rule,
  re-serialises through the same deterministic writer and recomputes
  `bytes`/`sha256`, so `manifest.json` still describes the file it ships with.
  Geometry, `bbox` and `area_km2` are byte-identical; the pass is idempotent.
- **Data updates now reach browsers.** The new sha forces a real re-import
  (`version_tag` mismatch), which bumps `index_version` 1 → 2, so the package
  etag moves `SIRAJ-OFFLINE-ADMIN:1.2` → `:2.2` and cached clients re-fetch
  instead of serving stale names behind a 304.

## The pack

| | Before | After |
| --- | --- | --- |
| bytes | 63 735 | 63 692 |
| sha256 | `65f493a8c9632478…` | `b17b7642a4ccf0f0…` |
| features | 95 (6 + 89) | 95 (6 + 89) — unchanged |
| `name_ar` cleared | — | `IL-TA`, `NL-BQ3` |

## Deploy

No schema change, but this time the import **re-runs** (new sha) — that is
expected and is how the corrected names reach the database.

```bash
cd ~/frappe-bench
SITE=site1.local; APP=~/frappe-bench/apps/siraj_research; TAG=v2.4.8
cd "$APP"
REMOTE=$(git remote | head -1); git fetch --tags --force "$REMOTE"
git checkout "$TAG"
grep -n '__version__' siraj_research/__init__.py            # "2.4.8"
grep -c 'renormalize' tools/build_offline_admin_pack.py     # 3+
sha256sum siraj_research/offline_data/admin_pack_v1/pack.geojson.gz
# b17b7642a4ccf0f010e72c53e66744b0535767b82964885dcfa8fdc4cf750d03

cd ~/frappe-bench
bench build --app siraj_research
bench --site "$SITE" clear-cache
bench restart
bench --site "$SITE" siraj-research install-offline-pack
```

Expect a **real import** this time, not `skipped`:

```json
{"dataset": "SIRAJ-OFFLINE-ADMIN", "version": "b17b7642a4ccf0f0",
 "feature_count": 95, "per_level": {"0": 6, "1": 89}, "unresolved": [],
 "area_overflow": [], "index_version": 2,
 "export": {"written": true, "polygons": 95, "etag": "SIRAJ-OFFLINE-ADMIN:2.2",
            "asset": {"readable": true}}}
```

Then the proof that the value changed — Tel Aviv's `name_ar` must now be empty
(or Arabic), never Hebrew:

```bash
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 32.0853, "longitude": 34.7818}'

bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 31.9038, "longitude": 35.2034}'
```

Tel Aviv → `IL` + `IL-TA` with `"name_ar": ""` and `"name_en": "Tel Aviv
District"`. Ramallah → `PS` + `PS-RBH` with
`"name_ar": "محافظة رام الله والبيرة"` unchanged (Arabic survives).

```bash
bench --site "$SITE" siraj-research offline-pack-status
curl -sk -o /dev/null -w 'status=%{http_code} bytes=%{size_download}\n' \
  -H "Host: $SITE" "http://127.0.0.1/assets/siraj_research/data/geo-package.json"
```

`dataset.index_version: 2`, `version_tag b17b7642a4ccf0f0`, `rows: 95`,
`active_is_pack: true`, and `status=200` with a fresh size.

## Gate

```
pytest tests/ -q                       872 passed, 414 subtests
node tests/test_map_extent_wiring.js   21 passed, 0 failed
node tests/test_country_visibility.js  66 passed, 0 failed
node tests/test_country_index.js       47 passed, 0 failed
ruff (touched files)                   clean
```
