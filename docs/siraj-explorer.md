# SIRAJ Explorer

Open **SIRAJ Explorer** from the workspace or `/desk/siraj-explorer`. The current project target is Frappe v16.65.0, but this Explorer has not been smoke-tested on a target Bench. Pure JavaScript tests do not prove server permissions, database behavior or browser compatibility. For an existing-site upgrade, follow the gates in [`V16_DEPLOYMENT_GUIDE.md`](../V16_DEPLOYMENT_GUIDE.md) and [`V16_MIGRATION_PLAN.md`](../V16_MIGRATION_PLAN.md); build/cache commands are not a substitute for a reviewed migration. The current `siraj_research/patches.txt` entries resolve to modules in this checkout, but the site's Patch Log and historical execution state are unknown. For feature differences from the source application, see [original-feature-parity.md](original-feature-parity.md).

## Geographic map

The three-zone map has a filterable, incrementally displayed record list, a map and an inspector; both side panels can be hidden. Points are the records' **own** coordinates; linked Place coordinates are never silently substituted. Click a marker or list entry for details. Invalid, unset and ambiguous `(0, 0)` coordinates are excluded; a single zero may also be an unset Frappe Float field and should be reviewed. The coordinate-entry control navigates temporarily without writing a record; the inspector shows decimal and DMS coordinates.

The map starts with a locally hosted **Natural Earth 1:110m** country basemap. It is a generalized, low-detail world overview, not a street map or authoritative boundary dataset. Leaflet, marker clustering, TopoJSON and the dataset are bundled with licenses under `siraj_research/public/vendor`. Local mode makes no public Internet requests, but the Frappe server and authenticated session must remain reachable. No offline street pack or offline record cache is included. **Online: OpenStreetMap** sends the browser IP address and viewed area to the public tile service; attribution is displayed. Assess the provider's usage policy before production use. SIRAJ Settings' map provider and download settings are not yet wired to the Explorer.

Clusters, search/type filtering, fit, uncertainty circles (up to 1,000 km), distance and approximate spherical polygon area, and GeoJSON export are available. Measurements are estimates, not survey-grade results; self-intersecting polygons are not validated. **Show relationship lines** requests the permission-filtered relationship graph and draws lines only when both endpoints have visible, valid points in the current filtered view; selecting a line shows its relationship. Exported files can contain sensitive research data. If the data endpoint fails the local basemap can still load with an error; it does not fabricate markers.

## Relationship map

The graph includes visible Person, Institution, Place, Event and Source records, including isolated records, and relationships only when both endpoints and the relationship are readable. Select a record or edge to inspect fields and connections in place. Neighbor and relationship buttons remain in the inspector; an explicit **Open record** button is optional navigation. Search, entity type, relationship type and hide-ended filters apply to the displayed graph. Hide-ended means a stored end date is present, including future dates, matching the source application's convention.

Choose **Force**, **Orbit**, or **Matrix**. A centered orbit places neighbors into rings by shortest relationship distance, with a choice of one, two or three degrees. With no center, it places all filtered nodes on one ring. A person or institution can be selected from the center picker, or any selected node can be centered with **Center on selected record**. Set the relationship depth to include one, two or three degrees. **Show all records** restores the filtered graph. Filtering by entity type removes other types and their edges; changing the search or entity filter exits centered mode. **Back** retraces inspector neighbor navigation first, then previous centers. **Only relationships with evidence** loads readable Evidence-row counts on demand; relationships whose evidence field is inaccessible have an unknown count and are excluded while the filter is active, with a warning. Counting evidence loads each visible relationship document and can be costly. Matrix cells and row/column labels are selectable; parallel edges in the same cell may overlap, but each is available in the inspector's connection list. Above 500 nodes force mode uses a grid instead of a physics simulation. **Export SVG** saves the currently filtered graph or matrix. Force and orbit exports reconstruct a vector diagram from the current node positions rather than copying the canvas exactly; the matrix export preserves the rendered cells. The file contains sensitive record labels and relationship information.

## Structures

The same counted hierarchy feeds **Treemap, Rings, Flow, Matrix, Discs and Tree**. Source choices include people, institutions, places, events, relationships, sources, the military unit and region command trees, the categorized forces view, Regions × Units, and Units × Operations. The composites count each visible record once, including parent records; they are not distinct-unit-only counts. Units are attached to their visible region and operations to their visible unit. Missing or inaccessible parents are grouped anonymously; cross-region unit parent links are detached. Unreadable component DocTypes are reported and omitted, and an unreadable grouping field causes an error. Pick a mark to inspect its count, then **Explore group** or use the breadcrumb to move through levels. The tree's collapsed branches display their immediate child-group count; an aggregate folded tail carries its record total and the number of folded groups. Unit/region branch counts include the represented unit/region itself plus visible descendants. Inaccessible or broken parents become roots; cycles are detached deterministically for display without changing database records.

