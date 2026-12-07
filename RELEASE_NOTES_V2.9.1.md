# SIRAJ 2.9.1 — the catalogue meets a real bench

`__version__ = "2.9.1"` · build stamp `2026-12-03.v2.9.1` · 2026-12-03

2.9.0 was built and tested against a fake site. The bench found four things the
fake could not: **one blocker, one duplicate, one silent collapse of same-named
districts, and one command that only worked in Python**. All four are fixed here,
and the fake is now strict enough to fail the way MySQL does.

## 1. The blocker: MySQL error 1054

```text
MySQLdb.OperationalError: (1054, "Unknown column 'source_feature_id' in 'SELECT'")
```

Only **Governorate** has a `source_feature_id` column. District, Municipality,
Village and Community do not. The writer filtered its columns per DocType; the
*reader* did not, so the first country whose mapping reached District — Egypt —
died before writing a row, and the whole 194-country run stopped there.

`_existing()` now asks each DocType only for columns it actually has. The fake
site answers an unknown column with `1054` instead of silence, so
`test_a_doctype_without_source_feature_id_is_never_queried_for_it` fails if this
ever comes back.

## 2. The duplicate: a second Ramallah

Palestine's first run reported `created: 1, matched: 15` — sixteen governorates
became seventeen. The catalogue says **"Ramallah"**; SIRAJ's own reference data
says `PS-RBH` is **"Ramallah and al-Bireh"**, aliased **"Ramallah"** in
`governorates.json`. The importer never read its own aliases.

Identity now has four steps, in this order:

| # | Rule | What it catches |
| --- | --- | --- |
| 1 | `source_feature_id` | a row this importer already made |
| 2 | the name, at the same level — same parent outranks a stranger, and an ambiguous name never matches | "Jenin" = "Jenin" |
| 3 | the P-code this record *would* be given already exists | a row whose label was edited but whose identity did not change |
| 4 | one name is a word-prefix of the other, and exactly one row at that level fits | "Ramallah" ⊂ "Ramallah and al-Bireh" |

Aliases from `setup/reference_data/*.json` are indexed alongside each row's own
labels, so step 2 alone now answers Palestine correctly: **`created: 0,
matched: 16`**, and `PS-RBH` learns `source_feature_id: PS0130`.

**The row 2.9.0 already created is still on the site.** A second run would follow
its source id to that artefact. Two new pieces handle it:

* the import now notices when the holder of a source id is an artefact with a
  reference twin, follows the twin instead (`matched_by: {"twin": 1}`) and lists
  the leftover in `duplicates`;
* `civil-catalogue-duplicates` finds those leftovers across every country, proves
  each one is safe — **no children, no geometry** — and removes them only with
  `--apply`.

```bash
# What is left over, and why removing it is safe. Writes nothing.
bench --site site1.local siraj-research civil-catalogue-duplicates --country PS

# Remove the rows that are safe to remove.
bench --site site1.local siraj-research civil-catalogue-duplicates --country PS --apply
```

```json
{"pack": "siraj-civil-catalogue-1", "safe_to_merge": 1, "blocked": 0,
 "apply": true,
 "removed": [{"doctype": "Governorate", "name": "PS-RAMALLAH", "kept": "PS-RBH"}],
 "rows": [{"country": "PS", "doctype": "Governorate", "level": 1,
           "remove": "PS-RAMALLAH", "remove_label": "Ramallah",
           "keep": "PS-RBH", "keep_label": "Ramallah and al-Bireh",
           "children": 0, "has_geometry": false, "safe": true}]}
```

A row someone drew a boundary on, or a row other rows point at, is `blocked` and
never touched. Only rows this importer created (`source_kind: Imported`) are ever
considered.

## 3. The rows that quietly collapsed

Egypt publishes 365 districts. The first run wrote 343 and reported `22 matched`
— on a site with no districts at all. A second run then created 18 more.

