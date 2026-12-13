# Advanced review: Frappe v16.65.0 desk, workspaces and navigation

**Source basis:** read-only inspection of the Frappe `version-16` source at the v16.65.0 tag / commit `314dec450f578db4f4cd1987b152563648b32010`, including `frappe/desk/desktop.py`, `frappe/boot.py`, workspace/dock/sidebar doctypes and clients, widget implementations, Number Card, Dashboard Chart, and onboarding controllers. Project mapping uses this repository's Siraj Research doctypes and current 2.11.0 desk assets.

**Evidence boundary:** this is a source/API capability review, not a runtime certification. No target v16.65.0 Bench/browser session or real site was available. The project's available tests validate its JSON/file contracts, not the running Frappe desk. The repository's deployment gates still prohibit treating migration of an existing-data site as authorized or safe.

## Executive assessment

The 2.11.0 desk surface already uses the strongest v16 primitives coherently: a standard app `Dock` entry selects the app `Sidebar`; the standard `Workspace` is composed from explicit content blocks and child tables; number cards/charts/custom HTML blocks are separately importable app records; quick lists and onboarding expose operational queues and guided setup; and site/user navigation customization lives in layered Frappe records rather than modifying app files.

The next gains should be **operational and permission-aware**, not simply more dashboard widgets: role-specific workspaces, disciplined visibility/ordering customization, actionable lists for real workflow bottlenecks, server-authoritative report/chart metrics, and measured/translated onboarding. Keep app-owned content standard and version-controlled. Avoid freezing a layout in a site's `Custom Workspace` snapshot unless that site intentionally accepts divergence from future app layout releases.

## 1. How the desk assembles and routes the surface

### Boot and visibility

`frappe/boot.py::get_app_data` supplies each app's dock entries; inaccessible apps receive an empty dock list. `bootinfo.dock = resolve_dock()` resolves the final rail. Inaccessible apps are therefore not made visible merely by a row in a workspace. Module sidebars are separately built from navigable module content, so removing a dock entry removes rail discovery, not necessarily direct route reachability. Apply DocType/page/report permissions and route-level authorization as the security boundary; a hidden icon is not access control.

`frappe/desk/desktop.py::get_workspaces` is request-cached. It overlays site `Custom Workspace` appearance, visibility, role deltas, sequence and icon/indicator properties before presenting pages. `get_desktop_page` checks workspace permission and returns the block/widget payload. Navigable module sidebars are independent. A permission-aware workspace is therefore a discovery and organization surface; every underlying endpoint still needs correct permission checks.

**Project implication:** use workspace cards/shortcuts and sidebar sections for discoverability, but validate access against Siraj Research's DocType permissions, SIRAJ roles, Data Group restrictions and whitelisted methods. Test both visible and direct-route/API access for SIRAJ Viewer, Researcher, Reviewer, Administrator, System Manager and unauthorized users.

### Dock: choose the app shell

Frappe v16's Dock supports exactly `Sidebar`, `Workspace`, and `URL` destinations. Resolution composes app-standard, site, and user layers; named hidden entries can be restored by a later layer, but an unmentioned app entry is absent from that arrangement. Duplicate entries are first-wins. Companion apps mount through `mount_on`: the host must be installed and ship a dock, while the companion must ship rows; the host cannot veto a companion and the site layer can hide it. App rows are appended in installation order.

The project ships the standard app-rooted `Dock` for `siraj_research`, pointing to its `Sidebar` with `geo-pin-soft` and title `SIRAJ Research`. The standard record should remain small and stable. Use site/user arrangement for local ordering/hiding; do not add a second competing dock entry to solve module organization. Consider a companion mount only if a future approved SIRAJ companion app has a distinct, coherent desk destination.

### Workspaces: page models, access and customization

