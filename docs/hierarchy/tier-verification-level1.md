# Level 1 tier verification (second-tier Governorate records)

Status: **working record, gate still OPEN.** No shipped data has been changed by this document.
Scope: the 417 records with derived `admin_level = 2` (committed in `7515d49`) plus the 6 unresolved records.
Source priority: national legislation and official registers, then national statistical and geographic authorities, then official country datasets. ISO 3166-2 is corroboration only.

Machine-readable companion: `tier-verification-level1.json` (one row per country, with per-code lists).

## Important limits

- Per-record outcomes are assigned per **country**. A country outcome applies to every listed code of that country. Individual record checks against each official register are **not complete** (see "Not yet verified").
- Some primary texts could not be retrieved (fetch errors on `one.gob.do`, `collectivites-territoriales.gov.ma`). Those rows rest on search excerpts and are marked as such.
- Of the 417 records, none is individually verified against an official register yet. This record does not close the gate.

## Corrections to earlier working notes

| Earlier note | Correction | Basis |
|---|---|---|
| Morocco "Décret 2.15.10" | Governing decree is **n° 2-15-40 of 20 Feb 2015** (12 regions). The province/prefecture list is decree **n° 2-21-509 of 2 Jul 2021**. | Search excerpt of an official-source summary; collectivites-territoriales.gov.ma fetch failed (HTTP 500). |
| Equatorial Guinea "provinces are first-order" | **Withdrawn.** The UK FCDO factfile is not a Guinean source. INEGE (national statistics) gives 2 regions containing 8 provinces, which matches the derivation. | INEGE "Guinea Ecuatorial en Cifras 2022" (search excerpt); FCDO factfile. |
| Dominican Republic "provinces are first-level" | **Withdrawn as a conflict.** The 2024 Constitution, Art. 12, divides the state into a National District and regions, provinces and municipalities "que las leyes determinen", and says regions are made of provinces. This matches the derivation. Whether regions are a real administrative tier (they have no government) is **unresolved**: the enabling law was not retrieved. | Constitution of 27 Oct 2024, Art. 12 (official PDF, search excerpt). |

## Outcome per country

Outcomes: **CONSISTENT** (tier matches primary source), **CONSISTENT-PARTIAL** (tier matches, records incomplete), **CONFLICT** (tier contradicts primary source), **OUTDATED** (primary source changed after the data was built), **UNRESOLVED** (sources insufficient or conflicting).

