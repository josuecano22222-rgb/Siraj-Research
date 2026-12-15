# SIRAJ Research — Release v2.12.5

**Date:** 2026-12-15 · **Tag:** `v2.12.5`

## Highlights

- **Data Group list-sort fix (live defect, A-31).** After the v2.12.4
  deploy, opening the Data Group list threw
  ``Order By has invalid backtick notation: `tabData Group`.`is_default``.
  Frappe v16's list view passes the DocType `sort_field` verbatim to
  `SortSelector.get_sql_string()`, which backtick-wraps it whole — the
  multi-sort `is_default desc, modified desc` became an unclosed term the
  query engine rejects. `sort_field` is now the single bare `is_default`
  (direction from the existing `sort_order: DESC`): the flagged default
  still sorts to the top of every list, search and link dropdown.
- **Regression pins.** The Data Group schema pin now asserts the single
  bare `sort_field` + `DESC` order, and a new app-wide sweep fails any
  DocType whose `sort_field` contains a comma or direction — the whole
  v16 list-view failure class.

## Changed

- `data_group.json`: `sort_field: "is_default desc, modified desc"` →
  `"is_default"` (`sort_order: "DESC"` unchanged).
- `tests/test_default_data_group.py`: updated contract pin + new sweep
  test (`test_no_doctype_declares_a_multi_or_directed_sort_field`).

## Validation

- Local engine harness against the pinned Frappe v16 parser reproduces
  the exact live error with the old string and accepts the fixed list /
  search order strings.
- Gates: pytest (full suite), `npm run test:js`, ruff (changed files),
  `git diff --check` — see the ledger CI row for the Frappe v16 run.

## Deploy

```bash
cd ~/frappe-bench
bench --site site1.local migrate      # DocType sort_field sync (required)
bench build
bench --site site1.local clear-cache
bench restart
```

Then verify: the Data Group list loads without the Order By error and the
flagged default is first; `siraj.bundle.*.js` carries
`2026-12-15.v2.12.5` stamps.
