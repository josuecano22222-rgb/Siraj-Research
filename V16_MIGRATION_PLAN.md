# Frappe v16.62.2 migration plan

> **Historical snapshot — target Frappe v16.62.2.** The current target is
> Frappe v16.65.0 (`314dec450f578db4f4cd1987b152563648b32010`). The v16.65
> workspace/navigation deltas and the release implementing them are in
> [`V16_65_WORKSPACE_UPGRADE.md`](V16_65_WORKSPACE_UPGRADE.md). The 16.62.2
> findings below remain the evidence base for the controller, query, patch and
> permission changes; nothing here certifies a v16.65 runtime.

**Status:** Repository-side remediation implemented and partially tested; target-runtime and site-migration validation are pending.
**Target:** Frappe Framework v16.62.2, source commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`.
**Branch:** `arena/528970d5-siraj-research`.
**Non-negotiable rule:** Preserve app behavior, user data, permissions, site customizations and integrations. Do not run a database migration, destructive operation or production deployment without explicit authorization and a fresh, verified, restorable database-plus-files backup.

## Current release verdict

**Not release-ready and not certified on Frappe v16.** Source-level fixes and local tests exist, but they ran under Python 3.11/Node 22 rather than the target runtime. The configured v16 CI workflow has not run in this workspace. No Bench, site, database, backup, staging clone or production environment is available here.

Use `V16_TEST_REPORT.md` for exact commands/results and remaining validation blockers. A successful CI job or `bench migrate` alone does not establish production compatibility.

## Release gates

All gates must be satisfied before production approval:

1. **Target code/runtime:** Green Python 3.14, Node 24, Ruff, pure-Python and JavaScript workflows; exact Frappe v16.62.2 SHA assertion; Bench install, app install and asset build.
2. **App functionality/security:** All relevant app and DocType tests pass on target Bench; role and Data Group boundaries, endpoint methods, GET read-only behavior, query aggregates and Country handling pass.
3. **Test debt:** The complete root pure-Python suite (including the four formerly failing modules) passes on the target runtime without exclusions. The local Python 3.11 suite is green; target-runtime confirmation remains pending.
4. **Database/patch safety:** Exact target DB engine validated; all seven registered patches and migration hooks reviewed against the site's actual `Patch Log`, records, children, customizations and files.
5. **Clone rehearsal:** A disposable clone restored from a verified database-plus-files backup is migrated only after explicit authorization; before/after records and metadata are compared and accepted.
6. **Functional acceptance:** Security, data integrity, navigation, reports, print format, integrations, background jobs and representative performance checks pass on target.
7. **Production authorization:** Release owner explicitly accepts target and clone evidence, change window, backup/restore, deployment refs, monitoring and rollback responsibilities.

## Completed repository-side work (not v16 runtime certification)

### 1. Runtime, dependencies, CI and documentation

- `pyproject.toml`: Python `>=3.14,<3.15`, Ruff target `py314`, Frappe v16.62.2 reference.
- `package.json`: Node engine `>=24`.
- `.github/workflows/ci.yml`, `linter.yml`: Python 3.14; CI Node 24; Ruff 0.17.6. The pure-Python gate runs all root tests without exclusions. Four formerly failing modules were repaired against current fixture and app behavior and now pass locally; see `V16_TEST_REPORT.md`.
- `.github/workflows/server.yml`: Frappe v16.62.2, Python 3.14, Node 24, MariaDB 10.11, exact SHA check, and `test_location_cascade_api`. The job is configured but not executed here.
- `README.md` and `docs/installation.md`: target setup guidance, without implying migration or production certification.

### 2. Permission, API and query changes

- `siraj_research/permissions.py`: explicit `True` for allowed scope cases, retained explicit denials and create-time Data Group stamping. Frappe's native roles/User Permissions still determine grants.
- `siraj_research/utils/military.py`: `frappe.qb.sum` replaces the raw SQL aggregate string.
- Whitelisted methods: 52 endpoints have explicit allowlists (26 GET+POST, 13 GET-only, 13 POST-only); state-changing routes are POST-only where reviewed. Coverage is checked by `tests/test_whitelist_coverage.py` and the app integration registry.
- `siraj_research/api/location_cascade.py`: `resolve_location_chain` accepts GET and POST; GET forces `create_missing=False`, while POST may create permitted hierarchy rows.

### 3. Geography and transactions

- `siraj_research/geo_hierarchy.py`: known Country aliases, including alpha-3, map to canonical alpha-2 codes; only a known canonical label is eligible for insertion; unknown values such as `ZZ` fail closed.
- Country and hierarchy duplicate insertion recovery uses savepoints and scoped rollback instead of a transaction-wide commit from the caller's validation path.
- `tests/test_geo_hierarchy.py`, `tests/test_geo_upsert_mandatory.py`, `tests/test_military_unit_save.py` and `tests/test_permissions_v16.py` add local regression coverage. No live target DB or concurrency test has run.

### 4. Patch sequence

`siraj_research/patches.txt` lists four pre-model-sync and three post-model-sync patches:

- `v1_1.add_pcode_and_admin_boundary_fields` creates geography Custom Fields; index creation was removed from this pre-sync patch.
- `v1_2.add_admin_geography_indexes` uses `frappe.db.add_index` after schema sync. Frappe v16.62.2's MariaDB helper commits before creating a missing index. Source review considers this acceptable for the isolated patch: the patch runner commits before entry and the patch performs only read checks/idempotent index DDL before success. The fake now models helper commits and re-run idempotence, but the target DB behavior still needs a disposable Bench check.
- `v1_0.fix_doctype_cleanup` and `v2_0.backfill_family_derived` no longer manually commit.
- `v2_1.delete_research_event` guards legacy Research Event and Evidence child rows before metadata cleanup.
- `v2_2.drop_research_event_table` repeats those guards and performs MariaDB-only `DROP TABLE IF EXISTS` in a separate patch.

Unit checks exist in `tests/test_delete_research_event_patch.py` and `tests/test_admin_geography_index_patch.py`. No patch was executed on any site. The real site's patch log and data must be examined before any migration; the table drop requires explicit authorization and verified backup even though the guard is present.

### 5. Test/data/UI coverage maintenance

- `tests/test_whitelist_coverage.py` repairs method-policy parsing and validates exact endpoint coverage.
- `tests/test_location_layout.py` now checks effective Frappe `field_order`, not equality with the JSON `fields` array.
- `siraj_research/translations/ar.csv` adds six missing Arabic source translations.
- The Siraj Research workspace now links all 77 shipped DocTypes across relevant sections.
- Several fake Frappe whitelist decorators were updated to accept `methods=`.

## Phase A — target-runtime workflow execution

Run the workflow on the actual supported runtime before provisioning a site clone:

1. Execute `.github/workflows/ci.yml` on Python 3.14 and Node 24; save the run URL/logs and exact package/runtime versions.
2. Execute `.github/workflows/linter.yml`; record dependency-audit findings without hiding errors.
3. Execute `.github/workflows/server.yml` and confirm that Bench fetched SHA `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`, installed the app, built its assets and passed every selected module.
4. Run the 17-module release-gate matrix in `.github/workflows/server.yml` and verify the permission, endpoint, Country and migration-helper tests are discovered.
5. On the same disposable Bench, run `bench --site <test-site> run-tests --app siraj_research` as a broader test sweep. It is outside the curated CI matrix; preserve and triage all failures rather than skipping modules.
6. Run the complete root Python suite with no exclusions on Python 3.14; all 651 tests and 308 subtests currently pass locally on Python 3.11.2. Use `V16_LOCAL_VALIDATION.md` for operator commands and safe scope.

## Phase B — actual site inventory (read-only)

Before migration, the operator must record from the actual site:

- `bench version`, exact commits for Frappe, `siraj_research` and every companion app, plus Python/Node/database/Redis versions.
- Database type/version, storage and attachment layout, worker/queue/scheduler configuration, provider endpoints and setting/key presence (never copy secret values).
- Actual `Patch Log`; identify which of the four pre-sync and three post-sync app patches are pending.
- Core and child records, geography/Country mappings, workflow state, Data Groups, attachments/files and stable checksums/exports.
- Site Custom Fields, Property Setters, DocPerms/roles, workflows, scripts, workspace/cards/charts, autoname values, print formats and integrations.
- Authorized test users/groups and expected same-group/cross-group outcomes.

Do not infer site state from source JSON or this repository. No site or patch log is available in the workspace.

## Phase C — disposable target Bench and fresh install

Provision an isolated Bench with Python `>=3.14,<3.15`, Node `>=24`, Redis `>=6`, a supported database and exact pinned framework/companion-app refs. Install the app on a disposable fresh site, build assets and run all app/DocType tests. Exercise:

- Permission hook deny-only behavior and role/Data Group matrix.
- All 52 whitelist methods through the actual router, including GET/POST/PUT/DELETE, auth and CSRF.
- Query Builder sums, Country aliases/insert/no-op, savepoint rollback and duplicate races.
- Patch guards and index behavior on the target DB engine.
- Workspace, routes, reports, dashboards, classic print format, bilingual UI, offline maps and external integration failure paths.

## Phase D — authorized clone migration rehearsal

This is a database operation and requires explicit approval before execution. On a verified disposable clone:

1. Restore the complete DB and matching public/private files; verify the restore and isolate production integrations.
2. Capture before-state record counts/checksums, child rows, patch log, metadata/customizations, workflow/permissions, workspace/card/chart state, autoname and file hashes.
3. Review every pending patch and `after_migrate` effect. In particular, inspect `v2_1`/`v2_2` Research Event rows/children/references and `sync_insight_widgets` / `ensure_hierarchy_autoname` effects.
4. Run migration with full console logs only after explicit clone-migration authorization; inspect all commits, DDL, skipped indexes, warnings and data changes.
5. Compare after-state records, names/links, role/Data Group access, schema/customizations and files. Explain every delta; do not accept only row-count equality.
6. Run a repeat/no-op rehearsal only after the first result is analyzed. Do not infer idempotence from comments or unit stubs.

## Phase E — production cutover (separate explicit authorization)

Proceed only when all gates pass and the release owner signs off:

1. Pin exact framework/app/companion refs and a tested runtime/image.
2. Schedule the window; freeze writes/import jobs according to the rehearsed procedure.
3. Take a fresh full DB plus public/private files backup and prove it restores.
4. Deploy only the tested refs. Run production migration only under explicit authorization with logs retained.
5. Verify patch log, data/customization diffs, permissions, reports, workspace, APIs, background jobs and integrations before re-enabling users.
6. Keep rollback capacity and the pre-upgrade restore point through the agreed observation period.

## Rollback and stop conditions

Treat schema/data migration as forward-only. If a failure occurs after migration begins, stop writes and workers and use the complete pre-upgrade DB+files restore to the old tested runtime; do not try an in-place downgrade with old code or an older `bench migrate`. Stop for any cross-group access, unexpected metadata/data deletion, ambiguous patch history, failed restore, unreviewed overwrite, swallowed error or target/runtime mismatch. See `V16_ROLLBACK_GUIDE.md`.

## Acceptance checklist and current state

- [x] Repository inventory and target-source review recorded.
- [x] High-confidence source/API remediations implemented with local regression tests.
- [x] Python 3.14 / Node 24 / Frappe v16.62.2 CI configuration added and statically parsed.
- [ ] CI executed on Python 3.14 and Node 24; pinned v16 Bench install/build successful.
- [x] Four formerly excluded root test modules repaired and re-enabled; full local root suite passes (**651 tests, 308 subtests** on Python 3.11.2).
- [ ] All Frappe-backed and DocType-local tests pass on target Bench.
- [ ] Site-specific patch log/customizations reviewed; authorized clone migration and integrity comparison pass.
- [ ] Security, browser/UI, integration, performance and restore/rollback acceptance completed.
- [ ] Production deployment explicitly authorized and completed.

No database migration, destructive operation, production deployment or rollback was performed in this session. Production remains on hold until every applicable target and site-specific gate is complete.
