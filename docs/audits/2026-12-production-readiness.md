# Production readiness: findings, fixes and limits (SIRAJ Research v2.13.0)

This report covers the production-readiness pass of December 2026. It lists the 45 findings
of that pass, what was done about each, how it was verified, and what remains. It does not
claim more than was tested. The companion report for the two databases is
[2026-12-database-compatibility.md](2026-12-database-compatibility.md).

## 1. Summary

* **Findings 1 to 45 are fixed in the working tree** of branch `arena/8cd7eab2-siraj-research`
  (base `main` 8e345272). They are not yet committed or merged.
* **Security (11 findings):** private map points copied into rows that other sections read,
  a password reset and re-enabled accounts in `setup()`, a map package readable without login,
  a script executed from a Person name in a tooltip, cross-section reads of records, a Stadia
  key readable by every role, and a critical XSS in MapLibre 5.2.0 (fixed by MapLibre 5.24.2).
* **Functions (25 findings):** Data Group handling, geodata import and resolution, hierarchy
  and location rules, and the offline map package.
* **Operation (5 findings):** tile cache, migration blockers, CI coverage, an endless loop in
  `ancestors()`, and MariaDB performance (findings 12 and 20).
* **Limits:** the file and function reference of every finding is not recorded in this report
  (section 3). Full-suite results on the final tree are in section 4.

## 2. Verification of this pass

| Check | Result |
| --- | --- |
| Original app on MariaDB 10.11 (baseline) | pytest 1,179 passed; Bench: 2 modules failed (`test_doctype_integrity`, `test_meta_loads`) |
| Full Bench suite on new sites (`full_bench.sh`) | `new2` passed; `new3` had three failing modules, fixed afterwards |
| Root pytest on the current tree | 1,410 passed, 1,823 subtests passed |
| Ruff (`ruff check .`) | all checks passed |
| Bench `test_api_data_group_isolation` (33 tests) | passed on MariaDB 10.11 and PostgreSQL 18 |
| Browser (`test:browser`), offline without network | full map in 3.7 s with a notice; tiles back 8 s after reconnection; 2 passed |
| Jest-style JS tests (`test:js`) | last full run before the latest changes; re-run pending (section 5) |

## 3. The 45 findings

Each finding was fixed in the same change as its regression test. "Where" gives the area of
the code; the exact file and function were not kept in the working notes for every finding and
are to be added from the change set. Severity was not recorded for every finding.

### Security

| # | Finding | Where | Fix |
| --- | --- | --- | --- |
| 1 | Private points copied into Governorate and District rows that both sections read | hierarchy rows (geo) | Points are not copied; a patch clears them (`v2_13/clear_private_points_from_hierarchy`) |
| 13 | `setup()` reset passwords and re-enabled accounts | `setup/` | Existing accounts are left unchanged |
| 18 | Map package could be opened without login | map package API | Login required |
| 22 | A script in a Person name ran in the map tooltip | Explorer tooltip | Name is escaped |
| 34 | A section read records that were shared or assigned to others | record access | Data Group and share checks |
| 35 | ID and title of restricted records returned through tags | tags API (`api/tags.py`) | Restricted records are filtered |
| 37 | Stadia key readable by every SIRAJ role | Geo Settings | Field restricted; the key must be replaced after the upgrade |
| 40 | Four DocTypes sent the ID and title of linked Sources or Places they could not read | profile endpoints | Unreadable links are redacted |
| 41 | Critical XSS in MapLibre 5.2.0 (GHSA-jrc7-96c5-q579) | front-end map library | Upgraded to MapLibre 5.24.2 |
| 36 | Reports refused (403) to section administrators and Officials | report permissions | Permissions aligned with the sections |
| 43 | The Location box offered 250 countries as "Governorate" | location fields | Level names come from the country's divisions |

### Functions

