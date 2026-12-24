# PR #31: final evidence and release-gate report (this pass)

Supersedes `release-readiness-2026-12-21.md` (SHA `79294e4`). Status vocabulary: PASSED (complete evidence exists), OPEN (work remains), BLOCKED (external or owner decision). READY is not used. Levels 0 and 1 remain OPEN. Level 2 and below are LOCKED.

## 1. Remote HEAD and CI

- Remote HEAD and local HEAD at report time: verified by `git fetch` and `git rev-parse` (see the commit that adds this file for the exact SHA; CI below is for the SHA recorded in the final message).
- Working tree: clean at each commit of this pass.
- Earlier CI (`79294e4`) was green but is superseded by the commits after it.
- CI for `3892f12`: **CI success** (run 51443954905, includes Static Validation, Dependencies success). **Frappe v16 Integration success** on MariaDB 10.11, MariaDB 11.8, PostgreSQL 15, PostgreSQL 18 (run 51443954875). Dependencies success (51443954912).
- CI for `c4a042d` failed on `Static Validation` (CRLF line endings in evidence CSVs). Fixed in `3892f12`. The `c4a042d` Frappe run was cancelled. Neither counts as evidence.

**Status: PASSED for `3892f12`.** Any later commit needs its own CI.

## 2. Level 0 code-level audit

- Country set: 249 ISO-equivalent records, identical codes. `XK` missing from the Country list but used by world pack, civil catalogue and country config; Kosovo governorate units filed under `RS-KM`. Recognition-sensitive decision: **owner decision required** (recommendation A in `level-0-audit.md`).
- Labels: 35 differ from ISO names (earlier figure of 47 not reproduced). Classified 16 / 15 / 4. Keep labels, add ISO names as aliases after a collision test. Not applied.
- Coordinates: Country DocType has no coordinate fields. Governorate coverage gap in §3.

**Status: OPEN.**

## 3. Zero-coordinate inventory (read-only)

- 5,544 records: 4,034 level-1/2 Governorates with (0,0) (map-required), 1,495 not required by current policy, 10 unlevelled (NL-AW/CW/SX and seven Indonesian groupings), 5 non-zero unverified. 0 invalid, 0 NULL.
- Sentinel handling is correct in the main paths (`map_point`, geo fill, location cascade, map search, JS `isZero`). Two gaps: `geo_hierarchy` fill ignores origin confirmation; `world_pack` writes 0 for a missing centroid. `geo_package` Gazetteer filter is latent.
- Artefacts: `zero-coordinate-inventory.md`; `evidence/zero-coordinate-records-ci2-2026-12.csv`.
- Earlier note of 4,002 was out of date.

**Status: inventory PASSED (bench site); remediation OPEN.** No bulk update performed.

## 4. Level-1 country-by-country

| Country | Status | Evidence / open work |
|---|---|---|
| Philippines | OPEN | Record-level: 18/18 regions, 82/82 provinces match PSA 3Q-2026 on level and parent (after 3 parent corrections). PSA sign-off outstanding. |
| Iraq | OPEN | Gazette 4824 / Law 7 of 2025 confirmed by MoJ announcement. Gazette PDF not retrieved. Decree number unresolved (sources give 17, 19, 21). KRG boundary decision not found. 18 district links not individually verified. IQ-HLB has no geometry (retained, approved). |
| Burkina Faso | OPEN | 17 regions and 47 provinces match Décret 2025-1012 Annexe II. Names and renamings in the test. Identifier provenance recorded (approved sigles). No boundary geometry for 2025 units. Not verified on PostgreSQL 15 or MariaDB 10.11. |
| Morocco | OPEN | 108 district-parent links not individually verified. 75 level-2 units have no pack geometry. |
| Italy | OPEN | 12 special-status units not resolved with legal sources. 92 world-pack conflicts unverified by boundary. IT-GE and IT-SU have no geometry. |
| Dominican Republic | OPEN | Planning/statistical vs administrative regions not resolved. DO-07 polygon identity mismatch ("La Estrelleta" vs "Elías Piña"). |
| Spain, Belgium, Equatorial Guinea | OPEN | Conflicts classified; boundary identity not verified; GQ-DJ has no geometry. |
| Indonesia (seven groupings) | OPEN | Groupings ID-JW, KA, NU, ML, SL, SM, PP documented as unlevelled. Representation as non-administrative entities not decided. |
| Netherlands (NL-AW, CW, SX) | OPEN | Documented as constituent countries (Statute Art. 1), no level. Decision on representation pending. |

**Status: OPEN for every country.** Level 1 cannot close.

