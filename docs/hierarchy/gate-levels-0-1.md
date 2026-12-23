# Hierarchy gate record: levels 0 (national) and 1 (first-level)

**Status (2026-12-21): level 0 NOT CLOSED. Level 1 NOT CLOSED. Levels 2 and below are locked and were not implemented or populated.**

This record applies the formal completion gate from the hierarchy brief: ten
criteria per level, and a lower level stays locked until the one above passes
every mandatory criterion. Both levels fail, so nothing below them was started.

## Method

* Authoritative standard: **ISO 3166-1** (249 countries) and **ISO 3166-2**
  (5,046 subdivisions in 200 countries), taken from the `pycountry` distribution
  on PyPI, which redistributes the Debian `iso-codes` data (version 26.2.16).
* Bundled data: `siraj_research/setup/reference_data/countries.json` and
  `governorates.json`.
* Installed state: fresh-install replay sites on MariaDB 10.11 (`ci_mdb.test`)
  and PostgreSQL 15 (`ci_pg15.test`), queried directly.
* Reproduce the reference-data results with
  `tools/hierarchy_gate_audit.py --iso-dir <pycountry databases>`. The tool is
  read-only; its JSON output for this record is kept at `/tmp/audit/gate_audit.json` (scratch, not in the repository).

ISO 3166-2 does not say which of its entries is the first tier of a country.
Where that matters below, the tier is named as a finding to decide, not assumed.

## Level 0: national

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | Authoritative structure identified | Pass | ISO 3166-1, 249 codes |
| 2 | All required records present | Fail | Installed `Country` holds 250 rows: the 249 ISO codes plus `XK` (Kosovo). `XK` is not in `countries.json`, so the installed and bundled lists disagree. Measured: `tabCountry` on `ci_mdb.test`. |
| 3 | Geographic information verified or classified unavailable | Fail | No representative point is stored for any country (`Country` has no coordinate field). Whether any `Admin Boundary` level-0 rows exist was not checked. |
| 4 | Parent-child relationships valid | Pass | Countries are top-level; no parent field. |
| 5 | No unresolved structural defects | Fail | The `XK` entry is a non-ISO national record with no documented policy. |
| 6 | Integrated throughout the application | Partial | Codes and labels are used in forms; `XK` alias exists in `country_admin_config.py` (`COUNTRY_ALIASES`) only. |
| 7 | Relevant tests pass | Pass | 1,412 pytest tests, 79 JS tests, and the Frappe server suite on all four engines (see the release record). |
| 8 | Documentation and provenance complete | Fail | No official-name field; the source of the `countries.json` labels is not recorded per row. |
| 9 | No known issue undermines the next level | Fail | The `XK` row and the missing official names affect every level below. |
| 10 | Stable, reviewed implementation | Not assessed | Needs review after the items above are settled. |

Measured facts:

* Codes: 249 of 249 ISO codes present in `countries.json`; none missing, none extra.
* Alpha-3: all 249 agree with ISO.
* Labels: 47 differ from the ISO short name (for example `Bolivia` against
  `Bolivia, Plurinational State of`; `Russia` against `Russian Federation`). The
  labels are display names. ISO official names are not stored anywhere.