| Country | Records (level 2) | Level-1 rows | Outcome | Primary source(s) | Discrepancy |
|---|---|---|---|---|---|
| ID Indonesia | 36 | 7 | **CONFLICT** | UU 23/2014 Art. 2(1), as quoted in search excerpts (faolex.fao.org, bkn.go.id). Primary PDF not fetched. | Law: the state is divided into provinces (*daerah provinsi*), which are divided into regencies and cities. Provinces are the first tier. The data places 36 provinces under 7 island groupings (`ID-SM`, `ID-JW`, ...), which are not administrative units. Proposed fix: provinces to level 1; groupings flagged as non-administrative. **Not applied.** |
| DO Dominican Republic | 31 | 10 | **UNRESOLVED** (provisionally consistent with Constitution Art. 12) | Constitution 2024, Art. 12 (primary). Wikipedia and a travel site (secondary, conflicting). `one.gob.do` fetch failed. | Whether the 10 regions (`DO-41`, `DO-38`, ...) are a legal administrative tier needs the enabling law. Not resolved. |
| GQ Equatorial Guinea | 8 | 2 | **CONSISTENT** (provisional) | INEGE 2022 (national statistics, search excerpt). Ley 4/2017 (creates Djibloho) not fetched. | UK FCDO factfile differs; not a Guinean source. |
| FJ Fiji | 14 | 5 | **CONSISTENT** (secondary only) | Wikipedia "Provinces of Fiji" and "Local government in Fiji". No official register retrieved. | None found. Needs official register. |
| BF Burkina Faso | 45 | 13 | **OUTDATED** | Décret N°2025-1012/PF/PRIM/MATM/MEF of 7 Aug 2025 (gouvernement.gov.bf, **fetched**): 17 regions, 47 provinces, 350 departments. Art. 2 creates provinces PDMG (Dyamongou) and PKPL (Karo Peli). Art. 3 creates regions Sirba, Soum, Sourou, Tapoa. Décret 2025-1003 renames provinces and regions. | Data has 45 provinces and 13 regions. Missing: 2 provinces and 4 regions. Level-2 tier is correct. Renames pending. Parent changes under Art. 6 and 7 need checking. **Not applied.** |
| MA Morocco | 62 | 12 | **CONSISTENT-PARTIAL** | Décret 2-15-40 (20 Feb 2015): 12 regions. Décret 2-21-509 (2 Jul 2021): province list. Summary sources: 75 prefectures and provinces (13 prefectures, 62 provinces). HCP census tables (cited in summary). | Tier correct. **13 prefectures are absent** (62 of 75). The 62 existing rows are checked against the count only, not individually. Morocco district audit is separate (Track 2). |
| PH Philippines | 82 | 17 | **CONSISTENT-PARTIAL** | PSA PSGC 3Q-2026 release (psa.gov.ph, **fetched**): 18 regions, 82 provinces, 33 HUCs at 30 Sep 2026. RA 12000 (Negros Island Region Act, 11 Jun 2024): creates the Negros Island Region (NIR), region code 18, including Negros Occidental, Negros Oriental and Siquijor. | 82 provinces match. **NIR (region 18) is missing from level 1.** Three provinces (`PH-NEC`, `PH-NER`, `PH-SIG`) need reparenting to NIR under RA 12000. `PH-14` is labelled ARMM and should be BARMM (RA 11054). **Parent changes not applied.** |
| IT Italy | 80 | 20 | **CONSISTENT-PARTIAL** | Constitution Art. 114 (senato.it, search excerpt): Republic made of Comuni, Province, Città metropolitane, Regioni, State. | Provinces (80) and 15 regions + 5 autonomous regions match the constitutional structure. **The 14 Città metropolitane are absent** as level-2 entities. Modelling choice needed for overlap with provinces. |
| ES Spain | 46 | 19 | **CONSISTENT-PARTIAL** | Constitution Art. 141 (La Moncloa, Junta Electoral Central): province is a local entity made of municipalities. Art. 143: autonomous communities (regional). | Spain has 50 provinces. 46 present. Four absent (`ES-LO`, `ES-MU`, `ES-O`, `ES-S`), which are provinces coextensive with single-province communities. **Modelling decision needed** (coextensive province). `ES-RI` mistyped as Province in an earlier revision, now level 1 (correct). |
| BE Belgium | 10 | 3 | **CONSISTENT** | Federal Constitution Art. 3 and 5 (const-court.be, **fetched** text): 3 Regions; Flemish Region has 5 provinces, Walloon Region has 5; Brussels has no provinces. Art. 6 and 7. | Tier and count match. Parent mapping per province not individually checked. |
| IQ Iraq (3 KR governorates) | 3 | — | **UNRESOLVED** (see unresolved table) | Constitution 2005 Art. 116–117 (recognised by search excerpts). Iraqi Law No. 7 of 2025 (Halabja), per Rudaw and Channel 8. | See unresolved table. |

Row counts above are from `governorates.json` (unchanged since `7515d49`; code HEAD is `0f434e3`) and match `tools/derive_governorate_levels.py --check`.

## The six unresolved records

