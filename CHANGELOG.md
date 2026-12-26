# Changelog

All notable changes to `siraj_research`. Dates are UTC. Tags follow the
release-notes table in [`docs/installation.md`](docs/installation.md).

## [Unreleased]

- Installation fix: pin the `jsdom` dev dependency to `29.1.1`. `jsdom@31.3.0`
  declares Node `^22.22.2 || ^24.15.0 || >=26.0.0`, while Frappe benches still
  run Node 24.13; `bench get-app` / `yarn install --check-files` therefore
  stopped on an engine mismatch before the app was installed. `jsdom@29.1.1`
  supports Node `^20.19.0 || ^22.13.0 || >=24.0.0`, and all 89 Node suites
  pass on Node 24.13.0. The profile-field test now looks up the
  `data-i18n-source` attribute directly instead of relying on jsdom 29's
  attribute-selector handling of `&`.

## [2.14.0] — 2026-12-25

- New reusable floating onboarding component: `SirajOnboarding` renders a
  non-blocking *Getting started* card bottom-right of the workspace (progress
  meter, next recommended step, Start Step, collapse, close, Skip all, Hide for
  a day) and a dimmed field-level tour overlay with Back/Next for the step's
  `Form Tour`. It is configured by `public/js/siraj-onboarding-config.js` and
  backed by `api/onboarding.py` (`get_onboarding`, `skip_all`); the native
  `onboarding` workspace block is removed so the checklist renders once.
  See [docs/onboarding-setup.md](docs/onboarding-setup.md) and
  [decisions.md](siraj_research/docs/decisions.md).
- Onboarding now uses the native Frappe v16 layers: a focused seven-record
  Module Onboarding checklist (five required first records, an optional
  administrator geography/settings step validated against
  `Geo Settings.active_boundary_dataset`, and an optional quality review) plus
  five on-demand Form Tours. Rationale, role matrix and the v16 deviations from
  the v15 blueprint: [docs/onboarding-setup.md](docs/onboarding-setup.md).
- `SIRAJ Viewer` is no longer in `allow_roles`: it is read-only, so every
  required step was unreachable. Viewers keep the guided tours from the form
  menu.
- New standard `Form Tour` records for Source, Place, Person, Institution and
  Siraj Event, launched from their Create Entry steps. `public/js/form_tours.js`
  adds **Menu → Take a guided tour** on those forms — the always-available way
  back once the site-wide checklist retires. It never starts on load, and form
  tours store no per-user completion (`User.onboarding_status` is for UI tours).
- Eight earlier onboarding step records are retained but unmapped (deprecate by
  unmapping, never by renaming); `docs/workspace-v16.md` and the bilingual
  tutorial index describe the new shape. New `tests/test_onboarding.py` and
  `tests/test_form_tours.js` pin the contracts, and the translation audit now
  covers Form Tour titles, step prose and onboarding action labels.

## [2.13.0] — 2026-12-21

- MariaDB and PostgreSQL: fourteen differences between the engines corrected (DB-01 to
  DB-14), each with a regression test that runs on both. See
  [docs/audits/2026-12-database-compatibility.md](docs/audits/2026-12-database-compatibility.md)
  and [docs/databases.md](docs/databases.md).
- Updates: an update from before 2.4.5 no longer stops on PostgreSQL (DB-13, patch
  `v2_13/store_boundary_area_as_whole_number`). Updates from v2.12.7 and V2.0.0 were tested on
  MariaDB 10.11 and 11.8 and on PostgreSQL 15 and 18.
- Charts and list-sidebar counts of groups show the largest groups first on PostgreSQL
  (DB-14: `api/charts.py`, `api/listview.py`).
- Production-readiness pass, findings 1 to 45: see
  [docs/audits/2026-12-production-readiness.md](docs/audits/2026-12-production-readiness.md).
- Offline use: map, tiles and geodata work without a connection; see
  [docs/offline-first.md](docs/offline-first.md).

## [2.12.7] — 2026-12-18

