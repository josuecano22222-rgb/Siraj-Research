# Frappe v16.62.2 rollback guide

> **Historical snapshot — target Frappe v16.62.2.** The current target is
> Frappe v16.65.0 (`314dec450f578db4f4cd1987b152563648b32010`). The v16.65
> workspace/navigation deltas and the release implementing them are in
> [`V16_65_WORKSPACE_UPGRADE.md`](V16_65_WORKSPACE_UPGRADE.md). The 16.62.2
> findings below remain the evidence base for the controller, query, patch and
> permission changes; nothing here certifies a v16.65 runtime.

**Status:** Draft restore procedure; no rollback operation has been performed.
**Principle:** Treat a Frappe schema/data migration as forward-only. Do not assume a git checkout or older `bench migrate` safely downgrades a v16 site.

## Required rollback point

Before any migration, prepare and independently retain all of the following:

- A complete database backup taken immediately before cutover.
- Matching public and private files/attachments, plus any object-storage/site data changed by the app (including offline-map packs and tile caches if they are part of the recovery requirement).
- Exact pre-upgrade Frappe/app/companion-app refs, Python/Node environment, Bench/site configuration and database engine/version.
- A tested method and operator to restore the entire site to an isolated Bench. Verify that the DB and file backups are from the same consistent point and can actually be restored.
- The staging-tested restore checklist, post-restore validation queries, expected baseline counts and business owner/operator contacts.

A database-only backup is insufficient if the site relies on private uploads, public files, imported boundary data, offline packs or generated files. Never put credentials or secret values in the backup report.

## Decision tree

### A. Failure before migration has started

1. Stop the deployment and keep the site in maintenance mode if code/runtime was already changed.
2. Restore the previously tested Frappe/app/companion refs and compatible Python/Node environment using the approved release process.
3. Confirm no schema migration, patch or data-writing deployment step ran; inspect logs before resuming writes.
4. Run the minimal old-release smoke suite and verify app versions, workers, scheduler and external integrations.

If any migration or patch began, use the database-and-files restore path below; do not assume a partial migration is reversible.

### B. Failure after schema/data migration began

1. Put the site into maintenance mode and stop user writes, scheduler and background workers/import jobs. Record queued/running job IDs and logs; do not let jobs continue against a mixed schema.
2. Preserve the failed v16 logs and the failed site's current database/files as a separate diagnostic snapshot. Do not overwrite the only pre-upgrade backup.
3. Decide with the incident owner whether post-upgrade writes must be recovered. If they must, export them for a controlled reconciliation before restoring; do not merge them by ad hoc SQL.
4. Restore the **complete pre-upgrade database and matching public/private files** to the old tested runtime and exact old app/framework refs. Restore site config and any external storage snapshot consistently.
5. Do **not** run `bench migrate` on the restored old site as a downgrade mechanism. Do not rerun a destructive app patch to “repair” the new site.
6. Verify the restored site using the pre-upgrade baseline: DB connectivity, app versions, core record counts/checksums, attachments/files, workflows, roles, data-group access, queues, scheduler and key user workflows.
7. Re-enable workers and user writes only after the incident owner confirms validation. Keep both the failed target snapshot and the original backup until the incident review concludes.

## Data preservation cautions

- Research Event cleanup is split across `v2_1.delete_research_event` (metadata cleanup after parent/Evidence child-row guards) and `v2_2.drop_research_event_table` (repeats those guards, then performs MariaDB-only `DROP TABLE IF EXISTS`). If the latter has run, recovering the table requires the pre-upgrade DB backup or a separately verified export. The guard does not replace a restore-tested backup or site-specific review.
- Earlier cleanup/backfill patches may delete Custom Field/Property Setter metadata or update Person-derived fields; inspect their actual before/after changes.
- `after_migrate` may import Number Card/Dashboard Chart JSON and update hierarchy DocType autoname. A code rollback alone will not necessarily restore site customizations.
- If external tile/geocoding services, import queues, offline packages or file paths changed during the attempted release, restore or reconfigure those consistently with the database/files snapshot.
- Frappe app/core code rollback is not equivalent to database rollback. Do not mix a restored old database with untested v16 code, or a migrated v16 database with old code, except as part of a staging-tested recovery procedure.

## Recovery acceptance

The rollback is complete only when the restored versions and data match the pre-upgrade baseline, file/attachment integrity is confirmed, background jobs and integrations are healthy, and representative user/permission/workflow tests pass. Record the incident cause and retain the evidence before rescheduling an upgrade.

## Authorization status

This document is a runbook draft, not an instruction to execute a rollback. No production or staging restore has been performed or authorized in this session. A restore is a destructive database operation and requires explicit operational authorization and verified backups.
