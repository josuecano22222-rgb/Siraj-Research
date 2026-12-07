# v2.10.0 — More than one spouse

`__version__ = "2.10.0"` · build `2026-12-03.v2.10.0` · 2026-12-03

## The two requests

> Add a "Marital Status" field with options Married, Single, Divorced — and,
> since a person may have several spouses, come up with a creative solution.

The first is a one-line change: the field already existed under **Family** with
`Single` / `Married`, so it now reads `""`, **Single**, **Married**, **Divorced**.
Two things had to change with it: a divorce used to *hide* the Spouse and
Children sections, which is exactly backwards — a divorce does not erase the
family a marriage produced — and the blank still means "not recorded", so a
researcher is never forced to answer.

The second cannot be a field. A second "spouse name" box only moves the problem
one spouse down.

## A marriage is a row

`Person` → **Family** → **Marriages** is a new table (`Person Marriage`), one
row per union:

| | |
| --- | --- |
| **Spouse** | a `Person` link when the spouse has their own dossier, a name when the source only names them |
| **Marriage status** | Married · Divorced · Widowed · Separated — per union, not per person |
| **Marriage date** / **End date** | the comparable date *and* the wording the source used |
| **Marriage place** | a `Place` record, when known |
| **Notes** | anything else the source adds |

So a man with two wives has two ongoing rows. A widow has a Widowed row with the
date the union ended. A dossier whose spouse is a name in a 1998 file still
records the marriage — **a row never requires the spouse to exist as a record**,
the same rule the siblings table already follows.

## What the form then tells you

* **Marital status** is derived while rows exist: *Married* if any union is
  ongoing, *Divorced* if every union ended in divorce. It is **left as typed**
  for Widowed and Separated, because those are union facts the three-option
  field cannot express — a wrong answer would be worse than a general one. With
  no rows it is exactly what you typed, so old records keep working.
* **Current marriage** — a per-row tick, derived: marked Married and no end date.
* **Current spouse** — derived: the other partner of the newest ongoing union.
* **Family summary** — gains `Marriages: 2 · Current spouse: …`.

## One union, both dossiers

When a row links a `Person`, saving writes the reciprocal row on that person's
record: same status, same dates, same place, same notes, pointing back at you.
The mirror is matched on `(person, marriage_date)` and updated in place, so
editing a note once is enough. Removing the row removes the mirror — no ghost
unions. An ambiguous undated pair appends a new row instead of silently
rewriting the wrong one, and a spouse you may not write to is reported in an
orange message rather than written behind Frappe's permission check.

## Your existing dossiers

Nothing moved: the flat `spouse_name` / `marriage_date` / `marriage_place` block
is still there and still yours. To give an old dossier its first row:

```
bench --site site1.local siraj-research marriages-backfill
bench --site site1.local siraj-research marriages-backfill --apply
```

Only what the flat fields *prove* is converted — `Married` becomes an open
union, `Divorced` a divorced union. `Single`, Widowed and blank are counted as
`skipped_ambiguous`: those fields do not say a union existed, and inventing one
would be worse than leaving them alone. A record that already has rows is
counted and skipped. A rehearsal is the default; `--limit N` reads more than the
200 most recently modified.

## Why not a shared `Marriage` DocType

The other obvious design — one document per couple, both partners linked — makes
a `Person` depend on the existence of a second record. Most spouses in this
archive are named in a source and have no dossier; a marriage that cannot be
recorded gets written into a note instead. Embedded rows keep every dossier
complete on its own, and the reciprocal row adds the two-sided view when both
sides exist. The trade-off is written down in `docs/person-family.md`.

## Deploying

```
cd ~/frappe-bench/apps/siraj_research
git fetch --tags --force "$(git remote | head -1)"
git reset --hard v2.10.0

cd ~/frappe-bench
bench --site site1.local migrate        # required: a new DocType and new fields
bench build --app siraj_research
bench --site site1.local clear-cache
bench restart
```

`bench migrate` **is** required this time: `Person Marriage` is new, and
`Person` gains `marriages`, `current_spouse` and a new Select option. Confirm the
console reads `[SIRAJ] build 2026-12-03.v2.10.0` afterwards.

Then, if you want the old dossiers carried forward, rehearse the backfill
before applying it:

```
bench --site site1.local siraj-research marriages-backfill
```

## Gates

1 096 passed / 414 subtests (was 1 074 / 414) · JS 66 across 21 files · ruff
clean on every touched file. New `tests/test_marriage.py` (22), updated
`tests/test_person_family.py`, and seven bench-side integration tests in
`siraj_research/tests/test_person_family.py::TestMarriages` for the parts only a
live site can prove (the mirror, its removal, polygamy, bad dates).
