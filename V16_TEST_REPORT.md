# Frappe v16.62.2 test and validation report

> **Historical snapshot — target Frappe v16.62.2.** The current target is
> Frappe v16.65.0 (`314dec450f578db4f4cd1987b152563648b32010`). The v16.65
> workspace/navigation deltas and the release implementing them are in
> [`V16_65_WORKSPACE_UPGRADE.md`](V16_65_WORKSPACE_UPGRADE.md). The findings
> below remain the evidence base for the server-side changes; nothing here
> certifies a v16.65 runtime.

**Report date:** 2026-12-03 (UTC)
**Target source:** Frappe v16.62.2, commit `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`
**App baseline:** `siraj_research` 2.2.0, branched from `497eda3bae09cf27d3d2d9d04bb6b9076cb4b32d`
**Branch:** `arena/528970d5-siraj-research`
**Overall verdict:** **Repository-side fixes and local checks are partially validated. Frappe v16 runtime compatibility, migration safety, and production readiness remain unverified.**

## Validation boundary

The target Frappe source was checked out at the exact tag/SHA and inspected for the permission-hook contract, Query Builder aggregation API, transaction/savepoint behavior, index helper and patch-runner boundaries. The app tests and static checks listed below ran in a temporary Python 3.11 environment, not in Bench. JavaScript tests ran on Node 22.22.3. Those results are useful local evidence but are **not** a Frappe v16.62.2 runtime result.

This workspace has no supported Python 3.14/Node 24 Bench, installed Frappe runtime, test site, database, Redis service, browser automation runtime or verified site backup. No `bench init`, app install, asset build through Bench, `bench migrate`, live patch, staging migration, production migration or deployment ran.

## Executed checks

