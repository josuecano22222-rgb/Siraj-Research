# SIRAJ v2.4.4 — the pack can finally be imported

**Tag:** `v2.4.4` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.4.4`

The first real import of the offline pack failed on a field length:

```
CharacterLengthExceededError: Boundary Dataset SIRAJ-OFFLINE-ADMIN:
'Source' (Bundled pack: Natural Earth 1:10m admin-0 countries (public domain) +
OpenStreetMap ISO 3166-2 boundaries via country-levels-export (ODbL 1.0,
© OpenStreetMap contributors)) will get truncated, as max characters allowed is 120
```

`Boundary Dataset.source` is a **120-character Data field**; the constant was
**172**. Frappe validates length *before* the insert, so nothing was written:
no dataset row, no polygons, no active layer, no browser package. The pack
itself was fine — `pack_ok: true`, hash verified — which is exactly why this
needed a fix in the import, not in the data.

## Fixed

* **`DATASET_SOURCE` is 88 characters:** “Natural Earth 1:10m (public domain) +
  OpenStreetMap via country-levels-export (ODbL 1.0)”. The full attribution
  (both sources, both licences, © OpenStreetMap contributors) moved to
  **`import_log`**, which is Long Text — no attribution is lost.
* **Every length-limited write goes through `_fit(value, limit)`** — `code`,
  `label_en`, `label_ar`, `source`, `version_tag`, `url`. A future manifest or
  label change truncates instead of aborting an import.

## Why the tests missed it, and what changed

The import path could not run outside a bench: `geo_import` imports `frappe` at
module import time, so `tests/` only ever exercised the pure helpers — the
manifest, the resolver, the records — never `_ensure_dataset` against a
Document that validates lengths.

* `import_pack` now resolves its Admin Boundary writer through
  `_admin_boundary_writer()` (override: `_UPSERT_OVERRIDE`), a documented seam.
* `tests/test_offline_admin.py` drives **a fake bench** whose Documents
  reproduce Frappe's length validation on assignment *and* on save, and asserts
  the whole outcome: 95 rows written, `per_level {"0": 6, "1": 89}`,
  `import_status Complete`, `feature_count 95`, `import_progress 100`,
  `index_version` bumped, `version_tag` = pack hash, attribution present in
  `import_log`, a second run returning `{"skipped": "up_to_date"}`, `--force`
  re-importing, and a mid-import failure rolling back with the dataset marked
  `Failed`.
* A regression test feeds a **400-character** source string and asserts the
  import still completes with the value truncated to 120 — the exact bench
  failure, reproduced and closed.
* Column-length guards read `boundary_dataset.json` and `admin_boundary.json`
  and assert every constant and every pack-derived value fits its column.

Suite: **35** tests in `tests/test_offline_admin.py`, **820** overall.

## Deploy

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git fetch --tags "$REMOTE"
git checkout v2.4.4
grep -n '__version__' siraj_research/__init__.py      # "2.4.4"

cd ~/frappe-bench
bench build --app siraj_research
bench --site site1.local clear-cache
bench restart                                         # sudo on this bench

bench --site site1.local siraj-research install-offline-pack
bench --site site1.local siraj-research offline-pack-status
```

No `migrate` is required (no DocType change), but it is harmless.

Expected `install-offline-pack`:

```json
{"dataset": "SIRAJ-OFFLINE-ADMIN", "pack": "siraj-offline-admin-1",
 "version": "65f493a8c9632478", "feature_count": 95,
 "per_level": {"0": 6, "1": 89}, "unresolved": [],
 "gaps": ["IQ-KR: …", "NL-BQ1: …", "NL-BQ2: …", "PS-BTH: …", "PS-JEM: …"],
 "coverage": {"…": "…"},
 "activation": {"active": "SIRAJ-OFFLINE-ADMIN", "previous": null},
 "export": {"written": true, "polygons": 95, "places": 0, "etag": "…",
            "path": "…/public/data/geo-package.json"}}
```

Then `offline-pack-status` must show `dataset.import_status: "Complete"`,
`feature_count: 95`, `rows: 95`, `active_is_pack: true`.

## Gate

```
$ PYTHONPATH=. python -m pytest tests/ -q
820 passed, 414 subtests passed
$ node tests/test_map_extent_wiring.js   → 21 passed, 0 failed
$ node tests/test_country_visibility.js  → 66 passed, 0 failed
$ node tests/test_country_index.js       → 47 passed, 0 failed
```
