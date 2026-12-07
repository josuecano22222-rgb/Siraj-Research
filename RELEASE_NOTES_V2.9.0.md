# SIRAJ 2.9.0 — every published level, stored

`__version__ = "2.9.0"` · build stamp `2026-12-03.v2.9.0` · 2026-12-03

Six DocTypes have always described the world: **Country → Governorate →
District → Municipality → Village → Community**. Until now only the first two
could be filled, and only where a boundary proved them. A map click in Tokyo
found the prefecture and stopped; the 1 597 municipalities were a form asking for
something the app could not supply.

This release stores the published tree. **421 822 records across 194 countries**,
every level the source publishes, in the DocTypes that already exist — no new
DocType, no schema change, no re-import of anything already stored.

## What is now in the box

| | |
| --- | --- |
| Source | [openadmindata.org](https://openadmindata.org) — CC BY 4.0, attribution shipped |
| Countries | 194 (Nauru publishes no country code in its README) |
| Records | **421 822** — level 1: 3 192 · level 2: 56 928 · level 3: 110 930 · level 4: 250 772 |
| Bundle | 7.5 MB, 195 files, inside the app — nothing is fetched at runtime |
| Geometry | none: names, parents, identifiers and centroids only |

Indonesia 88 295 · Thailand 88 187 · Philippines 43 771 · Egypt 6 108 · Brazil
5 599 · Japan 1 644 (47 prefectures + 1 597 municipalities) · Kenya 1 787 ·
Lebanon 1 644 · Netherlands 468 · Iraq 413 · Israel 23 · Palestine 18.

## Three decisions that keep it honest

**A source level is matched by name, not position.** Palestine's level 1 is a
*Region*, a concept SIRAJ does not have. Filing it as a Governorate would have
looked like success. Instead:

| Country | Stored | Reported, not stored |
| --- | --- | --- |
| Palestine | 16 Governorates | 2 Regions |
| Egypt | 27 Governorates + 365 Districts | 5 716 Shiyakhas |
| Lebanon | 34 Governorates + Districts | 1 610 level-3 units |
| Israel | 6 Districts | 17 sub-districts |

Unconfigured countries map positionally and keep the source's own word in
`admin_level_type`, so a Thai *Tambon* is a Municipality that still says
`Tambon`.

**Identity before creation.** A record is matched by `source_feature_id`, then by
normalised name within its level, then by one extra token ("Tokyo Metropolis" ↔
"Tokyo"). A match keeps its name and learns what it lacked — the source id, and
an Arabic label when the local name is Arabic. A hand-made `PS-JEN` becomes
`PS-JEN` *with* `source_feature_id: PS0101` and `label_ar: جنين`. Run the import
twice: the second run reports `"created": 0, "matched": 16`.

**The tree is walked.** Palestine's governorates hang off Regions that SIRAJ does
not store, so their real parent is the country; the importer walks up to the
nearest stored ancestor and fills every ancestor Link a row needs. The 151
records whose ancestors the source never publishes at all (Mali 149, South Sudan
2) are counted as `orphans` and skipped — or kept under the country with
`--place-orphans`, with a note saying exactly why. The ledger balances either
way:

```text
created 414 326 + unmapped 7 345 + orphans 151 = bundle_records 421 822
```

## Two commands

```bash
bench --site site1.local siraj-research civil-catalogue-status --country PS
bench --site site1.local siraj-research civil-catalogue-import --country PS
```

`--dry-run` reports every row it would write and writes none. `--levels`,
`--limit`, `--create-countries` and `--place-orphans` narrow it. Writes are
100-row `bulk_insert` chunks with per-row fallback, committing as they go, so an
interrupted country resumes on re-run instead of restarting.

In the desk, every **Country** now carries a *Civil catalogue* section:
`Published · Stored · Missing` per level, the unmapped source levels, the licence
and attribution, **Preview** for anyone who may read, and **Store this country**
for System Manager where a request can honestly finish (under 5 000 records).
Thailand shows the bench command instead — 88 187 rows in a web request is a
timeout, not an import.

## What this release does not do

* **No geometry.** These records have no polygons; a click still resolves by
  boundary where a boundary exists, and now finds a stored row where it does not.
* **No invention.** A level SIRAJ lacks stays unplaced and reported. An orphan
  stays an orphan unless you ask for it to be kept.
* **No new DocType.** Country, Governorate, District, Municipality, Village and
  Community are unchanged; `Community` still has no `source_feature_id` column,
  and the importer filters its columns from the real DocType meta rather than
  guessing.

## Deploying

```bash
cd ~/frappe-bench
bench --site site1.local set-config maintenance_mode 1
cd apps/siraj_research && git fetch --tags && git checkout v2.9.0 && cd ../..
bench --site site1.local migrate
bench build --app siraj_research
bench --site site1.local clear-cache
bench --site site1.local set-config maintenance_mode 0
bench restart
```

Then, on the site:

```bash
# 1. The pack is intact (re-hashes all 195 files, 7.5 MB, offline).
bench --site site1.local execute siraj_research.civil_catalogue.verify --kwargs '{"deep": true}'

# 2. Japan's own numbers: 47 prefectures, 1 597 municipalities.
bench --site site1.local siraj-research civil-catalogue-status --country JP

# 3. Palestine first — the smallest real check of every rule.
bench --site site1.local siraj-research civil-catalogue-import --country PS --dry-run
bench --site site1.local siraj-research civil-catalogue-import --country PS
bench --site site1.local siraj-research civil-catalogue-status --country PS
```

What each must print:

| Step | Pass looks like |
| --- | --- |
| 1 | `"ok": true`, `"pack": "siraj-civil-catalogue-1"`, `"countries": 194`, `"records": 421822` |
| 2 | `"catalogue": {"records": 1644, "counts": {"1": 47, "2": 1597}}`, `"mapping": {"1": 1, "2": 2}`, `"stored": {"1": 0, "2": 0}` before the import |
| 3 | dry run: `"created": 16`, `"dry_run": true`, `"unmapped": {"1": {"label": "Region", "records": 2}}` |
| 4 | `"created": 16`, `"totals": {"bundle_records": 18, "unmapped_records": 2, "accounted_for": 18, "balanced": true}` |
| 5 | `"published": 18`, `"stored_total": 16`, `"missing": 2`, `"stored": {"1": 16, "2": 0}`, and the Region still reported as unmapped |

Re-run step 4 to prove idempotency: `"created": 0, "matched": 16`.

Storing everything (10–30 minutes depending on the box):

```bash
bench --site site1.local siraj-research civil-catalogue-import
```

The closing ledger must read `"created": 414326`, `"unmapped_records": 7345`,
`"orphan_records": 151`, `"accounted_for": 421822`, `"balanced": true`. Then:

```bash
bench --site site1.local siraj-research civil-catalogue-status | grep -c '"missing": 0'
```

Every country you expected to be complete prints `0`.

Open any Country in the desk: the *Civil catalogue* section must show the same
numbers, with the attribution line underneath. If a country shows `Missing` on
the form and `"missing": 0` in the command, the browser is serving a stale bundle
— `bench build --app siraj_research` and hard-reload.

## Gate

* Python: **1 036 passed, 414 subtests** (`pytest tests/`, Python 3.14 / frappe 16 target).
* JavaScript: **66 assertions** across 21 files, including the new
  `tests/test_country_catalogue_panel.js`.
* Ruff clean on every touched file.
* Bundle: `verify(deep=True)` → 194 countries, 421 822 records, all 195 sha256
  match.
* Reconciliation, all 194 countries, dry run: 414 326 + 7 345 + 151 = 421 822,
  `balanced: true`; with `--place-orphans`: 414 477 stored, 0 orphans.