The standard workspace is a public `Workspace` module page. v16 workspace types include `Workspace`, `Link`, and `URL`. The create flow expects a module; a Link page also needs `link_type` DocType/Page/Report and a URL page an external link. In the reviewed implementation, non-Workspace page payloads are not rendered as full block workspaces by the desk view, so treat Link/URL pages as thin navigation stubs, not a substitute for a full custom workspace. `parent_page` is a grouping label, not a nested-page renderer.

Access distinguishes private `for_user` workspaces from shared pages; shared pages can carry role restrictions. A Workspace Manager can manage broader visibility and editing. Use private pages for a user's personal workbench, or public pages with roles for genuinely role-specific discovery; never rely on the page being hidden to protect records.

`Custom Workspace` is only for a standard app-shipped Workspace. Its properties have different semantics:

- Visibility (`Inherit`/`Visible`/`Hidden`), role additions/removals, icon, indicator color and sequence are overlays/deltas. Effective roles continue to incorporate base roles.
- `content` is a **snapshot**, not a patch/delta. A layout customization freezes the current page content and later app block changes will not flow through until customization is reset. Appearance-only customization leaves the base content live.
- The page's base child records remain the source of linked cards/widgets. Added widget rows in customization are separately represented/pruned.
- Standard workspace files are app-owned and protected from ordinary site edits; site-created pages cannot be converted into `Custom Workspace` deltas.

**Recommendation:** keep the Siraj Research app layout in JSON. For production site-specific appearance/role adjustments, document the owner and change, prefer overlay fields, and avoid saving layout edits unless a frozen snapshot is intentional. After an app release changes workspace structure, inspect and reset stale customizations deliberately on an authorized test clone; do not expect `bench migrate` to repair a site snapshot.

### Sidebar: derived content and layered arrangements

A `Sidebar` record controls app navigation and can declare `editor_roles`, `allowed_item_types`, and authored items. Frappe supports item types Dashboard, DocType, Page, Report, Section, Spacer, URL, View, and Workspace; visibility is determined by permission rules such as readable DocType, permitted Page and always-visible. Custom item types can supply their own visibility logic. Item identity is based on `item_key`, and duplicates resolve first-wins. Derived entries are not rearrangeable; empty sections are dropped. Report entries need injected report metadata (`report_type`, `ref_doctype`) or can render without a functioning destination.

Layered `Custom Sidebar` arrangements support app/site/user intent, with item overrides/anchors, ordering, added items and resets. The project sidebar currently has 45 entries (37 links, 8 section breaks), permits Workspace/Page/DocType/Report/Dashboard/URL/Section/Spacer for added items, and names SIRAJ Administrator + System Manager as editors. Site/user arrangements are a better place for personal navigation than editing standard sidebar JSON.

**Caveats:** do not ship `View` items as normal links: the v16 route helper returns the path without navigation for non-Link types. `only_for` on workspace links uses `System Settings.country` specifically, not the site default-country helper used elsewhere; mismatched settings can silently hide entries. Validate report metadata and all destination routes in a real target desk. Use item `filters` only after confirming how identity and route options behave in the targeted UI.

## 2. Workspace composition and widgets

### Content block system and responsive layout

The current block registry includes `header`, `paragraph`, `card`, `chart`, `shortcut`, `spacer`, `onboarding`, `quick_list`, `number_card`, and `custom_block`. The workspace content JSON names child records by labels; labels must be unique within their widget table because the save/cleanup path uses labels to reconnect content blocks with child rows. The app's contract suite guards the matching rows and 12-column layout. Default column widths are generally 12, with cards and number cards commonly 4; tune columns and `header_size` for useful hierarchy rather than cramming more at-a-glance numbers into a row.

Header/paragraph content is raw HTML/text and does not automatically pass through translation lookup. Keep it explicitly bilingual and keep every new navigation/widget label covered in `siraj_research/translations/ar.csv`. Continue running the translation audit; it currently reports no missing labels.

The current workspace contains 62 blocks, 94 card links, 12 shortcuts, 12 number cards, 8 charts, 4 quick lists and one custom field-guide block. Its organization covers registry, geography, spatial data, military/operations, reference data, governance, configuration and insights. Use section/card descriptions to communicate the difference between authoritative records, imported/source data and analytical views.

