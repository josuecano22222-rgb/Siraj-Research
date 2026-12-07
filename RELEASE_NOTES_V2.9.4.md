# SIRAJ 2.9.4 — a migrate that cannot run backwards

`__version__ = "2.9.4"` · build stamp `2026-12-03.v2.9.4` · 2026-12-03

A `git switch` moved a bench app directory onto a branch left over from the
2.2.0 era while the site held a 2.9.1 database. `migrate` then tried to turn
`tabAdmin Boundary.area_m2` — a bigint holding square metres since 2.4.5 — back
into `decimal(21,9)`, which cannot hold a country:

```text
MySQLdb.DataError: (1264, "Out of range value for column 'area_m2' at row 2")
```

Nothing was lost: that ALTER failed, so the schema stayed as it was. The next
stale checkout might drop a column instead of overflowing on it, and Frappe's
schema sync would do exactly that without a word. So this release puts a guard in
front of the schema sync, and writes down the recovery that unstuck the bench.

## 1. The guard

`before_migrate` runs in Frappe's `pre_schema_updates` — **before the first
DocType is synced**. For the seven tables the geo layers and the civil catalogue
write to (Country, Admin Boundary, Governorate, District, Municipality, Village,
Community) it compares:

* the columns the **site** has,
* the columns **this checkout's DocType JSON** defines,
* minus the custom fields the site created itself.

More than two columns that only the database knows about, in a table that holds
rows, stops the migrate:

```text
This checkout is older than the database it is migrating.

Its DocType definitions do not contain these columns, which hold data in the site:

  Governorate: parent_pcode, label_en, source_kind, source_feature_id
  …

Frappe's schema sync would drop them (or fail altering a column whose type got
smaller). Nothing has been changed: this check runs before the first DocType is
synced.
```

Then the commands that put the app directory back on the release.

Deliberate choices:

| case | behaviour |
| --- | --- |
| a site that matches its code | no query beyond the column lists, no output |
| one field removed in a later release | allowed — that is an edit, not a downgrade |
| a column the site added itself (custom field) | allowed — somebody's work, not evidence |
| an unreadable or missing DocType JSON | "cannot tell", allowed |
| an empty table | allowed — nothing to lose |
| migrating backwards on purpose | `bench --site <site> set-config allow_siraj_downgrade 1` |

## 2. The recovery, written down

The bench branch had **451 commits the remote did not have and 25 it did**, so
`git pull --ff-only` refused, and `git switch` had already moved the tree to that
older line. The runbook now says what to do — and what not to:

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)

git status --short          # must be empty; if not: git stash push -m before-update
git tag "rescue/$(date +%F)-$(git rev-parse --short HEAD)"   # keep the old tip
git fetch "$REMOTE"
git reset --hard "$REMOTE/arena/528970d5-siraj-research"

grep -n '__version__' siraj_research/__init__.py
test -f siraj_research/civil_catalogue.py && echo "catalogue OK"
```

`git reset --hard` is safe **here** because the tree was clean and the old tip is
now a tag. It moves a branch, so HEAD stays attached and `bench update` keeps
working. Never merge or rebase a bench onto a rewritten history.

The pre-flight checklist also grew two lines that would have caught this before
`migrate` started (`civil_catalogue.py` exists, the civil pack directory exists),
and one command that proves the commands themselves arrived:

```bash
bench --site site1.local siraj-research civil-catalogue-status --help | grep -q -- --summary \
  && echo "commands OK"
```

## Upgrade

App source first, then the schema — in that order, and prove each step:

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git status --short                 # empty, or stash
git fetch --tags "$REMOTE"
git switch arena/528970d5-siraj-research
git pull --ff-only "$REMOTE" arena/528970d5-siraj-research
#   refused? the local branch is on another history:
#   see docs/deploy-runbook-v2.4.md · "reset, never merge"

grep -n '__version__' siraj_research/__init__.py    # must read "2.9.4"
test -f siraj_research/civil_catalogue.py && echo "catalogue OK"

cd ~/frappe-bench
bench --site site1.local migrate
bench build --app siraj_research
bench --site site1.local clear-cache
bench restart
bench --site site1.local siraj-research civil-catalogue-status --help | grep -q -- --summary \
  && echo "commands OK"
```

If `migrate` stops with "This checkout is older than the database", that is the
guard doing its job: the app directory is not the release, and nothing was
changed. Fix the checkout and run it again.

## Compatibility

* No schema change, no data migration, bundle untouched.
* One new module (`siraj_research/guards.py`) and one hook (`before_migrate`).
* The guard never fires on a forward upgrade or a fresh install.

## Gate

**1 063 passed, 414 subtests**; 8 tests in `tests/test_guards.py`; JS 66 assertions
across 21 files; ruff clean on every touched file.
