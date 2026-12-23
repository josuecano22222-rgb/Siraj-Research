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
- **GB-WSM (Westminster)**: root cause found and fixed. The writer is `geo_hierarchy.upsert_level` (`siraj_research/geo_hierarchy.py`), reached from `geo_doc_events.auto_fill_hierarchy` for a demo Person and Place at London coordinates (`setup/demo_data.py` `seed_demo_data`). The resolver's governorate slot took the level from the pack, so a level-2 unit was written as level 1. Fix: a Governorate is created only when its code is verified in `governorates.json` with a resolved level, and that level is used (not the resolver's). Otherwise the result is `missing` with reason `level_not_verified`. Regression tests: `TestCoordinateAutoFillDepth`. After the fix the demo load creates no GB-WSM and 4,007 Governorates. Existing sites that already hold GB-WSM still have it: removing it is a data change, which needs authorisation.
- **417 reclassifications and 126 district checks**: not independently verified.
- **Coordinates**: 4,002 of 4,007 are (0,0) placeholders. Not part of this level's gate, but must be recorded as a gap.

## Verification performed so far

- Backfill on `ci_m118.test` and `ci_pg15.test`: filled 4,000 / 4,006, conflicts 0, second run 0.
- `test_governorate_admin_level.py`: 19/19 on upgraded and fresh sites (MariaDB 11.8 and PostgreSQL 15).
- Fresh-install full CI-order replay on MariaDB 11.8 and PostgreSQL 15: 83 modules, 511 tests, all exit 0.
- Root suite: 1,412 passed. Ruff 0.17.6: passes.

## Independent verification (added after the fix)

- `tools/verify_governorate_levels_iso.py` (pycountry ISO 3166-2, method independent of the derive tool): 4,007 rows, all valid ISO codes; 4,001 match ISO depth (3,587 at level 1, 414 at level 2); 6 unresolved; 0 mismatches. Output: `docs/hierarchy/level-1-iso-check.json`. This covers the 417 second-tier records (414 matched plus the 3 unresolved Kurdistan rows). It checks ISO structure only; it is not a per-record authoritative source.
- `docs/hierarchy/district-parent-reconciliation.json`: 126 rows. Structural checks pass: all parents exist in the reference data, recorded parent levels match, 0 reparented. Per-record authoritative verification: **0 of 126**. Not verified; needs sources per Morocco and Iraq record.
- Replays with the final code: fresh install, MariaDB 11.8 and PostgreSQL 15, 83 modules, 513 tests each, all exit 0 (`full_fresh_m118.log`, `full_fresh_pg15.log`).

## Gate status

Not closed. Still open: per-record authoritative verification of the 417 reclassifications and 126 districts; the 6 unresolved rows (Halabja and the Kurdistan and Caribbean cases); level-2 review; the existing-site GB-WSM row; and the MariaDB 11.8 fresh-versus-upgraded comparison.

## Not in scope of this proposal

- Level 2 population (locked until the level-1 gate passes).
- Installed-site deletion of legacy tables, which needs separate authorisation.