Two districts can share a name inside one governorate. The record that created
`EG-…-MARKAZ-X` had its P-code indexed, so the *next* record with the same name
found that fresh row, "matched" it, and was never stored. Rows created during a
run are now claimed, so each source record answers for exactly one row: Egypt
writes **392** and a second run writes **0**.

## 4. The command that only worked in Python

```text
NameError: name 'true' is not defined. Did you mean: 'True'?
```

`bench execute` evaluates `--kwargs` as **Python**, not JSON. Every example is
now `--kwargs '{"deep": True}'`, and `verify()` accepts `"true"` as well, because
the mistake should not need a second round-trip.

## What the bench proved before it broke

Palestine's stored state, read from the live site:

```json
"stored": {"1": 16, "2": 61, "3": 1, "4": 7, "5": 2}, "published": 18, "missing": 0
```

The reference governorates, districts, municipalities, villages and communities
were already there. That is why the correct result for Palestine is `matched: 16`
and `created: 0` — not `created: 16`, as 2.9.0's notes said. On a site with no
reference rows at all, `created: 16` remains right.

The pack itself verified on the first try: `"ok": true, "countries": 194,
"records": 421822`.

## Deploying

```bash
cd ~/frappe-bench
bench --site site1.local set-config maintenance_mode 1
cd apps/siraj_research && git fetch --tags && git checkout v2.9.1 && cd ../..
bench --site site1.local migrate
bench build --app siraj_research
bench --site site1.local clear-cache
bench --site site1.local set-config maintenance_mode 0
bench restart
```

## Verifying — in this order

```bash
# 1. The pack (Python kwargs, True not true).
bench --site site1.local execute siraj_research.civil_catalogue.verify --kwargs '{"deep": True}'

# 2. The leftover from 2.9.0: one Ramallah, safe to remove.
bench --site site1.local siraj-research civil-catalogue-duplicates --country PS

# 3. Remove it.
bench --site site1.local siraj-research civil-catalogue-duplicates --country PS --apply

# 4. Palestine now matches instead of creating.
bench --site site1.local siraj-research civil-catalogue-import --country PS --dry-run

# 5. And stores nothing new.
bench --site site1.local siraj-research civil-catalogue-import --country PS

# 6. Egypt: the country whose districts killed the run.
bench --site site1.local siraj-research civil-catalogue-import --country EG
bench --site site1.local siraj-research civil-catalogue-status --country EG
```

| Step | Pass looks like |
| --- | --- |
| 1 | `"ok": true`, `"countries": 194`, `"records": 421822` |
| 2 | `"safe_to_merge": 1`, `"rows": [{"remove": "PS-RAMALLAH", "keep": "PS-RBH", "children": 0, "has_geometry": false, "safe": true}]` |
| 3 | `"removed": [{"doctype": "Governorate", "name": "PS-RAMALLAH", "kept": "PS-RBH"}]` |
| 4 | `"created": 0`, `"matched": 16`, `"duplicates": []`, `"balanced": true` |
| 5 | same numbers, `"dry_run": false`; `civil-catalogue-status --country PS` shows `"stored": {"1": 16, …}` |
| 6 | no traceback. Egypt reports `"created": 392` on an empty site, or `"matched": 392` after a run; `"unmapped": {"3": {"label": "Shiyakha", "records": 5716}}` either way |

Re-run step 6 immediately: the second run must report `"created": 0, "matched": 392`
and the District table must still hold 365 rows. That pair of numbers is what
proves no record was collapsed into another.

Then the full run, which is what failed before:

```bash
bench --site site1.local siraj-research civil-catalogue-import
```

It must end with `"failed_countries": []` and `"balanced": true`.

## Gate

* Python: **1 046 passed, 414 subtests** (was 1 036).
* JavaScript: 66 assertions, 21 files — unchanged, the panel needed no fix.
* Ruff clean; the fake site now raises `1054` on unknown columns, so the class of
  bug that stopped the bench is a failing test rather than a field report.
