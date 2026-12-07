# SIRAJ v2.4.2 — commands that tell you what they did

**Tag:** `v2.4.2` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.4.2`

A one-defect release, found while writing the operator runbook: the two new
bench commands returned their summary but printed nothing. Click discards a
command's return value, so `bench --site <site> siraj-research
install-offline-pack` imported 95 polygons and left an empty terminal.

## Fixed

* **`install-offline-pack` and `offline-pack-status` now print indented JSON.**
  Both go through `commands._emit`, which prints and returns — the same
  behaviour `bench execute` already had. `tests/test_offline_admin.py` asserts
  both commands use it, so a silent command cannot return.

## Added

* **[`docs/deploy-runbook-v2.4.md`](docs/deploy-runbook-v2.4.md)** — the whole
  deploy as copy-paste blocks: pre-flight, fetch (tag or branch),
  build/migrate/restart, pack import, **eleven** verification steps with the
  expected value for each, a one-shot log collector that writes a single file,
  the browser checklist (including the offline click), and rollback.

## Deploy

```bash
cd ~/frappe-bench
SITE=site1.local

cd apps/siraj_research && git fetch --tags --prune origin && git checkout v2.4.2 && cd ~/frappe-bench

bench build --app siraj_research
bench --site "$SITE" migrate
bench --site "$SITE" clear-cache
bench restart

bench --site "$SITE" siraj-research install-offline-pack     # skips if already imported
bench --site "$SITE" siraj-research offline-pack-status      # now prints its report
```

Verification: `offline-pack-status` prints `pack_ok: true`,
`dataset.import_status: "Complete"`, `dataset.feature_count: 95`, `rows: 95`,
`active_boundary: "SIRAJ-OFFLINE-ADMIN"`, coverage IL 6/6 · PS 14/16 · EG 27/27
· LB 8/8 · IQ 18/19 · NL 16/18. `build_info` reports
`2026-12-03.v2.4.2`. Then the four extent checks in the runbook (§4.3–4.6) and
the browser checklist (§6).

## Gate

```
$ PYTHONPATH=. python -m pytest tests/ -q
813 passed, 414 subtests passed
$ node tests/test_map_extent_wiring.js   → 21 passed, 0 failed
$ node tests/test_country_visibility.js  → 66 passed, 0 failed
$ node tests/test_country_index.js       → 47 passed, 0 failed
```
