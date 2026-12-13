# Frappe v16.62.2 deployment guide — draft

> **Historical snapshot — target Frappe v16.62.2.** The current target is
> Frappe v16.65.0 (`314dec450f578db4f4cd1987b152563648b32010`). The v16.65
> workspace/navigation deltas and the release implementing them are in
> [`V16_65_WORKSPACE_UPGRADE.md`](V16_65_WORKSPACE_UPGRADE.md). The 16.62.2
> findings below remain the evidence base for the controller, query, patch and
> permission changes; nothing here certifies a v16.65 runtime.

**Status:** Not a production authorization. This guide is a staged release procedure, not a statement that the app has passed v16 testing.
**Target:** Frappe Framework 16.62.2, commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`.
**Current disposition:** Do not deploy yet. Repository-side permission/API/patch changes have partial local test coverage, but no target Frappe runtime, site-specific customization review or migration rehearsal has completed.

## 1. Hard prerequisites

Do not schedule production cutover until all items are satisfied:

- The app's v16 compatibility changes are reviewed, tested on the exact target and merged through the approved release process.
- A staging Bench uses Python `>=3.14,<3.15`, Node `>=24`, Redis `>=6`, and a database version supported by the selected Frappe v16 release. Target Frappe source treats MariaDB below 10.6 as unsupported and warns versions above 11.8 are not yet tested; validate the actual DB engine/version. Keep the site's current database engine unless a separately approved conversion is tested.
- Every installed companion app (ERPNext, HRMS, theme, or other app) has a compatible and pinned v16 revision. Record exact framework/app SHAs, not only branch names.
- The current site's patch log, customizations, data and file storage have been inventoried. Every app patch and `after_migrate` hook effect is understood.
- A full database **and** public/private files backup is complete, retained outside the Bench/site, and successfully restored to an isolated environment. A backup file that has not been restore-tested is not a verified rollback point.
- A deployment owner has explicitly authorized the production migration/deployment and accepted the staged test evidence. No such authorization has been granted or exercised in this session.

Do not use `bench update --reset` as a substitute for a pinned, reviewed deployment. Do not copy production credentials into this repository or these guides.

## 2. Pre-upgrade inventory (read-only)

Before changing any environment, record:

1. `bench version`, exact git commits for Frappe and all installed apps, current app version, Python/Node/DB/Redis versions.
2. Site DB engine and version, worker/queue configuration, filesystem/object-storage layout, scheduler state and the relevant feature flags.
3. Current app `Patch Log`; compare it to `siraj_research/patches.txt` and inspect which patches will be considered pending.
4. Baseline counts/checksums for core research entities, child records, data groups, geography, boundary/gazetteer data, workflow history and files/attachments.
5. Site customizations: Custom Fields, Property Setters, custom DocPerms/roles, scripts, workflows, Print Formats, workspace/dashboard/number cards, and `autoname` values for Governorate, District, Municipality, Village and Community.
6. API integrations, tile/geocoder providers, scheduled jobs, external callers and operational contacts. Record key names/configuration presence only; do not paste secret values into this guide.

The app has four pre-model-sync and three post-model-sync patches. `v2_1.delete_research_event` now refuses cleanup while parent or Evidence child rows remain; `v2_2.drop_research_event_table` repeats those guards before a MariaDB-only table drop. The drop is still destructive and must be reviewed against the site's actual patch log and data. `after_migrate` hooks can force-import widget JSON and set DocType autoname. Reconcile all these changes against site state before continuing.

## 3. Staging rehearsal (required before production)

1. Provision a disposable Bench at the exact target refs and the same DB engine/version and relevant app set as the site.
2. Take and restore a verified source backup, including files, into an isolated staging site. Keep it off production network integrations unless explicitly needed and sanitized.
3. Capture the pre-migration baseline from the restored staging site. Confirm the site's patch log and identify every patch to run.
4. Review and authorize the staging database migration separately. `bench migrate` is not a dry run and can update schema/data. Do not run it without explicit approval and a fresh verified backup of the staging clone.
5. Run the migration with complete logs; investigate every error, skipped patch/index, swallowed exception, warning, data mutation and commit boundary. Do not treat a successful exit alone as compatibility evidence.
6. Build app assets under the target Node version and run the test matrix in `V16_TEST_REPORT.md`.
7. Compare pre/post records, IDs, parent-child links, role/data-group permissions, patch log, Custom Fields, Property Setters, workflows, widget documents, `autoname`, print formats and file checksums. Explain and approve each delta.
8. Complete functional/security/performance smoke checks using representative roles and data. Verify GIS integrations both enabled and disabled where applicable, without exposing keys.
9. Re-run a second clean clone rehearsal after code/patch changes. Save logs and sign-offs with the release record.

## 4. Production cutover (only after explicit authorization)

1. Confirm the release SHA, tested Bench image/runtime, companion-app versions, operator, change window, monitoring owner and tested rollback instructions.
2. Freeze writes and stop/finish background imports/jobs according to the staging-tested procedure. Communicate the downtime/maintenance window to users.
3. Take a fresh full DB and public/private files backup. Verify restoreability and storage integrity before changing framework/app code.
4. Pin/deploy the exact tested Frappe v16.62.2 source and app release using the organization's approved Bench/packaging workflow. Do not upgrade unrelated apps or alter database engine during cutover.
5. Run the reviewed production migration only with the explicit authorization, with console logs retained. Do not bypass, skip or rerun a failed/destructive patch without an approved recovery decision.
6. Run post-migration integrity checks and the release smoke suite: data-group permissions, records/links, workflows, reports/dashboard, workspace/page routing, print/export, maps, offline features, background queue and integrations.
7. Re-enable workers, scheduler and user writes only after the release owner approves the evidence. Monitor errors, failed jobs, database growth, query latency, file/cache storage, external provider traffic and user reports.
8. Keep the verified pre-upgrade restore point and the old compatible runtime/app refs available until the business owner signs off and the agreed observation period ends.

## 5. Minimum go/no-go checklist

**Go only if every item is true:**

- [ ] Target Frappe/app/companion refs and runtime are pinned and tested.
- [ ] Permission hook tests pass for Administrator and every SIRAJ role/group boundary.
- [ ] All state-changing API methods and callers are reviewed and tested.
- [ ] Query aggregate and Country inputs pass target tests.
- [ ] Every pending patch and automatic migration hook is understood; destructive behavior is explicitly approved.
- [ ] DB plus files backup and restore are verified; rollback owner/window are ready.
- [ ] Test suite results, any failures/skips, and performance/security checks are recorded accurately.
- [ ] Before/after data and customization diffs are reviewed and accepted by the owner.
- [ ] Production migration/deployment is explicitly authorized.

## 6. Stop/rollback triggers

Stop before cutover for any permission regression, cross-group visibility, unexpected data/metadata deletion or overwrite, mismatch in patch history, failed restore test, unreviewed migration warning/error, unbounded import/storage growth, or missing approval. If a post-migration issue requires reverting schema, use the restore-based procedure in `V16_ROLLBACK_GUIDE.md`; do not assume that checking out old app code or running an older `bench migrate` reverses v16 schema/data changes.

## Session outcome

Repository code, CI configuration and documentation were changed, and local tests ran outside Frappe. No Bench install/build, database operation, staging or production migration, deployment or rollback was performed. This draft must be reconciled with the real site and completed by the release owner after target-runtime and authorized staging-clone results are available.
