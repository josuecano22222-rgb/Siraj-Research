# SIRAJ v2.4.7 — written is not served

**Tag:** `v2.4.7` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.4.7`

v2.4.6 did its job: `"export": {"written": true, "polygons": 95}` and a
191 496-byte `geo-package.json` on disk — shapely alone, as designed. Then the
HTTP check came back `404`, and the point checks failed on argument names.

## What the two failures were

**1. The package was written but not served.** `sites/assets/siraj_research`
must expose `apps/siraj_research/siraj_research/public` for
`/assets/siraj_research/…` to resolve. When that link is absent or stale, the
file is 191 KB on disk and invisible to the browser — and in bootstrap mode the
client fetched *only* the static file, so a broken link meant **no index at
all** while the same-origin API could have answered.

**2. The check itself was wrong twice over.** The asset URL was curled against
gunicorn on `:8000`, which never mounts `/assets` in production (frappe applies
its `SharedDataMiddleware` only in the dev server; nginx serves assets). And
`resolve_point` was invoked with `lat`/`lon` when its parameters are
`latitude`/`longitude`. Both were documentation bugs, not app bugs — and both
cost a round-trip on a machine we cannot log in to.

## Fixed

- **Export proves the route, not just the file.** After writing, the export
  repairs the app link (absent, stale, dangling, or a copied `assets` tree that
  needs a subdirectory link) and reports:
  `"asset": {"readable": true, "url": "/assets/siraj_research/data/geo-package.json"}`.
- **Neither client mode can end up index-less.** Bootstrap mode now falls back
  to the same-origin API when the static file 404s; the API mode already fell
  back to the static file.
- **The runbook is corrected**: §4.11 checks **both** ports and states the trap
  (`:8000` = gunicorn, no `/assets` in production), and the point commands use
  `latitude`/`longitude`.

## Added

| File | What |
| --- | --- |
| `siraj_research/geo_assets.py` | frappe-free `ensure_asset_link()`: relative per-app symlink, repoints stale links, links a subdirectory when `assets/` is a real directory, follows dangling links, never raises |
| `tests/test_geo_assets.py` | 9 tests: create / leave alone / repoint / real dir / dangling / missing assets dir / outside `public/` / wiring |
| `tests/test_runbook_commands.py` | 6 tests pinning the runbook to the code: real `resolve_point` parameter names, the two-port asset check, `TAG=` == `__version__`, build stamp, release notes present |
| `siraj_research/api/geo_package.py` | `_assets_dir`, `_serve_check`, `asset` in the export payload |

## Deploy

No schema change. `build` + `restart` needed because the client bundle changes.

```bash
cd ~/frappe-bench
SITE=site1.local
APP=~/frappe-bench/apps/siraj_research
TAG=v2.4.7

cd "$APP"
REMOTE=$(git remote | head -1)
git fetch --tags --force "$REMOTE"
git checkout "$TAG"
grep -n '__version__' siraj_research/__init__.py        # "2.4.7"
grep -n 'def ensure_asset_link' siraj_research/geo_assets.py   # found

cd ~/frappe-bench
bench build --app siraj_research
bench --site "$SITE" clear-cache
bench restart

bench --site "$SITE" siraj-research install-offline-pack
```

Expect the export to now carry the serving proof:

```json
"export": {"written": true, "polygons": 95, "etag": "SIRAJ-OFFLINE-ADMIN:1.2",
           "asset": {"readable": true, "created": true,
                     "url": "/assets/siraj_research/data/geo-package.json"}}
```

`"created": true` means the link was missing and has just been made — that was
the 404. Then verify what the browser sees, on **nginx**:

```bash
for P in 80 8000; do
  printf 'port %s: ' "$P"
  curl -sk -o /dev/null -w 'status=%{http_code} bytes=%{size_download}\n' \
    -H "Host: $SITE" "http://127.0.0.1:$P/assets/siraj_research/data/geo-package.json"
done
```

`port 80 → 200` with ~191 000 bytes is the pass. `port 8000 → 404` is expected
in production and is not a defect.

And the two clicks, with the **correct** parameter names:

```bash
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 31.9038, "longitude": 35.2034}'   # Ramallah -> PS, PS-RBH

bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 32.0853, "longitude": 34.7818}'   # Tel Aviv -> IL, IL-TA
```

## Gate

```
pytest tests/ -q                       860 passed, 414 subtests
node tests/test_map_extent_wiring.js   21 passed, 0 failed
node tests/test_country_visibility.js  66 passed, 0 failed
node tests/test_country_index.js       47 passed, 0 failed
ruff (touched files)                   clean
```