| Code | Name | Current data | Country source | Proposed treatment | Status |
|---|---|---|---|---|---|
| IQ-AR | Erbil | level None, no parent | Constitution Art. 116–117 (KR recognised as a federal region); Kurdistan Region governorate list (Wikipedia, secondary) | Level 2, parent `IQ-KR`, since governorates in a region are sub-units of it. | **Proposed, not applied.** Needs the KRG's official governorate list. |
| IQ-DA | Duhok | same | same | Level 2, parent `IQ-KR`. | Proposed, not applied. |
| IQ-SU | Sulaymaniya | same | same | Level 2, parent `IQ-KR`. | Proposed, not applied. |
| NL-AW | Aruba | type Country, level None | Statute for the Kingdom, Art. 1: the Kingdom comprises Netherlands, Aruba, Curaçao and Sint Maarten. Aruba is a constituent country, not a Dutch subdivision. | Keep as country-level representation, not a Governorate tier. Not an admin-level record. | **Resolved as non-subdivision.** Needs a schema rule that excludes country-level rows from `admin_level` validation. |
| NL-CW | Curaçao | same | same | same | Resolved as non-subdivision. |
| NL-SX | Sint Maarten | same | same | same | Resolved as non-subdivision. |

Iraq also has **Halabja (IQ-HA)** missing from the data entirely. Law No. 7 of 2025 (published in the official gazette, 5 May 2025, per Rudaw) made it Iraq's 19th province. It should be added as a level 2 record under `IQ-KR` if the official Kurdistan membership confirms it. **Not applied.** The earlier note "Halabja status disputed" is outdated for the national law but still open for Kurdistan's own structure.

## Not yet verified

- Per-record check of all 417 records against official registers (only country-level outcomes above).
- Indonesia primary PDF of UU 23/2014; Dominican Republic enabling law (Ley 5220 and the 2024 territorial law); Equatorial Guinea Ley 4/2017 text; Fiji official register; Italy metropolitan list; Spain INE province codes; Morocco prefecture list (2-21-509 text).
- Morocco and Burkina Faso source fetches were partial or failed in places.
- Everything in the 126-district track (separate record).

## Decisions requested from the user

1. Indonesia: approve moving provinces to level 1 (36 records), with the 7 island groupings flagged as non-administrative. This is a shipped-data change and needs the gate record approval.
2. Burkina Faso: approve adding the 2 provinces and 4 regions from Décret 2025-1012 (new records, no deletion).
3. Philippines: approve adding the Negros Island Region (region 18) and reparenting 3 provinces (RA 12000). PH-14 label change ARMM to BARMM.
4. Morocco: approve adding 13 prefectures.
5. Iraq: approve the proposed level-2 treatment for IQ-AR, IQ-DA, IQ-SU under IQ-KR, and adding Halabja (IQ-HA).
6. Modelling decisions: coextensive provinces (ES), metropolitan cities (IT), constituent countries (NL-AW, NL-CW, NL-SX as non-subdivisions).

## Applied in this change (after the approved corrections)

Source of truth: `tools/derive_governorate_levels.py` (explicit, sourced `LEVEL_OVERRIDES`, `ADDITIONS`, `NOT_A_SUBDIVISION`, `GEOGRAPHICAL_GROUPINGS`). `--write` regenerates `governorates.json`; `--check` reports no difference. Derivation snapshot: pycountry 24.6.1 (`/tmp/fenv`). pycountry 26.2.16 gives the same result.