## 5. Original 417 records

- Mechanical reconciliation: all 417 assigned a level and parent (381 level 2, 36 level 1). Per-record evidence: `evidence/reconcile-417-records.csv` (417 rows: source basis, mechanical check = pass, substantive verification = NOT PERFORMED, result = classified from country-level instrument).
- Substantive verification: not performed for any record.

**Status: mechanical PASSED; verification OPEN.**

## 6. 126 district links

- 0 reparented. 108 Morocco, 18 Iraq. Not individually verified.

**Status: OPEN.**

## 7. World-pack conflicts

- 316 conflicts, all "stale level and parent". Classification: 270 valid polygon by name (boundary not verified), 45 Burkina Faso polygons no longer reliable for current units (kept as historical; never answer as current), 1 identity unconfirmed (DO-07). 99 reference level-2 units have no pack polygon (Morocco 75, Fiji 14, Philippines 4, Italy 2, Burkina Faso 2, Equatorial Guinea 1, Iraq 1).
- Runtime alignment is an interim safeguard. Resolver entry points tested: `_load_trees`, `_world_units`. Fallback paths: not all covered (see §12).
- Packs not regenerated (approved decision).
- Evidence: `evidence/world-pack-conflicts-2026-12.csv`; proposal: `world-pack-remediation-proposal.md`.

**Status: classification PASSED; remediation OPEN.** The 316 are not resolved.

## 8. JO-ZZ read-only investigation

- Unverified legacy/manual site record with audit/test provenance (AUDIT-JO dataset, example.com accounts, placeholder coordinates, generic label). Not an ISO subdivision of Jordan. Not in reference data. Created 2026-12-22 04:20 (one day after today; anomaly). No version history. Two Places in Data Groups GD and GC. No relationship references.
- Preserved. Not deleted, merged, reclassified or moved. Kept out of fresh-install reference data.
- Real-site use: cannot be determined here.

**Status: investigation PASSED (upg118.test); real-site remediation BLOCKED (owner approval).**

## 9. Fresh-install and upgrade matrix

| Database | Fresh install | Upgrade from v2.12.7 and V2.0.0 (CI) | Repeat migration (local, this SHA) | Schema/permissions/Data Group comparison (this SHA) |
|---|---|---|---|---|
| MariaDB 10.11 | CI success | CI success | not run | not run |
| MariaDB 11.8 | CI success | CI success | rc=0 (ci2_m118, 79294e4 code) | not run |
| PostgreSQL 15 | CI success | CI success | not run | not run |
| PostgreSQL 18 | CI success | CI success | not run | not run |

CI covers: install, server tests, upgrade from the last release and from V2.0.0 followed by four test modules, backup/restore/reinstall with `compare_sites.py`.

**Status: OPEN.** Exact-SHA CI passed; local repeat migration on three engines and the fresh-vs-upgraded comparison on this SHA are not done.

## 10. Dynamic Link permission assessment

- Affected: Relationship subject/object (scoped), Admin Boundary linked_hierarchy (reference). Enforcement is application-owned (`permissions.py`, `validate_same_data_group_links`). Tests exist (`test_07`, `test_21`, relationship enforcement).
- No exploit found in write or read paths. Residual: pre-HD-4 rows on real sites are not audited.

**Status: PASSED for write and read paths; residual audit OPEN.**

## 11. Dependency advisories

- npm (lockfile): `npm audit --package-lock-only` reports 0 vulnerabilities.
- MapLibre GHSA-jrc7-96c5-q579 (< 5.24.1; >= 6.0.0 <= 6.4.0): vendored bundle is 5.24.2. Not affected.
- parse5 GHSA-wp8c-jm64-5g84 (7.0.0 to < 8.1.1): locked 8.1.1. Not affected. jsdom is a dev dependency only.
- Python dependencies: not audited in this pass.

**Status: npm and vendored JS PASSED; Python dependencies OPEN.**

## 12. Legacy PostgreSQL failure

- Original log kept (`t_legacy_pg.log`): 2 failures on a leftover legacy-table state.
- Reproduction: 5 clean runs pass (11/11). Seeded leftover table fails a different test (exact-count assertion). Confirmed hermeticity defect in `test_guard_refuses_and_changes_nothing_when_legacy_rows_exist`.
- Original cause not established (migration log timeline conflicts). Not claimed fixed.

**Status: OPEN.** Test fix needs review. Not suppressed.

## 13. Remaining release blockers