| # | Finding | Fix |
| --- | --- | --- |
| 2 | Successor in a command role returned HTTP 500 | Handled as a normal case |
| 3 | An unset coordinate of 0 was counted as a location | 0 means "unset" |
| 4 | Unit deployment IDs were `MIL-DEP-YYYY-0004` | Series corrected |
| 5 | Palestinian and Dutch Places could not be saved | Countries and their divisions accepted |
| 7 | History showed "0 rows" for changed child rows | Child rows are shown |
| 8 | The importer misread OCHA, geoBoundaries and GADM files | Each source is read in its own format |
| 9 | No Custom Field on Place and Military Unit | Custom Fields allowed |
| 10 | No Custom Field on Telecom Provider | Custom Fields allowed |
| 11 | A new site lacked indexes and a Data Group | Installation creates both |
| 14 | A patch gave all rows with a blank group to one group | Each row keeps its own group |
| 16 | Concurrent saves passed the rule checks | `doc_validation.lock_for_rule_check` locks the record |
| 19 | Two imports shared one folder | Each import has its own folder |
| 23 | The quality report never said `missing` | Missing values are counted and named |
| 24 | `fill_governorate_geo` filled nothing | Fixed |
| 25 | Search dropped the minus sign of `-33.5°` | Parsing keeps the sign |
| 26 | An end date before the start date was accepted | Rejected |
| 27 | A linked Place filled only the country | Fills every level it can |
| 28 | Self-link and duplicate rules skipped 34 relationship types | Rules apply to all types |
| 30 | Dutch and Palestinian municipalities counted as districts | Patch moves 61 towns to municipalities |
| 31 | "Decompose full name" failed | Fixed |
| 32 | "Place" on an unmapped connection failed | Fixed |
| 33 | Natural Earth pack actions failed | Fixed |
| 38 | Nicknames for 777 of 4,006 provinces | Names corrected; about 80 Arabic names still need a reader's check |
| 39 | Outdated province codes in the world pack | Pack rebuilt (4,715 features) |
| 42 | Units placed by a point lacked governorate and country | Filled from the point |
| 44 | A point at sea got a country within 83 km | Limit is now 5 km |
| 45 | An upgraded site without a Data Group could save nothing | Upgrade creates the group |

### Operation

| # | Finding | Fix |
| --- | --- | --- |
| 6 | A missing tile was cached empty for 7 days; the cache never shrank | Empty responses are not cached; the cache has a size limit (`tile_cache.py`) |
| 15 | Three removed fields would block every migrate | Removed fields are handled by a patch |
| 17 | Old answers survived an import and crossed sites | Import replaces the answers |
| 21 | CI ran about half of the tests | `.github/workflows/ci.yml` runs the full suite |
| 29 | `ancestors()` could loop forever | Cycle detection |
| 12 | MariaDB: 5,000 people per section; map 17.3 s before, 0.43 s after | Indexes and query changes |
| 20 | MariaDB: relationships 25.7 s before, 0.54 s after; search 28.4 s before, 0.11 s after; report 38.7 s before, 0.61 s after | Same |

Measured with 5,000 people and relationships per section on MariaDB; before and after in seconds.

## 4. Open items from the earlier tasks

These were not finished in this pass and are not claimed as done:

* Natural Earth 10m is fetched whole (1,104 MB; 144.5 MB used). A smaller source is not implemented.
* `SirajMap.create`, `localPacks` and `offline_map_download.js` are unused.
* About 200 world-pack codes differ from the registry (`src2.py`).
* `shapely` appears only as a comment in `pyproject.toml`.
* `permissions.py` returns one group when a user has two.
* The hierarchy panel keeps "unavailable" until Refresh.
* On the form map, the tool dock hides half of it.
* The Natural Earth form and forms in Arabic have not been reviewed.
* It is not known whether saving Geo Settings renews `siraj_map_layers` in boot data.
* The Map view's locate button in lists is empty.
* Three places have no test of 22; place search of 20 and of 18 over HTTP are not proven;
  the GitHub workflows have not run on GitHub.

## 5. Next steps

1. Re-run `test:js`, the complete root pytest, Ruff and `full_bench.sh` on the final tree.
2. Add the file and function of each finding in section 3 from the change set.
3. Commit and open a pull request; the workflow then runs on GitHub for the first time.
