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
- The lease requires the vendored Leaflet **1.9.4** and replaces a foreign
  build (desk ships 1.2.0), and it pins `L.Icon.Default` to the vendored marker
  images so a default `<img>` marker can never render with an empty `src`.
- Orphaned Leaflet image markers — the litter of a map torn down without
  `remove()` — are swept by `siraj-compat.js` and logged in
  `window.__sirajSweptMarkers`. The diagnostics row fails only for an image
  marker inside a map this app owns, so a stray one from another widget is
  reported with its ancestor chain instead of failing the page you are on.
- `SirajLeaflet.diagnostics()` returns the live picture
  (`{hasGlobal, isLeaflet, version, cluster, …}`) for bug reports.

### Explorer panel

- Every block in the map's app panel folds: the three sections and, inside
  them, the query row, quick filters, region/type chips, country cascade,
  active-filter line, type presets, visible-type chips, record list and export.
  Headers are buttons with `aria-expanded`/`aria-controls`; `ArrowLeft` /
  `ArrowRight` fold from the header. A folded block keeps a one-line summary
  ("Showing all 4 types · 4 records"), folds persist per block in
  `localStorage`, and **Collapse all** / **Expand all** reach nested blocks.
  Blocks that are empty by nature (cascade, active filters) hide instead of
  showing an empty fold.
- **Coordinates resolve to a country on a site that has imported nothing.**
  `Geo Settings.active_boundary_dataset` is empty by default, and the resolver
  returned an empty chain in that state — successfully, with the warning
  `no_active_dataset` — so the country and governorate fields stayed blank on
  every form, from every map click, with no error anywhere, while the browser
  package was built empty and the worker logged `0 polygons, 0 places`. The
  country now comes from the bundled 1:110m Natural Earth pack (no import, no
  download, no library), the gazetteer and Governorate bbox fallbacks are
  reachable again, and the form says in words why only the country was filled.
  A point the coarse pack cannot place stays unresolved rather than being
  snapped to a neighbouring country. The browser worker refuses to cache or
  load an empty package and reports `offline_ready: false` with the reason.
- **Palestine is configured** in `country_admin_config` (country → governorate
  → municipality → village). Without an entry, `get_applicable_fields("PS", …)`
  dropped the governorate before resolution, so no amount of boundary data
  could ever have filled it.
- **`decompose_full_name` no longer 417s.** The Person DocType declared it as a
  `Server Action` while it was really a client handler, so Frappe POSTed
  `/api/method/decompose_full_name` and the server answered `Failed to get
  method for command decompose_full_name`. It is a client button now, and a
  guard fails any `Server Action` that is not a dotted method path.
- **Mapped records** is now an index of the pins rather than a flat list of
  buttons: a sticky header per DocType carrying its true total, the record name
  on a second line, and a precision (`±250 m`) or `Inferred` chip **only** when
  the coordinate is not exact. `Showing N of M` plus a sort choice (grouped by
  type · name A–Z · nearest to the map centre, remembered across reloads) sit
  above the list; reaching its end loads the next hundred rows, with **Show
  more** kept as the keyboard path. The list is a bounded scroll region with a
  painted bar, keeps its scroll position when a page loads, marks the selected
  row with `aria-current`, and distinguishes *no records match the filters*
  (with a **Clear filters** button) from an empty dataset. Rendering lives in
  `public/js/siraj-records-view.js`, whose ordering/grouping are pure functions
  covered by `tests/test_records_view.js`.
- The panel is a **fixed shell with one scroll region** (`.sx-panel-scroll`)
  rather than one growing, scrolling block. Fully expanded, the old layout let
  the sticky tools row slide over the first section header and the sections
  spill past the clamped box; the tools now sit outside the scroller and the
  region declares `min-height: 0` so it is the only thing that scrolls. The
  folding wrapper is no longer `position: relative`, which had re-anchored
  absolutely positioned children (the search results menu). Scrollbar painted,
  gutter stable. The duplicated "Showing all 4 types · 4 records" caption moved
  to the section header, and record names clamp to two lines with the full text
  in `title`.
- Every scroll region inside the panel paints its bar: the record list
  (`max-height: 30vh`) and the list/table containers share `.sx-scroll` — 10px,
  stable gutter, contained overscroll — instead of an invisible overlay bar.
- Map counts render in a **dock under the canvas** instead of floating over the
  panel: `sx-stats-dock` was `position: absolute; z-index: 950` inside the map,
  above the panel's 500, and covered its controls. Canvas and dock now share a
  `.sx-map-shell` grid cell; `.is-docked` uses static positioning. Record-form
  coordinate maps keep the in-map dock.

### Offline pack