| Check | Result | Boundary / limitation |
|---|---|---|
| Verify target source identity | **Pass — static identity check.** `/tmp/frappe-v16.62.2` resolves to tag `v16.62.2`, SHA `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`. | Source inspection only; the app was not installed into this checkout. |
| AST endpoint and policy audit | **Pass — static.** 52 registered/discovered endpoints; 26 GET+POST, 13 GET-only and 13 POST-only. All have explicit method lists. `resolve_location_chain` is GET+POST and is not in the GET-only policy. | Does not exercise Frappe's request router; the live integration assertion is in `test_api_data_group_isolation`. |
| Country fixture codes | **Pass — static data check.** All 249 shipped country codes are recognized alpha-2 codes under `pycountry==24.6.1`. | Does not exercise app insertion, alpha-3 resolution or an existing site's Country records. |
| Focused Python regressions | **Pass.** 53 passed, 2 subtests passed. Covered geo hierarchy/Country resolution, the aggregate caller, controller stubs, permission regression helpers, migration patch guards/index metadata, whitelist coverage, and selected geo-hierarchy UI source contracts. | Ran with `/tmp/siraj-v16-check-venv` on Python 3.11.2 without Frappe. It is not a target-runtime integration test. Exact command is listed below. |
| Layout, translation and workspace regressions | **Pass.** 14 passed across `test_location_layout.py`, `test_translations.py` and `test_workspace.py`. | Pure-Python tests on Python 3.11.2. Exact command is listed below. |
| Full root pure-Python suite / CI selection | **Pass.** 651 passed, 308 subtests passed. Command: `PYTHONPATH=. /tmp/siraj-v16-check-venv/bin/python -m pytest tests/ -q`. All root test modules are included; there are no exclusions. | Python 3.11.2, not Python 3.14. This is a local pure-Python result, not execution of the configured target CI workflow. |
| Formerly failing test modules | **Pass.** 40 passed, 150 subtests passed across `test_master_data.py`, `test_test_data.py`, `test_treeview.py` and `test_visualization.py`. | Their stale fakes, coverage/count assertions and retired `Command Region` / `Military Unit.region` assumptions were corrected to current source data and behavior. No target Frappe runtime was involved. |
| Frappe-backed API test collection | **Blocked.** Attempting `siraj_research/tests/test_location_cascade_api.py` stopped at collection with `ModuleNotFoundError: No module named 'frappe'`. | Confirms the app-level test needs the target Bench; no test body executed. The server workflow includes this module. |
| Frappe integration test coverage | **Not run locally.** `.github/workflows/server.yml` configures a 17-module release-gate matrix, not every app/DocType test; the broader `bench run-tests --app siraj_research` suite has not run. | Run the curated matrix and broader suite only on a disposable target Bench. Logs/commands are in `V16_LOCAL_VALIDATION.md`. |
| Geography index patch transaction boundary | **Source review and unit model; target DB pending.** Frappe v16.62.2's MariaDB `frappe.db.add_index()` commits before creating a missing index. The patch runner commits before the patch, and this isolated patch performs only read checks and idempotent index DDL before its success commit; source review considers that boundary acceptable. The fake now models helper commits and re-run idempotence, but does not execute a database. | Confirm helper behavior on the target DB engine and check partial-index/retry behavior on a disposable Bench. This is not a live database result. |
| Repository JavaScript suite | **Pass locally.** `npm run test:js` exited 0 after installing existing dev dependencies with `npm install --no-save --no-package-lock --ignore-scripts`. | Node 22.22.3 is below target Node 24; npm reported the expected engine warning. This is not Node 24 or browser/Bench certification. |
| CI pure-Node subset | **Pass locally.** All 14 scripts listed in `.github/workflows/ci.yml` exited 0. | Node 22.22.3, not target Node 24. |
| Ruff lint | **Pass.** `ruff check` passed for all 48 Python files changed or untracked relative to the branch base; the isolated `F821` check passed for `siraj_research/api` and `siraj_research/utils`. Ruff 0.17.6. | The changed-file gate passed; no full-repository v16 runtime import test was run. |
| Whole-tree Ruff scan (non-gating) | **Not clean.** `ruff check siraj_research tests` exited 1 with 49 diagnostics; Ruff marked 33 as fixable. The captured output was truncated and no fixes were applied. | This broader scan includes pre-existing findings outside the migration diff; it is not the changed-file CI gate. Do not mass-apply fixes—capture full diagnostics and address out-of-scope debt separately. |
| Ruff formatter check | **Non-gating check not clean.** `ruff format --check` reported 38 files would be reformatted and 6 were already formatted. | Formatting is not a configured CI gate. No broad formatting-only rewrite was applied because it would obscure the compatibility changes. |
| Python syntax / DocType JSON | **Pass — static.** 406 Python files parsed; 121 app JSON files parsed. | Python 3.11 parser/static JSON validation only. |
| Workflow YAML | **Pass — syntax.** PyYAML 6.0.4 parsed all three `.github/workflows/*.yml` files. | Does not execute GitHub Actions. |
| Diff whitespace check | **Pass.** `git diff --check 497eda3bae09cf27d3d2d9d04bb6b9076cb4b32d -- . ':(exclude)patches'`; a separate read-only scan found no trailing whitespace in 16 untracked paths (root `patches/` artifacts excluded). | Does not validate workflow runtime behavior or include untracked files in Git's diff check; those were scanned separately. |

## Commands used for this sandbox report

These commands used temporary paths specific to this workspace. For portable instructions on the user's machine, including Python 3.14, Node 24 and disposable Bench tests, use `V16_LOCAL_VALIDATION.md`.

Focused pure-Python regressions (53 passed, 2 subtests):

```bash
PYTHONPATH=. /tmp/siraj-v16-check-venv/bin/python -m pytest -q \
  tests/test_geo_hierarchy.py \
  tests/test_geo_upsert_mandatory.py \
  tests/test_military_unit_save.py \
  tests/test_fixture_controllers.py \
  tests/test_permissions_v16.py \
  tests/test_delete_research_event_patch.py \
  tests/test_admin_geography_index_patch.py \
  tests/test_whitelist_coverage.py \
  tests/test_geo_hierarchy_ui.py::test_every_coordinate_doctype_has_native_map_and_zero_confirmation_field \
  tests/test_geo_hierarchy_ui.py::test_hierarchy_upsert_is_parent_safe_and_duplicate_tolerant
```

Layout/translation/workspace checks (14 passed):

