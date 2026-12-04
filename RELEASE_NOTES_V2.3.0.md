# SIRAJ Research 2.3.0 — Frappe v16 support

Released against **Frappe framework v16.62.2** (tag `v16.62.2`, commit `5cd95b9`).
`__version__ = "2.3.0"`, build stamp `2026-12-03.v2.3.0`.

This is the first release that targets v16 only. It is a **targeted upgrade of
the workspace, navigation and Explorer surfaces**, not a rewrite: the DocTypes,
controllers, patches and permission model of 2.2.0 are carried forward.

## What is in this release

### Frappe v16 compatibility

Four defects found on a clean v16 site were fixed in product code, not in tests:

- `api/location_cascade.py` no longer assumes `frappe.request` is bound outside
  a request (`getattr` raises `RuntimeError: object is not bound`).
- `Importer` subclasses implement `before_import()`, the v16 hook name.
- `frappe.has_permission("Person", "create", doc=…)` is answered with the v16
  signature (`doc` may be a dict); the previous call returned `False` on site.
- The `delete_research_event` patch asserts its own message rather than
  framework wording, and `test_api_static` is collectable by the Bench gate.

### Sidebar and tree view

- `Sidebar "Siraj Research"` — 45 curated links in 8 sections, shipped as
  standard data (`siraj_research/siraj_research/sidebar/…`) with a matching
  Workspace.
- Labels are stored **English-only**; Arabic is supplied by
  `translations/ar.csv` and applied at render time by
  `public/js/siraj-nav-i18n.js`, which wraps
  `frappe.ui.Sidebar.prototype.load_sidebar_data`. This keeps row identity
  single-language (the sidebar editor derives identity from the label) while
  an Arabic user still reads `السجل`, `البيانات المكانية`, …
- `Sidebar` has no migration hash in v16, so the importer skips a file whose
  `modified` is not newer than the row. Every change to
  `sidebar/…/siraj_research.json` must bump `modified`; see
  `SIDEBAR_AND_TREE_VIEW.md`.
- Tree create controls (`Add`) restored on Place and Military Unit through
  `utils/tree_group.py` + `public/js/siraj-tree-actions.js`, with per-DocType
  settings tests.

### Explorer

- The record identity block (glyph, type, title, ID with copy, state chip,
  actions) moved from a sticky banner into the **Overview** tab; the tab strip
  keeps the dismiss control and `Escape` still closes the panel.
- **Ordered Leaflet lease** (`public/js/siraj-map/siraj-leaflet-loader.js`).
  `frappe.require(list)` runs the list through `Promise.all`, so listing
  `leaflet.js` and `leaflet.markercluster.js` together never guaranteed order;
  the plugin resolves the bare global `L` at eval time and threw
  `Cannot read properties of undefined (reading 'extend')`, killing the whole
  geography view with `L.markerClusterGroup is not a function`. The lease
  loads the two scripts strictly in order, refuses to hand a non-Leaflet
  `window.L` to the plugin (desk ships its own Leaflet 1.2.0 in
  `leaflet.bundle.js`), repairs a stub global from `window.leaflet`, and
  reports `cluster: false` so the view degrades to unclustered pins instead of
  failing.
- `/app/siraj-diagnostics` loads again: its Jinja `.html` template is gone and
  the page builds its body from `siraj_diagnostics.js`, because v16 serialises a
  page template into a single-quoted literal without escaping (KI-27).
- `SirajLeaflet.diagnostics()` returns the live picture
  (`{hasGlobal, isLeaflet, version, cluster, …}`) for bug reports.

### Data and patches

- `v2_1/delete_research_event` + `v2_2/drop_research_event_table` retire the
  research-event DocType and its table; `v1_2/add_admin_geography_indexes`
  adds the index used by the cascade.

### Documentation

`V16_MIGRATION_PLAN.md`, `V16_DEPLOYMENT_GUIDE.md`, `V16_ROLLBACK_GUIDE.md`,
`V16_COMPATIBILITY_REPORT.md`, `V16_KNOWN_ISSUES.md`, `V16_TEST_REPORT.md`,
`V16_LOCAL_VALIDATION.md`, `SIDEBAR_AND_TREE_VIEW.md`, plus
`docs/qa/record-head-preview.html` (layout reference rendered from the shipped
CSS).

## Upgrade from 2.2.0

1. Back up the site.
2. Check out the tag in `apps/siraj_research`, then
   `bench build --app siraj_research` (JS/CSS changed — the build stamp also
   moved to `2026-12-03.v2.3.0`, which changes the `?v=` on every CSS asset).
3. `bench --site <site> clear-cache`, then `bench --site <site> migrate` if the
   v2_1 / v2_2 / v1_2 patches have not run on that site yet.
4. Hard-reload the desk. Verify: sidebar renders in one language per user,
   `Add` appears in Place/Military Unit trees, the Explorer map draws pins, and
   `SirajLeaflet.diagnostics()` reports `cluster: true` plus `version: 1.9.4`.

No schema change is introduced by 2.3.0 itself; the patches shipped earlier in
the 2.x line are listed above.

## Release gate

| Check | State |
| --- | --- |
| `pytest tests/` | 669 passed, 308 subtests |
| `node tests/test_leaflet_loader.js` | PASS (new) |
| `node tests/test_explorer_sections.js` | PASS (identity card + dismiss invariants) |
| `node tests/test_nav_i18n.js` | PASS |
| `node tests/test_tree_navigation.js` | PASS |
| `ruff check` on touched files | clean (49 pre-existing repo-wide) |
| Bench gate, 17 curated modules | green on `siraj-v16-test.local` before this bump |
| Bench re-validation of 2.3.0 | **required before tagging** (see checklist) |

### Checklist before `git tag v2.3.0`

- [ ] `bench build --app siraj_research` produces a new `siraj.bundle.*.js` and
      the console shows `build 2026-12-03.v2.3.0`.
- [ ] Geography view renders pins; console has no
      `L.markerClusterGroup is not a function` and no `.extend` error.
- [ ] `SirajLeaflet.diagnostics()` → `{isLeaflet: true, version: "1.9.4", cluster: true}`.
- [ ] Explorer: identity card only in Overview; `×` works from Activity;
      Arabic user sees `شخص` / `موثّق`.
- [ ] Sidebar labels single-language in the record; Arabic user sees Arabic.
- [ ] `/app/siraj-diagnostics` opens with a populated check table and no
      `SyntaxError` in the console (KI-27, fixed in this release).
- [ ] `bench --site <site> migrate` clean on a disposable site, Patch Log
      reviewed.

## Known issues carried forward

See `V16_KNOWN_ISSUES.md`. KI-25 (Leaflet ordering), KI-26 (the desk's own
Leaflet build) and KI-27 (the diagnostics page template) are all addressed by
this release.
