# SIRAJ Research 2.11.0 — the v16.65 desk surface

Released against **Frappe framework v16.65.0** (tag `v16.65.0`, commit
`314dec45`). `__version__ = "2.11.0"`, build stamp `2026-12-13.v2.11.0`.

This release finishes the desk. 2.3.0 made the app's server code safe on v16 and
gave it a sidebar; 2.11.0 gives it the three records v16 actually navigates by —
a **Dock**, a standard **Workspace** and that **Sidebar** — and fills the page
with the operational surface a researcher opens first: four work queues, twelve
counters, eight charts, a field guide and every DocType, in one grid.

Still not a migration authorization: no target bench was available in this
workspace, so the runtime checks below are listed, not claimed.

## The app now has a rail

`dock/siraj_research/siraj_research.json` is new. v16 resolves docks at the app
root (`<app>/dock/<app>/<app>.json`), not inside the module, and an app without
one is simply absent from the launcher rail even when its sidebar exists. The
record is standard (`standard: 1`, `user: ""`, `name` = app) and carries one
entry: `Sidebar` → **SIRAJ Research**, icon `geo-pin-soft`.

`add_to_apps_screen` now points at `/desk/siraj-research`; v16 redirects
`/app/*` to `/desk/*`, so old links keep working.

## The workspace is app-owned content

`workspace/siraj_research/siraj_research.json` gained the metadata Frappe writes
in its own exports:

| Field | Value |
| --- | --- |
| `standard` | `1` |
| `type` | `Workspace` |
| `link_type` | `DocType` |
| `module_onboarding` | `SIRAJ Research Setup` |

Without `standard`, the page is not file-backed: orphan cleanup ignores it and
site edits do not become a `Custom Workspace`. With it, the shipped layout is
the base layer a migrate restores while a site's own arrangement survives.

The page is now 62 blocks over 94 links:

- **header + onboarding** — the v16.65 onboarding, 14 steps;
- **four quick lists** — *Persons in review*, *Sources to assess*, *Events
  without a place*, *Datasets in flight*. Each shows four recent records, an
  Add action and **View List**, filtered. Quick lists are v16's own widget type
  and the page had never used one;
- **twelve shortcuts** — each with its lucide icon and a `stats_filter`, so the
  count and the destination are the same filtered list;
- **twelve number cards** — the existing ten plus **Persons in Review** and
  **Sources to Assess**;
- **eight charts** — plus **Persons by Status** and **Sources by Reliability**;
- **the field guide** — a bilingual custom block with six tiles (Explorer,
  Persons, Sources, Events, Boundary datasets, Geo settings), rendered in a
  shadow root so its CSS cannot leak;
- **twelve cards** — Registry, Places, Geography, Datasets, Events, Persons,
  Organizations, Military, Reference, Access, Configuration, Diagnostics — each
  with its icon, a translated description and the real `link_count`.

Every chart now carries `empty_state_message`, so an empty site says
"لا توجد سجلات بعد." instead of drawing an empty frame.

## Navigation: types and editors

The 45-item sidebar is unchanged in content and now declares:

- `allowed_item_types` — Workspace, Page, DocType, Report, Dashboard, URL,
  Section, Spacer: what a site-wide or personal `Custom Sidebar` may add;
- `editor_roles` — SIRAJ Administrator, System Manager: who may curate the
  site-wide arrangement.

This matters because a `Sidebar Item` is a field-by-field record, not a menu of
anything Frappe can route to. Narrowing the types is what keeps a customised
sidebar resolvable.

## Onboarding stops asking for everything at once

Five of the fourteen steps are now optional (`is_optional: 1`): military units,
relationships, supporting-data imports, map search and the quality review.
`required_steps_done()` ignores optional steps, so an implementation is
"complete" when settings, geography, Place, Source, Person, organization and
event are done — the advanced capability tours are offered, not demanded.

## Import, and why the field guide ships

`Custom HTML Block` is not in Frappe's import list. `hooks.py` now declares it
under `importable_doctypes`, and the block file lives at
`custom_html_block/siraj_field_guide/siraj_field_guide.json` with an explicit
`name`. The workspace addresses it by **label** (`SIRAJ Field Guide`), which is
the identity the renderer uses; the document name and label are deliberately the
same string.

The block is public (`private: 0`) and restricted to the four SIRAJ roles plus
System Manager and Administrator. A site that wants different content should
copy it, not edit the app-owned row: a later file change replaces the shipped
block.

## Translation

`ar.csv` gained 22 rows: the new queue labels, card and chart names, chart empty
states and all twelve card descriptions. `setup/translation_audit.py` now also
extracts quick-list labels, custom-block labels, link descriptions and chart
empty-state strings, so this class of omission fails a test instead of shipping
English into an Arabic page.

## Tests

Two new suites, both pure Python, both in CI:

- `tests/test_v16_workspace_contract.py` — metadata, block types, 12-column
  grid, every block rendered exactly once, every record addressed by a block,
  quick-list and card filters against real fields, chart grouping, custom-block
  packaging, card descriptions and `link_count`, sidebar item types;
- `tests/test_dock.py` — app-rooted path, standard layer, destinations, unique
  rail entries, the `/desk` route and the `importable_doctypes` hook (read from
  `hooks.py` via `ast`, not by importing Frappe).

Local results on this branch:

| Check | Result |
| --- | --- |
| `python3 -m pytest tests -q` | **1 122 passed, 414 subtests** |
| `npm run test:js` | **66 passed / 21 files** |
| `python3 -m compileall` | clean |
| JSON parse of every changed record | clean |

The JavaScript suite needs `npm install`; the repository has no lockfile, so CI
uses `npm install`, not `npm ci`.

## Upgrade

No DocType, no patch, no schema change. On a v16.65.0 bench:

```bash
bench --site <site> migrate        # imports dock, workspace, cards, charts, block
bench --site <site> clear-cache
```

Then hard-reload the desk. The new rail entry opens the page; an existing
site's `Custom Workspace`, if any, still wins, so remove it deliberately if you
want the shipped 2.11.0 layout.

## What still has to be proven on a bench

1. migrate imports every new record without a validation error;
2. `frappe.get_doc("Dock", "siraj_research")` exists and boot `app_data` carries
   the dock;
3. the workspace renders its queues, shortcuts, counters, charts, cards,
   onboarding and the custom block;
4. a Viewer sees it permission-filtered; a non-SIRAJ user does not see the field
   guide;
5. `bench run-tests --app siraj_research` on Python 3.14 / MariaDB.

See [`V16_65_WORKSPACE_UPGRADE.md`](V16_65_WORKSPACE_UPGRADE.md) for the
source-level rationale and the full runtime checklist.

## Compatibility

- Frappe v16.65.0 (source-aligned; not runtime-certified here).
- Python 3.14, Node 24, MariaDB 10.11+.
- Carries forward every 2.10.x fix: marriages, civil catalogue, depth,
  dangling links, the v16 permission and Query Builder corrections.