## Level 1: governorate / first-level subdivision

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | Authoritative structure identified | Partial | ISO 3166-2 identifies the subdivisions. It does not state the tier for every country. Per-country tier decisions are open (see below). |
| 2 | All required records present | Fail | Bundled table: 4,006 codes, all valid ISO codes, none invented. Installed table: 4,007 rows (see `GB-WSM`). For 23 countries, ISO codes are absent from the bundled table: 1,040 codes in total. Some of these are second-tier units, but the top tier was not verified for all 23. |
| 3 | Geographic information verified or classified unavailable | Fail | Installed: 4,002 of 4,007 rows have latitude and longitude `0, 0` and no bounding box. Only 5 rows carry coordinates: `IQ-AR` (36.3695, 44.1623), `IQ-BA` (30.2000, 47.3005), `IQ-BG` (33.3105, 44.4066), `IQ-KA` (32.4395, 43.8054) and `PS-TKM` (32.3264, 35.0840), all `Imported`. The 4,002 rows are not classified as unavailable; they hold placeholder zeros. |
| 4 | Parent-child relationships valid | Partial | Every governorate's country exists. No cross-country parent is stored. Tiers are mixed in four countries (below). |
| 5 | No unresolved structural defects | Fail | See the findings table below. |
| 6 | Integrated throughout the application | Partial | Forms, lists and the explorer use the table. The coordinate fill job `api/governorate_geo.py` was not run on the fresh replay sites. |
| 7 | Relevant tests pass | Pass | Same suites as level 0. No test asserts the tier of any Spanish, Italian or Philippine first-level unit, so the findings below pass the suite. |
| 8 | Documentation and provenance complete | Fail | The source of the bundled names and types is not recorded per row. `source_kind` is `Manual` for `GB-WSM`. |
| 9 | No known issue undermines the next level | Fail | Mixed tiers and missing coordinates would carry into districts. |
| 10 | Stable, reviewed implementation | Not assessed | Blocked by the items above. |

### Level 1 findings

| Finding | Evidence (ISO 3166-2 and bundled data) | Consequence |
|---|---|---|
| **Spain: two tiers in one table.** | ISO first tier: 17 autonomous communities and 2 autonomous cities. ISO second tier: 50 provinces. Bundled: 47 `Province` rows, of which `ES-RI` (La Rioja) is a community mistyped as a province, so 46 real provinces. Missing from the bundle: 4 provinces (`ES-LO` La Rioja, `ES-MU` Murcia, `ES-O` Asturias, `ES-S` Cantabria) and 1 community (`ES-NC` Navarra). 46 + 4 = 50 ISO provinces. | The level holds two tiers and is missing 1 community and 4 provinces. Needs a decision on how to split (below). |
| **Italy: regions and provinces in one table.** | Bundled `IT`: 15 Region, 5 Autonomous region, 80 Province. ISO also lists 14 Metropolitan city, 6 Free municipal consortium, 2 Autonomous province, 4 Decentralized regional entity, none bundled. | Mixed tiers, and 26 ISO first-level or second-level entries are absent. |
| **Philippines: regions and provinces in one table.** | Bundled `PH`: 17 Region, 82 Province. | Mixed tiers. |
| **Netherlands: national entities duplicated.** | Bundled `NL` contains `NL-AW` Aruba, `NL-CW` Curaçao and `NL-SX` Sint Maarten as type `Country`. Each is also a national record. | Duplicate entities across levels. ISO assigns these codes to the subdivision table, so the decision is which record is authoritative. |
| **Yemen: identical labels for two records.** | `YE-SA` "Sanaa" (Municipality) and `YE-SN` "Sanaa" (Governorate). | Ambiguous display; the codes are distinct and both are valid ISO codes. |
| **Slovenia and North Macedonia: first tier is the municipality.** | ISO 3166-2 lists only municipalities for `SI` (212) and `MK` (80). Bundled matches ISO. | Consistent with ISO, but not the national administrative structure for Slovenia, where statistical regions are not administrative. Needs a documented exception or a different model. |
| **`GB-WSM` (Westminster) in the installed table, not in the bundled data.** | ISO type: London borough, parent `GB-ENG`. Installed row (`ci_mdb`): country United Kingdom, `source_kind` `Manual`, owner `Administrator`, coordinates 0, 0. Its `creation` timestamp is 2026-12-23 04:22 UTC, later than the record date of 2026-12-21, so the row's origin or the site clock needs checking. The repository contains no reference to it. | Unexplained extra row. Second-tier unit in the first-level table. Origin not established. |
| **Type disagreement.** | `ES-RI` La Rioja: bundled `Province`, ISO `Autonomous community`. | Single data error; the audit found no other. |
| **Official names absent.** | 1,214 bundled English labels differ from the ISO names, including transliteration (`Abū Z̧aby` for `Abu Dhabi`). | Labels are display names. Official names need a field. |
| **Coordinates absent.** | 4,002 of 4,007 at `0, 0`. The fill job `api/governorate_geo.py` runs only when invoked explicitly; no install or migrate path calls it. | Level 1 geography is not verified. |
| **Countries with missing codes.** | 23 countries have ISO codes absent from the bundled table: AZ, BD, CV, CZ, DO, EE, ES, FR, GB, GN, GW, ID, IE, IS, IT, KN, LK, LT, MA, MH, MW, RS, UG. Their top tier is not yet verified against an authoritative source. | Gate criterion 2 cannot pass until each is decided. |

