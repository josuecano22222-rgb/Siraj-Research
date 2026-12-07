# v2.10.3 — the gate was right

`__version__ = "2.10.3"` · build `2026-12-03.v2.10.3` · 2026-12-03

The pull request stayed red. None of it was your site; all of it was the gate
doing its job on things this branch had left behind.

| what CI said | what was actually wrong |
| --- | --- |
| `Frappe v16` — `test_api_data_group_isolation`, `AssertionError: 58 != 56` | the endpoint census grew from 52 to 58 between v2.8.0 and v2.9.0; the tripwire still said 56 |
| `Frappe v16` — `test_person_family`, 1 failure | a new marriage row keeps its date as **text** until reloaded; the test compared text with a `date` object |
| `Frappe v16` — `admin_outline`, `no_geometry_for_code` | the isolation fixtures build users, groups and places, never a boundary; the test demanded a drawn polygon on a site with no geometry |
| `Frappe v16` — `preview`, `0 != 16` | `install-app` seeds Palestine's 16 governorates as reference data, so a dry run would create 0 of them, not 16 |
| `Static Validation` — exit 2 | the 31 Arabic rows added in v2.10.0/2.10.2 ended in CRLF; `git diff --check` rejects trailing whitespace |
| `Ruff (changed files only)` — RUF012 | `tests/test_form_integrity.py` had a mutable class attribute |

All of them are fixed. Each was a test asserting something a fresh install
cannot promise — a boundary nobody imported, a dry run that "must" create rows
the reference seed already provides. They now assert the promise the code
actually makes. Nothing in the application's behaviour changed: no DocType, no
field, no validation, no command.

## Deploying

Nothing to deploy if you are already on 2.10.2 — this release exists so the
branch and `main` carry a tag whose CI is green. If you want the stamp to match:

```
cd ~/frappe-bench/apps/siraj_research
git fetch --tags --force "$(git remote | head -1)"
git reset --hard v2.10.3
cd ~/frappe-bench
bench build --app siraj_research
bench --site site1.local clear-cache
bench restart
```

No `bench migrate`: no schema or DocType change.

## Gates

1 098 passed / 414 subtests · JS 66 across 21 files · ruff clean on every Python
file this branch touches · `git diff --check` clean · DocType JSON and Python
syntax clean.