1. Level 0: XK representation (owner decision), label aliases, country coordinate store decision.
2. Level 1: every country in §4; 417 substantive verification; 126 district links; 316 world-pack boundary verification; PSA sign-off; Iraq primary sources and KRG roster; Morocco 108 links; Italy 12 special-status units; DR region classification; null-record representation.
3. Zero-coordinate remediation (two code gaps; Gazetteer filter) and coverage standard.
4. Upgrade matrix: local repeat migration on PostgreSQL 15/18 and MariaDB 10.11 on this SHA; fresh-vs-upgraded comparison.
5. Dynamic Link residual audit on real sites; regression test for Dynamic Link coverage.
6. Python dependency audit.
7. Legacy PostgreSQL hermeticity fix review.
8. Real-site inventories (GB-WSM, Liguria/Genoa, JO-ZZ): read-only, then owner decisions.
9. Owner decisions: pack regeneration after boundary verification; JO-ZZ handling; XK; label naming policy.

Not done in this pass: merge of PR #31, tagging `v2.13.0`, level-2 hierarchy, real-site cleanup. Each requires explicit owner authorization.

## Milestone update: coordinate pair contract (`836f417`)

- Remote and local HEAD: `836f417` (branch `arena/8cd7eab2-siraj-research`). CI runs on this exact SHA: CI 51457841452, Dependencies 51457841436, Frappe v16 Integration 51457841401, all success (`gh run watch --exit-status`).
- Change: one pair contract (`utils.coordinates.usable_pair` / `pair_state`) now governs `geo_hierarchy` fills, `governorate_geo` predicates, `world_pack._correct_copies`, `geo_import`, `geo_resolve`, `geo_package` and the `clear_private_points` patch (which now also resets `coordinate_origin_confirmed`).
- Tests: root `tests/` 1476 passed (`836f417` tree). Bench on `ci2_m118.test`: `test_coordinate_pair_writes` 9 OK; `test_patches` 12 OK; `test_coordinate_resolution` 19 OK; `test_governorate_admin_level` 44 OK; `test_hierarchy_cascade` 5 OK; `test_geo_doc_events` 8 OK.
- Test doubles completed without loosening assertions: `tests/test_geo_hierarchy.py` (`_Doc.get` default), `tests/test_world_pack_import.py` (`get_column_type`). The removal assertion now includes the origin reset `coordinate_origin_confirmed: 0`, which is the intended new behaviour.
- Not yet covered: a bench test for `geo_package._pack_places` filtering; a fail-before-fix demonstration for the new bench tests; the full bench matrix (MariaDB 10.11/11.8, PostgreSQL 15/18) has not been rerun on `836f417`. Gates stay OPEN until the matrix is rerun on the final candidate.
- Finding: `tests/test_world_pack_import.py` was order-dependent before this change (it fails in isolation at HEAD, 7 failed, because `offline_admin` binds `frappe` at import time). The fixture now supplies the missing DB method; the root cause of the order dependence is not fixed.

## Final handoff (this pass)

Gate statuses use PASSED, OPEN or BLOCKED only. Green CI alone is not READY.

### Coordinates (items A and E of the owner brief)

- PASSED for the scope demonstrated: pair contract applied to geo_hierarchy fills,
  governorate predicates, `world_pack._correct_copies`, geo_import, geo_resolve, geo_package,
  map_search centroids and the Gazetteer anchor, and the clear_private_points patch.
- Fail-before/fix-after: `docs/hierarchy/evidence/coordinate-fix-before-8895b4b.json` and
  `coordinate-fix-after.json`, produced by `tools/coordinate_fix_probe.py` on the pre-fix
  commit and the fixed tree. Three behaviours changed: a confirmed origin was overwritten;
  a copied centre was cleared without resetting the origin flag; a real single zero counted
  as empty. Two other scenarios behaved the same before and after and guard regressions only.
- Bench tests: `test_coordinate_pair_writes` 11; `test_patches` 13; `test_coordinate_resolution`
  19; `test_governorate_admin_level` 44; `test_hierarchy_cascade` 5; `test_geo_doc_events` 8.
- Corrected tests that pinned the defect: `tests/test_geo_coverage_fallback.py` (centroid
  per value replaced by per pair; Gazetteer filter no longer per value).
- Plan and remaining resolver limits: `world-pack-boundary-verification-plan.md`.

### Test isolation (item B)

- PASSED for `test_world_pack_import.py`: offline_admin and geo_import are bound to the fake
  frappe through monkeypatch (restored at teardown). Ordering runs: alone 11 passed; with
  test_offline_admin in either order 54 passed; 5-file mix 89 passed; full root 1498 passed.
