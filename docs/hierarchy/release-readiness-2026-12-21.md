# Release readiness: PR #31, branch `arena/8cd7eab2-siraj-research`

Date: 2026-12-21. Current SHA: `3a30462` (pushed). Base `main` `8e345272` (v2.12.7).
Overall: **NOT READY. Levels 0 and 1 remain OPEN.** Level 2 and below are locked. PR #31 is not merged. Tag `v2.13.0` is not created. Both need explicit owner authorization.

## CI on the current SHA

| SHA | Workflow | Result |
|---|---|---|
| `3a30462` | CI (run 51433061748) | success |
| `3a30462` | Dependencies (51433061596) | success |
| `3a30462` | Frappe v16 Integration (51433061698) | success: MariaDB 10.11, MariaDB 11.8, PostgreSQL 15, PostgreSQL 18 |
| `51dadde` | CI, Frappe | cancelled (superseded by `3a30462`). Not evidence. |
| `cff3168`, `67231dd` | Frappe v16 Integration | cancelled. Not evidence. |

Earlier green runs (`2a7b207`, `41065fa`) verify those SHAs only.

## Gate status

Status key: PASSED = evidence complete on the current SHA. OPEN = evidence incomplete. BLOCKED = a known defect or missing input prevents closure.

### Level 0: country

| Gate | Status | Evidence / gap |
|---|---|---|
| Installed Country set = ISO 249 + `XK` (250) | OPEN | Bundled `countries.json` has 249 rows, no `XK`. |
| Country labels against ISO short names | OPEN | 47 labels differ. |
| Representative coordinates | OPEN | Not provided. |

### Level 1: geography

| Gate | Status | Evidence / gap |
|---|---|---|
| Coordinates on all units | OPEN | 4,002 rows at (0,0); 5 real. |
| Philippines (PH) | OPEN | PSA record-level comparison complete: 18/18 regions, 82/82 provinces match on level and parent (`docs/hierarchy/evidence/psa-compare-3q2026.json`, enforced by `tests/test_psa_philippines.py`). Three parents corrected (Lanao del Norte to Region X; Sarangani and South Cotabato to Region XII). PSA sign-off still pending. |
| Iraq (IQ) | OPEN | Primary sources not retrieved. Gazette 4824 / Law 7 of 2025 confirmed by MoJ announcement. Decree number unresolved (17 / 19 / 21 in sources). KRG boundary decision (Law Art. 2) not found. 18 district links not individually reviewed. Halabja retained as `IQ-HLB` (approved), no geometry. |
| Burkina Faso (BF) | OPEN | 17 regions and 47 provinces match Décret 2025-1012 Annexe II. No boundary geometry (`historical_geometry`). Not verified on PG15 or MariaDB 10.11. |
| 417 ISO second-tier records | OPEN | Classified by country-level instruments only. Not verified record by record (`docs/hierarchy/reconcile-417.json`). |
| 126 district links | OPEN | Reviewed; 0 reparented. Not verified. |
| Italy: 12 units | OPEN | Not verified. |
| Dominican Republic: region classification | OPEN | Constitution Art. 12 text only; `one.gob.do` fetch failed. |
| Indonesia, Morocco, Spain, Belgium | OPEN | Secondary or constitutional sources. Record-level checks not done. |
| 10 null-level records (7 ID groupings, NL-AW/CW/SX) | OPEN | Unassigned. |
| Offline pack compatibility | OPEN | `world_pack_v1`: 2,998 compatible; 316 level conflicts (pack level 1, reference level 2) handled at resolution time (`reference_alignment.py`, commit `cff3168`). Pack regeneration still undecided. `admin_pack_v1`: 3 IQ conflicts, 3 null-level records. |
| Alias ambiguity (12 same-level, 12 cross-level) | OPEN | Guard implemented and unit-tested; mutation-checked. Frappe-backed replay not yet run. Same-level keys pinned by `KNOWN_SAME_LEVEL_COLLISIONS`. |
| Resolution (offline) | PASSED on `ci2_m118.test`, pre-PH-fix | BF-SOM centroid returns country BF; IT-42 resolves Liguria at level 1; root `tests/` 1,443 passed at `cff3168`. Re-run on `3a30462` is covered by CI. |