### Shortcuts and card links

Shortcuts can open DocType lists and other supported destination types with view, stats filters, formatting, colors, and supported specialized views such as Tree, Calendar, Kanban or Image. A DocType shortcut's stats filter should align with the destination filter so the displayed count and list agree. Advanced views require a compatible target DocType/view implementation and browser validation; do not assume every DocType supports every view.

Card links can include descriptions, icons, dependencies, country conditions, onboarding/report metadata, and link counts. Split card groups with Card Break rows. Dependencies can express prerequisites; use them to guide workflows such as establishing geography before spatial assignments, but test incomplete states and ensure they do not block legitimate expert paths. Because the country condition is based on System Settings country, prefer explicit supported conditions over an implicit assumption about site country.

### Quick Lists

A Quick List shows a small recent-record sample (four rows in the v16 widget) and a View List route, with its serialized filter expression. Users with create permission can get an Add New quick-entry action; the filter dialog allows updating filters locally. Existing project queues are useful operational signals:

- Person: `workflow_state = In Review`;
- Source: `source_reliability` not set;
- Siraj Event: `place` not set;
- Boundary Dataset: `import_status` in Pending/Queued/Running.

Recommended next step: add queues only for owned, actionable backlogs (e.g. unreviewed source evidence or failed imports) and make each filter match the intended role's actual action. Validate the filter field/DocType and role permissions. These widget-level filters are not a replacement for server-side permission conditions.

### Number Cards

Number Cards support Document Type, Report and Custom modes. The document-type path is appropriate for straightforward counts/aggregates; Report cards can derive a value from a report field/function; Custom cards call a configured method. The framework also supports static/dynamic filters, percentage comparisons over a configured time interval, display formatting/full-number behavior, and background/color presentation. Visibility/permission checks apply to the target DocType/report/custom card path, and cards may be role-restricted.

The current app contributes operational cards including Persons in Review and Sources to Assess. A measured next wave could expose Boundary Datasets pending/failed, Places without coordinates, Sources without reliability assessment, Events needing place linkage, and hierarchy records needing review. Before adding each one, define the metric's exact population, user role, data-group boundary, and whether a permission-filtered count is intended. Avoid reporting cross-group totals to users who cannot see the underlying rows. Prefer a reviewed report/custom method for business logic that cannot be expressed transparently in the standard aggregate.

**Security warning:** v16 dynamic filter expressions are evaluated in client JavaScript (`eval` in dashboard utilities). Treat dynamic filter configuration as trusted administrator-authored code, not user-supplied input. Do not embed secrets or authorization decisions in client-side filters.

### Dashboard Charts

Charts support document-type, report and custom sources; grouping/aggregation, time series, filters, chart configuration, role restrictions, percentage/stat interval behavior, and heatmap-oriented options. For custom charts, the configured method supplies the result; report charts derive a dataset from report output. `get_chart_config` and chart result paths govern data computation. App-owned records include namespaced report/chart configuration and should be tested against target data volumes and permissions.

The current eight charts cover geographic distribution, event types, relationships, import statuses and reliability/status distributions. Keep each chart's interpretation, empty state, time range and underlying population explicit. Use charts to answer a defined research question, not as decorative totals. Verify report permissions and aggregation leakage by role; ensure no custom chart method bypasses `frappe.has_permission` or Data Group policy. A chart's `roles` restrict discovery/display but is not a replacement for query-level access controls.

### Custom HTML Blocks

Frappe Custom HTML Blocks support HTML, CSS and JavaScript, optional privacy and role rows. The desk renders content in an open shadow root and strips script/style tags from the HTML fragment before attaching separately stored CSS/JS. The project field guide is a bilingual static block with role restrictions; this is a suitable bounded use.

