# Frappe v16.62.2 migration changelog

> **Historical snapshot — target Frappe v16.62.2.** The current target is
> Frappe v16.65.0 (`314dec450f578db4f4cd1987b152563648b32010`). The v16.65
> workspace/navigation deltas and the release implementing them are in
> [`V16_65_WORKSPACE_UPGRADE.md`](V16_65_WORKSPACE_UPGRADE.md). The 16.62.2
> findings below remain the evidence base for the controller, query, patch and
> permission changes; nothing here certifies a v16.65 runtime.

**Target:** Frappe Framework v16.62.2, commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`
**App baseline:** `siraj_research` 2.2.0, branched from `497eda3bae09cf27d3d2d9d04bb6b9076cb4b32d`
**Branch:** `arena/528970d5-siraj-research`
**Date:** 2026-12-03 (UTC)

## Phase 1 — discovery and target-source review

Added the required migration records:

- `MIGRATION_DISCOVERY.md` — application inventory, runtime constraints, static compatibility findings, migration risks and evidence boundaries.
- `V16_COMPATIBILITY_REPORT.md` — evidence-ranked compatibility findings and implementation/validation status.
- `V16_MIGRATION_PLAN.md` — completed repository-side work and remaining staging/production gates.
- `V16_TEST_REPORT.md` — exact local checks, failures, environment limits and tests still required.
- `V16_DEPLOYMENT_GUIDE.md` and `V16_ROLLBACK_GUIDE.md` — gated operator drafts; neither authorizes a migration.
- `V16_KNOWN_ISSUES.md` — open runtime, migration, test-debt and customization risks.

Target Frappe source was checked out at v16.62.2 / SHA `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2` and inspected for permission handling, Query Builder helpers, Country validation, request-method registration, savepoints, index creation and patch-runner transaction boundaries.

## Phase 2 — repository-side compatibility work

### Backend and endpoint contracts

- `siraj_research/permissions.py`: changed positive/defer returns to explicit `True` for scope-allowed cases while retaining cross-group and no-group denials and create-time Data Group stamping. Target source confirms controller hooks are deny-only; ordinary role permissions still apply.
- `siraj_research/utils/military.py`: replaced raw `sum(...)` SQL in `frappe.get_all` with the target API `frappe.qb.sum` while preserving integer/zero behavior.
- `siraj_research/geo_hierarchy.py`: Country resolution now maps bundled aliases (including ISO alpha-3 aliases) to canonical alpha-2 values, creates only known canonical Countries, refuses unknown values such as `ZZ`, and handles duplicate inserts with savepoint-scoped rollback/current reads.
- `siraj_research/geo_hierarchy.py::upsert_level`: replaced transaction-wide `frappe.db.commit()` on duplicate retry with a named savepoint, rollback of only the failed insert, and a locking/current lookup. This preserves the caller's transaction in principle; the database race still needs target execution.
- Added explicit `methods` to the whitelisted endpoints across `siraj_research/geo_cascade.py`, `geo_hierarchy.py`, `geo_hierarchy_ui.py`, `geo_quality.py`, `offline_bootstrap.py`, `treeview.py`, `visualization.py`, `siraj_research/api/` (audit, boundary import, diagnostics, entity profile, geo resolve, location cascade, map relations/search, relationship profile), and the Military Unit, Natural Earth Vector Pack and Person controllers.
- Added method-contract sets in `siraj_research/tests/_isolation_fixtures.py`, AST/fixture coverage in `tests/test_whitelist_coverage.py`, and live registry assertions in `siraj_research/tests/test_api_data_group_isolation.py`. Current static contract: 52 endpoints; 26 GET+POST, 13 GET-only, 13 POST-only.
- `siraj_research/api/location_cascade.py`: `resolve_location_chain` remains GET+POST; GET always disables hierarchy creation, and POST honors `create_missing`. `siraj_research/tests/test_location_cascade_api.py` adds the corresponding Frappe-backed cases, which have not run in this environment.

### Patches and transaction safety

- `siraj_research/patches/v1_1/add_pcode_and_admin_boundary_fields.py` now creates Custom Fields only; index DDL was removed from this patch.
- Added `siraj_research/patches/v1_2/add_admin_geography_indexes.py` and registered it in `siraj_research/patches.txt` after model sync. Frappe v16.62.2's MariaDB helper commits before creating each missing index. Source review considers this acceptable for the isolated read-plus-idempotent-DDL patch; the test fake now models helper commits and rerun idempotence. Target DB execution remains required.
- `siraj_research/patches/v2_1/delete_research_event.py` now checks both `tabResearch Event` parent rows and `tabEvidence` child rows before metadata cleanup; it does not drop the table.
- Added `siraj_research/patches/v2_2/drop_research_event_table.py`, registered after v2_1. It repeats both data guards, refuses non-MariaDB, and performs plain `DROP TABLE IF EXISTS` only in the later patch transaction. It does not delete research rows, reset `transaction_writes` or call `commit()`.
- Removed explicit manual commits from `siraj_research/patches/v1_0/fix_doctype_cleanup.py` and `v2_0/backfill_family_derived.py`; Frappe's patch runner owns the patch boundary. The patches were not executed on a site.
- Added local unit coverage in `tests/test_delete_research_event_patch.py` and `tests/test_admin_geography_index_patch.py`.

### Runtime, CI and documentation

- `.github/workflows/ci.yml` and `linter.yml` now use Python 3.14; CI uses Node 24 and Ruff 0.17.6. The pure-Python gate runs every root test module without exclusions; four formerly failing modules were repaired against current app/data behavior.
- `.github/workflows/server.yml` is now a Frappe v16 integration workflow using Python 3.14, Node 24, MariaDB 10.11, Frappe v16.62.2 and an exact SHA assertion. It includes `test_location_cascade_api`. The workflow is configured but has not run in this workspace.
- `pyproject.toml` now declares Python `>=3.14,<3.15` and Ruff `py314`; `package.json` declares Node `>=24`. Ruff remains a CI tool pin rather than an application runtime dependency.
- Updated `README.md` and `docs/installation.md` for Frappe v16.62.2 and clarified that CI/docs do not imply production certification.

### Coverage and UI metadata follow-ups

- Updated fake `frappe.whitelist` stubs in `tests/test_military_unit_save.py`, `tests/test_fixture_controllers.py`, `tests/test_treeview.py` and `tests/test_visualization.py` to accept decorator method arguments.
- Fixed whitelist test helper handling of methods and AST traversal; corrected geography index-name assertions in `tests/test_admin_geography_index_patch.py` and escaped regex strings in `tests/test_delete_research_event_patch.py`.
- Corrected `tests/test_location_layout.py` to validate the effective `field_order` location section rather than incorrectly assuming the JSON `fields` array is the runtime order. Added six missing Arabic translations and all 14 missing DocType links to the workspace sections; the workspace and translation audits now pass.
- Repaired the four previously excluded pure-Python test modules: the master-data fake now models `new_doc`/Boundary Dataset and dataset-driven unique geography counts; fixture tests assert declared record-type coverage and the full graph type set; tree/visualization tests now cover Place-based command areas, current `units-ops`, anonymous inaccessible parents, and reject retired region routes. All four are now in the default pytest gate.

## APIs, behavior and breaking changes

- `frappe.get_all(...fields=["sum(...)"])` is replaced with `frappe.qb.sum(...)` per the target Query Builder API.
- Whitelisted state-changing calls now require POST. Read-only GET endpoints remain available according to the reviewed registry. Integrators using GET for a newly POST-only mutator must update their caller.
- `resolve_location_chain` changes intentionally: a GET request cannot create hierarchy rows, even if `create_missing=1` is supplied. Use POST when permitted creation is required.
- The Python package metadata now requires Python 3.14.x and the Node engine declaration requires Node 24+. Existing installations on older versions must upgrade their runtime before installing this target release.
- Existing business logic is retained: data-group isolation is still a denial boundary, native role permissions are not intentionally bypassed, known geography aliases resolve to real Countries, unknown values fail closed, and Research Event data is never silently deleted by the cleanup patches.

## Executed verification and remaining uncertainty

- Focused Python regressions: **53 passed, 2 subtests passed** under Python 3.11.2.
- Layout/translation/workspace checks: **14 passed** under Python 3.11.2.
- Full root pure-Python suite, with every module included: **651 passed, 308 subtests passed** on Python 3.11.2 (`PYTHONPATH=. /tmp/siraj-v16-check-venv/bin/python -m pytest tests/ -q`). The four formerly failing modules separately passed **40 tests and 150 subtests**.
- `npm run test:js` and all 14 pure-Node CI scripts passed on Node 22.22.3, below target Node 24.
- Ruff changed-file lint, isolated F821, Python syntax, DocType JSON and workflow YAML checks passed locally.
- No target Python 3.14/Node 24 execution, Frappe Bench install/build, Frappe-backed test, database operation, staging migration, production migration or deployment was performed.

## Remaining compatibility concerns

The target Bench integration and site-clone migration rehearsal are still required. Validate permission boundaries, real aggregate queries, Country insertion, endpoint routing, concurrent savepoint retries and patch behavior on the pinned runtime/database. Review `after_migrate` widget imports and DocType autoname against actual site customizations. Re-run the complete no-exclusion test suite on Python 3.14. Production remains on hold pending target results, explicit operational authorization and a verified restorable DB+files backup.