The **Records** toggle shows a maximum of 48 named record leaves per terminal group and an explicit aggregate for remaining records. It starts off above 3,000 records to avoid creating an enormous SVG; labels and counts remain available at the grouped levels. The accessible table follows the focused hierarchy, and SVG and CSV exports contain that displayed hierarchy. CSV values are quoted and formula-like cells are prefixed to reduce spreadsheet injection. Handle all exports as sensitive data. The two-level flow and matrix can be drilled into for deeper levels. Rings show at most 12 outer labels; the legend and table carry the remaining names. Depth limits visible group levels relative to the current focus; selecting a collapsed group and exploring it drills deeper. Find searches the loaded (already folded and leaf-limited) tree, so it cannot discover omitted names. The legend can be hidden. With focus in the deck, keys 1–6 switch layouts and Escape moves up a level. The interface does not yet implement all original deck controls.

## Details panel layout

The aside is split into three zones, each with one job:

| Zone | Contents | Visible on |
| --- | --- | --- |
| Tab strip | Overview · Fields · Connections · Location · Activity, with the dismiss **×** docked at its end | every tab |
| Identity card | glyph, type kicker, title, record ID with copy, state chip, Open record / History | **Overview only** |
| Tab pane | the sections that belong to the active tab | the active tab |

The identity block used to be a sticky banner above the tab strip, so the glyph,
title, type chip and actions repeated on all five tabs while the content beneath
them changed - the panel header stopped describing what was on screen. It is now
a card inside `[data-tab-pane="overview"]`, the tab that answers "what is this
record?". It is rebuilt on each visit to Overview and painted before the profile
payload arrives; the payload only adds the state chip. State is shown once: the
`Record details` section keeps Modified, Owner and Permissions.

Dismissing stays available everywhere, because it is a control rather than
identity: the tab strip carries `×` and `Escape` still closes the panel.

The relationship (edge) panel deliberately keeps `sx-panel-head`: for an edge,
the relationship type and the subject → object banner are context for the
Evidence and Endpoints tabs, so they are not owned by its Overview tab.

Markup contract, asserted in `tests/test_explorer_sections.js`:

* `.sx-record-head` exists inside `[data-tab-pane="overview"]` and nowhere else;
* `.sx-panel-tabbar .sx-panel-close` exists on every tab and dismisses the panel;
* `.sx-record-title` keeps the source label in `title` and `dir="auto"`;
* `.sx-record-id` keeps the raw docname with `dir="ltr"` plus a copy button;
* the state chip appears once, in the card, translated through `__()`.

`docs/qa/record-head-preview.html` renders both states with the shipped
`siraj_explorer.css`, so the layout can be checked without a bench site.

## Permissions, counts and scale

All endpoints scan Frappe `get_list` in pages and additionally check document-level read permission. Relationship endpoints never return edges whose endpoints are not included in the visible graph. Structures counts are for the current user's permitted records, not all records in the database; hidden grouping fields cause an error rather than a misleading “not recorded” count. There is no former 1,500-record per-type cutoff. A synchronous scan plus a per-document permission check and full in-browser graph/map can be slow or run out of time/memory on large datasets. Concurrent edits during paging can change results; the scan is not a guaranteed cross-request snapshot. Assess scale on a representative staging database before production rollout.

## Map asset loading

Leaflet and its marker-cluster plugin are leased through
`public/js/siraj-map/siraj-leaflet-loader.js` (`window.SirajLeaflet.ensure()`),
never through one `frappe.require([...])` list. `AssetManager.execute` maps a
list over `Promise.all`, so list order is not load order; the plugin resolves
the bare global `L` when it evaluates and desk ships its own Leaflet 1.2.0
(`leaflet.bundle.js`), which also assigns `window.L`.

`ensure()` resolves to `{leaflet, cluster, version}`:

* the two scripts are requested strictly one after the other;
* `window.L` must pass `FeatureGroup`/`Marker`/`map`/`divIcon` checks before the
  plugin is fetched, and a stub global is repaired from `window.leaflet`;
* the leased build must be the vendored **1.9.4**. Desk ships Leaflet 1.2.0
  (`leaflet.bundle.js`), and this app uses 1.9 APIs (`map.panInside`), so a
  foreign version is replaced by re-loading the vendor file rather than used;