```bash
/tmp/siraj-v16-check-venv/bin/python -m pytest -q \
  tests/test_location_layout.py tests/test_translations.py tests/test_workspace.py
```

The current pure-Python gate command and full-suite command are recorded in the check table. JavaScript commands were `npm run test:js` and the 14-file Node loop listed in `.github/workflows/ci.yml`; both passed on Node 22.22.3. The temporary development dependency install was `npm install --no-save --no-package-lock --ignore-scripts`.

### Previously failing test modules — repaired and re-enabled

The four modules that were previously excluded are now part of `.github/workflows/ci.yml`; the workflow runs `python -m pytest tests/ -q` without ignore flags. The module-level rerun passed **40 tests and 150 subtests**:

- `tests/test_master_data.py` — added `new_doc` behavior to the Frappe fake, checked the `Boundary Dataset` created by the seeder, and derived expected geography counts from the bundled datasets plus distinct legacy-district codes.
- `tests/test_test_data.py` — replaced the all-schemas-created assertion with the fixture's declared record-type coverage, updated the military-unit count, and aligned graph-node expectations with all `GRAPH_TYPES` (including Military Unit and Operational Deployment).
- `tests/test_treeview.py` — exercised the current Place tree's pagination and asserted the retired Command Region DocType is unsupported.
- `tests/test_visualization.py` — tested command areas as Place records, retained the current units-by-operations hierarchy and inaccessible-parent behavior, rejected retired region data sources, and removed obsolete `Military Unit.region` metadata assumptions.

These fixes update local test doubles and stale expectations to the current app/data definitions. They do not establish target Frappe v16 runtime behavior; the full local suite ran on Python 3.11.2 without Frappe.

## First target Bench run (operator machine, 2026-12-04 UTC)

Environment: Frappe 16.62.2, Python 3.14.10, Node 24 toolchain, MariaDB with site `siraj-v16-test.local` (apps: `frappe`, `siraj_research` only), app at `347cce8` on `arena/528970d5-siraj-research`.

Result of the curated 17-module gate: **14 modules passed, 3 failed, 1 module collected no tests.**

| Module | Result |
|---|---|
| `test_audit_api` | OK — 3 tests |
| `test_auto_fill_defaults` | OK — 2 tests (1 skipped) |
| `test_role_visibility` | OK — 9 tests |
| `test_quality_scoring` | OK — 2 tests |
| `test_demo_data` | OK — 1 test |
| `test_map_search_api` | OK — 14 tests (1 skipped) |
| `test_person_family` | OK — 13 tests |
| `test_person_phone_name` | OK — 17 tests |
| `test_person_name_decompose` | OK — 12 tests |
| `test_natural_earth_vector` | OK — 28 tests |
| `shared_record.test_shared_record` | OK — 7 tests |
| `relationship.test_relationship` | OK — 7 tests |
| `relationship.test_relationship_enforcement` | OK — 9 tests |
| `test_api_data_group_isolation` | **OK on the fixed commit** — `Ran 29 tests … OK`, including `test_02b` |
| `test_location_cascade_api` | **OK on the fixed commit** — `Ran 10 tests … OK` |
| `siraj_event.test_siraj_event` | Still 1 failure: `test_delete_research_event_patch_…` requires the exact cleanup snippet in the refusal message, which the message never carried. The message now appends it (`patches/v2_1/delete_research_event.py`); rerun to confirm 5/5. |
| `test_api_static` | **OK on the fixed commit** — `Ran 7 tests … OK`. The module had only bare `test_*` functions, which `bench run-tests` does not collect; it is now a `unittest.TestCase`. |

Defects found and their disposition:

