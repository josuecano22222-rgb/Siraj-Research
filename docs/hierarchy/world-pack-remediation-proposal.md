# World-pack conflicts: classification and remediation proposal

Date: 2026-12-21. Evidence: `docs/hierarchy/evidence/world-pack-conflicts-2026-12.csv` (316 conflicts + 99 missing-geometry rows). Compatibility report: `docs/hierarchy/pack-reference-compat.json`.

Decision (approved): do not regenerate either pack yet. Keep the packs and the resolution-time compatibility handling (`reference_alignment.py`, commit `cff3168`) as an **interim safeguard only**. The 316 conflicts are **not resolved** by that safeguard.

## Shape of the conflicts

All 316 are the same shape: pack level 1 under the bare country code, reference level 2 under a region or province parent. Every conflict has both `level` and `parent` stale. No conflict is level-only or parent-only.

Name-consistency (first identity check, not a boundary check): 287 match the reference label or an alias; 28 differ only by language or spelling (endonyms, transliterations); 1 (`DO-07`) is a real mismatch.

## Classification

| Class | Count | Basis |
|---|---|---|
| A. Valid polygon, stale level only | 0 | None found |
| B. Valid polygon, stale parent only | 0 | None found |
| C. Valid polygon, both level and parent stale | 270 | Name matches (287 total minus BF and DO-07), boundary **not verified** |
| D. Polygon identity valid, current boundary changed | 0 verified | Candidates to check: PH provinces created or moved since the pack source; IT Sardinia (2016); not verified |
| E. Polygon no longer reliably identifies a current unit | 45 (BF) + 1 (DO-07, identity unconfirmed) | BF: 2025 reorganisation; DO-07 name mismatch |
| F. Missing or unsupported geometry | 99 | Reference level-2 units with no pack polygon (see below) |

Note: the earlier split into "IT 92, PH 78, ES 50, DO 31, BE 10, GQ 7, IQ 3, BF 45" is unchanged. The per-country class rows are in the CSV.

## Missing geometry (class F, 99)

| Country | Missing units | Count |
|---|---|---|
| Morocco (MA) | Provinces and prefectures, reference level 2 | 75 |
| Fiji (FJ) | FJ-01 to FJ-14 (divisions) | 14 |
| Philippines (PH) | PH-DVO, PH-MGN, PH-MGS, PH-DIN | 4 |
| Italy (IT) | IT-GE (Genoa), IT-SU (Sud Sardegna) | 2 |
| Burkina Faso (BF) | BF-PKPL, BF-PDMG (2025 provinces) | 2 |
| Equatorial Guinea (GQ) | GQ-DJ | 1 |
| Iraq (IQ) | IQ-HLB (Halabja) | 1 |

Fabrication is not permitted: no replacement polygons. These need an authoritative boundary source, or they stay absent with a documented gap.

## Country-by-country remediation

| Country | Conflicts | Class | Authoritative boundary source (to obtain) | Expected work | Migration implications | Tests required |
|---|---|---|---|---|---|---|
| IT | 92 | C (identity by name; 10 endonym pairs) | ISTAT administrative boundaries (current), Law 56/2014 province list | Verify each polygon against ISTAT by code; correct level/parent at runtime via reference; add IT-GE, IT-SU geometry if sourced | Level/parent corrections are reference-side; no row rewrite | Per-code polygon identity test; coverage test; metropolitan city cases |
| PH | 78 | C (77 name-consistent; PH-MOU label) | PSA PSGC 3Q-2026 (names and codes checked, see `psa-compare-3q2026.json`); PSA boundary files for geometry | Confirm polygon identity for 78 provinces; add four missing provinces only from a sourced boundary | PH parents already verified by record (82/82) | Polygon-to-PSGC identity test; missing-province gap test |
| ES | 50 | C (38 name-consistent; 12 Catalan/Basque/Galician names) | INE codes and the Constitution Art. 141 province list; IGN boundaries | Verify polygon by INE code; keep local-language labels as aliases | Levels already in reference | Identity test by INE code |
| DO | 31 (30 + DO-07) | C (30); E (DO-07) | ONE / ONE-IDM boundaries; the region classification is itself open (see Level-1 plan) | Resolve DO-07 identity first (pack "La Estrelleta" vs reference "Elías Piña") | Region classification affects parents; defer until the planning/administrative question is decided | DO-07 identity test; region classification test |
| BE | 10 | C (7 name-consistent; 3 Dutch/French labels) | Statbel NIS codes; Constitution Arts. 3, 5 | Verify polygon by NIS code; Brussels stays outside provincial division | Parents already in reference | Identity test by NIS code |
| GQ | 7 | C (all name-consistent) | INEGE; no boundary source found yet | Obtain boundary source before any correction | Only 2 regions and 8 provinces (INEGE) | Identity test once sourced |
| IQ | 3 | C (2 name-consistent; IQ-SU spelling) | Official KRG list (not retrieved); Gazette 4824 (not retrieved) | Confirm the 3 Kurdistan polygons; IQ-HLB geometry absent | Mixed-tier model is an application convention (approved), not legal classification | Kurdistan membership test once the roster is sourced |
| BF | 45 | E: pre-2025 polygons | Décret 2025-1012 (roster, retrieved); no boundary geometry for the 2025 units | Keep historical_geometry; do not generate current answers from these polygons | Historical data preserved; no current answers | Test that BF polygons never answer as current (exists: `cff3168`) |

## Classes not found

- Class A and B: none in this pack. Any future level-only or parent-only conflict must be classified and tested separately.
- Class D: not verified for any unit. Requires boundary sources, not name checks.

## Recommendation

1. Keep the interim safeguard. Extend its tests to the fallback paths listed in the remediation plan (the resolver entry points).
2. Obtain boundary sources for IT, PH, ES, BE; verify identity by official code. Only then decide regeneration.
3. Do not regenerate the packs until class C is verified. This is a new owner decision if the verified result differs from the interim safeguard.

Status: OPEN. The 316 conflicts are classified but not resolved.