Several countries have more than one unit type at level 1 for legitimate reasons,
for example the United States (states, outlying areas and DC). The audit lists
91 such countries for review. Only the findings above are defects.

## Level 2 and below: locked

Not implemented, not populated, not changed. `districts.json` (1,350 rows, 21
countries) is shipped as it was. Its totals are corrected in
`docs/global-admin-hierarchy.md` and `docs/master-data.md` to the measured values.

## Decisions needed before level 1 can close

1. **Official names.** Store the ISO official name on each national and
   first-level record in a new field? This is a schema change (a patch and a
   backfill) and needs approval.
2. **`XK` (Kosovo).** Add it to the bundled `countries.json` as a documented
   non-ISO entry, or remove it from installed sites? The app already aliases it.
3. **Country coordinates.** Use a representative point per country (a new field,
   or `Admin Boundary` level 0)? Choose one.
4. **Spain, Italy, Philippines.** Option A: keep first-tier units at level 1 and
   move second-tier units to the district level when level 2 opens. Option B:
   keep the current table and flag each tier. Option A is the sequential rule.
   It changes shipped data and must be approved.
5. **Netherlands constituent countries.** Keep `NL-AW`, `NL-CW` and `NL-SX` as
   level-1 records, or treat them as national records only?
6. **Slovenia and North Macedonia.** Accept municipalities as the first level
   (ISO definition), documented as an exception? Or model municipalities as the
   local level and remove the first level for these two countries?
7. **Yemen labels.** Disambiguated display names for `YE-SA` and `YE-SN`. Which
   wording?
8. **`GB-WSM`.** Delete the installed row, or keep it as a second-tier record
   after level 2 opens? Its origin must first be traced on the site.
9. **Coordinates for level 1.** Natural Earth admin-1 at 10m (public domain) is
   the most likely source; the repository has 110m only. Downloading the 10m
   layer needs approval and a size check.
10. **Tier verification for the 23 countries** in the table above. This needs an
    authoritative per-country source (for example each country's statistics
    office or official gazette) for each one. Approve the sources before
    research starts.

## Changes made in this step

* `tools/hierarchy_gate_audit.py`: new read-only audit against ISO 3166-1 and
  3166-2. No dependency added.
* `docs/global-admin-hierarchy.md`, `docs/master-data.md`: corrected the bundled
  and installed counts to the measured values.
* This record.

No data, schema, seeder or DocType was changed.

## Closure

Level 0: **not closed.** Level 1: **not closed.** Level 2 and below: **locked.**
Re-open this gate after decisions 1–10 are answered and the corresponding work
is verified on MariaDB and PostgreSQL.

## Decisions received (2026-12-21)

* **Tier policy: option A (sequential tiers) approved** for decision 4 above.
  Approved in principle; not yet applied. Applying it changes shipped
  reference data and needs its own patch and tests, and level 1 is still not
  closed (criteria 2, 3, 5 and 8 are open).
* Other decisions 1–3 and 5–10: still open.