Keep executable scripts minimal and app-reviewed. Shadow DOM scopes styles but does not make the content a security sandbox: scripts execute in the page's browser context and may call desk APIs. Never place untrusted user content or secrets in block code; do not treat `private`/roles as isolation from server permissions. Prefer static guidance, links, and accessible markup. Test Arabic directionality, keyboard access, mobile layout and stale cached block records.

## 3. Onboarding and setup guidance

Module Onboarding has role-aware visibility and completion, required/optional steps, progress reset, and a set of step actions: Create Entry, Update Settings, Show Form Tour, View Report, Go to Page, View Docs, and Complete Onboarding. The project has 14 steps, five optional; roles include System Manager and the SIRAJ roles. Core steps guide workspace use, settings, initial geography and research records; optional items cover advanced spatial/operational capabilities.

Advanced recommendations:

1. Make required steps represent actual minimum viable setup, not every feature. Keep specialist imports, map search and quality review optional where appropriate.
2. Make each action idempotent or clearly repeatable. `Update Settings` and import steps should explain prerequisites, expected side effects, and where to verify results.
3. Assign role visibility narrowly: a Reviewer should see review guidance; an Administrator should see configuration/import actions; viewers should receive orientation without actions they cannot perform.
4. Test completion for each role and both optional/incomplete states; verify that progress reset does not modify domain records.
5. Keep instructional text bilingual and link to maintained docs. Completion signals should not imply data quality or migration validation that the step does not actually perform.

## 4. Project-specific implementation priorities

### P0 — validate before release

- Exercise the dock → sidebar → workspace route on exact v16.65.0 with a fresh disposable site, then run the authorized app-update path on a disposable clone if applicable.
- Verify every Siraj role's page visibility, widget output, direct route, API access and data-group filtering. Include unauthorized and cross-group attempts.
- Compare card/chart totals to independently permission-filtered DocType/report results; test empty states and large lists.
- Check all labels, card descriptions, chart empty messages and workspace prose in Arabic; run `translation_audit.coverage_gaps()` and inspect rendered RTL, not only CSV presence.
- Validate real browser interactions: card links, Quick List filter dialog, Quick Entry, charts, onboarding actions, custom block, route navigation and mobile/responsive columns.

### P1 — high-value extension

- Add small, role-scoped action queues for research review and import exception handling, with explicit ownership and status filters.
- Add a role-specific Workspace (shared page with roles) only where it materially reduces noise; retain the primary workspace as the universal research entry point.
- Use `indicator_color`, icons and sequence as a consistent information hierarchy; do not encode sensitive status solely by color.
- Use number-card percentage/time interval only when the underlying dates and comparison window are meaningful for the domain.
- Define a documented Workspace Manager process for site/user sidebar and dock arrangements, reset-to-standard, and custom workspace snapshots.

### P2 — conditional / avoid until requirement exists

- Private or group workspaces and `parent_page` grouping: useful for personal analysis or large navigation trees, but not needed merely to mirror departments; validate visibility and lifecycle first.
- URL/Link workspaces: thin navigation stubs in the examined desk renderer; prefer a sidebar URL item or card link unless a target UI test demonstrates the needed behavior.
- Companion dock mounts: use only when a companion app has independently maintained content and an intentional host relationship.
- Custom sidebar item types, item anchors/overrides, nested collapsible groups, `hide_custom`, `not_a_desk_shell`, reset actions and user/site dock arrangement: powerful site-curation features; establish ownership and reset/upgrade behavior before adopting them as app requirements.
- Custom Number Card methods, report-driven cards/charts, dynamic filters, heatmaps, Kanban/Image views: adopt only after method/query authorization, data-volume and permission tests. Keep business logic server-side.

## 5. Import, customization and upgrade semantics

The project files use Frappe's module import walk for workspace/sidebar/onboarding and an app-rooted walk for Dock. Number Card, Dashboard Chart and Custom HTML Block are explicitly added to `importable_doctypes`; otherwise the app JSON would not be imported. The field guide is named and matched by label. Widget identity and layout reconstruction depend on unique labels.