### Migrations and database matrix

| Gate | Status | Evidence / gap |
|---|---|---|
| Upgrade v2.12.7 to final SHA, MariaDB 10.11 | OPEN | Verified at `2a7b207` (rc=0). Not re-run on the final SHA. |
| Upgrade v2.12.7 to final SHA, MariaDB 11.8 | OPEN | Verified at `e44d6d5` (rc=0). Not re-run on the final SHA. |
| Upgrade v2.12.7 to final SHA, PostgreSQL 15 and 18 | OPEN | Verified at `a79f465` / `741e5ad`. Not re-run on the final SHA. |
| Fresh install, four database targets | PASSED on `3a30462` | Frappe v16 Integration success on all four. |
| Repeat migration (idempotent) | PASSED on `ci2_m118.test` | Philippine patch: 3 rows updated, second run no-op. |
| `test_legacy_pair_removal` on PostgreSQL | OPEN | Two failures in the original run; log not kept. Reruns (`legacy_pg_rerun_{1,2}.log`) both show 11/11 OK. Original cause unexplained; not reproduced. |
| Real-site legacy-table impact | OPEN | Not inventoried. |
| Migration and generator safety review (including `RETIRED_CODES`) | OPEN | Not completed. |

### Non-geography release gates

| Gate | Status | Evidence / gap |
|---|---|---|
| Root test suite | PASSED at `cff3168` (1,443) | Re-run on `3a30462` through CI. |
| Real-site data safety | PASSED for the actions taken | No deletions on real-site data. `JO-ZZ`, `JO-ZZ-01`, Places `PLC-0001`/`PLC-0002` and Data Group links preserved. |
| GB-WSM | OPEN | Creation refused in `upsert_level`. Existing-site inventory not done. |
| Liguria / Genoa links | OPEN | `IT-GE` corrected to `IT-42`. Existing-site inventory not done. |
| JO-ZZ decision | OPEN | Owner decision needed. Survival through upgrade is not evidence of legitimacy. |
| Frappe permissions (Dynamic Link) | OPEN | User Permission does not cover Dynamic Link fields (Frappe v16.67.1). Mitigation not decided. |
| Browser verification | PASSED (partial) | Entity Relationships panel verified on `pairs-m118.test`. |
| Dependency and security advisories | OPEN | MapLibre < 5.24.1 (GHSA-jrc7-96c5-q579); parse5 via jsdom (GHSA-wp8c-jm64-5g84). Not assessed against the lockfile. |

### Release actions (blocked on owner authorization)

| Action | Status |
|---|---|
| Merge PR #31 | BLOCKED: awaiting explicit owner authorization. |
| Tag `v2.13.0` | BLOCKED: awaiting explicit owner authorization. |
| Level 2 hierarchy | LOCKED. |

## Corrections made in this session

- Philippines: the reference had three provinces under the wrong region (PH-LAN, PH-SAR, PH-SCO). Corrected by sourced override, not by ISO parent.
- Iraq: the decree number in working notes ("21/2025, Gazette 4825") is not supported by any retrieved source. Recorded as unresolved in `docs/hierarchy/evidence/iq-halabja-sources-2026-12.md`.
- Earlier Frappe runs for `67231dd` and `cff3168` were cancelled, not passed. They are not counted.

## Next steps (in order)

1. Compare the 417 ISO second-tier records and 126 district links one by one; record a source for each row.
2. Read the Iraq Gazette 4824 PDF and the KRG boundary decision; resolve the decree number.
3. Re-run the upgrade matrix on `3a30462` (MariaDB 10.11, 11.8, PG15, PG18).
4. Capture a reproduction of the `legacy-pg` failure or document it as a flake with evidence.
5. Frappe-backed replay of the alias guard.
6. Coordinates for the 4,002 (0,0) rows, and the `XK` Level 0 gap.
7. Owner decision on pack regeneration for the 316 conflicts, and on JO-ZZ.
