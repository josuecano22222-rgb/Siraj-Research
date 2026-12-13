# Frappe v16.65.0 — workspace and navigation upgrade

**Target:** Frappe Framework v16.65.0, commit
`314dec450f578db4f4cd1987b152563648b32010`
**App baseline:** `siraj_research` 2.10.3
**Release:** 2.11.0 (2026-12-13)
**Status:** source alignment and pure-Python contract tests are complete. **No
v16.65.0 site was available in this workspace, so runtime certification is
still pending.** This document describes what was read in the pinned source and
what changed in the app; it is not an upgrade authorization.

---

## Why this release exists

The previous compatibility work (see `V16_COMPATIBILITY_REPORT.md`, a 16.62.2
snapshot) made the app's *server* code safe: permission hooks, Query Builder,
patch boundaries, whitelisted methods. The desk surface was a separate story.
v16 builds it from three records — a **Dock** (the app's rail), a **Sidebar**
(the curated shell) and a **Workspace** (the page) — and the app shipped only
the last two. It also left the workspace in a shape that predates several v16
fields, so the most visible part of the product was the least aligned.

The pinned v16.65.0 source was read for these decisions:

| Source | What it establishes |
| --- | --- |
| `frappe/model/sync.py` | which doctypes an app may ship, and that `Dock` and `Sidebar` are **app-rooted**; only a `Workspace` with `standard: 1` is file-backed for orphan cleanup |
| `frappe/desk/doctype/workspace/workspace.py` | `standard` protection, `type`/`link_type`, `module_onboarding`, content sanitisation, `link_count` use |
| `frappe/desk/doctype/dock/*` | `<app>/dock/<app>/<app>.json`; entries open a `Sidebar`, `Workspace` or `URL`; standard rows need an icon and title |
| `frappe/desk/doctype/sidebar/*` | item types, `allowed_item_types`, `editor_roles`, app ownership of standard rows |
| `frappe/public/js/frappe/views/workspace/blocks/*` | the closed set of block types and their data keys |
| `frappe/public/js/frappe/widgets/quick_list_widget.js`, `desktop.py` | quick lists are addressed **by label** and run a real filter |
| `frappe/hooks.py` | `/app/(.*)` → `/desk/\1` and `/app` → `/desk` compatibility redirects |

---

## What changed in the app

### 1. A dock, so the app has a rail

`siraj_research/dock/siraj_research/siraj_research.json` is new. It is app-rooted,
`standard: 1`, `user: ""`, named after the app, and carries one entry:

```
Sidebar "Siraj Research" · icon geo-pin-soft · title "SIRAJ Research"
```

Without it, `docked_apps()` returns no entry for this app: the workspace and
sidebar exist but the desk has no rail that chooses them.

### 2. The workspace is now standard, typed and linked to its onboarding

| Field | Before | After |
| --- | --- | --- |
| `standard` | absent (0) | `1` |
| `type` | absent | `Workspace` |
| `link_type` | absent | `DocType` |
| `module_onboarding` | absent | `SIRAJ Research Setup` |

A workspace that is not `standard` is not treated as file-backed, so orphan
cleanup and the "site edits go to a Custom Workspace" rule do not apply to it.
`type` and `link_type` are the fields v16 writes in its own exported files.

### 3. Work queues (quick lists)

Four `quick_lists` rows and four `quick_list` blocks were added. They are the
first quick lists in the app and the only part of the page that answers "what
needs attention now?" rather than "what exists?":

| Queue | DocType | Filter |
| --- | --- | --- |
| Persons in review | Person | `workflow_state = In Review` |
| Sources to assess | Source | `source_reliability is not set` |
| Events without a place | Siraj Event | `place is not set` |
| Datasets in flight | Boundary Dataset | `import_status in [Pending, Queued, Running]` |

The filter is a standard Frappe filter expression; the contract test resolves
every DocType and field against the shipped metadata.

### 4. A bilingual field guide (custom block)

The page had no custom blocks. v16's workspace renderer supports them, and the
page now ships one: **SIRAJ Field Guide**, a shadow-DOM block with six tiles
(Explorer, Persons, Sources, Events, Boundary datasets, Geo settings), English
and Arabic on every line.

Because `Custom HTML Block` is not in Frappe's import list, `hooks.py` adds it to
`importable_doctypes`. Its file lives under
`custom_html_block/siraj_field_guide/siraj_field_guide.json`; the block is public
(`private: 0`) and restricted to the four SIRAJ roles plus System Manager and
Administrator.

### 5. Operational insight, not only totals

- **Number cards** grew from 10 to 12: *Persons in Review* and *Sources to
  Assess* join the existing totals, all on a three-column grid.
- **Charts** grew from 6 to 8: *Persons by Status* and *Sources by Reliability*.
- Every chart now carries the v16 `empty_state_message`, so an empty site says
  "No records yet." instead of drawing a blank box.

### 6. Card metadata the desk actually uses

Every Card Break now carries an icon, a description (translated) and a correct
`link_count`. The old rows all said `0`; v16 uses that column when it rebuilds a
card, so a stale count corrupts a later edit.

Shortcuts now carry their lucide icon and a `stats_filter`, which gives each
shortcut a live count and makes its destination the same filtered list it
counted.

### 7. Sidebar: item types and editors

The existing 45-item sidebar is unchanged in content. It now declares:

- `allowed_item_types`: Workspace, Page, DocType, Report, Dashboard, URL,
  Section, Spacer — the types a site-wide or personal `Custom Sidebar` may add;
- `editor_roles`: SIRAJ Administrator, System Manager — who may curate the
  site-wide arrangement.

### 8. Onboarding optionality

The 14-step onboarding now marks five advanced steps optional (`is_optional: 1`).
`ModuleOnboarding.required_steps_done()` ignores optional steps, so completion
no longer depends on importing supporting data or visiting the map search. The
core path — settings, geography, Place, Source, Person, organization, event —
stays required.

### 9. v16 desk route

`add_to_apps_screen` now declares `/desk/siraj-research` rather than
`/app/siraj-research`. v16 redirects `/app/*` to `/desk/*`, so the old route
still works, but new installs start on the route the version actually serves.

### 10. Contract tests

Two new pure-Python suites and an extended translation audit:

- `tests/test_v16_workspace_contract.py` — metadata, block types, grid spans,
  rendered-once invariants, quick-list and card filters, number-card fields,
  chart grouping, custom-block packaging, card descriptions and `link_count`,
  sidebar item types;
- `tests/test_dock.py` — app-rooted path, standard layer, resolvable
  destinations, unique rail entries, the `/desk` route, `importable_doctypes`;
- `setup/translation_audit.py` now also extracts quick-list labels, custom-block
  labels, card descriptions and chart empty-state messages, so a new widget
  cannot ship untranslated.

Local result for this branch: **1 122 pure-Python tests passed / 414 subtests**,
**66 JavaScript assertions across 21 files passed**, JSON and Python syntax
clean.

---

## Runtime checks still required

Run these on a disposable v16.65.0 bench; they are the parts source review
cannot prove.

1. `bench --site <site> migrate` imports the dock, the standard workspace, the
   field guard block, the 12 cards and 8 charts without `ValidationError`.
2. `frappe.get_doc("Dock", "siraj_research")` exists, is standard, and
   `frappe.boot.app_data` carries a non-empty `dock` for `siraj_research`.
3. The desk shows the app rail; the **SIRAJ Research** entry opens the workspace
   at `/desk/siraj-research`.
4. The workspace renders: onboarding, four queues (with records or an empty
   state), 12 shortcuts with counts, 12 cards, 8 charts, the field guide.
5. A `SIRAJ Viewer` sees the page with permission-filtered blocks; a user
   without any SIRAJ role does not see the field guide but can still open
   DocTypes they are allowed to read.
6. A site-wide `Custom Sidebar` offers exactly the declared item types, and a
   `SIRAJ Administrator` — not a Viewer — can save it.
7. `bench --site <site> run-tests --app siraj_research` on the target runtime.

Until those pass, treat 2.11.0 as **source-aligned with v16.65.0**, not
runtime-certified.

---

## Rollback

This release adds no DocType, no patch and no schema change. Rolling the files
back restores the 2.10.3 workspace on the next migrate. Rows created by this
release that a rollback leaves behind (the dock, the two cards, the two charts,
the field-guide block) are inert: they are not referenced by the older
workspace and are removed by the next migrate's orphan cleanup only if their
files are gone — inspect them before deleting anything by hand.