- A-33: the Explorer "Add relationship" dialog now opens with **Data
  Group** already filled (live report: blank required field → "Missing
  Values Required" on save, despite a valid boot default). `FieldGroup`
  applies `df.default` in a microtask after the Dialog constructor
  returns, and the prefilled subject is read-only so its `change` event
  never fired — the sync routine was skipped deterministically and never
  ran. The field now seeds from `frappe.boot.siraj_default_data_group`
  through the proven `df.default` path and re-runs after the async
  defaults settle, so the subject's own group still wins over the boot
  default (HD-4). New jsdom regression
  `tests/test_explorer_relationship_dialog.js` (4 cases; fails on the
  pre-fix code), wired into `npm run test:js` and the CI Node list.

## [2.12.6] — 2026-12-15

- Coordinate-map test suite repaired and wired (audit open item 8):
  the harness now stubs element sizes (jsdom's 0×0 tripped the map-init
  gate), loads `siraj-basemap.js` (mount died silently without it), and
  exits deterministically; one stale zero-pair wording pin updated to
  the confirm-flow contract. 40/40 assertions pass; the suite is in
  `npm run test:js` and the CI Node list (with an `npm install` step).
- A-32: sites with **no Data Group rows** heal on migrate. The new
  `ensure_default_data_group` patch creates the flagged `Default` group
  when none exists (flagging the oldest when rows exist unflagged), then
  adopts every blank scoped `data_group` into it. This restores the A-30
  chain end-to-end — boot default, relationship dialog's read-only field,
  and HD-4 link validation (blank link targets were rejected) — without
  relaxing HD-4 itself.

## [2.12.5] — 2026-12-15

- Fix the live Data Group list defect: `Order By has invalid backtick
  notation: \`tabData Group\`.\`is_default`. The A-30 multi-sort
  `sort_field: is_default desc, modified desc` reaches Frappe v16's list
  `SortSelector.get_sql_string()` unsplit and gets backtick-wrapped whole,
  which the query engine then comma-splits into an unclosed term and
  rejects. The DocType now uses the single bare `sort_field: is_default`
  (direction from the existing `sort_order: DESC`), keeping the default at
  the top of every list, search and link dropdown.
- Regression pins: the Data Group sort_field contract plus an app-wide
  sweep asserting no DocType declares a comma- or direction-bearing
  `sort_field` (the v16 list-view failure class).

## [2.12.4] — 2026-12-15

- Single fixed default Data Group (requester-directed): a new `is_default`
  flag (one group only, auto-set for the first group, patched in on
  migrate) is applied universally — the stamp fills blank groups, forms
  never offer a picker, and the Explorer dialog falls back to it, so the
  required field can never be left blank.
- The default now sorts to the **top** of every Data Group list, search
  and link dropdown (`sort_field: is_default desc, modified desc`) instead
  of the bottom (`modified desc`).

## [2.12.3] — 2026-12-15

- Explorer map overlays are fully translated: stats chips, the
  multi-select bar, the command palette chrome and both command lists,
  plus the donut/bar chart type labels (the A-21 locale class).
- Geo Settings error dialogs and the Explorer geography catch no longer
  stringify raw rejection objects (`[object Object]`); they surface
  real message text only (A-28).

## [2.12.2] — 2026-12-15

- Explorer relationship dialog derives and submits `data_group` (fixes the
  `Linked records must belong to the same Data Group.` 403 on every
  "Add relationship" save) and its error toasts use a safe error-text
  helper — no more `Could not save: [object Object]`.
- `geo_package.current` answers 304 from `index_version` alone before
  rebuilding polygons/places (fixes the `geo_package.current` 504 on a
  cold worker).
- The Leaflet loader re-binds the vendored markercluster factory to the
  leased build and re-pins `window.L` on every `ensure()` (fixes
  `L.MarkerClusterGroup is not a constructor` when another build
  replaced the global).

## [2.12.1] — 2026-12-15

Patch release. `__version__ = "2.12.1"`, build stamp `2026-12-15.v2.12.1`.

- Hierarchy panel, cascade summary, coordinate-map status line and country
  field labels follow `frappe.boot.lang` (A-21..A-23); offline rows carry
  real Arabic level labels; the primary-phone error is fully translated.
- Form coordinate map: contained stacking context (no more painting over
  the sticky tabs/navbar) and mouse-wheel zoom like the other maps (A-24).

## [2.12.0] — 2026-12-13

Minor release. `__version__ = "2.12.0"`, build stamp `2026-12-13.v2.12.0`.

- Added an 11-entry SIRAJ Dock: Home, Explorer, Diagnostics, Registry,
  Administrative Geography, Spatial Data, Military & Operations, Reference
  Data, Access & Governance, Configuration, and Insights.
- Gave every Dock entry its own focused Sidebar. Data/report shortcuts stay
  scoped to their section and land directly on the selected destination;
  section catalogs no longer duplicate the Dock or Home dashboard.
- Organized Sidebar shortcuts into collapsible, translated groups; retained the
  distinct Home dashboard and its shortcuts.
- Added the formal SIRAJ app mark and aligned the app-screen branding.
- Added navigation, Frappe v16 contract, translation, and asset regression
  coverage. Validation: 1,128 Python tests and 415 subtests; JavaScript suite
  passed in the release branch.


## [2.11.0] — 2026-12-13

Minor release. `__version__ = "2.11.0"`, build stamp `2026-12-13.v2.11.0`.
Targets Frappe v16.65.0 (`314dec45`); source-aligned, not runtime-certified.

The desk surface catches up with v16.65: the app ships the three records the
version navigates by (Dock, Sidebar, Workspace), the workspace becomes standard
app content with v16's own widgets, and two new suites pin the contract.

### Added

- `dock/siraj_research/siraj_research.json` — app-rooted standard dock with one
  `Sidebar` → **SIRAJ Research** entry (icon `geo-pin-soft`), so the app appears
  in the v16 rail (an app without a dock is absent from it).
- `custom_html_block/siraj_field_guide/` — public, role-restricted, bilingual
  **SIRAJ Field Guide** rendered in a shadow root; `hooks.py` adds
  `Custom HTML Block` to `importable_doctypes`, which is what makes the block
  reproducible on a fresh site.
- Four workspace quick lists: **Persons in review** (`workflow_state`),
  **Sources to assess** (no `source_reliability`), **Events without a place**
  (no `place`), **Datasets in flight** (`import_status` Pending/Queued/Running).
- Number cards **Persons in Review** and **Sources to Assess** (10 → 12).
- Dashboard charts **Persons by Status** and **Sources by Reliability**
  (6 → 8). All eight charts now carry `empty_state_message`.
- Sidebar `allowed_item_types` (Workspace, Page, DocType, Report, Dashboard,
  URL, Section, Spacer) and `editor_roles` (SIRAJ Administrator, System
  Manager).
- `tests/test_v16_workspace_contract.py` (18 checks) and `tests/test_dock.py`
  (6 checks); `setup/translation_audit.py` now extracts quick-list labels,
  custom-block labels, link descriptions and chart empty states.

### Changed

- Workspace metadata: `standard: 1`, `type: Workspace`,
  `link_type: DocType`, `module_onboarding: SIRAJ Research Setup`; rebuilt to
  62 blocks / 94 links / 12 shortcuts / 12 cards / 8 charts / 4 quick lists /
  1 custom block.
- Every Card Break carries an icon, a translated description and a correct
  `link_count` (previously `0`); shortcuts carry icons and `stats_filter`.
- Five of fourteen onboarding steps marked `is_optional: 1` (military units,
  relationships, supporting imports, map search, quality review).
- `add_to_apps_screen` route `/app/siraj-research` → `/desk/siraj-research`
  (v16 redirects the legacy path).
- `ar.csv`: 22 rows for the new cards, charts, queues, empty states and all
  twelve card descriptions.
- Docs: new `docs/workspace-v16.md` and `V16_65_WORKSPACE_UPGRADE.md`; README,
  installation guide, CI workflow and local-validation pins moved from
  v16.62.2 (`5cd95b92`) to v16.65.0 (`314dec45`); the 16.62.2 reports carry a
  historical-snapshot banner.

### Verification

- `python3 -m pytest tests -q` — **1 122 passed, 414 subtests**.
- `npm run test:js` — **66 passed / 21 files**.

## [2.10.3] — 2026-12-03

Patch release. `__version__ = "2.10.3"`, build stamp `2026-12-03.v2.10.3`.

The pull request's CI never went green, and the red was not this app's data: it
was the gate telling the truth about three things.

### Fixed

- **A bench module expected a bare site.** `test_api_data_group_isolation`
  asserted that a dry run of the civil catalogue for PS would create 16 rows and
  that no `Governorate` carried `source_kind: Imported` — but `install-app` seeds
  Palestine's 16 governorates as reference data, *with* that source kind. It now
  asserts what the pack promises: the dry run writes nothing and answers the
  same way twice.
- **A bench module required geometry a fresh CI site cannot have.**
  `test_api_data_group_isolation` called `admin_outline("PS")` and demanded a
  drawn polygon, but the isolation fixtures build users, groups and places —
  never a boundary. The test now asserts what it is actually about: a Viewer may
  call the endpoint, and when there is nothing to draw it says
  `no_geometry_for_code` instead of raising.
- **The whitelisted-endpoint census was stale.** `ALL_WHITELISTED_ENDPOINTS`
  grew from 52 to 58 between v2.8.0 and v2.9.0; the assertion still said 56, so
  `test_api_data_group_isolation` failed on every run since. The tripwire now
  reads 58 — the number the fixtures actually list.
- **A new marriage row's date is a string until it is reloaded.** The bench-side
  test compared a freshly set `marriage_date` (text) with a reloaded one (a
  `date`), which can never be equal. It compares the text of both now.
- **`ar.csv` was appended with CRLF.** The 31 translated rows added in v2.10.0/
  v2.10.2 ended `\r\n`, and `git diff --check` refuses trailing whitespace.
  The file is LF throughout again.
- **`tests/test_form_integrity.py`** carried a mutable class attribute
  (`LAYOUT = {...}`), which ruff 0.17.6 reports as RUF012 in the changed-files
  gate. It is a `ClassVar` now.

### Tests

1 098 passed / 414 subtests · JS 66 / 21 files · ruff clean on every Python file
this branch touches · `git diff --check` clean.

## [2.10.2] — 2026-12-03

Patch release. `__version__ = "2.10.2"`, build stamp `2026-12-03.v2.10.2`.

The Marriages section was always visible; the Spouse and Children sections hide
themselves for a person whose marital status says there is nothing to show. The
desk asked for the same rule on the marriages table.

### Changed

- `sb_marriages` now carries
  `eval:doc.marital_status != 'Single' || (doc.marriages && doc.marriages.length)`.
  Hidden for a person recorded as **Single**, visible for Married and Divorced —
  and **visible whenever rows exist**, so a status change can never hide a union
  that has been recorded. A blank status also shows it, unlike Spouse/Children:
  a widowed or separated person's union is recorded here, and the three-option
  field cannot say "Widowed" — hiding the table would make it unreachable.
- The section's description says so, in both languages.

### Tests

1 098 passed / 414 subtests; the two contract tests that pinned "always visible"
now pin the gate, including the row clause.

## [2.10.1] — 2026-12-03

Patch release. `__version__ = "2.10.1"`, build stamp `2026-12-03.v2.10.1`.

On a real bench, `marriages-backfill` answered `{"examined": 0, …}`. That is a
fact about the data — no Person on that site carries a `spouse_name` — but the
report did not say so, and an operator cannot tell an empty archive from a
command that failed to find the field.

### Changed

- The report now states `persons_total` (every Person record), `examined` (how
  many carry a spouse name), and `skipped_no_name` (records whose flat fields
  prove a union — `Married`/`Divorced` with a date or a place — but never name
  the spouse; a row without a spouse cannot be saved, so they are reported).
- When nothing is examined the report carries a `hint` explaining exactly that.

Nothing about what is converted changed.

### Tests

1 098 passed / 414 subtests (was 1 096 / 414): two new tests pin the empty
archive and the nameless union.

## [2.10.0] — 2026-12-03

Minor release. `__version__ = "2.10.0"`, build stamp `2026-12-03.v2.10.0`.

The desk asked for a third marital option and for a way to record more than one
spouse. One field cannot answer the second question, so a marriage became a row.

### Added

- **`Person Marriage`** — a child table on `Person`, one row per union: the
  spouse (a `Person` link when they have their own record, a name when they do
  not), a per-union status (Married / Divorced / Widowed / Separated), the
  marriage and end dates (comparable and as stated), the place, and notes.
- **Derived facts** — `is_current` per row (Married and no end date);
  `marital_status` from the rows while rows exist (Married if any union is
  ongoing, Divorced if every union ended in divorce, otherwise left as typed);
  `current_spouse` (the other partner of the newest ongoing union); and
  `family_summary` gains `Marriages: 2 · Current spouse: …`.
- **One union, both dossiers** — a row that links a `Person` writes the
  reciprocal row on that record, matched on `(person, marriage_date)`, updated
  in place, and removed when the row is. An ambiguous undated pair appends
  rather than guessing; a spouse this user may not write to is reported, never
  bypassed.
- **`marriages-backfill`** — turns what the flat `spouse_name` block proves
  (`Married`, `Divorced`) into a first row; `Single`, Widowed and blank are
  reported as `skipped_ambiguous`. A rehearsal is the default.

### Changed

- `marital_status` gains **Divorced** (`""`, Single, Married kept as they were).
- `sb_spouse` / `sb_children` / `sb_grandchildren` no longer hide themselves for
  a divorced person: a divorce does not erase the family a marriage produced.
- `field_order` on `Person` now lists every field, so `bench migrate` keeps the
  layout the JSON describes.

### Notes

- Existing data is untouched: the flat spouse fields are kept, never cleared.
  `marriages-backfill` is the only thing that writes rows into old dossiers.
- Documented in `docs/person-family.md` — including why a shared `Marriage`
  DocType was rejected (a spouse who is not a record still has to be recordable).

### Tests

1 096 passed / 414 subtests (was 1 074 / 414). New: `tests/test_marriage.py`
(22). `tests/test_person_family.py` updated for the new option, the two
visibility gates and the deliberate `current_spouse` link. Bench-side:
`siraj_research/tests/test_person_family.py::TestMarriages` (7 integration
tests: polygamy, derivation, the mirror, its removal, self-marriage, bad dates).
JS 66 / 21 files, ruff clean on every touched file.

## [2.9.6] — 2026-12-03

Patch release. `__version__ = "2.9.6"`, build stamp `2026-12-03.v2.9.6`.

A real site's console showed what 2.9.5 could not fix from inside the catalogue:

```
Governorate: IL-D did not match any results.
Village / locality: V-M-IL-D-RAMAT-NEGEV-REGIONAL-COUNCIL-4013 did not match any results.
Municipality: M-IL-D-RAMAT-NEGEV-REGIONAL-COUNCIL did not match any results.
POST …/api/method/siraj_research.api.geo_extent.admin_extent → 500
```

The first three are Frappe telling the truth about a Link: the document is not
on this site. The fourth was SIRAJ's fault, and this release is about both.

### Added

- **`dangling-links`** — every administrative Link whose value is no document in
  this site, per DocType and field, with counts, distinct values, a sample, and
  how many of those values are the `pcode`/`code` of a document that *does*
  exist. The field list is read from the app's own DocType JSONs (45 fields
  across 15 DocTypes), so a new administrative field is covered the day it lands.
  `--apply` re-points the provable ones; `--clear` also unsets the rest. A
  rehearsal is the default and nothing is ever invented.

### Fixed

- **`admin_extent` can no longer answer 500.** It validates the DocType, accepts
  the `{doctype, name}` object the map sends (binding that to `pcode` was one way
  to break it), and converts any exception into
  `{found: false, reason: "server_error", error: {type, message}}` with the
  traceback in the Error Log. A selection that is not there is
  `document_not_found`; an unknown DocType is `unsupported_doctype`.
- **`Municipality`, `Village` and `Community` are selection DocTypes.** They were
  missing from `ADMIN_DOCTYPES`, so a municipality or village chosen in the desk
  was answered as if this app did not know the level.
- The map's console now says which answer came back (not on this site / server
  error and why) instead of `undefined`.

### Tests

1 074 passed / 414 subtests (was 1 065 / 414); `tests/test_links.py` is new
(5 tests), `tests/test_geo_extent.py` gains 4. JS 66 / 21 files, ruff clean.

## [2.9.5] — 2026-12-03

Patch release. `__version__ = "2.9.5"`, build stamp `2026-12-03.v2.9.5`.

The 2.9.3/2.9.4 tools met a real site: 410 286 rows got their parents back, and
Egypt's 147-row surplus answered the question it had raised. Two defects fell out.

### Fixed

