# Upgrade and fresh-install evidence (code commit a79f465)

Scope: level-1 tier corrections (`e44d6d5`), gate-status note (`352563f`), and the
PostgreSQL upgrade fix (`a79f465`). Gate status: **open** (see `gate-levels-0-1.md`).

## 1. GitHub CI

| Commit | Job | Result |
|---|---|---|
| 352563f | CI, Dependencies | success |
| 352563f | Frappe v16 Integration | **failure**: `postgres 15` and `postgres 18` failed at "Upgrade a site from the last release and from V2.0.0"; the aggregator "Frappe v16 on every database" failed because `server-tests` failed. MariaDB 10.11 and 11.8 passed. GitHub job log archive was unavailable, so the step was reproduced locally (section 2). |
| a79f465 | CI, Dependencies | success (run 51418177501, 51418177468) |
| 741e5ad (a79f465 code + docs) | Frappe v16 Integration, all five jobs: mariadb 10.11, mariadb 11.8, postgres 15, postgres 18, Frappe v16 on every database | **success** (run 51420570532) |

## 2. Reproduction of the failed CI upgrade step (PostgreSQL)

Script `/tmp/audit/ci_upg_pg15.sh` (PG18: `ci_upg_pg18.sh`). Same sequence as `.github/workflows/server.yml` L205–235: site created on tag `v2.12.7`, `install-app`, app switched to HEAD (`git archive`), `clear-cache`, `migrate`, `set-config allow_tests`, then the four CI modules.

| Commit | Engine | Step | rc |
|---|---|---|---|
| 352563f | PG15 | migrate | 1 |
| 352563f | PG15 | test_meta_loads / test_record_rules / test_database / test_patches | 1 / 1 / 1 / 1 (not run: migrate failed first; the site is unusable) |
| a79f465 | PG15 | newsite / install-app / migrate / 4 modules | 0 / 0 / 0 / 0,0,0,0 |
| a79f465 | PG18 | newsite / install-app / migrate / 4 modules | 0 / 0 / 0 / 0,0,0,0 |

**Cause (verified from the failing traceback and the database).** `migrate` raised `ValidationError: Parent Governorate ES-RI must be in the same country at Admin Level 1`. The stored `ES-RI` row still had `admin_level = 0`. v2.12.7 wrote lowercase country codes on PostgreSQL, so `merge_duplicate_countries` merged 44 duplicate countries and reseeded geography. Reseeding inserted level-2 provinces under parents that the backfill had not yet levelled. The validator refused them correctly. MariaDB does not write duplicate countries, so this path does not run there.

**Fix (`a79f465`).** `merge_duplicate_countries` now runs the idempotent `backfill_governorate_admin_level` before reseeding. The later backfill patch is a no-op in the same run. Output on PG15: `filled 3465, inserted 576, unresolved 13, conflicts 0`; second run `filled 0, inserted 0`.

## 3. MariaDB 11.8: upgraded (v2.12.7 dump) vs fresh, same code (e44d6d5 / both sites)

Fresh site `ci2_m118.test` (CI-order replay, section 4); upgraded site `upg118.test` (`/tmp/audit/upg_final_m118.log`: restore rc=0, sync rc=0, migrate rc=0, clear-cache rc=0; `HEAD e44d6d5`).

| Item | Fresh | Upgraded | Difference / attribution |
|---|---|---|---|
| Tables (information_schema) | same list | same list | none |
| Governorate rows | 4,041 | 4,042 | `JO-ZZ` only: legacy audit row, preserved (not a code difference) |
| Governorate fields (code, country, admin_level_type, admin_level, parent_pcode, label_en) | identical | identical | except `JO-ZZ` |
| Relationship Type | 35 | 34 | `Test ISO_AFFILIATED` only: test-only vocabulary |
| Relationship Type Allowed Pair | 252 | 171 | 81 rows under `Test ISO_AFFILIATED`, which exists only on the fresh test site. The 171 pairs under the other 33 types are identical by parent. |
| Relationship rows | 0 | 2 | upgraded site's legacy test data |
| Data Group | GC, GD | GC, GD | identical |
| DocPerm (Governorate, Relationship, Relationship Type, Allowed Pair) | identical hash | identical hash | none |
| Legacy link tables | absent | absent | 14 removed (empty in dump) |

**Correction to the earlier notes.** `Other` is not test-only. It has 81 pairs on both sites, the same as the fresh site.

Not yet compared in this record: legacy row counts before migration beyond the 14 empty tables, and inverse mappings field-by-field. Those are open.

## 4. Fresh-install CI-order replay on e44d6d5

`/tmp/audit/full_fresh_m118.log` and `full_fresh_pg15.log`: `new-site`, `install-app`, `migrate`, `allow_tests`, `siraj_work_offline` and 82 test modules plus `natural_earth_vector_pack` (0 tests).

| Engine | Modules with rc≠0 | Tests |
|---|---|---|
| MariaDB 11.8 | 0 | 520 |
| PostgreSQL 15 | 0 | 520 |

Governorate tests (`test_governorate_admin_level`): 28/28 OK on `fresh-corr-m118.test` and `fresh-corr-pg15.test` (before the pack fix; the fix is covered by the root suite and the upgrade replay).

## 5. Root suite

`/tmp/v311/bin/python -m pytest tests` on e44d6d5: **1,412 passed** (`root_pytest_corr2.log`). The earlier failure (`test_world_pack.py::test_a_code_never_names_two_places`) is resolved. Ruff check on the repository: passed.

## 6. Not done (open)

- MariaDB 10.11 and PG18 fresh installs on a79f465 (only the CI job covers them).
- Full replay on PG18 fresh and MariaDB 10.11 upgrade on the final SHA.
- Browser checks for the Governorate change.
- Real-site inventory and authorization for the legacy table and GB-WSM/JO-ZZ operations.
- Per-record verification of 417 reclassifications and 126 district links (level 1 gate).
