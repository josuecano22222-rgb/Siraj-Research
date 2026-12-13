# Migration discovery: `siraj_research` → Frappe v16.62.2

> **Historical snapshot — target Frappe v16.62.2.** The current target is
> Frappe v16.65.0 (`314dec450f578db4f4cd1987b152563648b32010`). The v16.65
> workspace/navigation deltas and the release implementing them are in
> [`V16_65_WORKSPACE_UPGRADE.md`](V16_65_WORKSPACE_UPGRADE.md). The findings
> below remain the evidence base for the server-side changes; nothing here
> certifies a v16.65 runtime.

**Discovery date:** 2026-12-03 (UTC)
**Branch:** `arena/528970d5-siraj-research`
**App baseline:** `siraj_research` 2.2.0, branched from `497eda3bae09cf27d3d2d9d04bb6b9076cb4b32d`
**Target:** Frappe Framework v16.62.2, source commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`
**Status:** Discovery and target-source inspection are complete. Repository-side remediations and local tests have followed; target-runtime and site-migration validation remain open.

> This inventory is based on the checked-out application and the exact Frappe tag. It is not an inventory of a live Bench or production site. The workspace contains no site, database, Redis service, installed-app registry, site configuration, patch log or verified backup. No v16 Bench install, application migration, destructive database operation or deployment has been performed.

## Executive summary

SIRAJ Research is a substantial Frappe app combining a bilingual research registry, data-group isolation, administrative geography, map/boundary workflows, offline map support, reports, dashboards and custom roles/workflows. Data integrity, role checks, geography links, workspace state and site customizations are core migration constraints.

The target source at `v16.62.2` was inspected for the app's high-risk API assumptions. Repository changes now explicitly return allow/deny results from the controller permission hook, use Frappe's Query Builder aggregate helper, avoid creating unknown Countries, constrain all whitelisted routes to explicit HTTP methods, make location-resolution GET read-only, replace hierarchy duplicate-retry commits with savepoints, and separate guarded Research Event metadata cleanup from its later MariaDB-only table drop. CI/docs target Python 3.14 and Node 24, with integration CI pinned to Frappe v16.62.2 and an asserted source SHA.

Local checks run on Python 3.11/Node 22, not the target runtime. The complete root pure-Python suite now passes locally with no exclusions (651 tests, 308 subtests), including four formerly failing modules repaired to current app/data behavior. No production migration or compatibility certification is claimed. Remaining high-risk work is the exact pinned Bench run, target-database behavior, and an authorized clone rehearsal using the actual patch log/customizations.

## Repository and application inventory

### Repository shape and app architecture

- At the discovery baseline the Git checkout contained **833 tracked files**; this count predates the migration reports/tests added in this work.
- The Frappe app lives under `siraj_research/`. The repository also has root-level pure-Python tests, JavaScript tests, documentation, and GitHub Actions workflows.
- App version metadata is **2.2.0**.
- The app ships **77 DocTypes**, including **14 child-table DocTypes** and **2 tree DocTypes**; the inventory found **56 DocType-local Python test files** and **50 DocType JavaScript files**.
- UI/report artifacts include **3 reports**, the `siraj-explorer` and `siraj-diagnostics` pages, a `Siraj Research` workspace, number cards/dashboard charts, and the `SIRAJ Research Dossier` classic server print format.
- Principal domains: People, institutions, military units, places, events, sources, relationships, family/leadership data, data groups, administrative hierarchy, boundaries/gazetteer imports, maps, offline setup, reports, audit and diagnostics.

### Runtime dependency graph

```text
Frappe Bench + Frappe Framework
  └── siraj_research app
      ├── hooks, DocTypes/controllers, document events and permission hooks
      ├── whitelisted APIs, reports, pages, workspace and setup patches
      ├── Desk JavaScript/assets and offline map workflows
      └── optional geospatial/provider integrations
