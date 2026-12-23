# Level 1 proposal: Governorate `admin_level` (v2.13.0)

Status: **approved in principle by the user (2026-12-23) for the branch `arena/8cd7eab2-siraj-research`.**
Level 1 gate: **NOT CLOSED.** Approval of the proposal does not close the gate. The gate closes only when every criterion in `gate-levels-0-1.md` is verified independently.

## Scope

1. Add integer `admin_level` to `Governorate` (mandatory for new records, validated against the country hierarchy). `admin_level_type` stays as the descriptive label. Free text is not the source of depth.
2. Backfill `admin_level` from ISO 3166-2 parents and verified country sources. Missing levels are not guessed; they are flagged as unresolved and fail the gate until resolved.
3. Reclassify the 417 second-tier records found in the tier audit (PH 82, IT 80, MA 62, ES 46, BF 45, ID 36, DO 31, FJ 14, BE 10, GQ 8, IQ 3). Each reclassification must be independently verified.
4. Add `ES-NC` (Navarre). Correct the Spain record `ES-RI` (mistyped type).
5. Preserve all 126 dependent districts. No deletion, no automatic reparenting. Morocco (108) and Iraq (18) are reconciled individually. Record old parent, new parent, source, rationale and migration effect (`docs/hierarchy/district-parent-reconciliation.json`).
6. Delivered by a reviewed, idempotent patch (`siraj_research/patches/v2_13/backfill_governorate_admin_level.py`). Refuses unsafe changes without partial modification. Tested on fresh install and upgrade on MariaDB and PostgreSQL.

## Result of the derivation (current branch state)

| Level | Count |
|---|---|
| 0 (country-level rows) | 7 |
| 1 | 3,587 |
| 2 | 414 |
| Unresolved | 6 reference rows: IQ-AR, IQ-DA, IQ-SU, NL-AW, NL-CW, NL-SX |

Level-2 values (414) still require review before the gate can close.

## Known open items (block gate closure)

- **Unresolved rows (6)**: Iraq Kurdistan Region codes (IQ-AR, IQ-DA, IQ-SU) and Dutch Caribbean constituent countries (NL-AW, NL-CW, NL-SX). Not guessed.
- **Halabja (Iraq)**: sources conflict on whether it is a governorate (2014 vs 2025). Unresolved.
- **GB-WSM (Westminster)**: a Governorate row is created as a side effect of the demo load. The demo London Place (51.507, -0.128) triggers coordinate auto-fill (`geo_doc_events.auto_fill_hierarchy`, `geo_doc_events.py:144`). The row carries `admin_level` 1, but ISO places Westminster at level 2 under GB-ENG. The exact writer function has not been located; the trigger is verified. Fix required before the gate: auto-fill must not create a Governorate without a verified ISO-consistent level, or demo data must not produce it.
- **417 reclassifications and 126 district checks**: not independently verified.
- **Coordinates**: 4,002 of 4,007 are (0,0) placeholders. Not part of this level's gate, but must be recorded as a gap.

## Verification performed so far

- Backfill on `ci_m118.test` and `ci_pg15.test`: filled 4,000 / 4,006, conflicts 0, second run 0.
- `test_governorate_admin_level.py`: 19/19 on upgraded and fresh sites (MariaDB 11.8 and PostgreSQL 15).
- Fresh-install full CI-order replay on MariaDB 11.8 and PostgreSQL 15: 83 modules, 511 tests, all exit 0.
- Root suite: 1,412 passed. Ruff 0.17.6: passes.

## Not in scope of this proposal

- Level 2 population (locked until the level-1 gate passes).
- Installed-site deletion of legacy tables, which needs separate authorisation.
