# SIRAJ v2.4.3 — a deploy runbook that survives a real bench

**Tag:** `v2.4.3` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.4.3`

Documentation-only release. The 2.4.x **code** is unchanged from v2.4.2; what
changed is the instruction to install it, after the first real deploy exposed
three assumptions that are false on the reference bench:

| Assumption | Reality on the bench |
| --- | --- |
| the git remote is `origin` | it is **`upstream`** — `git fetch origin` fails, the checkout silently stays on 2.3.x, and every later step runs old code |
| the clone has full history | it is **shallow** (`… (grafted, HEAD, tag: v2.3.1)`), so a tag fetch may need `--unshallow` |
| `bench setup requirements --app <app>` | this bench wants apps **positionally**: `bench setup requirements siraj_research` |

The failure mode was ugly because it *looked* like a broken feature:
`No such command 'install-offline-pack'`,
`ModuleNotFoundError: No module named 'siraj_research.api.geo_extent'`, and a
cascade `NameError: name 'siraj_research' is not defined` — all symptoms of a
checkout that never happened.

## What the runbook does now

* §1 detects the remote (`REMOTE=$(git remote | head -1)`), fetches the tag,
  documents the shallow-clone case, and — the important part — **proves the
  checkout before anything is built**: `__version__` must read `"2.4.3"` and
  `geo_extent.py`, `offline_admin.py` and `offline_data/admin_pack_v1/` must
  exist. If they don't, stop.
* §2 uses `bench setup requirements siraj_research`.
* §6b adds a nine-row troubleshooting table (symptom → cause → fix), including
  the `NameError` cascade and the "`install-offline-pack` prints nothing" case
  that belongs to v2.4.1 and older.
* Rollback wording corrected: `v2.3.1` is the last release before the 2.4.x
  line.

## Deploy (the corrected path)

```bash
cd ~/frappe-bench
SITE=site1.local
APP=~/frappe-bench/apps/siraj_research

cd "$APP"
REMOTE=$(git remote | head -1); echo "remote: $REMOTE"
git fetch --tags "$REMOTE" || git fetch --unshallow "$REMOTE"
git checkout v2.4.3

# prove it landed — all four must print OK and __version__ must be "2.4.3"
grep -n '__version__' siraj_research/__init__.py
test -f siraj_research/api/geo_extent.py        && echo "geo_extent    OK"
test -d siraj_research/offline_data/admin_pack_v1 && echo "pack          OK"
test -f siraj_research/offline_admin.py         && echo "offline_admin OK"
grep -c 'install-offline-pack' siraj_research/commands.py

cd ~/frappe-bench
bench setup requirements siraj_research
bench build --app siraj_research
bench --site "$SITE" migrate
bench --site "$SITE" clear-cache
bench restart

bench --site "$SITE" siraj-research install-offline-pack
bench --site "$SITE" siraj-research offline-pack-status
```

Expected: `feature_count: 95`, `per_level {"0": 6, "1": 89}`,
`activation.active: "SIRAJ-OFFLINE-ADMIN"`; then `offline-pack-status` prints
`pack_ok: true`, `import_status "Complete"`, `rows: 95`, coverage IL 6/6 ·
PS 14/16 · EG 27/27 · LB 8/8 · IQ 18/19 · NL 16/18, and `build_info` reports
`2026-12-03.v2.4.3`.

## Gate

```
$ PYTHONPATH=. python -m pytest tests/ -q
813 passed, 414 subtests passed
$ node tests/test_map_extent_wiring.js   → 21 passed, 0 failed
$ node tests/test_country_visibility.js  → 66 passed, 0 failed
$ node tests/test_country_index.js       → 47 passed, 0 failed
```
