# SIRAJ 2.9.2 — the report stops lying about a good import

`__version__ = "2.9.2"` · build stamp `2026-12-03.v2.9.2` · 2026-12-03

2.9.1 made the full 194-country import possible, and it ran: **410 493 created,
3 833 matched, 2 688 updated, 151 skipped, 0 countries failed, balanced**. Then
the status report described that success in a way no operator could act on — and
in one place, in a way that looked better than it was. Both are fixed here, and
nothing else changes.

## What the bench showed

```text
civil-catalogue-status --country EG
catalogue {"1": 27, "2": 365, "3": 5716}
stored    {"1": 27, "2": 512, "3": 0}
missing   5569
```

Three numbers, all three wrong in the same way:

* **5 569 missing** — Egypt's 5 716 Shiyakhas are level 3, and SIRAJ has no
  Shiyakha DocType. They can never be stored. Counted as missing, they made a
  perfect import look 5 569 rows short, forever. Re-running could not clear it,
  because there was nothing to clear.
* **512 stored districts against 365 published** — 147 rows nobody asked for.
  The clamp `max(published − stored, 0)` made this invisible: `missing` was not
  negative, so the report read as healthy.
* **`missing` was one number for a three-level country** — a shortfall at one
  level and a surplus at another could cancel out.

## 1. A row can only be missing if there is somewhere to put it

`status()` now separates what the source publishes from what SIRAJ can store:

| field | Egypt | Palestine |
| --- | --- | --- |
| `published` | 6 108 | 18 |
| `placeable` | 392 (27 + 365) | 16 (governorates) |
| `stored_placeable` | 392 (27 + 365) | 16 |
| `missing` | **0** | **0** |
| `unplaceable` | 5 716 (Shiyakhas) | 2 (Regions) |

The unplaceable levels are still reported, still listed as `unmapped` with their
reason (`level_not_declared`), and still in the bundle — they are simply not
counted as work the import can do. The same fields are on every `coverage` row,
and the desk panel's headline now reads `Published 16 · Stored 16 · Missing 0`
on Palestine instead of `Published 18 · Stored 16 · Missing 2`.

## 2. A surplus is now visible

Each row carries `surplus` per level and `surplus_total`; the totals carry
`surplus` and `surplus_countries`. On the bench that is:

```text
"surplus": {"2": 147}
"surplus_total": 147
"advice": "147 stored rows at level 2 are not in the pack; run
           `civil-catalogue-duplicates --country EG`"
```

Those 147 are not a new defect — they are what an import run *before* the 2.9.1
identity fixes left behind, and `civil-catalogue-duplicates` (added in 2.9.1) can
prove and merge them. What was wrong was that the report did not say so.

`complete` and `complete_countries` keep their plain meaning — nothing that can
be stored is missing. A country with a surplus is complete *and* has a surplus
reported beside it; the two are different questions and are no longer one number.

## 3. `--summary`: the shape an operator can act on

A 194-country status dump is a thousand lines. The new flag prints the totals,
then one line per country that still owes rows, biggest shortfall first, plus a
`surplus` list:

```bash
bench --site site1.local siraj-research civil-catalogue-status --summary
```

## Upgrade

```bash
cd ~/frappe-bench
bench --site site1.local migrate      # no schema change; keeps the stamp honest
bench build --app siraj_research
bench --site site1.local clear-cache
bench restart
```

Then read the site, not the log:

```bash
# Totals + only the countries still owing rows. Expect "missing": 0 where the
# import did its job, and a short surplus list where an older run left rows.
bench --site site1.local siraj-research civil-catalogue-status --summary

# Egypt specifically: expected missing 0, surplus {"2": 147}.
bench --site site1.local siraj-research civil-catalogue-status --country EG

# If (and only if) a surplus appears, prove what it is before merging.
bench --site site1.local siraj-research civil-catalogue-duplicates --country EG
bench --site site1.local siraj-research civil-catalogue-duplicates --country EG --apply
```

Nothing is deleted by the status change. `--apply` on `civil-catalogue-duplicates`
is the only command here that writes, it only touches rows it can prove are
duplicates of a kept row, and it refuses — with a reason — everything it cannot.

## Compatibility

* Fields are **added**; nothing is removed. `missing` changes meaning: it now
  counts only rows that could have been stored. Any external dashboard that
  compared `missing` with `published` should compare it with `placeable`.
* No schema change, no data migration, no change to the bundle
  (`siraj-civil-catalogue-1`, 194 countries, 421 822 records).
* Codes, names and existing rows are untouched.

## Gate

**1 048 passed, 414 subtests** (2.9.1: 1 046); civil catalogue alone 40; JS 66
assertions across 21 files; ruff clean on every touched file. New tests: an
over-count surfaces as `surplus` and never as a healthy zero, and the summary
prints totals plus only the countries that owe rows.