```

- The repository has no `setup.py` install entry point. `pyproject.toml` is the app metadata/build configuration; Frappe itself is installed and managed by Bench.
- The application declares no hard Python runtime dependencies in `pyproject.toml`; the geospatial stack (`shapely`, `pyproj`, `pyogrio`) is documented as optional. CI installs `pytest`, `cryptography` and `shapely` for its pure-Python gate.
- `package.json` contains JavaScript test dependencies (`jquery`, `jsdom`); the Node engine is now declared as `>=24`. The app's frontend assets are loaded through Frappe's asset/build system.
- The actual installed Frappe, ERPNext, HRMS, theme or other companion-app versions are **unknown** because no Bench is present. The integration workflow provisions Frappe v16.62.2, but it has not executed here. Do not infer installed-app compatibility from the repository alone.

### Framework surfaces inventoried

- **DocTypes/controllers:** JSON metadata, child tables, tree controllers, lifecycle methods, role/DocPerm configuration, naming and geography metadata.
- **Hooks:** document events, `has_permission`, `permission_query_conditions`, fixtures, app/workspace integration and migration hooks.
- **APIs:** AST audit and registry identify **52** whitelisted callables. Current explicit method contracts are 26 GET+POST, 13 GET-only and 13 POST-only.
- **Background/setup work:** offline bootstrap, boundary imports, Natural Earth provisioning, scheduled/setup hooks and queue operations.
- **Frontend:** Desk form/list scripts, map/cascade/geolocation modules, custom pages, workspace, offline viewer and bundled assets.
- **Business outputs:** Script/Query reports, dashboard charts/number cards, bilingual workspace and classic print format.
- **Patches:** `siraj_research/patches.txt` currently lists **4 pre-model-sync** and **3 post-model-sync** patches. Their source-side behavior is detailed below; actual site patch history is unknown.
- **External providers identified in app configuration/code:** OSM, ArcGIS/Esri, Stadia, USGS/NASA tile sources; Nominatim, ArcGIS, Photon and Google geocoding/reverse-geocoding paths. Provider credentials, rate limits, production endpoints and uptime are not available in this workspace.

## Runtime and environment evidence

| Item | Available here / configured target | Consequence |
|---|---|---|
| Local Python | 3.11.2; a temporary venv contains pytest, cryptography, shapely and Ruff 0.17.6 | Root pure-Python tests can run as local tests only. It is below Frappe v16.62.2's declared `>=3.14,<3.15`. |
| Local Node/npm | Node 22.22.3, npm 10.9.8 | JavaScript suites can be exercised locally, but this is below target Node `>=24`. |
| Target Frappe | v16.62.2, source SHA `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2` | Exact source was cloned under `/tmp/frappe-v16.62.2` and inspected; no Bench/site installation occurred. |
| Target integration workflow | Python 3.14, Node 24, MariaDB 10.11, Redis services, Frappe tag plus SHA assertion | Configuration exists in `.github/workflows/server.yml`; no Actions run result is available in this workspace. |
| Bench/site and companion apps | Not installed / unknown | Cannot run Frappe-backed tests, build assets through Bench, inspect real installed apps or execute migrations. |
| Database/Redis/browser | No site DB or Redis service, no Docker/Podman/browser runtime available to the local test session | No staging clone, database migration, browser smoke test, backup or restore can be performed here. |
| App database scope | `v2_2.drop_research_event_table` explicitly supports MariaDB only; integration CI uses MariaDB 10.11 | PostgreSQL or other database support is not claimed without separate target validation. |

## High-risk compatibility findings and changes

### 1. Permission-hook behavior

Frappe v16.62.2 `frappe.permissions.has_controller_permissions` treats controller permission hooks as deny-only: falsey results deny before role permission evaluation; successful controller checks allow normal role/User Permission processing to continue. `siraj_research/permissions.py::has_permission` now returns explicit booleans for those paths. Scope denials remain in place, and new member records are stamped with the user's Data Group before the normal role checks.

**Evidence/status:** target source was inspected; pure permission tests pass locally. The Frappe-backed integration assertions in `siraj_research/tests/test_api_data_group_isolation.py` have not run on v16. Test Administrator, SIRAJ Official, same-group, cross-group, unassigned, create/read/write and list-query behavior on a target site. A truthy controller result does not itself prove the user has a role permission.

### 2. Query Builder aggregate

`siraj_research/utils/military.py::subtree_personnel` previously passed a raw SQL function expression in `frappe.get_all(fields=...)`. It now uses `frappe.qb.sum(doctype, "direct_personnel", filters=...)`, matching the helper implemented by the pinned target source and retaining integer/empty-result behavior.

**Evidence/status:** local stub tests pass and target source/API shape was inspected. No query has executed against a live target DB; validate the resulting type and empty/zero/multiple-row behavior there.

### 3. Country resolution

Target Country validation requires a recognized ISO alpha-2 code. All **249** shipped Country fixture codes passed a static check with the target-pinned `pycountry==24.6.1`. `_resolve_country` now maps bundled English/Arabic labels and alpha-3 aliases to canonical alpha-2 values, checks existing records first, only creates a Country with a canonical reference name and permission, and refuses unknown values such as `ZZ`.

**Evidence/status:** pure tests pass locally; live Country insertion, aliases against existing site data and concurrency remain untested.

### 4. Whitelist HTTP methods and location API

All 52 discovered whitelisted endpoints carry explicit methods. The endpoint registry and method policy are checked in pure tests and the Frappe integration suite. Mutating routes are POST-only; selected cached/read routes remain GET-only; intentional read APIs retain GET+POST. `resolve_location_chain` is GET+POST, but a GET request always forces `create_missing=False`. Existing callers that need permitted creation must use POST.

**Evidence/status:** static AST/policy tests pass. The target Frappe request router, CSRF/auth behavior and external callers have not been exercised.

### 5. Transaction-safe hierarchy retry

`geo_hierarchy.upsert_level` previously committed an entire transaction if a concurrent duplicate insert was invisible to the current snapshot. It now uses a savepoint, rolls back only the failed insert, releases the savepoint and uses `get_value(..., for_update=True)` to find a concurrently committed row. Country creation uses a similar scoped failure recovery. No production duplicate-insert race was reproduced.

### 6. Patch ordering and destructive operation boundary

Current patch sequence:

- **Pre-model-sync (4):** `v1_1.add_pcode_and_admin_boundary_fields`, `v1_0.fix_doctype_cleanup`, `v1_0.remove_duplicate_custom_fields`, `v2_0.backfill_family_derived`.
- **Post-model-sync (3):** `v1_2.add_admin_geography_indexes`, `v2_1.delete_research_event`, `v2_2.drop_research_event_table`.

`v1_1` is limited to Custom Field creation. `v1_2` calls `frappe.db.add_index` after schema sync. Frappe v16.62.2's MariaDB helper commits before creating a missing index. Source review considers that acceptable for this isolated patch because the patch runner commits before entry and the patch performs only read checks and idempotent index DDL before its success commit. The unit fake now models the helper commit and repeat behavior, but a target DB run is still needed. `v1_0.fix_doctype_cleanup` and `v2_0.backfill_family_derived` no longer manually commit. Research Event cleanup is split: v2_1 guards parent and Evidence child rows before removing metadata; v2_2 repeats the guards and performs a MariaDB-only plain table drop in the following patch transaction. Neither patch deletes data or resets Frappe's transaction-write counter.

**Evidence/status:** unit tests and Frappe patch-runner source were inspected; no patch has run here. Existing sites may have different `Patch Log` state, data or customizations. Review all four pre-sync and all three post-sync patches against the actual site before migration. Require explicit authorization and a fresh verified database-plus-files backup for a disposable clone rehearsal.

### 7. CI and install guidance

The project metadata and active workflows now target Python 3.14, Node 24 and Frappe v16.62.2; the integration workflow asserts the exact source SHA. README/install guidance states that this configuration does not establish production certification. Current local Python/Node versions do not satisfy those target baselines, and the workflows have not run on the target versions.

## Local test status

- Focused Python regression command: **53 passed, 2 subtests passed** under Python 3.11.2.
- Location layout, translation and workspace tests: **14 passed**.
- Complete root pure-Python suite (all modules, no exclusions): **651 passed, 308 subtests passed** on Python 3.11.2. Four formerly failing modules were repaired against the current fixture, hierarchy and visualization behavior and are now included in `.github/workflows/ci.yml`.
- JavaScript CI subset and `npm run test:js`: passed on Node 22.22.3, below target Node 24.
- Ruff changed-file checks, isolated F821, Python syntax, app JSON and workflow YAML parsing passed locally.
- Frappe-backed tests, Bench build, v16 runtime install, migration, browser suite and site data comparison: **not run**.

## Missing production/site information

Before any staging or production migration, the operator must establish from the actual site:

- Bench/Frappe/app/companion-app versions and exact commits; Python/Node/DB/Redis versions.
- Database engine, storage layout, worker/scheduler configuration, relevant site settings and external service configuration (record key presence only; never copy secret values into reports).
- The site's `Patch Log`, including whether every registered patch has run and whether any earlier patch implementation differs from this checkout.
- Core and child-record counts/checksums, Country and geography mappings, boundary/gazetteer data, attachment/file inventory, key workflows, roles/Data Groups and access samples.
- Site-specific Custom Fields, Property Setters, DocPerms, roles, workflows, workspace/cards/charts, client scripts, print formats, autoname overrides and integrations.
- A complete database plus public/private files backup, independently retained and restored successfully to an isolated environment.

## Recommended migration sequence

1. Run the configured Frappe v16 integration workflow on Python 3.14/Node 24 and the pinned Frappe SHA; archive full logs.
2. Run the complete root pure-Python suite with no exclusions under Python 3.14. It currently passes locally on Python 3.11.2, including the four formerly failing modules.
3. Provision an isolated Bench with the actual companion-app refs and target DB engine. Install and build the app; run every app/DocType-local test.
4. With explicit authorization and a verified restore point, clone the relevant site, inspect its patch log and customizations, and rehearse the ordered migration. Compare records, child rows, metadata, files and integrations before/after.
5. Complete role/security, API method, workspace/navigation, report/print, external-provider, performance and restore/rollback smoke checks.
6. Do not authorize production until all applicable acceptance gates pass and the owner explicitly approves the cutover.

## Discovery conclusion

The repository-side work addresses high-confidence Frappe v16 compatibility issues without replacing business functionality or editing standard Frappe source. The code is **not certified** on v16 because no target-runtime test or migration has occurred. Database patches, site-specific customizations and production data remain protected by an explicit hold until a verified, authorized clone rehearsal is complete.