- `active_layer()` reports **`maxNativeZoom`** and a per-layer `caps` map.
  Online, that is the catalog depth — the server fills any missing tile on
  request. On a locked site it is the depth the offline pack actually holds,
  from `private/offline-cache/pack-manifest.json` (written by the bootstrap,
  recording only zooms that downloaded with zero failures) or, failing that,
  the bootstrap's own ceiling of 14. A sparse directory from online browsing is
  never mistaken for a pack. Explorer, the coordinate map and the basemap
  switcher all overzoom from it.
- `prepare_offline_site` reconnects to MariaDB before writing status and never
  lets a status write mask the run's real result. A long tile pass previously
  ended in `OperationalError: (2006, 'Server has gone away')` *after* a
  successful download, and left `bootstrap_running = 1` blocking the next run.
- `prepare_offline_site(world=True)` packs the whole world's overview (Web
  Mercator extent, hierarchy skipped, manifest labelled `WORLD`), and
  `bbox=[lat_min, lon_min, lat_max, lon_max]` packs any rectangle. Runs beyond
  `MAX_TILE_BUDGET` (250 000 tiles per layer) are refused before downloading —
  world z0–8 passes, z0–9 needs `allow_huge=True` and days.
- `docs/offline-region-pack.md` documents Israel/Palestine end to end: the
  bbox, the exact tile pyramid per zoom, a staged plan, verification and what
  is deliberately not cached. The runbook's `frappe.com` placeholder is fixed.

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
3. **`bench restart`.** Switching the checkout changes Python on disk, but the
   gunicorn workers keep the modules they imported: `clear-cache` alone leaves
   `__version__` and `SIRAJ_BUILD` at their old values. The diagnostics page
   reports this precisely — `client=2026-12-03.v2.3.0 server=2026-11-24…` and
   `siraj_research: 2.2.0` mean "restart the bench", not "the build is wrong".
4. `bench --site <site> clear-cache`, then `bench --site <site> migrate` if the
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
- [ ] `SirajLeaflet.diagnostics()` →
      `{isLeaflet: true, isVendorBuild: true, version: "1.9.4", cluster: true}`.
- [ ] Explorer: identity card only in Overview; `×` works from Activity;
      Arabic user sees `شخص` / `موثّق`.
- [ ] Sidebar labels single-language in the record; Arabic user sees Arabic.
- [ ] `/app/siraj-diagnostics` opens with a populated check table, no
      `SyntaxError`, all three stamp rows green and every pin row PASS — the
      image-marker row judges only maps this app owns (KI-27, fixed here).
- [ ] `active_layer()` reports `maxNativeZoom` equal to the packed depth, and
      zooming past it overzooms instead of showing blank tiles.
- [ ] `bench --site <site> migrate` clean on a disposable site, Patch Log
      reviewed.

## Cutting the tag

Two pitfalls account for every failed attempt so far; both are environmental,
not release problems.

**The tag must be cut inside the app checkout.** `~/frappe-bench` is not a git
repository, so `git config`, `git tag` and `git push` there all fail with
`fatal: not in a git directory` — and, because the `git config` failed, the
annotated tag has no committer identity either.

**The checkout is shallow.** `git fetch --depth 1 upstream +<branch>` leaves a
graft boundary, so a tag created on top of it points into history GitHub cannot
traverse. `git show <sha> --stat` printing every file as an addition is the tell.

```bash
cd ~/frappe-bench/apps/siraj_research          # NOT ~/frappe-bench

# identity, without touching a global config on a shared bench box
git -c user.name="josuecano22222-rgb" \
    -c user.email="josuecano22222@gmail.com" \
    tag -a v2.3.0 -m "SIRAJ Research 2.3.0 — Frappe v16 support" HEAD

git rev-parse --is-shallow-repository          # true → deepen before pushing
git fetch --unshallow upstream 2>/dev/null || git fetch upstream --tags --force

git show --stat --oneline v2.3.0 | head -3     # must name the release commit
git push upstream v2.3.0
```

`git config --global user.name/user.email` works from any directory if a
persistent identity is preferred; the `-c` form above keeps it out of the box's
config.

Tag the commit that is released. If this branch is merged into `main` first,
tag the merge commit (`git tag -a v2.3.0 -m "…" <merge-sha>`), not the branch
tip.

Before publishing a GitHub release, move a wrong tag instead of living with it:

```bash
git tag -d v2.3.0
git push upstream :refs/tags/v2.3.0
```

Tags are cheap to delete before a release is published and expensive after, so
publication (`gh release create v2.3.0 --notes-file RELEASE_NOTES_V2.3.0.md`)
belongs after the checklist above, not with the tag itself.

## Known issues carried forward

See `V16_KNOWN_ISSUES.md`. KI-25 (Leaflet ordering), KI-26 (the desk's own
Leaflet build) and KI-27 (the diagnostics page template) are all addressed by
this release.