- **`unexplained` examined every level of a country with a surplus.** Egypt's
  District level holds 147 rows the pack does not publish, and the report
  answered with nine **Governorate** rows whose only sin is a different spelling
  ("Asyut" for the pack's "Assiut"). Only the levels that actually hold more rows
  than the pack publishes are examined now.
- **A row that is not a duplicate was not explained either.** Every
  `unexplained` row now carries `provenance`: `not_from_the_catalogue` when it has
  no `parent_pcode` (this importer always writes one, so the row predates it),
  `unmatched_name` otherwise — plus `source_dataset`, `source_kind` and its
  parent. `unexplained_counts` gives the exact count per level and provenance
  beside the 25-row sample.
- **`civil-catalogue-repair-links` reported `unresolved`** for rows it could
  never have resolved: 220 Egyptian Districts have no `parent_pcode` at all. The
  field is now `no_parent_code`, and it means exactly that.

### Changed

- `status()`'s per-country advice no longer sends the operator to a merge tool as
  if a surplus were duplicates: it says the rows are beyond what the pack
  publishes, and that `civil-catalogue-duplicates` tells duplicates from other
  sources.

### Tests

1 065 passed, 414 subtests (2.9.4: 1 063); `tests/test_civil_catalogue.py` 49. New:
a surplus is scoped to its own level, a row without a parent code is reported as
another source's, and the repair no longer calls that "unresolved".

## [2.9.4] — 2026-12-03

Patch release. `__version__ = "2.9.4"`, build stamp `2026-12-03.v2.9.4`.

A `git switch` moved a bench app directory onto a branch left over from the 2.2.0
era while the site held a 2.9.1 database. `migrate` then tried to turn
`tabAdmin Boundary.area_m2` — a bigint holding square metres since 2.4.5 — back
into `decimal(21,9)`, which cannot hold a country:

```text
MySQLdb.DataError: (1264, "Out of range value for column 'area_m2' at row 2")
```

Nothing was lost, because that ALTER failed. The next stale checkout could drop
columns instead of overflowing on them.

### Added

- **`before_migrate` guard** (`siraj_research/guards.py`) — runs in Frappe's
  `pre_schema_updates`, before the first DocType is synced. For the seven
  hierarchy and geometry DocTypes it compares the columns the site has with the
  columns this checkout's JSON defines; more than two columns that only the
  database knows about, in a table that holds rows, stops the migrate and prints
  the columns, the reason and the recovery. Custom fields are excluded (they are
  a site's own work), and an unreadable JSON means "cannot tell", never "stale".
- `bench --site <site> set-config allow_siraj_downgrade 1` is the recorded way to
  migrate backwards anyway.

### Documentation

- `docs/deploy-runbook-v2.4.md`: the "branch is on another history" case — a
  diverged local branch cannot be fast-forwarded, and `git switch` may move the
  tree *backwards*; recovery is `git reset --hard` onto the release after proving
  `git status` is clean and tagging the old tip. The pre-flight checklist now also
  proves `civil_catalogue.py` and the civil pack exist, and one bench command
  proves the commands themselves landed (`civil-catalogue-status --help` lists
  `--summary`).

### Tests

1 063 passed, 414 subtests (2.9.3: 1 055); 8 in `tests/test_guards.py`. The guard
is pinned on: a matching site passes, an older checkout is stopped with the
columns named, one removed field is not a downgrade, an empty table never blocks,
custom fields are not evidence, a missing JSON is not evidence, the way out
works, and the hook is wired to the function.

## [2.9.3] — 2026-12-03

Patch release. `__version__ = "2.9.3"`, build stamp `2026-12-03.v2.9.3`.

The bench ran the 2.9.2 report against a site imported by 2.9.1 and asked the
obvious question: the surplus is 147 districts, so why does
`civil-catalogue-duplicates` say "0 rows"? Two answers, both defects.

### Fixed

- **Imported rows were stored without their parent Links.** `_ancestor_links()`
  labelled each ancestor one level too high, and `frappe.db.bulk_insert` does not
  validate Links, so nothing complained: an imported **District** carried no
  `governorate` at all, an imported **Municipality** carried a District's name in
  its `governorate` field, and a **Village** was off by one at every level. On
  this site that is 56 928 Districts, 110 930 Municipalities and 250 772
  Villages. Each row now gets every ancestor, addressed from its own stored
  `parent_pcode` (never by splitting a code: P-codes are length-capped, so a deep
  Village's code does not end in its parent's).
- **`civil-catalogue-duplicates` reported "0 rows" on a 147-row surplus.** It only
  ever merged a row this importer created beside a row the site already had; two
  import artefacts sitting next to each other — the actual bench case — produced
  silence, which is the worst answer a reconciliation tool can give. The command
  now reports the `surplus` per level in the same units as `status()`, the
  same-label groups it will not merge (`review`, with P-codes, `source_kind` and
  creation stamps), and the rows at a surplus level whose names the pack never
  publishes (`unexplained`, capped at 25).

### Added

- **`civil-catalogue-repair-links`** (`--country`, `--apply`) — restores the
  parent Links of imported rows from their P-codes. Rehearses by default, skips
  rows that are not `source_kind: Imported` (reported as `skipped_manual`), and is
  idempotent: a second run finds nothing to fix.
- `_existing()` can carry extra columns (`extra=`), so an audit can read Links
  without the importer's own read growing.

### Changed

- A group of same-named rows counts as a surplus only when it holds **more** rows
  than the pack publishes under that name — Egypt publishes several district
  names many times over, and those repeats are not duplicates.

### Tests

47 in `tests/test_civil_catalogue.py`, 1 055 in the suite with 414 subtests
(2.9.2: 1 048). New: a District points at a real Governorate, a four-level country
carries the whole chain, the repair rehearses before writing and never touches a
hand-made row, and a surplus surfaces with its groups and unexplained rows.

## [2.9.2] — 2026-12-03

Patch release. `__version__ = "2.9.2"`, build stamp `2026-12-03.v2.9.2`.

The full 194-country import that 2.9.1 made possible succeeded, and then the
report told the operator two untrue things about it.

### Fixed

- **`missing` counted rows that can never be stored.** `status()` summed stored
  rows across every level and compared them with *everything* the source
  publishes. Egypt publishes 27 governorates, 365 districts and 5 716
  Shiyakhas; SIRAJ has no Shiyakha DocType, so a perfect import read
  `"missing": 5569` forever and re-running could never clear it. A row can only
  be missing if there is somewhere to put it: the report now carries
  `placeable` / `stored_placeable` / `missing` (`missing` = the difference) and
  `unplaceable` (5 716 on Egypt, 2 Regions on Palestine), reported rather than
  mistaken for work to do.
- **A surplus was indistinguishable from a clean import.** The clamp
  `max(published - stored, 0)` hides over-counts by construction: a site storing
  512 districts against 365 published reported `"missing": 0`. Each row now
  carries a per-level `surplus` and `surplus_total` (Egypt: `{"2": 147}`),
  the totals carry `surplus` and `surplus_countries`, and a row with a surplus
  carries an `advice` line naming `civil-catalogue-duplicates --country …`.

### Added

- **`civil-catalogue-status --summary`** — the four site-wide totals plus one
  line per country that still owes rows, biggest shortfall first, and a
  `surplus` list. A 194-country status dump is a thousand lines; this is the
  shape an operator can act on.
- `coverage` returns the same `placeable`, `surplus` and `surplus_total` fields,
  and the desk panel's headline now counts what can be stored
  (`Published 16 · Stored 16 · Missing 0` on Palestine instead of
  `Published 18 · Stored 16 · Missing 2`).

### Changed

- `complete` / `complete_countries` mean "nothing that can be stored is
  missing". A country with a surplus still counts as complete — the rows are all
  there — but its surplus is reported beside it.

### Tests

1 048 passed, 414 subtests (2.9.1: 1 046). New: an over-count shows up as
`surplus` and never as a healthy zero, and the summary prints totals plus only
the countries that owe rows.

## [2.9.1] — 2026-12-03

Patch release. `__version__ = "2.9.1"`, build stamp `2026-12-03.v2.9.1`.

2.9.0's tests ran against a fake site that never said no. The bench said no
three times.

### Fixed

- **`MySQLdb.OperationalError: (1054, "Unknown column 'source_feature_id' in
  'SELECT'")`** — the full import died on the first country whose mapping
  reached District. Only Governorate has that column; `_existing()` now asks each
  DocType for the columns it actually has, and the fake site raises `1054` on an
  unknown column so the regression cannot return silently.
- **A second Ramallah.** The importer did not read its own reference aliases
  (`PS-RBH` = "Ramallah and al-Bireh", alias "Ramallah"), so the source's
  "Ramallah" became a new row: `created: 1, matched: 15` on a site that already
  had all 16. Identity now also matches on the deterministic P-code and on a
  unique word-prefix, and indexes reference aliases beside every row's labels.
  Palestine: `created: 0, matched: 16`.
- **22 Egyptian districts were collapsed into their namesakes.** A row created
  earlier in the same run was re-used as another record's identity, so the first
  run reported `created: 343, matched: 22` on an empty site and the second
  created 18 more. Rows created in a run are now claimed: Egypt writes 392 and a
  second run writes 0.
- **`bench execute --kwargs '{"deep": true}'` → `NameError: name 'true' is not
  defined`.** `--kwargs` is evaluated as Python. Every example now passes
  `{"deep": True}`, and `verify()` also accepts `"true"`.

### Added

- **`civil-catalogue-duplicates`** (`--country`, `--apply`) — finds rows an
  earlier import created beside the reference row they copied, proves each is
  safe to remove (no children, no geometry, `source_kind: Imported`) and removes
  them only with `--apply`. `find_duplicates()` and `merge_duplicates()` back it.
- **`duplicates` in the import report.** When a source id sits on an artefact
  that has a reference twin, the import follows the twin (`matched_by: {"twin":
  1}`) and lists the artefact instead of reinforcing it.

### Changed

- `_existing()` also reads `source_kind`, so "did this importer create this row?"
  is answerable without a second query.

### Tests

1 046 passed, 414 subtests (was 1 036 / 414). New tests: the unknown-column read,
the alias match, the contained-name match, the P-code match, an ambiguous name
that must *not* match, the artefact-with-source-id case, three on duplicate
merging (rehearsal, geometry blocks, only imported rows are candidates), and
Egypt's repeated district names (392 rows, idempotent on re-run).


## [2.9.0] — 2026-12-03

Minor release. `__version__ = "2.9.0"`, build stamp `2026-12-03.v2.9.0`.

The app could say what a country's levels are *called*; it could only store
those its boundaries proved — one level, in most countries. This release stores
the published tree: **421 822 records across 194 countries**, every level the
source publishes, in the six DocTypes that already existed. No new DocType, no
migration of existing fields, no re-import of existing data.

### Added

- **The civil catalogue bundle** (`siraj_research/offline_data/civil_catalogue_v1/`,
  7.5 MB, 195 files). 421 822 records from openadmindata.org (CC BY 4.0) —
  level 1: 3 192 · level 2: 56 928 · level 3: 110 930 · level 4: 250 772 — as
  one `xx.json.gz` per country plus a manifest carrying each country's counts,
  levels, byte size, sha256 and sources. Ships inside the app; nothing is
  fetched at runtime. Indonesia 88 295 and Thailand 88 187 are the largest;
  Palestine 18 and Israel 23 the smallest.
- **`siraj_research/civil_catalogue.py`** — the reader, verifier and importer:
  `verify`, `manifest`, `countries`, `records`, `vocabulary`, `level_map`,
  `derive_code`, `arabic_label`, `import_country`, `import_catalogue`, `status`.
  Rows are written with `frappe.db.bulk_insert` in 100-row chunks with per-row
  fallback, committing per chunk, so a country import resumes rather than
  restarts.
- **`civil-catalogue-import` and `civil-catalogue-status`** bench commands
  (`--country`, `--levels`, `--limit`, `--dry-run`, `--create-countries`,
  `--place-orphans`).
- **A coverage panel on the Country form** (`public/js/country_catalogue.js`):
  published / stored / missing per level, the unmapped source levels, the
  licence and attribution, **Preview** for every reader and **Store this
  country** for System Manager where a request can honestly finish (under
  5 000 records). Larger countries get the bench command instead.
- **Four whitelisted endpoints** (`api/civil_catalogue.py`): `coverage` and
  `levels` (read), `preview` (dry run, read) and `run` (administrator).

### Changed

- **Level mapping is by name, not position.** A configured country's source
  level is matched against the labels SIRAJ uses for that country, so Egypt's
  *Markaz* becomes a District and its *Shiyakha* is reported as unplaceable
  rather than becoming a Municipality. Unconfigured countries map positionally
  and keep the source's level name in `admin_level_type`.
- **Unmapped levels are reported, never forced.** 7 345 records sit at levels
  SIRAJ has no DocType for; they appear in every report with their counts.
- **Identity before creation.** A row is matched by `source_feature_id`, then by
  normalised name within the level (`exact`), then by one extra token
  (`prefix`, "Tokyo Metropolis" ↔ "Tokyo"). A match keeps its name and learns
  what it lacked — the source id, and an Arabic label when the local name is
  Arabic.
- **The tree is walked.** Palestine's governorates hang off *Regions*, which
  SIRAJ does not store; the importer walks up to the nearest stored ancestor and
  fills every ancestor Link (`country` … `village`) the row needs.
- **151 records are orphans.** The source publishes no ancestor for them (Mali
  149, South Sudan 2). They are skipped and counted by default; `--place-orphans`
  keeps them under the country with a note, and the ledger balances either way:
  `created + unmapped + orphans = bundle_records`.
- `siraj_research/translations/ar.csv` gains 17 strings for the new panel.

### Tests

1 036 passed, 414 subtests (was 1 008 / 414), plus 66 JS assertions (was 65
files' worth, +8 in `tests/test_country_catalogue_panel.js`). `tests/test_civil_catalogue.py`
builds a fake site from the real DocType JSON, so a column that does not exist
(Community has no `source_feature_id`) fails the import instead of the insert.

### Verified

`verify(deep=True)` re-hashes all 195 files: `{"ok": true, "countries": 194,
"records": 421822}`. A dry run of all 194 countries accounts for every record:
414 326 placeable, 7 345 unmapped, 151 orphans, `balanced: true`. Palestine
imported twice: `created: 16` then `created: 0, matched: 16`.


## [2.8.0] — 2026-12-03

Minor release. `__version__ = "2.8.0"`, build stamp `2026-12-03.v2.8.0`.

Depth was the last thing the app described by implication. A country's
configuration names six levels; the boundary data proves one. Everything
between those two numbers was left for the operator to infer from empty
fields. This release states it instead.

### Added

- **`depth-status`** (`siraj_research/geo_depth.py`). Per country, four facts
  kept apart: *declared* (the form's promise), *catalogued* (reference records
  that ship here — 4 006 first-level units across 200 countries, 1 411
  second-level across 22, 80 deeper across 6), *proven* (levels with a bundled
  polygon), and the *frontier* — the first level below the proof, with
  `no_geometry` or `no_geometry_and_no_records` as the reason.
- **A `depth` block on every click.** `resolve_point` now reports
  `declared`, `geometry_levels`, `proof_depth`, `reached`, `approximate`
  (levels filled by the labelled nearest-record fallback — a suggestion, never
  a proof), `frontier` and `beyond_frontier_total`.
- **Ancestor fallback for selections below the boundary depth.** A village with
  no polygon used to be `found: false` and nothing else. `admin_extent` now
  returns `found: false` **plus** the catalogued record and a `fallback`: the
  nearest ancestor that does have a boundary (`via: "ancestor"`, `levels_up`,
  `requested`). The map frames it, draws it dashed, and names the step up.
  Nothing is invented for the unit asked about.
- **Country vocabulary in the picker.** `region_children` takes `country` and
  returns `level_name` from the per-country reference (Japan → Prefecture,
  Algeria → Wilaya) with `has_geometry` per child, so a child that cannot move
  the map is marked rather than failing silently.
- 17 tests: `tests/test_geo_depth.py` (8 — the shipped catalogue's real counts,
  declared vs proven, the frontier moving with the data rather than the form,
  configured-first ordering, no-database safety), `tests/test_extent_ancestor.py`
  (6 — the climb, the named step up, the refusal to invent, the bounded walk),
  3 depth tests in the resolver suite, 5 new JS wiring checks.

### Changed

- Importers (`install-world-pack`, `install-offline-pack`) clear the depth
  cache after writing, so a newly imported level is visible without a worker
  restart.
- Two new UI strings, translated (`ar.csv`).

## [2.7.1] — 2026-12-03

Patch release. `__version__ = "2.7.1"`, build stamp `2026-12-03.v2.7.1`.

Two defects that the deployed v2.7.0 surfaced, both of them statements the
system made that were not true. Plus the deploy trap that the same session hit.

### Fixed

- **Tokyo was called a Governorate.** The app's taxonomy is Palestinian
  (level 1 = Governorate), and it was applied to every detected unit on earth.
  Detections now carry the country's own vocabulary from the Open Admin Data
  reference (CC BY 4.0, level names only, shipped offline): Tokyo is a
  **Prefecture**, Algeria's level 1 a **Wilaya**, Ukraine's an **Oblast**.
  Resolution order is registered configuration → reference → a neutral
  `Admin level N`; a registered level always wins, so Palestine still reads
  `Governorate`, and a country missing from the table is never mislabelled.
  Each entry reports which rule applied as `label_source`.
- **`admin_outline.bbox` described geometry that was not sent.** It reported the
  source geometry's box, so Tokyo's outline claimed to reach 154 °E
  (Minami-Torishima, a 0.4 % part that was dropped) while every drawn vertex sat
  west of 143 °E. Now `bbox` frames the payload and `bbox_all` is the true
  extent — the same two-box convention `admin_extent` already used.

### Added

- `siraj_research/admin_level_names.py` + `offline_data/admin_level_names_v1.json`
  (194 countries, 22 KB, level names and counts only — no identifiers, no
  coordinates, no geometry), generated by `tools/build_admin_level_names.py`
  from the per-country repositories at openadmindata.org. The attribution the
  licence requires travels with the file.
- `tests/test_admin_level_names.py` (8): vocabulary is real, credited and
  bounded; registered configuration beats the reference; unknown countries get a
  neutral name; a missing file degrades instead of breaking a click; the runtime
  module imports nothing that can reach the network.
- 2 outline tests: the reported box equals the drawn box, and Tokyo's two boxes
  genuinely differ.

### Docs

- `docs/installation.md` §10d: Open Admin Data as the reference for entering and
  storing data — what SIRAJ takes from it (level names, level order) and what it
  must never take (its identifiers, its geometry, its record set).
- `docs/deploy-runbook-v2.4.md`: why `bench update` aborts next to a tag
  checkout (`git symbolic-ref` on a detached HEAD), how to defuse it first, and
  how to finish an update that already aborted. Verification steps 4.16b (two
  boxes) and 4.16c (Prefecture vs Governorate).

## [2.7.0] — 2026-12-03

Minor release. `__version__ = "2.7.0"`, build stamp `2026-12-03.v2.7.0`.

Global coverage stopped at "the click answers". This release makes the
worldwide layer **auditable, legible and visible** without moving the browser
payload, and settles the hierarchy question as data rather than documents.

### Added

- **`world-audit`** (`siraj_research/geo_audit.py`, read-only). Classifies every
  world polygon: valid Country link, missing link, orphan link (a document that
  does not exist), and unmatched ISO codes, with the polygons and sample
  P-codes behind each. It also catches the case that looks fine and is not — a
  link whose Country's own `code` disagrees with the P-code prefix (`CD` linked
  to a Country whose code is `CG`). It writes nothing: creating a Country record
  is a data-governance decision, not an import side effect.
- **Detected-but-unregistered display** (Option C). A world answer now carries
  `detected: [{level, level_label, code, name_en, name_ar, dataset, status}]`
  and the map status line says what was identified and where it came from:
  "Detected Japan (JP) / Tokyo (JP-13) — Governorate · SIRAJ-OFFLINE-WORLD".
  No `Governorate` documents are created for 4 488 foreign units (Option A
  preserved): a Link to a record that does not exist is not a reference.
- **On-demand outlines** (`api.geo_extent.admin_outline`). Selecting a unit —
  world or detail — fetches that one unit's simplified GeoJSON and draws it,
  so a world unit is visible without shipping the world pack. Insignificant
  parts are dropped before simplification (99 % area coverage, 120 parts), the
  rest is simplified to ≤ 2 000 points at 5 decimals, and the payload reports
  `points`, `bytes`, `tolerance_deg`, `parts_used/total` and `area_retained`.
  Measured on the bundled pack: Tokyo 3 KiB / 99.2 %, France 32 KiB / 99.3 %,
  Canada 35 KiB / 97.5 %; build cost 0.9–204 ms (Canada worst), against 1.8 MB
  and 4.4 MB gzipped for the whole world.
- 26 tests: `tests/test_geo_audit.py` (10 — the four classifications, the
  read-only contract, an empty dataset, both P-code separators),
  `tests/test_geo_outline.py` (8 — point and byte budgets, 5-decimal rounding,
  island handling, area retention against the real pack, offline reads,
  `found: false` for an unknown unit) and 8 more across the resolver and the
  map-wiring suite (`detected` structure, outline wiring, budget guards).

### Changed

- `coordinate_map.js` draws the fetched outline after the fit — fire-and-forget,
  so a slow outline never delays the map; a failed outline is a console warning,
  never an error dialog. `bench build` is required for this release.
- `siraj_research/translations/ar.csv`: the two new status strings.
- Runbook step 4.15 (outline) and 4.16 (audit); installation §10c describes the
  audit, the detected display and the outline budget.

### Verified unchanged

- Detail precedence, largest-part fitting, the PS-RBH guard, open water and the
  five-chunk import are untouched; the two new endpoints read the same rows the
  resolver already used.

## [2.6.2] — 2026-12-03

Patch release. `__version__ = "2.6.2"`, build stamp `2026-12-03.v2.6.2`.

### Fixed

- **Selecting Tokyo zoomed out to the North Pacific.** Tokyo Metropolis owns
  the Izu and Ogasawara islands, so its stored box is 15.1° × 11.7°; fitting it
  gave `zoom: 5` over empty ocean — the map showed nothing after a form had
  just resolved "Tokyo". `admin_extent` now fits the largest polygon part when
  a *sub-national* unit's box is wider than 3° and the main part covers less
  than half of it: `JP-13` returns `bbox [138.923, 35.49, 139.886, 35.877]`,
  `zoom: 10`, 87 × 43 km. Countries are never trimmed — Indonesia and the
  Philippines keep their archipelago extent — and the untrimmed box stays in
  `bbox_all`, with `fit` saying which rule answered (`stored` or
  `largest_part`).
- The geometry read that decides this only happens for boxes wider than 3°:
  `PS-RBH` (0.45°) never touches `Admin Boundary Geom`, so the verified detail
  extents are byte-identical.

### Added

- 4 tests in `tests/test_geo_extent.py`: an island-trailed unit fits its main
  part; a mainland-shaped unit keeps its extent; a country is never trimmed;
  a small unit triggers no geometry read.

## [2.6.1] — 2026-12-03

Patch release. `__version__ = "2.6.1"`, build stamp `2026-12-03.v2.6.1`.

### Fixed

- **`install-world-pack` died on its first chunk**: the world dataset was
  written with `license_id = "CC0 1.0"` — accurate about the data, rejected by
  the `Boundary Dataset` Select, whose own wording for it is `Public Domain`.
  The import now writes `Public Domain`. Nothing else changed: the pack itself
  (`pack_ok: true`), the resolver and the detail pack were never at fault, and
  a re-run imports from scratch.
- `tests/test_world_pack_schema.py` (7 tests) makes the class of failure
  impossible to repeat: every value the importer writes is validated against
  the shipped DocType JSON — Select options, column lengths, field existence,
  integer areas — over all 4 727 features rather than a sample. A stub document
  validates nothing, which is why v2.6.0's suite was green while the bench was
  not.

## [2.6.0] — 2026-12-03

Minor release. `__version__ = "2.6.0"`, build stamp `2026-12-03.v2.6.0`.

**The map is global.** Until now a click outside the six configured countries
answered "on land, country unknown" from a coarsened country outline and left
the administrative chain empty. A second dataset now answers those clicks:
239 countries and 4 488 first-level units from Natural Earth 1:10m (public
domain), imported with `install-world-pack` and consulted by `resolve_point`
only when no active-dataset polygon contains the point. A click in Tokyo
returns `JP` + `JP-13` offline; a click in Ramallah still returns `PS-RBH` from
the detail pack, because the detail layer is answered first and the world layer
is coarser by design (`PS-WBK`).

### Added

- `world_pack_v1` (6 215 542 B, sha256 `b5aab8a13b693e35…`): 4 727 polygons —
  239 countries (level 0) and 4 488 first-level units (level 1). Every unit
  carries an ISO 3166-2 code; 4 481 of 4 488 carry an Arabic name; the 91
  documented gaps are duplicate listings merged with `unary_union` (never
  "keep the largest part", which silently deleted territory) and malformed
  Natural Earth codes (`AE-X01~`, `-99-X17~`) that cannot be stored as a key.
- `tools/build_world_pack.py`: rebuilds the pack from the two Natural Earth
  GeoJSON layers; `SIMPLIFY_LEVEL0=0.005`, `SIMPLIFY_LEVEL1=0.003`, 4 decimals.
- `siraj_research/world_pack.py`: dataset `SIRAJ-OFFLINE-WORLD`;
  `import_world_pack(force, limit)`, `status()`, `coverage()`. It never
  activates a dataset and never rebuilds the browser package.
- `bench siraj-research install-world-pack [--limit N] [--force]` and
  `bench siraj-research world-pack-status`. `--limit` writes one chunk and
  leaves the dataset `Running`; the next run resumes from the rows already
  written (keyed by P-code), so a slow bench can import in pieces.
- `resolve_point` world fallback: per-country STRtree (only the clicked
  country's units are loaded — 4 488 geometries in one index would cost
  hundreds of megabytes), provenance `["polygon_containment", "world_pack"]`,
  `fallback_dataset`, warning `world_pack_fallback`. Land Natural Earth leaves
  uncoded (Somaliland, Northern Cyprus, the sovereign base areas, Guantánamo)
  answers the nearest country within 80 km, flagged `nearest_country` with
  `country_distance_m`.
- 47 tests: `tests/test_world_pack.py` (artifact: codes, Arabic names, no
  duplicates, size budget, 17 world cities at both levels, open water),
  `tests/test_world_pack_resolver.py` (Tokyo, per-country loading, precedence,
  incomplete-import refusal, water) and `tests/test_world_pack_import.py`
  (writes its own dataset, never activates or exports, chunked resume, failure
  marking).

### Changed

- `docs/deploy-runbook-v2.4.md` gains step 3b (chunked world import with a
  verification command per chunk) and 4.12–4.13 (a world click and the
  precedence proof).

### Fixed

- A resumed world import reported only its own chunk as `feature_count`;
  it now reports the whole dataset, so the release check cannot pass on a
  half-imported layer.
- Country links are written from the `Country` document or left empty — never
  from the bare ISO code, which would fail Link validation on a site whose
  country list lacks the record.

## [2.5.1] — 2026-12-03

Patch release. `__version__ = "2.5.1"`, build stamp `2026-12-03.v2.5.1`.

### Fixed

- **Two halves of the UI disagreed about the country's name.** The bench
  reported `"country": "Palestinian Territory, Occupied"` for an extent of
  `PS-BTH` while the chain for the same point said `"name_en": "Palestine"`.
  Both were "correct" — `country` is a Link to the `Country` DocType and Frappe
  ships that document name — but only one of them is a place name a human
  should read next to the other. `extent_payload` now also returns
  `country_code` (the ISO code declared by the P-code) and `country_name` (the
  shipped reference label, e.g. "Palestine"), leaving `country` untouched for
  Link writes.

### Added

- 4 tests in `tests/test_geo_extent.py`: link value vs display name, a country
  extent naming itself, another reference country (`IL-TA` → Israel), and an
  unknown prefix reporting the structural code without fabricating a label.

## [2.5.0] — 2026-12-03

Minor release. `__version__ = "2.5.0"`, build stamp `2026-12-03.v2.5.0`.

**Israel and Palestine are complete in the bundled pack**: 6/6 Israeli
districts and 16/16 Palestinian governorates. `PS-BTH` (Bethlehem) and
`PS-JEM` (Jerusalem) — the two units the OSM export never published — now come
as real polygons instead of a bounding-box fallback and a hole.

### Added

- **Pack supplement pass** (`tools/build_offline_admin_pack.py --supplement`):
  replaces one country's whole level-1 layer from a single authoritative
  source, offline and deterministically (same writer, recomputed
  `bytes`/`sha256`, `gaps` refreshed). Topping up would have mixed two
  generalisations inside one country and produced slivers on every shared
  border.
- **`PS` +2 units from geoBoundaries gbOpen ADM2** (OCHA COD-derived,
  **CC-BY-4.0**), attributed in `manifest.json → sources`.
- **Rival claims are reported, not swallowed.** Where two sources claim a
  point (East Jerusalem: `PS-JEM` × `IL-JM`, ~60 km²), `resolve_point` keeps the
  smallest containing polygon as primary — the finer claim — and now lists
  every other containing polygon in `candidates` with `contains: true`, plus
  `ambiguous: true` and `boundary_ambiguity`. Previously only the boolean was
  reported, so the caller could not say *whose* other claim it was.
- `tests/test_pack_ps_governorates.py` (26 tests): 16/16 present, no pairwise
  PS overlap, union 6 013 km², plausible per-unit areas, names identical to the
  seeded `Governorate` rows, licence declared, PS-only source split, all 16
  capitals clickable, and East Jerusalem asserted as a dual claim.

### Changed

- **`pack.geojson.gz` rebuilt**: 95 → 97 features (6 + 91), 63 692 →
  82 897 B, sha256 `b17b7642…` → `ba7861aea5d408b6…`. A new sha forces a real
  re-import, which bumps `index_version` 2 → 3 and moves the package etag to
  `SIRAJ-OFFLINE-ADMIN:3.2`, so browsers re-fetch.
- **PS governorate names now come from the app's reference data**
  (`setup/reference_data/governorates.json`), so the map chain and the seeded
  `Governorate` rows always agree (`PS-RBH`: "Ramallah and al-Bireh" /
  "رام الله والبيرة"). The 14 OSM polygons were replaced by the coherent
  gbOpen set for the same reason.
- `gaps` is down to three: `IQ-KR`, `NL-BQ1`, `NL-BQ2`.

### Verified

Per-unit areas agree with the OSM set to within −3…+6.6 % (independent
generalisation noise), zero pairwise overlap inside PS, and every one of the 16
governorate capitals resolves through polygon containment.

## [2.4.8] — 2026-12-03

Patch release. `__version__ = "2.4.8"`, build stamp `2026-12-03.v2.4.8`.

### Fixed

- **`name_ar` carried non-Arabic text.** The pack's level-1 naming chain was
  `name:ar → localname`, so a subdivision without an Arabic translation got
  its local name in the Arabic field: `IL-TA` shipped as `מחוז תל אביב` and
  `NL-BQ3` as `Sint Eustatius`. A Tel Aviv click therefore returned a Hebrew
  "Arabic name" — visible in an Arabic UI. `name_ar` now holds Arabic script
  or nothing; every consumer already reads `name_ar || name_en`, and
  `name_ar` is optional on `Admin Boundary`, so the fallback is clean.
- **The shipped pack is repaired in place**, not rebuilt from the network:
  `tools/build_offline_admin_pack.py --renormalize` re-applies the naming rule,
  re-serialises deterministically and recomputes `bytes`/`sha256`, so the
  manifest still describes the file it ships with. Only two properties changed;
  every geometry, bbox and area is byte-identical.
- **Data updates now reach browsers.** A new pack sha forces a real re-import
  (`version_tag` mismatch), which bumps `index_version` — so the package etag
  moves from `…:1.2` to `…:2.2` and cached clients re-fetch instead of keeping
  stale names behind a 304.

### Added

- `tests/test_pack_names.py` (6 tests): every non-empty `name_ar` in the
  shipped pack is Arabic; `IL-TA`/`NL-BQ3` are empty with English intact;
  manifest `sha256`/`bytes`/counts match the file; the builder has no
  `localname → name_ar` path; the repair pass is idempotent and touches only
  the name.

### Changed

- `pack.geojson.gz` 63 735 B → 63 692 B, sha256
  `65f493a8…` → `b17b7642a4ccf0f010e72c53e66744b0535767b82964885dcfa8fdc4cf750d03`
  (same 95 features, 6 + 89).

## [2.4.7] — 2026-12-03

Patch release. `__version__ = "2.4.7"`, build stamp `2026-12-03.v2.4.7`.

### Fixed

- **`written: true` did not mean `served`.** The bench exported the package
  (`polygons: 95`, 191 496 bytes on disk) while
  `/assets/siraj_research/data/geo-package.json` was not reachable behind
  `sites/assets`. Export now repairs the app link (absent, stale, dangling, or
  a copied `assets` tree that needs a subdirectory link) and reports
  `"asset": {"readable": …, "url": "/assets/siraj_research/data/geo-package.json"}`,
  so the answer comes from the command instead of devtools.
- **A 404 on the asset no longer leaves the map index-less.** In bootstrap
  mode the client fetched the static file *only*; a missing link meant no
  index at all while the same-origin API could still answer. Both modes now
  fall back to the other same-origin source, so the map resolves clicks either
  way.

### Added

- **`siraj_research/geo_assets.py`** — frappe-free `ensure_asset_link()`:
  creates the relative per-app symlink, repoints a stale one, links a
  subdirectory when `sites/assets/<app>` is a real directory, follows dangling
  links, and never raises (a failed repair is reported, not thrown).
- **`tests/test_geo_assets.py`** (9 tests): link creation, healthy link left
  alone, stale link repointed, real directory case, dangling link, missing
  assets dir, file outside `public/`, plus wiring for `_serve_check` and the
  client fallback.

### Docs

- Runbook §4.11 checks **both** ports and states the trap plainly: `:8000` is
  gunicorn and gunicorn does not mount `/assets` in production (frappe's
  `SharedDataMiddleware` is applied by the *dev* server only), so a 404 there
  is expected and proves nothing about the asset. nginx on `:80` is what the
  browser uses.

## [2.4.6] — 2026-12-03

Patch release. `__version__ = "2.4.6"`, build stamp `2026-12-03.v2.4.6`.

### Fixed

- **A bench with shapely alone could not resolve a point or export the
  offline package.** `build_package` and `resolve_point` gated on
  `deps_ok()`, which requires shapely **and pyproj and pyogrio/fiona** — the
  *upload* stack. Reading stored WKB, building an STRtree and doing
  point-in-polygon need shapely and nothing else, so a perfectly functional
  bench exported `{"written": false, "error": "missing_dependencies"}` and
  answered every click with
  `server missing geospatial libs: pyproj,pyogrio (preferred) or fiona`.
  The gate is now split: `geo_import.geometry_ok()` (shapely) for resolution,
  package export and hierarchy sync; `deps_ok()` (all three) stays on the
  upload path where it belongs.
- **A failed geometry gate no longer swallows the bbox fallback.**
  `resolve_point` returned the country and an error, dropping the governorate
  the configured bounding boxes could still supply (observed live: Ramallah
  lost `PS-RBH` the moment a dataset was active). It now takes the same
  degraded path as "no active dataset" — country + governorate via bbox — with
  a `missing_geometry_lib` warning and an install hint.
- **Error messages name the command.** `missing_dependencies` payloads and the
  degradation message now carry `./env/bin/pip install shapely` (or the full
  upload set), instead of only listing package names.

### Added

- **`siraj_research/geo_capabilities.py`** — the frappe-free source of truth
  for "which library buys which capability": `geometry_missing`,
  `io_backend_missing`, `upload_missing`, `install_hint`, `status`. Upload
  requirements are asserted to be a superset of geometry requirements across
  the whole matrix.
- **`tests/test_geo_capabilities.py`** (23 tests): the full presence matrix,
  superset invariant, install-hint deduplication, capability report, and
  wiring — resolution/export/hierarchy must ask `geometry_ok`, the upload
  importer must keep `deps_ok`, and the shapely-less branch must call
  `_data_free_chain`.
- `boundary_import.dependencies()` now reports **both** capabilities
  (`geometry_ok`, `upload_ok`, `install_hint`) as well as the legacy
  `ok`/`missing` keys.

## [2.4.5] — 2026-12-03

Patch release. `__version__ = "2.4.5"`, build stamp `2026-12-03.v2.4.5`.

### Fixed

- **`Admin Boundary.area_m2` could not hold a country.** `Float` is
  `decimal(21,9)` in MariaDB, which stops at `999,999,999,999.999999999` m² —
  one million km². Egypt is 1,006,261 km², so the very first row of the pack
  import died with `MySQLdb.DataError: (1264, "Out of range value for column
  'area_m2'")` and nothing was written. The field is now **`Long Int`** (m² in
  a bigint, 64-bit), areas are written as whole square metres, and the upload
  importer rounds before writing so a float never reaches the column.
- **The import no longer depends on `migrate` having run.** `_area_capacity()`
  reads the live column type from `information_schema`; on a bench that still
  has the decimal column, values above its ceiling are stored as `NULL`
  (never truncated, never faked) and listed in the command's
  `area_overflow` plus the dataset's `import_log`. On a migrated column every
  area is stored exactly.

### Added

- Tests: decimal vs bigint capacity arithmetic, Egypt's area pinned above
  `1e12`, `_area_value`/`_whole` rounding, and two fake-bench imports — one
  against a **decimal** column (completes, `area_overflow == ["EG"]`, log
  records it) and one against a **bigint** column (every area stored, Egypt
  exact at 1.006e12 m²). 41 tests in the pack suite.

## [2.4.4] — 2026-12-03

Patch release. `__version__ = "2.4.4"`, build stamp `2026-12-03.v2.4.4`.

### Fixed

- **`install-offline-pack` could not create its dataset on a real bench.**
  `Boundary Dataset.source` is a 120-character Data field and the constant was
  172, so `doc.save()` raised `CharacterLengthExceededError` *before* the
  insert: no dataset, no polygons, no active layer, no browser package — a
  verified pack that could never be imported. `DATASET_SOURCE` is now 88
  characters; the full attribution (Natural Earth public domain + OpenStreetMap
  ODbL 1.0, © OpenStreetMap contributors) moved to `import_log`, which is Long
  Text. Every value written to a length-limited column passes through
  `offline_admin._fit`, so a future manifest or label change cannot abort an
  import.
- **The import path is now exercised end to end without a bench.** `import_pack`
  resolves its Admin Boundary writer through `_admin_boundary_writer()`, a
  documented test seam (`_UPSERT_OVERRIDE`), because `geo_import` imports
  frappe at module import time. `tests/test_offline_admin.py` drives a fake
  bench that reproduces Frappe's own length validation on assignment and on
  save, and asserts: 95 rows written, `per_level {"0": 6, "1": 89}`,
  `import_status Complete`, `feature_count 95`, `import_progress 100`,
  `index_version` bumped, full attribution in `import_log`, second run
  `{"skipped": "up_to_date"}`, `--force` re-imports, and a mid-import failure
  rolls back and marks the dataset `Failed`. A dedicated regression test feeds
  a 400-character source and asserts the row still lands (truncated to 120).

### Added

- **Column-length guards.** Tests read `boundary_dataset.json` /
  `admin_boundary.json` and assert every constant and every value derived from
  the pack fits its declared length, so a shortened column fails the suite
  instead of a deploy.

## [2.4.3] — 2026-12-03

Patch release. `__version__ = "2.4.3"`, build stamp `2026-12-03.v2.4.3`.

Documentation-only: the 2.4.x deploy instructions did not survive contact with
a real bench. The code in 2.4.0–2.4.2 is unchanged.

### Fixed

- **The runbook assumed a remote named `origin`.** Reference benches clone the
  repo as `upstream`, so `git fetch --tags --prune origin` failed with
  `fatal: 'origin' does not appear to be a git repository` and the checkout
  silently left the app on 2.3.x — the deploy then ran the *old* code, showing
  `No such command 'install-offline-pack'` and
  `No module named 'siraj_research.api.geo_extent'`. Section 1 now detects the
  remote (`REMOTE=$(git remote | head -1)`) and documents the shallow clone
  (`… (grafted, HEAD, tag: v2.3.1)`) with `git fetch --unshallow` as the
  fallback.
- **`bench setup requirements --app siraj_research` is not accepted by this
  bench** (`Error: No such option: --app`); apps are positional.
- **The runbook now proves the checkout before building.** Four `test -f`
  checks plus the `__version__` line must pass before `bench build`; without
  them a failed fetch looks like a broken feature.
- **Troubleshooting table added** (nine symptoms → cause → fix), including the
  cascade `NameError: name 'siraj_research' is not defined` that follows a
  `ModuleNotFoundError` in `bench execute` and is *not* a second problem.

## [2.4.2] — 2026-12-03

Patch release. `__version__ = "2.4.2"`, build stamp `2026-12-03.v2.4.2`.

### Fixed

- **The two new bench commands printed nothing.** `install-offline-pack` and
  `offline-pack-status` returned their summary, but Click discards a command's
  return value, so an operator ran the import and saw an empty terminal. Both
  now print their result as indented JSON (`commands._emit`), which is what
  `bench execute` already did. A test asserts both commands go through
  `_emit`, so a silent command cannot come back.
- **Operator runbook** added: [`docs/deploy-runbook-v2.4.md`](docs/deploy-runbook-v2.4.md)
  — pre-flight, fetch, build/migrate/restart, pack import, eleven verification
  steps with expected values, a one-shot log collector, the browser checklist
  and the rollback path.

## [2.4.1] — 2026-12-03

Patch release. `__version__ = "2.4.1"`, build stamp `2026-12-03.v2.4.1`.

The map was bidirectional in intent and one-directional in practice: a click
produced an administrative chain, but selecting a unit did nothing. This
release closes that half. See
[`docs/map-extent-navigation.md`](docs/map-extent-navigation.md).

### Added

- **`siraj_research/api/geo_extent.py`** — administrative selection → map
  extent. `admin_extent(pcode=… | doctype=…, name=…)` (whitelisted, `Place`
  read permission) resolves a bbox from the active dataset's `Admin Boundary`
  polygon columns, then the row's own `bbox`, then the governorate registry,
  then the bundled Natural Earth country polygon — reporting which source it
  used. `zoom_for_bbox` reproduces Leaflet's Web-Mercator fit (256 px tiles,
  `cos`-corrected latitude, 3–15 clamp), so the zoom is known server-side and
  is testable without a browser. No shapely, pyproj, PostGIS or network.
- **Selection → extent in the form map.** Picking a value in an administrative
  Link field, or pressing **Geography → Zoom to unit**, fits the map to that
  unit and draws a dashed highlight. The status line reports the unit and its
  extent in kilometres; a unit with no stored geometry says so.
- **`tests/test_geo_extent.py`** (16 tests): bbox parsing/normalisation,
  zoom monotonicity and Mercator pixel arithmetic, payload shape, bundled
  country bbox, and the full resolution order against a fake database.
- **`tests/test_map_extent_wiring.js`** (21 checks): the endpoint exists and is
  gated, the client calls it and fits the bbox, the suppression guard and its
  decrement are present, both entry points are bound, and a map click still
  resolves with zero debounce.

### Fixed

- **A programmatic chain fill no longer moves the map.** `applyAdminChain` is
  wrapped in a suppression counter, so resolving a point cannot hijack the
  viewport; only a user gesture focuses an extent.

## [2.4.0] — 2026-12-03

Minor release. `__version__ = "2.4.0"`, build stamp `2026-12-03.v2.4.0`.

The offline GIS now has geography the moment the app is installed: a bundled,
deterministic administrative pack (country + first-level units for IL, PS, EG,
IQ, LB, NL) that is imported into `Boundary Dataset` / `Admin Boundary` and
into the browser package, so a map click resolves the full chain with no
network access and no operator-supplied files. See
[`docs/offline-admin-pack.md`](docs/offline-admin-pack.md).

### Added

- **Bundled offline administrative pack** (`siraj_research/offline_data/admin_pack_v1/`):
  95 polygons (6 country + 89 ISO 3166-2 first-level units), 63 735 B gzipped,
  SHA-256 `65f493a8…`, built from Natural Earth 1:10m (public domain) and
  OpenStreetMap via `country-levels-export` (ODbL 1.0). Deterministic:
  coordinates rounded to 1e-5°, features sorted by P-code, gzip `mtime=0`.
- **`tools/build_offline_admin_pack.py`** — rebuilds the pack from the app's own
  configuration (`country_admin_config` + `governorates.json`), so the pack
  cannot drift from what the site seeds. Shapely `make_valid` with a recursive
  polygonal walk, ring cleanup, `cos(latitude)` area correction, manifest with
  sources, licences, counts, gaps and hash.
- **`siraj_research/offline_admin.py`** — pack access (`manifest`,
  `iter_features`, `coverage_report`, `verify_pack`, `gap_codes`), and the
  site import (`import_pack`, `status`). Verifies the hash before writing,
  upserts through the existing `geo_import._upsert_admin_boundary` contract,
  bumps `index_version` (invalidating the resolver caches), activates the
  dataset, rebuilds the browser package, and is idempotent
  (`{"skipped": "up_to_date"}` when the pack hash already matches).
- **Bench commands** `siraj-research install-offline-pack`
  (`--no-activate`, `--no-export`, `--force`) and
  `siraj-research offline-pack-status` (pack hash, coverage per country,
  dataset row, active layer, row count).
- **`tests/test_offline_admin.py`** (27 tests): manifest/hash/byte identity,
  levels and parents, P-code vocabulary against the seeded governorates,
  documented gaps, 14 known cities resolving to the right country *and*
  governorate (Bethlehem asserted as the documented gap), no overlapping
  units, projected area within 15 % of reality, record mapping, idempotency.

### Changed

- **A map click now identifies the point immediately.** `resolveAndApply` took
  a hard-coded 350 ms debounce on *every* resolution, including an explicit
  click on the map. The debounce stays for typing and toolbar bursts
  (`delay` defaults to 350) while a map click or map pick passes `delay: 0`,
  so the administrative chain starts filling on the next tick.

### Notes

- Five units have no polygon in the OSM source and are documented as gaps:
  `PS-BTH`, `PS-JEM`, `IQ-KR`, `NL-BQ1`, `NL-BQ2`. They resolve through the
  configured governorate bounding boxes (`provenance: "governorate_bbox"`)
  until an authoritative import replaces them; the pack never overrides a
  better local dataset.
- No new runtime dependency beyond `shapely`, which polygon import already
  requires. `pyproj`, `pyogrio` and PostGIS remain optional.


## [2.3.1] — 2026-12-03

Patch release. `__version__ = "2.3.1"`, build stamp `2026-12-03.v2.3.1`.

### Fixed

- **Selecting a country no longer hides the rest of the form.** The form layer
  hid *every* administrative level whenever a country was not one of the six
  configured ones — which, because country names were truncated to two letters
  to invent a code, was almost every country ("United States" → `UN`,
  "Germany" → `GE`, "Switzerland" → `SW`). Since the chain sits immediately
  after `country` in the layout, and Frappe collapses a section whose visible
  controls drop to zero (`layout.js refresh_sections`) and then the tab
  (`tab.js refresh`), the whole location block — and on some DocTypes the rest
  of the form — disappeared. `applyCountryVisibility` now hides only levels a
  *configured* country declares it does not have, never hides a field that
  holds a value, never touches layout breaks or `country`/`place_name`, and is
  idempotent so it stops re-triggering the layout refresh. See
  [`docs/country-field-visibility.md`](docs/country-field-visibility.md).
- **`country_admin_config.COUNTRY_NAME_TO_CODE` / `_normalize_code`** replaced by
  a real identity index built from the bundled ISO 3166-1 dataset (249
  countries, en + ar labels, ISO3), an alias table, and the site's own
  `Country` table. Unknown values now return `""` instead of a guessed code.
- **Palestine maps to `PS`, not `IL`** on both the server
  (`normalize_country_code`) and the client (`sirajCountryAdmin`), so a
  Palestinian record gets the Palestinian chain and labels.
- **`sirajCountryAdmin.getApplicableFields` keeps `place_name`** (the server
  always did), so the nearest-place label is no longer dropped from the
  resolution chain in the browser.
- **Map status note describes what resolved.** `no_active_dataset` no longer
  claims "only the country could be resolved" when the top administrative
  level came from the configured bounding boxes.

## [2.3.0] — 2026-12-03

Frappe v16 target release (`v16.62.2`). `__version__ = "2.3.0"`, build stamp
`2026-12-03.v2.3.0`.

### Added

- **Curated sidebar and workspace** — `Sidebar "Siraj Research"` with 45 links
  in 8 sections plus the matching Workspace, shipped as standard data.
- **`public/js/siraj-nav-i18n.js`** — renders sidebar labels in the active
  locale by wrapping `frappe.ui.Sidebar.prototype.load_sidebar_data`; the boot
  payload is copied, never mutated, because the sidebar editor derives row
  identity from the label.
- **`utils/tree_group.py` + `public/js/siraj-tree-actions.js`** — per-DocType
  tree settings and the create/`Add` affordances restored for Place and
  Military Unit.
- **Explorer record identity card** — glyph, type, title, ID with copy, state
  chip and actions inside the Overview tab; the tab strip keeps the dismiss
  control.
- **`public/js/siraj-map/siraj-leaflet-loader.js`** — ordered Leaflet +
  marker-cluster lease with stub repair and a graceful unclustered fallback.
- **Patches** — `v1_2/add_admin_geography_indexes`, `v2_2/drop_research_event_table`.
- **Docs** — `V16_MIGRATION_PLAN`, `V16_DEPLOYMENT_GUIDE`, `V16_ROLLBACK_GUIDE`,
  `V16_COMPATIBILITY_REPORT`, `V16_KNOWN_ISSUES`, `V16_TEST_REPORT`,
  `V16_LOCAL_VALIDATION`, `SIDEBAR_AND_TREE_VIEW`, `docs/qa/record-head-preview.html`.

### Changed

- Sidebar labels are stored English-only; Arabic comes from
  `translations/ar.csv` at render time. `Sidebar` has no migration hash in v16,
  so a label change must bump `modified` in the shipped JSON.
- The Explorer no longer repeats the record identity above every tab; the
  relationship panel keeps its compact header because the edge is context for
  Evidence/Endpoints.

### Fixed

- `frappe.request` unbound in `api/location_cascade.py` (KI-20).
- v16 `Importer.before_import()` API drift in the Data Import probe (KI-21).
- `frappe.has_permission("Person", "create", doc=…)` answered with the v16
  signature.
- Patch refusal message now carries the remediation snippet (KI-22).
- `test_api_static` is collectable by the Bench gate (KI-23).
- Geography view survived neither a parallel Leaflet/plugin load nor a stub
  `window.L`; both are now handled by the lease (KI-25, KI-26).
- Build stamp bumped so the `?v=` on every CSS asset changes and the new panel
  styles are not served from browser cache.
- **`/app/siraj-diagnostics` failed to load.** Its Jinja `.html` was serialised
  by v16 into a single-quoted JS literal without escaping, and the template had
  447 apostrophes, so the page threw `SyntaxError` on navigation. The page is
  now built from `siraj_diagnostics.js`; `tests/test_page_templates.py` keeps
  desk pages off that path (KI-27).

## [2.2.0] — 2026-11-24

### Added

- **Person phone-number table** (`Person Phone Number` child DocType,
  `Telecom Provider` master) — one row per phone number with the number, a
  normalized form, telecom provider, geographic location, primary flag, and
  phone type. Whole table is permlevel 1. Phone numbers are normalized on save
  (spaces/dashes/parentheses removed, `+` kept, leading `00` converted to
  `+`), empty/duplicate numbers rejected, at most one primary per Person.
- **Person name components** — separate first / second / third / last name
  fields in both Arabic and English. The full name is composed from the
  components via `compose_full_name`; the display name is derived from the
  full name. Read-only `full_name_en` / `full_name_ar` fields are computed on
  save.
- **Name decomposition** — the reverse of composition:
  `decompose_full_name` splits a full-name string back across the four
  name-component fields. Two strategies: `edges` (default: first token →
  first_name, last → last_name, middle fills second then third) and
  `sequential` (tokens fill first → second → third → last in order).
  Honorific stripping (English `Mr.`/`Dr.`/`Prof.`, Arabic
  `الأستاذ`/`الدكتور`/…), Arabic patronymic gluing (`بن`/`ابن`/`بنت`).
  Exposed via the whitelisted `Person.decompose_name_components` controller
  method and a Person form button with a strategy/overwrite dialog.
- **Governorate geo fill with provenance** — auto-populate country and
  governorate for records in coverage holes; honor
  `coordinate_origin_confirmed` zero-pair convention; pin Gaza on-land.
  Geo helpers imported from the package module. See
  `docs/decisions/governorate-geo-fill-design.md`.
- **Map Filter Builder** — creative map-search filter UI with presets,
  multi-select chips, and a summary. See `docs/map-search.md`.
- **Natural Earth vector layer** — `Natural Earth Vector` DocType, catalog,
  choropleth, country profile, and offline pack provisioning with bundled
  110m geoJSON layers.
- **Hierarchical location cascade** — auto-populate all location tiers
  (country → governorate → …) with an explicit resolution chain.
- **Arabic translations** for all new UI strings (phone table, name
  components, decompose button, strategy labels, governorate fields).

### Changed

- **Version** advanced from 2.1.0 to 2.2.0 (`siraj_research/__init__.py`,
  `package.json`; `pyproject.toml` takes the version dynamically from the
  package).
- **`Person.phone_numbers` replaced by `phone_table`** — the free-text
  mobile-number field is replaced by the structured `Person Phone Number`
  child table. Existing phone data must be migrated manually before upgrade.
- **`Telecom Provider` ships empty** — no seeded providers; add them via the
  master DocType after upgrade.

### Fixed

- **`search_fields` length** — trimmed to 104 chars (≤ Frappe v15 140-char
  limit) so `bench migrate` no longer aborts with `CharacterLengthExceededError`
  before the Person schema syncs.
- **`decompose_name_components` persistence** — the method now calls
  `self.save()` so decomposed components (and the recomputed full name /
  display name) actually persist; previously the in-memory changes were
  discarded by the form reload.
- **PR #22 test regressions** — restored `get_entity_profile("Person", …)`
  two-arg call and `00970591234567` duplicate-phone test input in the
  bench-side `test_person_phone_name.py`.
- **`test_display_name.py` mock** — added `frappe.whitelist` stub so
  controllers exposing `@frappe.whitelist` endpoints import cleanly under
  the mock.

### Known issues

- `test_api_data_group_isolation.py`: `test_02` and `test_04` error on a
  local bench with existing data, while CI passes on a fresh site.
- Governorate geometry fills only 51 of 4006 rows until the 50m/10m admin-1
  data and the geoBoundaries import are completed.
- Pre-existing failures listed in `docs/decisions/baseline.md` remain open:
  `test_master_data`, `test_test_data`, `test_treeview`, `test_visualization`,
  and the static `test_no_inline_svg` / `test_doctype_integrity` debt.

### Upgrade notes

- Run `bench --site <site> migrate` to sync the new DocTypes
  (`Person Phone Number`, `Telecom Provider`) and the Person schema
  (`phone_table`, name-component fields, trimmed `search_fields`).
- `Person.phone_numbers` (free-text) is replaced by the `phone_table` child
  table. Existing phone entries must be re-entered into the new table; no
  automatic migration is shipped.
- `Telecom Provider` starts empty — add provider records after upgrade.
- Rebuild assets (`bench build --app siraj_research`), clear cache, and
  restart the server.

## [2.1.0] — 2026-11-23

### Added

- Strict GD/GC row-level isolation for 28 core research DocTypes, combining
  native Data Group User Permissions, fail-closed list conditions, deny-only
  document checks, and server-side group stamping and locking.
- Idempotent section provisioning for ten users, full SIRAJ application roles,
  security settings, and a SIRAJ Official role profile for cross-section
  oversight.
- On-demand administrative boundary review: conflicts expose a Geography menu
  action and never interrupt create, edit, save, refresh, or map movement.
- Arabic translations and CI coverage for Desk `t()` help text, map controls,
  hierarchy prompts, geographic actions, and offline setup controls.
- Optional Person profile fields for gender and current residence, with
  optional identity, birth, nationality, marital-status, mobile, and accounts
  data; repeatable accounts may be recorded partially.
- Per-Person custom label/value rows for user-defined information (case-
  insensitive unique labels; values may be blank). ID, mobile, and current-
  residence fields use permission level 1.
- ID and mobile fields on Person and related spouse, parent, child, sibling,
  and grandchild records; enter one mobile number per line.

### Changed

- Version advanced from 2.0.0 to 2.1.0.
- Empty administrative fields continue to fill silently, while conflicting
  detected values remain available through an explicit review action.

### Fixed

- Deduplicated concurrent coordinate-map mounts and cleaned up stale maps after
  temporary documents receive permanent names.
- Released modal focus before Bootstrap applies `aria-hidden`, preventing a
  focused element from remaining inside a hidden modal.
- Localized geographic DocType action dropdowns on Frappe v15 builds that
  render their metadata labels without translation.

### Migration notes

- Run `bench --site SITE migrate`, rebuild assets, clear cache, and rerun the
  idempotent section setup command. Existing blank-group records intentionally
  remain Administrator-only until assigned to GD or GC.

## [2.0.0] — 2026-11-18

### Added

- **Family tab on Person** (Phase 0) — exclusive embedded spouse,
  children and grandchildren rows (no hollow Person records), the
  sibling-link exception, marital-status UI gating (hidden ≠ cleared),
  grandchild `through_child` lineage, server validation
  (`Person.validate_family`), derived `is_grandparent` +
  `family_summary` (in `search_fields`), Explorer Family section, and
  `docs/person-family.md`. 18 pure + bench-side controller tests.
- **Advanced map search** (Phase 1) — one widget on the Explorer map:
  exact coordinate answers (decimal verbatim, exact-fraction DMS, no
  rounding ever), regions (Admin Boundary + Country→Community registry),
  gazetteer places, permission-aware records; `search_bbox` viewport
  search with antimeridian wrapping; `region_children` cascade with
  pcode/exact centroids; coordinate hierarchy/missing-levels/nearby
  rendering; "Search this area" passes bounds verbatim.
- **Bilingual onboarding tutorial** (Phase 2) — 13 files
  (`docs/onboarding/01`–`10` + README + common-errors + quick-reference),
  English then العربية in every file, mirrored by the in-app checklist;
  IL/PS-only coverage prominently stated in README, step 2 and step 10.
- **Demo data lifecycle** (Phase 3) — `load-demo-data` /
  `remove-demo-data` bench commands, demo markers, workspace links.
- **Auto-fill defaults + coordinate audit history** (Phase 4) —
  auto-fill default settings, coordinate audit trail with full-precision
  coordinates (never rounded or shortened).
- **Quality scoring** (Phase 4/5) — deterministic presentation scores
  (`completeness`, `quality_score`, `confidence`) in the profile payload;
  the Quality section documents its weights in UI help text and marks
  evidence-derived confidence **(derived)** vs recorded, in the desk
  profile and the Explorer (shared renderer).
- **Permission matrix tests** — 4-role suite (Viewer / Researcher /
  Reviewer / Administrator) green in CI; `docs/qa/permission-test-report.md`.
- **Release-gate CI** — `.github/workflows/server.yml` runs the eight
  release-gate bench modules on a fresh site (advisory until one week of
  green runs); `.github/workflows/ci.yml` node job runs the pure-Node
  suites including `test_map_search_ui.js`.
- **Release artifacts** — `CHANGELOG.md`, `RELEASE_NOTES_V2.0.0.md`,
  `docs/qa/v2.0.0-runbooks.md` (migration safety, fresh-install
  integration, permissions quick reference).

### Changed

- **Version** — `0.0.1` → **`2.0.0`** (`siraj_research/__init__.py`,
  `package.json`; `pyproject.toml` takes the version dynamically from the
  package).
- **`npm run test:js`** — now runs all 13 pure-Node suites (superset of
  the CI node list): added `test_load_probe`, `test_map_search_ui`,
  `test_siraj_cascade_core`, `test_siraj_geopoint_core`.
- **`siraj_research/translations/ar.csv`** — 1827 rows (quality help,
  `(derived)` badge and tooltip added); round-trip validated, LF endings.
- **`docs/installation.md`** — release-tag table gains `V2.0.0` and an
  upgrade recipe; README states the current release.

### Fixed

- Quality tests: Source Type registry lookup (Link to registry, not
  Select); `unittest.SkipTest` in `setUpClass` (F821).
- Role-visibility matrix honours permlevel-0 row semantics (two Reviewer
  rows previously shadowed the base row).
- `@frappe.whitelisted()` TypeError → `frappe.whitelist()` (guarded by
  test); Explorer `layerGroup` stub for section tests; bundle-order pins;
  history probes pass `ignore_version=False` (frappe suppresses Version
  rows during tests).
- Registered the audit script at its actual public asset URL
  (`/assets/siraj_research/js/siraj-audit.js`) instead of the unresolved
  bare filename, preventing the Desk-wide `/siraj-audit.js` 404.

### Migration notes

- `bench --site <site> migrate` is the only data step. New patch
  **`siraj_research.patches.v2_0.backfill_family_derived`** recomputes
  *only* the derived `Person.is_grandparent` and `Person.family_summary`
  columns from stored family rows — user-entered data is never written.
  Idempotent (second run changes nothing); fresh installs mark it
  completed at install time like every other patch.
- **Removed four phantom `patches.txt` entries** (`v1_0.set_naming_counters`,
  `v1_0.fold_commanders`, `v1_0.migrate_person_traits`,
  `v1_0.map_notes_to_comments`) — the modules never existed in this
  repository, so they could never execute; any site that had not already
  logged them would fail the next migrate with an ImportError. The three
  real patches (`fix_doctype_cleanup`, `remove_duplicate_custom_fields`,
  `add_pcode_and_admin_boundary_fields`) are unchanged, and all four
  surviving entries resolve to a file with `def execute`.
- No schema changes require data repair beyond the family backfill:
  hierarchy/gazetteer seeding is exists-guarded (`seed_master_data`
  skips existing rows — no duplicate registry rows on re-run), and
  `DefaultValue` / geo hierarchy rows are untouched by any patch.

## [1.x]

Pre-2.0.0 history lives in the decision log
([`siraj_research/docs/decisions.md`](siraj_research/docs/decisions.md))
and the release-tag table in `docs/installation.md`.
