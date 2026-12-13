# SIRAJ Research 2.12.0 — contextual navigation

Released 2026-12-13. Build stamp: `2026-12-13.v2.12.0`.

## Navigation

- The app Dock now has 11 entries: Home, SIRAJ Explorer, SIRAJ Diagnostics,
  Registry, Administrative Geography, Spatial Data, Military & Operations,
  Reference Data, Access & Governance, Configuration, and Insights.
- Each Dock entry opens its own focused Sidebar. Data and report shortcuts are
  scoped to their section and open the corresponding destination directly.
- Related Sidebar shortcuts are arranged into collapsible groups. They do not
  duplicate other sections or repeat the Dock's section names.
- Home remains a distinct dashboard with its own shortcuts.

## Branding and translations

- Added the formal SIRAJ app mark for the application screen.
- Sidebar group labels include Arabic translations; source labels remain English.

## Validation

- Python suite: 1,128 tests and 415 subtests passed.
- JavaScript suite: passed.
- `git diff --check`: passed.

This release has source and contract-test validation; it does not claim an
installation or migration rehearsal on a target Bench. Review the v16 deployment
and rollback documentation before migrating an existing site.
