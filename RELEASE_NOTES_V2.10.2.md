# v2.10.2 — the Marriages section obeys the marital status

`__version__ = "2.10.2"` · build `2026-12-03.v2.10.2` · 2026-12-03

## What changed

The Spouse and Children sections hide themselves for a person whose marital
status says there is nothing to show. The Marriages section now does the same:

```
eval:doc.marital_status != 'Single' || (doc.marriages && doc.marriages.length)
```

| marital status | section |
| --- | --- |
| Married | shown |
| Divorced | shown |
| Single | **hidden** — unless rows already exist |
| blank (not recorded) | shown |

Two clauses beyond "the same as Spouse" are deliberate, and both protect data
rather than decorate it:

- **Rows keep it visible.** A status change never hides a union that has already
  been recorded. (Frappe keeps hidden values anyway, but a table you cannot see
  is a table you cannot check.)
- **A blank status shows it.** Spouse and Children hide when the status is
  blank; the marriages table does not, because a widowed or separated person's
  union is *recorded there* — the three-option field cannot say "Widowed", so
  hiding the table would leave it unreachable and the marriage unrecordable.

The section's description says all of this in the form, in Arabic and English.

## Deploying

Python and DocType metadata only — no schema change, so no `bench migrate`
required:

```
cd ~/frappe-bench/apps/siraj_research
git fetch --tags --force "$(git remote | head -1)"
git reset --hard v2.10.2
cd ~/frappe-bench
bench build --app siraj_research
bench --site site1.local clear-cache
bench restart
```

`depends_on` is part of the DocType metadata, so **`bench migrate` is the honest
way to push it** — `migrate` is what rewrites the DocType columns in the
database. It is safe here: nothing is added or dropped. Run it if the section
still appears for a Single person after the restart:

```
bench --site site1.local migrate
bench --site site1.local clear-cache
```

Confirm the console reads `[SIRAJ] build 2026-12-03.v2.10.2`.

## Gates

1 098 passed / 414 subtests · JS 66 across 21 files · ruff clean.