- OPEN for the legacy PostgreSQL test: see `legacy-pg-investigation.md`. The demonstrated
  defect (absolute count) is fixed; 5 of 5 clean reruns pass; the original two failures are
  not reproduced and their cause is unexplained.

### Level 0 (item C)

- OPEN. Aliases PASSED for scope: 210 aliases for 191 codes, 0 rejected, 35 of 35 label
  differences covered, 19 pure and 5 bench tests. Kosovo representation preserved and
  documented (`level-0-closure.md`). Coordinates not populated; coverage proposal awaits
  approval (`coordinate-coverage-proposal.md`).

### Level 1 (item D)

- OPEN. No new record-level verification was performed in this pass. The 417 reconciliation,
  126 district links, Morocco 108 links and 75 missing geometries, Iraq 18 district links and
  KRG roster, Italy 12 special-status units, DR planning vs administrative regions, Spain,
  Belgium, Equatorial Guinea remain unverified at record level. Philippines remains
  PSA-compared (18/18 regions, 82/82 provinces) with sign-off outstanding.

### World packs (item E)

- OPEN. Neither pack regenerated. Classification retained: 316 conflicts, 99 missing
  geometries, 270 name-consistent polygons not boundary-verified, 45 Burkina Faso polygons
  not usable for current units, DO-07 unresolved.

### Four-database matrix (item F)

- Repeat migration on the candidate tree, two runs per site, exit status 0 for every run:

| Engine | Version (read from the running site) | Site | migrate #1 | migrate #2 |
|---|---|---|---|---|
| MariaDB | 10.11.20-MariaDB | ci_mdb.test | 0 | 0 |
| MariaDB | 11.8.9-MariaDB | ci_m118.test | 0 | 0 |
| PostgreSQL | 15.20 | ci_pg15.test | 0 | 0 |
| PostgreSQL | 18.4 | ci_pg18.test | 0 | 0 |

- All four sites report 250 Country rows and 4,050 Governorate rows.
- OPEN: fresh-versus-upgraded schema, permission and Data Group comparisons were not run for
  this candidate. They need new fresh and upgraded sites built from the exact candidate SHA.
- The MariaDB 10.11 server (port 3307) was down at the start of this pass and was restarted
  with its own configuration (`/tmp/mdb/my.cnf`).

### Historical data and permissions (item G)

- BLOCKED: no authorised real-site access exists in this environment. Read-only inventories of
  GB-WSM, Liguria/Genoa and JO-ZZ on a real site are not performed.
- OPEN: Dynamic Link cross-group regression tests for existing links are not added in this pass.
  The assessment is in `dynamic-link-permission-assessment.md`.

### Dependency audit (item H)

- PASSED for the declared offline set (`requirements-offline.txt`, CI equivalent): no known
  vulnerabilities.
- OPEN for the Frappe v16.65.0 transitive set (not audited).
- Findings and decisions in `dependency-advisory-audit-2026-12.md`: pillow CVE-2026-137940
  (no fixed version published; the vulnerable `ImageMath` operation is not used); setuptools
  66.1.1 advisories (build tooling; 84.1.0 covers all listed fixes; CI upgrade needs a run).

### Owner decisions still needed

1. Coordinate storage for Country: option A (derive from a linked level-0 polygon; recommended),
   B (new fields) or C (new table). Also approve the provenance and coverage standard.
2. Kosovo: approve the neutral identifier strategy for new records. Separately decide whether
   `RS-KM` records are re-parented; that needs site-specific approval.
3. pillow advisory: accept the risk until a fixed release exists, or pin an alternative.
4. setuptools: approve upgrading the CI tooling to 84.1.0 or later.

### Not done (explicit)

- No merge of PR #31. No tag `v2.13.0`. No level-2 work. No legacy pair migration. No pack
  regeneration. No destructive real-site action. No bulk coordinate population.

### CI and exact SHA record (this pass)

- Code candidate: `c32251d` (local = remote). Tree clean at that commit.
- CI on `c32251d`: CI 51473785794 success; Dependencies 51473785793 success;
  Frappe v16 Integration 51473785803 success (all DB jobs, `gh run watch --exit-status`).
- Repeat migration on the `c32251d` tree: `ci_mdb.test`, `ci_m118.test`, `ci_pg15.test`,
  `ci_pg18.test`; two runs each; all exit 0.
- Root suite on `c32251d`'s code: 1498 passed. Ruff, `git diff --check`: clean.
- This section is a documentation-only commit after `c32251d`. Its own CI run is cited in the
  handoff message for the final HEAD.