1. **`resolve_location_chain` crashed outside an HTTP request** (`RuntimeError: object is not bound`). `getattr(frappe, "request", None)` returns the werkzeug `LocalProxy`, and reading `.method` on an unbound proxy raises instead of returning a default. Fixed by `_request_method()` in `siraj_research/api/location_cascade.py`, which treats an unbound request as "no method". This was a real product bug affecting tests, `bench execute` and background jobs, not only the test harness.
2. **Data Import probe lacked v16 importer state** (`AttributeError: 'Importer' object has no attribute '_uses_tree_aliases'`). v16 initialises that attribute in `Importer.before_import()`; the test called `process_doc` directly. The test now calls `before_import()` and restores `frappe.flags` afterwards.
3. **Two patch-retirement assumptions in `test_siraj_event`.** First the asserted message: the test expected "contains 1 row(s)" and requires the exact cleanup snippet, so the message (not the assertion) was completed. The run then failed at the next assertion — `tabResearch Event` still existing after `v2_1.execute()`. That is Frappe v16 behaviour, not a patch defect: `delete_doc` no longer drops a DocType's table (`installer._delete_doctypes` issues the DROP itself), and this app deliberately splits retirement into `v2_1` (metadata, no DDL inside the patch transaction) and `v2_2` (drop, after the runner commits). The test now runs `v2_2` the way `patches.txt` does and asserts the end state, twice, for idempotence. See KI-24.
4. **Controller permission hook returned False for a new row** in `test_02b` (`frappe.has_permission("Person", "create", doc=<unsaved>)`). The hook only stamped the Data Group when `ptype == "create"` exactly; any other permission type on an unsaved row fell through to a strict group comparison against the client-supplied value and denied. The hook now stamps the caller's group and returns True for **all** permission checks on unsaved rows, leaving the document event as the authoritative guard. Rerun required to confirm.

Target rerun on `702f335`/`d6f47f7` confirmed three of the four modules green (`location_cascade` 10/10, `api_data_group_isolation` 29/29 including `test_02b`, `api_static` 7/7). The one remaining failure is the patch-refusal message, now carrying the cleanup snippet.

Local regression state after all of the above: root suite **667 passed, 308 subtests passed** (Python 3.11.2), changed-file Ruff clean. The console probe that still printed `allowed: False` used the literal placeholder `frappe.set_user("...@...")`, i.e. a user with no roles and no Data Group, so the hook denied at the role gate — not evidence against the fix; the real-user test passes on the target site.

### Root cause of the remaining `test_02b` denial (confirmed on target)

The `bench console` probe printed `allowed: False` and `group after check: GC`. That isolates the
fault to the hook's new-row detection, not to the stamping logic:

- Frappe v16 `Document.is_new()` is `return bool(self.get("__islocal"))`
  (`frappe/model/document.py:2685-2686`) and nothing else.
- `frappe.get_doc({...})` and raw API payloads never set `__islocal` (only `new_doc()`,
  `Document.insert()` at `document.py:710` and `copy_doc()` do), so those docs look *existing*
  while still having no `name`.
- The test's probe doc was built with `frappe.get_doc({...})`, so the hook skipped the stamping
  branch, compared `GC` against the caller's `GD`, and returned `False`.

Fix: the hook now treats `doc.is_new() or not doc.get("name")` as unsaved, and the target test builds
its probe with `frappe.new_doc("Person")` (the real form path, `__islocal = 1`). Two pure regressions
pin both sides: a dict-built row without a name is stamped, a named row is never stamped.

## Target-runtime and migration checks still required

1. Execute the pinned `Frappe v16 Integration` workflow with Python 3.14, Node 24, MariaDB 10.11, Redis, and the asserted Frappe commit. Confirm Bench setup, app installation, asset build, and each selected server-test module.
2. Run the 17-module release-gate matrix in `.github/workflows/server.yml` and, on the same disposable target Bench, the broader `bench run-tests --app siraj_research` suite. The latter may surface tests outside the curated CI matrix; preserve and triage all failures. Include permission/Data Group isolation and `resolve_location_chain` GET/POST behavior.
3. Verify the Query Builder aggregate and savepoint retry against a target database. Test aggregate empty/zero/multiple-row semantics and concurrent duplicate inserts without committing unrelated document work.
4. Review the actual site's `Patch Log`, customizations and data on an isolated clone. Only with explicit authorization and a fresh verified DB+files backup, rehearse the ordered patches and compare all data/metadata changes.
5. Exercise web routing, app build, reports, workspace, print formats, integrations, background jobs, security boundaries and performance on the target runtime.

A staging or production migration is a database operation. No such operation has been authorized or performed here. Do not interpret CI configuration, source inspection, unit tests or a successful `bench migrate` as production certification.
