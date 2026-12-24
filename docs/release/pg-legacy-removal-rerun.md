# PostgreSQL legacy-removal test: rerun evidence (v2.13.0)

## Question

Action 24 of the release work recorded a `legacy-pg.test` run with 2 of 11
tests failing in `siraj_research/tests/test_legacy_pair_removal.py`. The log of
that run was not kept, so the failing test names and the traceback are unknown.

## Reruns (verified)

Site `legacy-pg.test` (PostgreSQL 15.20, port 5415), module
`siraj_research.tests.test_legacy_pair_removal`, repository code (identical to
the `bench4` copy at the time of the run):

| Run | Result |
|---|---|
| 1 | Ran 11 tests, OK |
| 2 | Ran 11 tests, OK |
| 3 | Ran 11 tests, OK |
| 4 | Ran 11 tests, OK |
| 5 | Ran 11 tests, OK |
| 6 | Ran 11 tests, OK |

Logs: `/tmp/audit/legacy_pg_rerun_1.log` to `_6.log` (scratch, not in the repository).

## Import-path defect found during the reruns (verified)

The bench's `bench_apps.pth` puts `/tmp/bench/apps` on `sys.path`, so the
stale `/tmp/bench` copy of `siraj_research` (79 files differ from the
repository) is imported unless the path is overridden. The first reruns
therefore failed with "No module named ...test_legacy_pair_removal". The
reruns above import the `bench4` copy explicitly (`/tmp/audit/run_b4.py`).

Whether the stale copy caused the original 2-of-11 failure is **not established**.
It is a hypothesis; no evidence links the two.

## Status

- Not reproduced in six consecutive runs on PostgreSQL 15.
- Cause of the original failure: **unexplained**. The original log is lost.
- Not yet run: the same module on PostgreSQL 18 and on both MariaDB engines.
