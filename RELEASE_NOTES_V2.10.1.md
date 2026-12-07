# v2.10.1 — `examined: 0` now explains itself

`__version__ = "2.10.1"` · build `2026-12-03.v2.10.1` · 2026-12-03

## What you saw

```
bench --site site1.local siraj-research marriages-backfill
{
  "apply": false,
  "examined": 0,
  ...
}
```

The deploy was correct: `migrate` ran, the DocTypes synced, the build is
`v2.10.0` and the command exists. **`examined: 0` is a fact about the data** —
the backfill looks for Person records whose flat `spouse_name` field is filled,
and on that site none is. Nothing was skipped and nothing was lost; there is
simply no legacy single-spouse data to carry into the new table.

But a report that says "0" without saying *why* reads like a broken command, and
that is worth fixing.

## What changed

The same command now answers the question directly:

```json
{"persons_total": 412, "examined": 0, "already_has_rows": 0,
 "skipped_ambiguous": 0, "skipped_no_name": 0, "would_create": 0, "created": 0,
 "rows": [],
 "hint": "No Person on this site has a spouse name, so there is nothing to convert. …"}
```

* **`persons_total`** — every Person record on the site, so `examined: 0` is
  visibly "the archive does not use that field", not "no archive".
* **`skipped_no_name`** — records that prove a union without naming the spouse
  (`Married`/`Divorced` plus a marriage date or place). Those are reported and
  **not** converted: a row with no spouse and no `Person` link would be rejected
  by its own validator, and inventing a name is worse than leaving it.
* **`hint`** — printed whenever nothing was examined.

Nothing about what gets converted changed: `Married` → an open union,
`Divorced` → a divorced union, everything else reported.

## How to check your own bench

```sql
select count(*)                                                        as persons,
       sum(ifnull(spouse_name, '') <> '')                              as with_spouse_name,
       sum(ifnull(marital_status, '') <> '')                           as with_marital_status,
       sum(ifnull(marriage_date, '') <> '')                            as with_marriage_date
from `tabPerson`;

select marital_status, count(*) from `tabPerson` group by 1;
select count(*) from `tabPerson Marriage`;
```

If `with_spouse_name` is 0 and `with_marriage_date` is not, the legacy data has
dates but no names — `skipped_no_name` will count them, and the marriages you
record from now on live in the table.

## Deploying

```
cd ~/frappe-bench/apps/siraj_research
git fetch --tags --force "$(git remote | head -1)"
git reset --hard v2.10.1
cd ~/frappe-bench
bench build --app siraj_research
bench --site site1.local clear-cache
bench restart
```

No `bench migrate` this time: no DocType changed, only Python. Confirm the
console reads `[SIRAJ] build 2026-12-03.v2.10.1`.

## Gates

1 098 passed / 414 subtests (was 1 096 / 414) · JS 66 across 21 files · ruff
clean.
