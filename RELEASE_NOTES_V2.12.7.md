# SIRAJ Research v2.12.7

**Tag:** `v2.12.7` · **Date:** 2026-12-18 · **Predecessor:** [`v2.12.6`](RELEASE_NOTES_V2.12.6.md)

## Highlights

- **A-33 — relationship-dialog Data Group prefill fix (live defect).**
  The Explorer's "Add relationship" dialog could open with a blank
  required **Data Group** field, so saving failed with "Missing Values
  Required" even though `frappe.boot.siraj_default_data_group` was
  correct. Root cause: `FieldGroup` applies `df.default` in a microtask
  after the Dialog constructor returns, and the prefilled subject is
  read-only — its `change` event never fires — so the sync routine was
  skipped deterministically and never ran.
- **Fix.** The read-only field now seeds its `default` from the boot
  default through the same proven path as every other field default,
  and the subject-group sync runs unconditionally plus a delayed
  re-run after the async defaults settle — so the subject's own Data
  Group still wins over the boot default (HD-4 unchanged).
- **Regression coverage.** New jsdom suite
  `tests/test_explorer_relationship_dialog.js` pins four cases
  (subject has a group · subject's group wins · group-less fallback ·
  read-only value present in `get_values`). It fails on the pre-fix
  code (`'' !== 'GH'`) and passes after; wired into `npm run test:js`
  and the CI Node list.

## Upgrade

```bash
cd ~/frappe-bench/apps/siraj_research
git fetch origin --tags
git checkout v2.12.7
cd ~/frappe-bench
bench --site site1.local migrate   # no new patches in this release
bench build
bench --site site1.local clear-cache
bench restart
```

JS-only release: **build is required** (stamp changed), no schema or
patch changes. Hard-refresh the browser afterwards.

## Verification

- Source stamps read `2026-12-18.v2.12.7` across `__init__.py`,
  `record_icons.py`, `siraj-record-meta.js`, `siraj-map.js`, and
  `siraj_explorer.js`; `SIRAJ_BUILD` ends with `v2.12.7`.
- Open the Explorer → add a relationship from a record: **Data Group
  is prefilled** (the subject's own group, else the fixed default) and
  "Save relationship" succeeds.
- Console shows `[SIRAJ] build 2026-12-18.v2.12.7` on page load.
- Gates before release: pytest (incl. runbook/version probes for
  `v2.12.7`), `npm run test:js` (all suites incl. the new dialog
  regression), ruff on changed files, CI Node + Pure-Python + Frappe
  v16 Bench jobs green.

## Full changelog

See [`CHANGELOG.md`](CHANGELOG.md) for the complete history; audit
findings and their evidence live in
[`docs/audits/2026-12-comprehensive-audit.md`](docs/audits/2026-12-comprehensive-audit.md).