v16 compares DB `modified` times with file metadata and ordinarily skips an import when the DB row is newer; force import changes that behavior. A plain migration therefore does not guarantee an app-owned record is overwritten or repairs a damaged standard record. The prior workspace sanitizer issue documented in `V16_65_WORKSPACE_UPGRADE.md` also means a damaged standard row may need an explicit force-import repair path. Treat force import as a controlled, reviewed operation on a disposable test site first; it can replace app-owned content and must not be proposed as a blind production fix.

Site customizations have separate semantics from app files: standard Sidebar changes can live in `Custom Sidebar` layers; standard Workspace changes can live in `Custom Workspace`; dock arrangement layers are per app and have site/user intent. A code update and a reset are not equivalent. Inventory customizations and decide whether to preserve, reset, or intentionally freeze each before any target-site migration.

## 6. Validation and evidence plan

### Repository contract checks

The current local results recorded for this branch are `pytest tests -q`: 1,122 passed / 414 subtests; `npm run test:js`: 66 passed across 21 files; changed-file Ruff checks and `git diff --check` passed. These ran on Python 3.11.2 / Node 22.23, not the declared Python 3.14 / Node 24 target. They are not Frappe-backed desk runtime tests.

### Target Bench acceptance

On an isolated, correctly provisioned v16.65.0 Bench:

1. Install the app on a fresh disposable site and build assets; capture full output.
2. Check the dock, app sidebar, workspace, widget imports, onboarding and translations in browser.
3. Use representative SIRAJ roles and multiple data groups to test record-level and aggregate leakage, direct routes, reports, API endpoints and exports.
4. Exercise changed workspace/sidebar/dock customizations and resets on a disposable clone; capture before/after JSON and record state.
5. If testing an existing-data clone, separately authorize it, restore a matching DB+files backup, inventory patch log/customizations, review hooks/patches, and compare all changes. This review itself does not grant that authorization.
6. Record target versions, SHA, browser, DB engine, commands, logs, failures and operator sign-off. Do not claim certification until this evidence exists.

## Comparative ecosystem patterns

A companion review compares the app's desk architecture with the inspected ERPNext and HRMS `version-16` source snapshots, including their modular dock/workspace patterns, onboarding placement, and domain-scoped metrics. See [`frappe-v16.65-ecosystem-patterns.md`](frappe-v16.65-ecosystem-patterns.md) for the evidence boundary, inspected commit hashes, Siraj-specific recommendations, and cross-app integration cautions. Those app branch heads are not claimed to be tested release pins paired with Frappe v16.65.0.

## Source map (v16.65.0)

The review examined the tagged source under `/tmp/frappe-src`, particularly:

- `frappe/boot.py` and `frappe/desk/desktop.py` — boot payload, dock resolution, workspace listing/page payload, customization overlays;
- `frappe/desk/doctype/workspace/workspace.py`, `custom_workspace/custom_workspace.py`, `frappe/public/js/frappe/views/workspace/workspace.js` — workspace validation, snapshots, editing and page creation;
- `frappe/desk/doctype/dock/dock.py`, `frappe/public/js/frappe/ui/sidebar/dock_manager.js` — dock layers and app mounting;
- `frappe/desk/doctype/sidebar/sidebar.py`, `custom_sidebar/custom_sidebar.py`, `frappe/public/js/frappe/ui/sidebar/sidebar_manager.js` — item generation, permissions, layer editor;
- `frappe/public/js/frappe/views/workspace/blocks/`, `frappe/public/js/frappe/widgets/` — block registry and widgets;
- `frappe/desk/doctype/number_card/number_card.py`, `dashboard_chart/dashboard_chart.py`, `custom_html_block/custom_html_block.py` — data and permission paths;
- `frappe/desk/doctype/module_onboarding/` and `onboarding_step/` — progress and action semantics.

The ephemeral source checkout is not part of the project repository. The exact target tag/SHA is recorded above so the source review can be reproduced.
