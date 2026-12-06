# SIRAJ 2.7.1 — two statements corrected

`__version__ = "2.7.1"` · build stamp `2026-12-03.v2.7.1` · 2026-12-03

The v2.7.0 deploy answered every check — audit clean, outline in 3 KiB, guards
unchanged — and the output still exposed two things the system said that were
not true. Both are fixed here, along with the deploy trap the same session hit.

## 1. Tokyo is a Prefecture, not a Governorate

The status line printed:

```text
Detected Japan (JP) / Tokyo (JP-13) — Governorate · SIRAJ-OFFLINE-WORLD
```

`Governorate` is SIRAJ's own taxonomy, correct in Palestine and wrong in 193
other countries. Detections now carry the country's own vocabulary:

| Click | Before | Now |
| --- | --- | --- |
| Tokyo | Governorate | **Prefecture** |
| Algiers wilaya | Governorate | **Wilaya** |
| Kyiv oblast | Governorate | **Oblast** |
| Ramallah | Governorate | Governorate *(registered configuration wins)* |
| Somewhere not in the table | Governorate | `Admin level 1` *(neutral)* |

Source: [Open Admin Data](https://openadmindata.org) — 194 countries' level
names, CC BY 4.0, shipped offline as a 22 KB file
(`offline_data/admin_level_names_v1.json`, credit line embedded). Names only:
no identifiers, no coordinates, no geometry, and no bulk import. The app never
contacts the site; `tools/build_admin_level_names.py` does, when the table is
rebuilt.

Resolution order is one function: registered configuration → reference → neutral
`Admin level N`. Each detected entry now reports which rule applied, as
`label_source` (`registered` / `reference` / `generic`), so the difference is
visible instead of assumed.

## 2. The outline's box described geometry that was not sent

```json
"bbox": [138.9228, 24.2121, 153.9856, 35.8773]     ← v2.7.0: the source's box
```

Tokyo administers Minami-Torishima, 1 800 km south-east, a part too small to
draw — the simplifier drops it, and correctly so. But the box reported the
source, so a client framing on it would zoom to the middle of the Pacific while
every drawn vertex sat west of 143 °E. Now, the same two-box convention
`admin_extent` already used:

```json
"bbox":     [138.9228, 35.4898, 139.886, 35.8773]   ← what was drawn
"bbox_all": [138.9228, 24.2121, 153.9856, 35.8773]  ← the unit's true extent
```

## 3. `bench update --reset` on a tag-pinned app

The session began with:

```text
ERROR: Command 'git symbolic-ref -q --short HEAD' returned non-zero exit status 1
```

`git checkout v2.7.0` leaves a detached HEAD; `bench update` asks each app for
its branch first and aborts. Nothing was corrupted, but the update stopped
before `migrate`. The runbook now documents both halves: defuse it before any
update (switch back to the branch — same commit, `git diff --stat v2.7.1 HEAD`
is empty), and finish an update that already aborted (`migrate`, `build`,
`clear-cache`, `restart`).

## Deploying

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git fetch --tags "$REMOTE"
git checkout v2.7.1
grep -n '__version__' siraj_research/__init__.py     # "2.7.1"

cd ~/frappe-bench
SITE=site1.local
bench --site "$SITE" migrate        # finishes the update that aborted, idempotent
bench build --app siraj_research
bench --site "$SITE" clear-cache
bench restart
```

Verification:

```bash
echo "### 4.16b two boxes (bbox ends < 145 °E, bbox_all > 150 °E)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_outline \
  --kwargs '{"pcode": "JP-13"}' | grep -o '"bbox[_a-z]*": \[[^]]*\]'

echo "### 4.16 audit unchanged (expect total 4727, clean true)"
bench --site "$SITE" siraj-research world-audit

echo "### 4.3 detail guard unchanged (expect fit stored, zoom 11)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-RBH"}'
```

Then click Tokyo: the status line should read `Prefecture`; click Ramallah: it
must still read `Governorate`.

## Gate

`991 passed`, 414 subtests, ruff clean; Node `test_map_extent_wiring.js` 37/0,
`test_country_visibility.js` 66/0, `test_country_index.js` 47/0.

## What the v2.7.0 audit said, for the record

```json
{"total": 4727, "with_country": 4727, "matched_country": 4727,
 "missing_country": 0, "orphan_country": 0, "mismatched": [],
 "unmatched_codes": [], "clean": true, "country_documents": 250}
```

Every world polygon links to a Country document whose code matches its P-code
prefix. Nothing to repair, so nothing was repaired.