* the leased build's `L.Icon.Default` is pointed at the vendored marker images.
  Leaflet's default marker is an `<img>`; without URLs it renders with an empty
  `src` (desk's own default points at `/app/images/...`, which 404s);
* `cluster: false` is a normal outcome — the geography view then draws a plain
  `L.layerGroup` and shows "Pin clustering is unavailable; showing individual
  pins." instead of failing.

`SirajLeaflet.diagnostics()` prints the live picture for a bug report. See
KI-25/KI-26 in `V16_KNOWN_ISSUES.md`.

## Checks

Run `python3 -m unittest discover -s tests -v`, `node tests/test_explorer_assets.js`, and `node --check` on both `siraj_research/public/js/structure_deck.js` and `siraj_research/siraj_research/page/siraj_explorer/siraj_explorer.js`. The DOM and Chromium smoke tests use synthetic data and can run without modifying app dependencies:

```bash
npm install --prefix /tmp/siraj-ui-test --no-save jsdom@24.1.3 jquery@3.7.1
NODE_PATH=/tmp/siraj-ui-test/node_modules node tests/test_explorer_ui.js
npm install --prefix /tmp/siraj-browser --no-save puppeteer-core@24.2.0 @sparticuz/chromium@133.0.0 jquery@3.7.1
NODE_PATH=/tmp/siraj-browser/node_modules node tests/test_explorer_browser.js
```

Alternatively point `CHROME_PATH` at an installed Chromium. These tests do not replace a Frappe bench test, role/field-permission checks against the real database, scale testing, or a side-by-side visual and behavioral comparison with the original in Arabic and English.

## Migration and patch caution

The current checkout registers four pre-model-sync and three post-model-sync patches. Their source modules are present, but that is not evidence that the matching patches have or have not run on an existing site. The actual Patch Log, schema, records, child rows, Custom Fields, Property Setters and site-specific customizations must be inspected before migration. In particular, the Research Event metadata/table cleanup is guarded but includes a MariaDB-only destructive table drop in its own patch. Do not use `--skip-failing`, invent no-op patches or run `bench migrate` as a diagnostic. Follow the clone, backup and authorization requirements in `V16_MIGRATION_PLAN.md` and `V16_DEPLOYMENT_GUIDE.md`.

## Record titles

On normal saves, Person, Institution and Place derive `display_name` from the English name, falling back to Arabic; Event uses its English then Arabic title, Source uses its title, and Relationship uses the stored endpoint identifiers and type. Titles are trimmed to 140 characters. Existing records are **not** mass-updated by this change; they acquire a derived title on a later normal save, and the Explorer otherwise falls back to the record ID. If a site customizes field-level permissions, treat the derived `display_name` as exposing the corresponding source name/title fields and configure its permissions accordingly.

## Link privacy hardening

Relationship primary-source identifiers are returned only when the Source appears in the permission-filtered graph snapshot; missing or inaccessible sources are blank. Report/tree helper link checks require both document permission and visibility in an exact-name Frappe list query, so custom query conditions can further restrict links. This can hide identifiers that were formerly shown and may add database queries; results and impact require testing with actual user permissions, query hooks and representative data. It does not comprehensively sanitize every linked detail/grouping value or resolve derived-label privacy. See `qa/permission-test-report.md` for the remaining checks.

## Panel layout and folding

The panel is a **fixed shell with one scroll region inside it**, not a single
growing, scrolling block:

```
.sx-app-panel      flex column, overflow hidden, max-height: calc(100% - 20px)
├─ .sx-panel-tools   Collapse all / Expand all — outside the scroll area
└─ .sx-panel-scroll  flex: 1 1 auto; min-height: 0; overflow-y: auto   ← the only scroller
   └─ .sx-app-section × 3
```

Three failures followed from having one scrolling box, and each is now
structurally impossible:

- **Tools covered a header.** The row was `position: sticky` *inside* the
  scroller; expanding everything let it slide over "Advanced search". It now
  sits above the scroll region.
- **Sections overlapped.** A flex child without `min-height: 0` refuses to
  shrink, so the sections spilled out of a box that was already clamped. The
  scroll region declares it.
- **Folding wrapper re-anchored absolute children.** `.sx-collapse` was
  `position: relative`, which makes it the containing block for anything
  absolutely positioned inside it — the search results menu anchors to
  `.siraj-map-search` and would have moved. The wrapper is unpositioned now.

The scrollbar is painted (10px, `scrollbar-color` + WebKit pseudo-elements)
because overlay bars hide until hovered, with `scrollbar-gutter: stable` so rows
do not shift when it appears. The record caption that repeated "Showing all 4
types · 4 records" is gone — the same sentence is the section header's summary.

Record names are clamped to two lines with an ellipsis, the full text staying in
the row's `title`: three-line names turned four records into a list that already
overflowed a 30vh box.

### The Mapped-records list

The list is an **index of the pins**, not a data dump: after the pin count, the
question it has to answer is *which record is this, and how much can I trust the
pin?* It is drawn by `public/js/siraj-records-view.js` — ordering and grouping
are pure functions there, so they are tested against a DOM with no map, no
server and no browser (`tests/test_records_view.js`).

| Element | What it says |
| --- | --- |
| Group header (sticky) | DocType, its swatch colour, and the **true** total for that type — not just the visible page |
| Row, line 1 | The record label, clamped to two lines (`title` has the whole thing) |
| Row, line 2 | The record **name** in monospace — the identity you can search for elsewhere |
| Row chip, only when needed | `±250 m`-style precision chip, or `Inferred` when the location came from a related record |
| Toolbar | `Showing 40 of 1 284` and the sort choice |
| Footer | `Scroll the list to load more` + **Show more** |

Three things follow from that structure:

- **Chips appear only when the coordinate is not exact.** A row with an exact,
  directly entered coordinate carries no chip at all — a badge on every row says
  nothing. `exact` / `rooftop` / `precise` / `building` all count as exact.
- **Grouping is by legend order, then by name, numerically** (`PRC-2` before
  `PRC-10`). Sorting can be switched to *Name, A–Z* or *Nearest to map centre*
  in the toolbar; the choice is stored under
  `siraj-explorer.geography.record-sort` and re-applied on the next load. An
  unknown DocType sorts after the known ones instead of vanishing, and
  `order()` never mutates the caller's array.
- **The list keeps its own scroll position.** Loading the next page, or picking
  a pin, does not throw you back to the top; a filter change does start at the
  top, because the contents are different. Reaching the end of the list loads
  the next hundred rows automatically; **Show more** stays as the
  keyboard-accessible path, and both share `listLimit`.

Selection is shared both ways: clicking a row selects the pin, and selecting a
pin anywhere else marks the row (`aria-current="true"`, `.is-selected`) and
scrolls it into view **only when it is actually out of view**, so clicking a
visible row does not shift the list under the cursor.

An empty list says which kind of empty it is: *No records match the filters* —
with a **Clear filters** button, the only way out on a phone — or *No located
records in this dataset* when there is nothing to show at all.

Every scroll region inside the panel paints its scrollbar: `.sx-scroll` (used
by the record list) and the list/table containers under it share a 10px bar,
`scrollbar-gutter: stable`, and `overscroll-behavior: contain`. The record list
used to be `style="max-height:30vh; overflow:auto"` — it scrolled, but with an
overlay bar that only appears while hovering, so a truncated list had no
affordance at all. A region with nothing to scroll still shows no bar; that is
the correct signal, not a missing one.

Map counts (Records · Selected · Visible · Links, then the per-type chips) render
in a **dock under the canvas**, not inside the map. They used to be an absolutely
positioned, `z-index: 950` dock inside the map container, 450 levels above the
panel, which is why they covered its fold controls. Canvas and dock now share one
grid cell (`.sx-map-shell`), so the dock is its own row and cannot overlap the
panel; `.sx-stats-dock.is-docked` drops the absolute positioning entirely. The
coordinate map on record forms keeps the in-map dock, where there is no panel to
collide with.


The app panel over the map canvas holds three sections — **Advanced search**,
**Mapped records**, **Data** — and, inside them, the blocks that eat vertical
space: the query row, quick filters, region/type chips, the country cascade,
the active-filter line, type presets, visible-type chips, the record list and
the export button. All of them fold (`public/js/siraj-panel-collapse.js`).

- Every header is a real `<button>` with `aria-expanded` / `aria-controls`, so
  Enter and Space work for free; `ArrowLeft` / `ArrowRight` fold and unfold from
  the header.
- A folded block keeps its header and its one-line summary, so folding removes
  space, not context: a folded **Mapped records** still reads
  "Showing all 4 types · 4 records".
- State is stored per block in `localStorage` under
  `siraj.panel.siraj-explorer.geography.<id>` and restored on the next load.
  Storage failures (private mode, quota) degrade to in-memory state instead of
  throwing — `storage()` probes the store first, because Safari throws on write,
  not on read.
- **Collapse all** / **Expand all** in the panel's top-right reach nested
  blocks, not just the three sections.
- Blocks that only exist when they have something to say (the country cascade,
  the active-filter line) hide themselves while empty rather than showing an
  empty fold.

Adding a foldable block is one call, placed after the element exists:

```js
SirajPanelCollapse.group(hostEl, {
  scope: 'siraj-explorer.geography',
  id: 'records.list',            // stable id — it is the storage key
  label: __('Records'),
  elements: [recordList[0], listMore[0]],   // or selector: '.sms-row'
  open: true,
});
```

`install()` wraps the existing children into `.sx-collapse-body`; it never
rebuilds a section, so event handlers bound by the caller keep working. It is
idempotent — installing twice returns the same API instead of nesting headers.
`tests/test_panel_collapse.js` pins all of that, including the persistence
round-trip and the nested collapse-all.
