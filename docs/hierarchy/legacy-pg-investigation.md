# Legacy PostgreSQL failure investigation (`test_legacy_pair_removal`)

Date: 2026-12-21. Logs: `/tmp/audit/t_legacy_pg.log` (the original failure, kept), `t_legacy_pg2.log`, `legacy_pg_rerun_{1..6}.log`, `pg_iso_clean_{1..5}.log`, `pg_iso_seeded.log`.

## What the original log shows

Original run on `legacy-pg.test` (PostgreSQL), 11 tests, 2 failures:

- `test_guard_reports_clean_on_removed_schema`: `{'Person Event': 1} != {}`
- `test_legacy_tables_are_absent`: table `Person Event` still exists

Migration logs for the same site (`mig_legacy_pg_refuse.log` at 20:42:34, `mig_legacy_pg_ok.log` at 20:42:47) show the migration first refused because legacy rows remained (`Evidence:Person Event=1, Person Event=1`), then reported `drop_legacy_pair_tables` as done. The failing run started at 20:42:55, eight seconds later, and still saw the table and one row.

## What the reruns show

- Six reruns on `legacy-pg.test` (after the removal): 11/11 OK each (`legacy_pg_rerun_1..6`).
- Five more isolated runs in this session on the clean site: 11/11 OK each.

## Reproduction

- A leftover table with one row, seeded before the run (`pg_iso_seeded.log`): fails a **different** test, `test_guard_refuses_and_changes_nothing_when_legacy_rows_exist`, with `'Person Event=1' not found`. The guard counted 2 rows (the seeded row and the probe row) and refused correctly. The assertion expects exactly one row.

## Analysis

1. **Test hermeticity defect (confirmed).** `test_guard_refuses...` asserts an exact count (`Person Event=1`) and does not account for pre-existing rows. It fails whenever the site has any leftover legacy row. The guard's refusal is correct. The test is not weakened by this finding; it needs a precondition check that fails with a clear message, not a silent pass.
2. **Cause of the original failure: not established.** The original signature (table present and one row present when the post-removal tests ran) matches a site that was not yet in its post-removal state, but the migration log says the drop ran 8 seconds earlier. That conflict is unresolved. A DDL transaction boundary on PostgreSQL is a plausible cause, not confirmed.
3. The test ordering is alphabetical. `test_guard_refuses...` runs before `test_guard_reports...` and `test_legacy_tables...`. Its `finally` drops the probe table. A failed or interrupted run leaves state that the next run inherits.

## Status

- Original failure: **not reproduced in 11+ runs; root cause not established.** Not claimed as fixed.
- Hermeticity defect in `test_guard_refuses...`: confirmed. Fix not applied in this pass; recommended fix: assert `count_before + 1` and state the precondition in the failure message. This is a test change and needs review before merge.
- CI: the failing test runs in the Frappe v16 Integration job on fresh databases, where no leftover state exists. Green CI on `79294e4` covers that path.

Status: OPEN (root cause unconfirmed; hermeticity fix pending review).

## Update — hermeticity (this pass)

- Demonstrated defect (reproduced on `legacy-pg.test`, PostgreSQL 15.20): the refusal test
  asserted the absolute count `Person Event=1`. With one pre-existing probe row the message
  read `Person Event=2` and the test failed. Fixed: the test asserts the count it adds.
- Demonstrated behaviour: a probe-only leftover table is removed by setUp; a table holding
  any non-probe row is refused (all 11 tests then fail loudly, and nothing is dropped).
  The DROP now runs on a clean transaction and is verified.
- Repeat runs after the fix: 5 of 5 clean runs pass; seeded PK-collision and seeded
  probe-row runs pass.
- Not reproduced: the original two absence-test failures (`test_guard_reports_clean_on_removed_schema`,
  `test_legacy_tables_are_absent`). The root cause of the original log remains unexplained.
  The fix addresses the demonstrated defect; it is not a claimed fix for the original failure.