| Country | Change | Count after | Basis |
|---|---|---|---|
| ID | 36 provinces to level 1, no parent; ID-JK and ID-YO added at level 1 | 38 level 1 | UU 23/2014 Art. 2(1); ISO types Province, Capital district, Special region |
| ID | 7 ISO "Geographical unit" groupings: level unset, type kept, note "non-administrative" | 0 parents | ISO type; not parents of any administrative unit |
| DO | DO-01 National District added at level 1, no parent | 1 | Constitution 2024 Art. 12-13 (ISO parent DO-40 not used) |
| DO | 10 regions kept at level 1 | unchanged | Constitution Art. 12 (regions contain provinces). Planning vs administrative status: **still open** (enabling law not retrieved) |
| ES | ES-LO, ES-MU, ES-O, ES-S added at level 2 under ISO communities | 50 provinces | Constitution Art. 141; ISO type Province; coextensive provinces kept as administrative units (user decision) |
| MA | 13 prefectures added at level 2 (ISO type Prefecture) | 75 level 2 (62 Province, 13 Prefecture) | Decree 2-15-40; 2-21-509; ISO count 87 = 12 + 62 + 13 |
| IT | 14 metropolitan cities added at level 2 under ISO regions | 94 level 2 | Constitution Art. 114; Law 56/2014; ISO type Metropolitan city |
| NL | NL-AW, NL-CW, NL-SX typed "Constituent country of the Kingdom", level unset | 0 | Statute Art. 1. The Country model cannot express this, so a documented type distinction is used |
| IQ | unchanged | — | Pending KRG membership list (user condition) |

Morocco: 75 level 2 records now match the decree count. The prefecture names and parents were checked against the ISO snapshot, not each against the decree text (`2-21-509`) yet.

### Still open (not applied)

- **Italy, 12 units not added:** 6 free municipal consortia (Agrigento, Caltanissetta, Enna, Ragusa, Siracusa, Trapani), 2 autonomous provinces (Bolzano, Trento) and 4 FVG decentralised entities (Gorizia, Pordenone, Udine, Trieste). Special-status arrangements (Sicily, Sardinia, Trentino-Alto Adige, FVG) need primary sources before adding.
- **Burkina Faso:** not applied. The decree (2025-1012) creates provinces **PDMG** and **PKPL** and regions **RSRB, RSUM, RSRU, RTPA**, and changes parents in Art. 6-7. Neither the new units nor the sigles have ISO codes in pycountry 26.2.16, so a code system must be decided before anything is added. Adding the decree sigles as codes would be inventing codes; this needs a user decision.
- **Philippines:** not applied. Negros Island Region (RA 12000, region 18) has no ISO code. ISO's `PH-14` is ARMM, while PSGC numbers differ. The change to BARMM needs the PSA roster to confirm the code and membership.
- **Iraq:** IQ-AR, IQ-DA, IQ-SU stay unresolved until the KRG list confirms membership. Halabja: ISO has no `IQ-HA` (pycountry 26.2.16 lists 19 Iraqi entries, none HA), so it is **not added**.
- **Dominican regions:** planning vs administrative classification is open.

## Pack fix found by the test suite

`offline_data/world_pack_v1` labelled Liguria (`lvl 1`, ISO `IT-42`) with the pcode `IT-GE`. That code is the Genoa metropolitan city, so Ligurian points would have been filed under Genoa. The builder already has a `RECODED` table for this case; `("IT-GE", "Liguria"): "IT-42"` is added there. The shipped artifact was changed by the same single rename (serializer verified to reproduce the original bytes first) and the manifest was recomputed (sha256 `b3af9347cd5d7da9…`, bytes 6206849). Sites that imported the old pack are re-imported by `patches/v2_13/correct_world_pack_liguria.py`, which reuses `correct_world_pack_provinces`.

## JO-ZZ inventory (not deleted; site owner decision needed)

On `upg118.test` (MariaDB 11.8, upgraded from the v2.12.7 dump):
- Governorate `JO-ZZ`: owner `gd1@example.com`, source Manual, created 2026-12-22 04:20:37, country Jordan, admin_level 0 (unset), parent none.
- Child district `JO-ZZ-01` "Audit District": owner `gd1@example.com`, created 04:20:37.
- Places `PLC-0001` (owner `gd1@example.com`, data group GD, 30.123456, 36.654321) and `PLC-0002` (owner `gc1@example.com`, data group GC, 30.9, 36.2).
- No other table column holds `JO-ZZ` in the inventory query (13 `data_group` columns checked; districts 1 link, places 2 links).
- These rows are audit fixtures from the legacy dump. They are preserved, not shipped reference data, and not legitimate production data. Deletion on a real site needs site-specific authorization.
