# MariaDB and PostgreSQL: audit, corrections, verification

SIRAJ Research v2.13.0 on Frappe v16.65.0 (`314dec45`), Python 3.14. December 2026.
How to use, update and develop on both engines is in [docs/databases.md](../databases.md).

## 1. Result

SIRAJ v2.12.7 could be installed on PostgreSQL, and most of its tests passed there. Its
data and its behaviour were wrong all the same: 541 governorates were missing, 44
countries existed twice, most searches had no index, and two people who saved at the same
moment got a server error. Fourteen differences between the engines were found and
corrected. Two of them, DB-10 and DB-12, were also faults on MariaDB.

Now a new site holds the same 5,687 records in all 75 record types on MariaDB 10.11 and
11.8 and on PostgreSQL 15 and 18. The Bench suite passes on each of the four; the tests that
were skipped are listed in section 6. On the same demonstration data, 1,384 answers of lists,
searches, reports, charts, maps and profiles were compared on MariaDB 11.8 and PostgreSQL 15.
1,362 are equal once timestamps and random record IDs are masked. Of the other 22, 12 are
link suggestions and 10 are profiles that list two records in another order; section 6 gives
the detail.

Two limits come from outside the app:

* **Frappe calls its PostgreSQL support "in development and considered experimental".**
  The differences of Frappe itself that remain are listed in section 7. They are documented;
  SIRAJ does not work around them.
* **The new workflow has not run on GitHub yet.** Its steps were run by hand here.

## 2. Baseline

Before any change, v2.12.7 was installed on PostgreSQL 18.4 beside MariaDB 10.11.20.

| | MariaDB | PostgreSQL |
| --- | --- | --- |
| Installation | succeeds | succeeds |
| Records of the installation | 6,365 | 5,797 |
| Countries | 250 | 294 |
| Bench test modules that failed | 2 of 82 | 3 of 82 |

The tests did not notice the missing data. That is why the comparison of whole sites and
of answers became part of the verification.

What was examined: the 1,985 columns of all DocTypes on both engines; the 24 raw SQL
statements; the 71 places that go on after a database error; every comparison and sorting
of text; all bulk inserts, indexes, locks and patches; the filters in JavaScript; the
endpoints, reports, charts and jobs.

## 3. Plan as carried out

1. Baseline of the original on both engines, then the inventory.
2. One compatibility layer, `siraj_research/database.py`, and `siraj_research/countries.py`
   for the lookup of countries. No DocType, permission or endpoint changes.
3. The corrections, one cause at a time, each tried on new sites of both engines.
4. Patches for the data that earlier versions stored on PostgreSQL.
5. A regression test per difference that runs unchanged on both engines. Mutation checks
   removed a fix and confirmed that its test fails: DB-02, DB-07, DB-10 and DB-14 in
   `mutate2.py`, ten fixes of `test_database.py` in `mutate.py`, and eleven patches in
   `mutpatch.py`. Not every fix has a mutation check; see section 6.
6. The life of a site on every engine: install, use, update, back up, restore, remove.
7. A matrix of four databases in the workflow, and a check of the coding rules.

## 4. Inventory of the incompatibilities

Paths are under `siraj_research/`. Tests are in `tests/test_database.py` unless named.

### DB-01 · Country codes in upper case · critical

* **Where:** `setup/master_data.py`, `civil_catalogue.py`, `geo_hierarchy.py`, `geo_coverage.py`
* **Cause:** Frappe stores `Country.code` in lower case, the app asked for `JO`. MariaDB
  ignores case, PostgreSQL does not.
* **Effect:** A new site got 44 countries twice. Their provinces counted as ambiguous and
  were left out: 541 governorates, 61 districts, 7 villages, 2 communities, 1 municipality.
* **Correction:** `countries.country_by_code` and `country_by_name` are the only lookups.
  The patch `v2_13.merge_duplicate_countries` merges the twins with Frappe's own rename,
  so that every link follows, and adds what was missing.
* **Evidence:** `test_a_country_is_found_in_any_spelling`, `test_the_registry_has_every_division_and_no_country_twice`,
  `test_countries_that_an_old_version_added_twice_are_merged`. A used v2.12.7 site on
  PostgreSQL was updated: 44 countries merged, 610 divisions added, no broken link in 59
  link fields.

### DB-02 · Most indexes missing · high

* **Where:** the DocTypes with `search_index`; `setup/install.py`
* **Cause:** Frappe names an index after its field. In PostgreSQL a name exists once per
  site, so only the first table with a `data_group` got its index. Child tables get none
  for `parent`, other tables none for `creation`.
* **Effect:** 104 of 183 indexed fields had none, among them the section on 26 of 27
  tables and the parent of all 15 child tables. Lists and forms read whole tables.
* **Correction:** `database.index_like_mariadb` adds what is missing under names of their
  own, after installation and after every `migrate`.
* **Evidence:** `test_every_indexed_field_has_its_index`

### DB-03 · Work that goes on after an error · high

* **Where:** `geo_bulk.py`, `civil_catalogue.py`, `offline_admin.py`, `links.py`,
  `setup/install.py` and others
* **Cause:** After a failed statement PostgreSQL refuses all others until a rollback, and
  a commit then stores nothing. MariaDB goes on.
* **Effect:** One name that was too long cost its whole batch of an import: 0 of 7 rows
  instead of 6. Elsewhere an error that was meant to be skipped ended the job.
* **Correction:** `database.all_or_nothing` puts a savepoint around what may fail;
  blocks that hid a database error are gone.
* **Evidence:** `test_a_row_that_cannot_be_stored_costs_only_itself`, `test_what_was_stored_before_an_error_stays`

### DB-04 · A function that only MariaDB has · high

* **Where:** `offline_admin.py`, `_area_capacity`
* **Cause:** The size of a column was read with `DATABASE()`.
* **Effect:** The import of the world boundaries failed.
* **Correction:** `frappe.db.get_column_type`
* **Evidence:** `test_the_largest_country_fits_the_area_column`

### DB-05 · A patch that refused PostgreSQL · high

* **Where:** `patches/v2_2/drop_research_event_table.py`
* **Effect:** A PostgreSQL site that still had the old table could not be updated.
* **Correction:** The patch accepts both engines and still refuses a table with rows.
* **Evidence:** `test_the_table_of_a_removed_doctype_is_dropped_once_it_is_empty`

### DB-06 · Two people save at the same moment · high

* **Where:** `doc_validation.py`, `hooks.py`
* **Cause:** Frappe works at REPEATABLE READ. PostgreSQL then refuses the second
  transaction if both touch one record, and both always touch the number series. MariaDB
  does so from 11.6 (`innodb_snapshot_isolation`).
* **Effect:** Server error for the second person, even for two unrelated records. Two
  edits that made relationships equal were both stored on PostgreSQL.
* **Correction:** Requests and jobs of SIRAJ that write run at READ COMMITTED, as Frappe's
  own automations do. `lock_for_rule_check` updates the record it locks, so that a rival is
  stopped even where that level does not apply.
* **Evidence:** the class `TestSavesAtTheSameMoment` sends overlapping HTTP requests;
  `test_a_job_of_the_app_sees_the_latest_data`. All pass on MariaDB 11.8 with its defaults.

### DB-07 · Names that differ only in case · medium

* **Where:** 30 DocTypes that are named after a field, and all unique fields
* **Cause:** `Azraq` and `azraq` are one name for MariaDB, two for PostgreSQL.
* **Correction:** unique indexes on the lower-case value. Where existing records contradict,
  the update goes on and names them.
* **Evidence:** `test_a_name_that_differs_only_in_case_is_taken`, `test_records_that_already_differ_only_in_case_do_not_stop_a_migration`

### DB-08 · `link_filters` cannot be read back · medium

* **Where:** Place, Command Appointment, Military Unit, Mission
* **Cause:** Frappe stores the property as JSON, reads it as a list from PostgreSQL and
  then expects text.
* **Effect:** Customize Form and new Custom Fields failed on these DocTypes.
* **Correction:** `public/js/siraj-link-filters.js` sets the same filters in forms and in
  Quick Entry. The server checked the same rules before and still does.
* **Evidence:** `tests/test_link_filters.js`; Customize Form and a Custom Field on five
  DocTypes and three databases

### DB-09 · Bulk inserts with an empty `idx` · high

* **Where:** `civil_catalogue.py`
* **Cause:** MariaDB stores the empty value as 0, PostgreSQL refuses the row.
* **Effect:** The import of a country reported 829 new units and stored none.
* **Correction:** `database.insert_rows` fills the value and counts what is really stored.
* **Evidence:** `test_a_row_that_cannot_be_stored_costs_only_itself`; the import of Jordan
  gives 119 districts and 742 municipalities on every engine

### DB-10 · Values changed without a word · medium, on MariaDB

* **Where:** every bulk insert
* **Cause:** Frappe's `ignore_duplicates` is `INSERT IGNORE` on MariaDB. It also shortens
  a text that is too long and lowers a number that is too large.
* **Correction:** `insert_rows` looks for existing names itself and inserts strictly. Both
  engines refuse the same rows, and the import names them.
* **Evidence:** as for DB-09

### DB-11 · The order of empty values · low

* **Where:** `local_map.py`, `labels`
* **Effect:** Units without a known area were labelled first and pushed the large ones out.
* **Correction:** An empty area counts as 0.
* **Evidence:** `test_a_unit_without_a_known_area_is_labelled_last`

### DB-12 · Pages that repeat and skip records · medium, on both engines

* **Where:** the lists of the Desk
* **Cause:** Thousands of units share one sort value; their order is undefined.
* **Effect:** With 100 rows per page, 588 of 4,006 governorates never appeared on MariaDB
  and 399 on PostgreSQL.
* **Correction:** `public/js/siraj-list-order.js` adds the name to the order.
* **Evidence:** `tests/test_list_order.js`, `test_the_pages_of_a_list_show_every_record_once`

### DB-13 · Update stops on PostgreSQL · high, on PostgreSQL

* **Where:** `database/postgres/schema.py:244` (Frappe); `patches/v2_13/store_boundary_area_as_whole_number.py`
* **Cause:** `Admin Boundary.area_m2` changed from Float to Long Int in 2.4.5. Frappe's
  default for a new Long Int column is an empty string (`utils/defaults.py` has no Long Int
  entry), which PostgreSQL refuses for a bigint. MariaDB converts it silently.
* **Effect:** An update from a version before 2.4.5 stopped on PostgreSQL with
  `invalid input syntax for type bigint: ""`.
* **Correction:** The patch changes the column to a whole number first, then the sync finds
  nothing to change. Its docstring names the versions: up to 2.4.4 the column was a Float.
* **Evidence:** `test_patches.py`; the patch is noticed when disabled (`mutpatch.py`); the
  update of the v2.12.7 sites on MariaDB 11.8 and PostgreSQL 15 exits 0.

### DB-14 · Group-by charts without an order · medium, on PostgreSQL

* **Where:** `api/charts.py` replaces `frappe.desk.doctype.dashboard_chart.dashboard_chart.get`
  (`hooks.py`); `api/listview.py` replaces `frappe.desk.listview.get_group_by_count` (the
  counts of the list sidebar)
* **Cause:** Frappe asks the database for the largest groups first. On PostgreSQL a query
  that groups drops its ORDER BY (`frappe/database/query.py`). The sidebar then keeps any
  50 of at most 1,000 groups; a chart shows its bars in no order.
* **Correction:** Both overrides read every group and sort them by size, then by label. The
  sidebar override is a whitelisted endpoint, listed in `tests/_isolation_fixtures.py`, with
  the HTTP methods GET and POST, as for the chart.
* **Evidence:** `test_a_chart_starts_with_the_largest_group`,
  `test_a_sidebar_count_starts_with_the_largest_group` (both engines),
  `test_03b_sidebar_group_counts_isolate_gc_rows` (counts only the rows the user may read).
  Mutation: without the override of `hooks.py` the chart test fails. 16 of 16 charts give the
  same answer on MariaDB 11.8 and PostgreSQL 15.

Two more faults came to light in the life of a site, on every engine: the menu of a new
site was incomplete until its first `migrate`, and an uninstalled app left two nightly
jobs behind. Both are corrected (`setup/install.py`, `hooks.py`, `tests/test_installation.py`).

## 5. The compatibility layer

`siraj_research/database.py` is the only module that treats the engines differently. It
uses Frappe's own interfaces, changes nothing in Frappe and needs no configuration.

| Function | For |
| --- | --- |
| `all_or_nothing` | going on after an error |
| `insert_rows` | many rows, strictly and with reasons |
| `index_like_mariadb` | the indexes and the rule on upper and lower case |
| `read_latest_in_request`, `read_latest_in_job` | hooks that let writers see the latest data |
| `this_schema` | the schema of the site in `information_schema` |

No dependency was added.

## 6. Verification

Every line was carried out separately on each engine.

### Installation, data and update

* **New sites** on MariaDB 10.11.20, MariaDB 11.8.9, PostgreSQL 15.20 and PostgreSQL 18.4:
  75 DocTypes and 5,687 records, equal on all four. Indexes: 1,153 on MariaDB, 918 on PostgreSQL.
* **Bench suite, all modules** (v1 run, before DB-13 and DB-14): 443 tests in 84 modules on
  10.11 and 15; 433 in 83 modules on 11.8 and 18, without `test_patches`. One test of
  `test_map_search_api` is skipped on all four; one test of `test_database` is skipped on 10.11.
* **Current tree**, after DB-14: `test_database` (19 tests) and `test_api_data_group_isolation`
  (33 tests) pass on MariaDB 10.11 and PostgreSQL 18; the full root suite (1,410 tests) and
  Ruff pass.
* **Update from v2.12.7** on PostgreSQL 18 with records: 44 countries merged, 610 divisions
  added, no broken link in 59 link fields. The same update was then run on 11.8 and 15:
  exit 0; 12 `v2_13` patches logged; 250 countries, 4,006 governorates, 1,355 districts, 68
  municipalities, 69 villages on each; `area_m2` is a whole number on each; `test_database`
  and `test_patches` pass on both.
* **Update from V2.0.0** (6 records, 10.11 and 18): exit 0; `test_meta_loads`,
  `test_record_rules`, `test_database`, `test_patches` pass on both.
* **Business tables of the two updated v2.12.7 sites** (11.8 and 15) were compared with
  timestamps, owners and internal columns removed: 17 of 18 tables are equal. The one difference
  is Governorate TR-06. The seed script had created a record "Ankara (own)" with that code
  before the update. The v2.12.7 site on PostgreSQL 15 had no record with that code; the cause
  is probably DB-01, not verified.
  The update did not overwrite it, which is the intended behaviour. Limit: this is a single
  example of a user-made code that blocks a world-pack record.
* **Backup, restore, migrate, removal and install** (earlier run): 353 tables and all indexes
  equal on 10.11, 14, 18 (14,387 rows) and 11.8, 15 (24,720 rows); removal leaves five roles.

### Demonstration data and the answers

`equiv.py` asks 1,384 questions of the demonstration data (lists, link searches, reports,
charts, number cards, profiles, map and search endpoints), once on MariaDB 11.8 and once on
PostgreSQL 15, with the same version of the app.

* Raw answers: 1,196 are equal. The other 188 differ in timestamps (`modified`, version
  `when`), in random record IDs and in the order of equal values.
* After masking timestamps and random IDs: 1,362 are equal. This includes 14 calls that
  fail with the same error on both engines (names that do not exist on this demonstration
  site and an argument of the script itself; not investigated further).
* The 22 that still differ:
  * 12 **link suggestions**. Frappe ranks them with `LOCATE` on the typed text, and on
    PostgreSQL that is case-sensitive (`strpos`). A search for `a` or `AL` therefore lists other
    records and other items past the cut-off of 20. This is Frappe's behaviour; see section 7.
  * 10 **profiles** that list two records of equal count in another order. The sample order
    has no tie-break. Not yet analysed; it is an open item in section 7.
* All 16 charts give the same answer, in the same order, on both engines (DB-14).
* The Desk-level comparison (`deskequiv.py`, earlier run, before DB-14) found 7,440 of 7,602
  answers equal on MariaDB 10.11 and PostgreSQL 18; 89 equal in content but in another order,
  63 different (mostly random-ID order and profile samples). The analysis of those 63 is
  incomplete; the parts that are not covered are listed in section 7.

### Writes, jobs and the Desk

* 51 Desk writes (`deskwrite.py`): imports with a duplicate, a too-long and an empty label.
  MariaDB reports `English label is required` as an error. PostgreSQL leaves the import
  `Pending`, because the duplicate-name check is not reached on that path. The results differ;
  this is not yet fixed.
* 35 scheduler jobs ran alike on all four sites. Restore, attachments, Kanban, prepared
  reports, user permissions and notifications behaved alike.
* `frappe.flow.knowledge.ingest.sync_due_sources` fails on both engines (an SQLite extension,
  not part of this change).

### Browser

On PostgreSQL 18 and MariaDB 11.8: every DocType in list, form and new form (`pgtour.mjs`):
no page error and no HTTP error 400 or above (63 DocTypes, 3 reports, the workspace). Link filters, Quick Entry, Custom Field and paging
(`pgfilter.mjs`); Customize Form on five DocTypes (`pgcustom.mjs`); Explorer region search
(`pgregion.mjs`); grouped Report View, count descending (`pggroup.mjs`). The search for an
Arabic term in Explorer returned nothing; the cause is not yet known.

### Mutation checks

| Check | Result |
| --- | --- |
| DB-02: indexes removed (209 on PostgreSQL 18) | `test_every_indexed_field_has_its_index` and a second test fail |
| DB-07: lower-case indexes removed (75) | `test_a_name_that_differs_only_in_case_is_taken` and a second test fail |
| DB-10: `INSERT IGNORE` on MariaDB | `test_a_row_that_cannot_be_stored_costs_only_itself` fails |
| DB-14: chart override removed | `test_a_chart_starts_with_the_largest_group` fails |
| DB-14: sidebar override removed | `test_a_sidebar_count_starts_with_the_largest_group` fails |
| `link_filters` put back in a copy of the v2.12.7 `place.json` | `test_no_doctype_has_link_filters` fails |
| `test_database` fixes (`mutate.py`) | 10 of 10 noticed on PostgreSQL 18 |
| Patches (`mutpatch.py`) | 11 of 11 noticed |

Each mutation was restored afterwards, and the restored tests pass.

### Speed


10,000 people, 10,000 relationships and 300,000 places, the best of two runs in seconds.
Both engines need the same number of queries.

| | MariaDB 10.11 | PostgreSQL 18 |
| --- | --- | --- |
| First page of a list | 0.016 | 0.005 |
| Search in a Link field | 0.024 | 0.031 |
| Map with all records | 0.33 | 0.25 |
| Relationships | 0.49 | 0.40 |
| Search for a person | 0.36 | 0.82 |
| Search among the places | 0.21 to 1.33 | 0.44 to 1.22 |
| Entity Relationship Graph | 0.54 | 0.46 |
| Store 300,000 places | 50 | 64 |

A search for a part of a name reads every row on both engines. That is fast enough for
the sizes above; a registry with several million places would need a text index.

## 7. State of each part

| | State |
| --- | --- |
| Installation, update from v2.12.7, removal | implemented and tested on both |
| Backup and restore on the same engine | tested on both; every table and index equal |
| Records, permissions, sections, reports, charts, endpoints, jobs, imports | tested on both |
| Overlapping saves | implemented and tested on both |
| Group-by charts and the sidebar counts of lists | implemented and tested on both (DB-14) |
| Workflow on four databases | implemented; not yet run on GitHub |
| Merge block for a failed database | needs the setting of an administrator of the repository |
| Desk filters that ignore accents on PostgreSQL | not supported, a limit of Frappe |
| Desk link search: typed text is matched case-sensitively on PostgreSQL (`LOCATE` becomes `strpos`, `frappe/database/postgres/database.py:578`), so the suggestions and their order differ | a limit of Frappe; documented, not overridden |
| Notification count of Error Log: Frappe's query for it fails on PostgreSQL with GroupingError (`frappe/desk/notifications.py`); Frappe logs the error and the count is still shown (14 on both engines) | a limit of Frappe; each refresh logs an error on PostgreSQL |
| Grouped Report View: the count and the filter dashboard raise GroupingError on PostgreSQL (Frappe code) | not reached by the Report View tested in the browser (`pggroup.mjs`); not yet checked whether any SIRAJ screen reaches them |
| Lists sorted by a text column with equal values (for example District or Governorate by `label_en`): the order of equal values has no tie-break | open; the same kind as DB-12; the lists were checked, the fix is not made |
| Profile samples of two records with equal count: the order has no tie-break | open; not analysed |
| Search of Explorer for an Arabic term | returned nothing in the browser test; the cause is not known |
| A user-made record with the code of a world-pack record (here TR-06) | the update does not overwrite it; the world-pack record stays absent (intended, documented as a limit) |
| First two records of a new number series at the same moment | a limit of Frappe on PostgreSQL; the second person saves again |
| A character with the code 0 in a text | refused by PostgreSQL |
| Moving a site to the other engine | no tested way |
| PostgreSQL 19, MySQL | untested |
| Desk-level comparison after DB-14 (`deskequiv.py` ran before the sidebar fix) | not yet repeated |

## 8. Recommended next steps

1. Push the branch and let the workflow run. Then require the check **Frappe v16 on every
   database** for `main`.
2. Before using PostgreSQL in production, repeat the update and the restore with a copy of
   the real data.
3. Report the race of the number series and the reading of `link_filters` to Frappe.
4. Follow Frappe's releases: v16.67.1 still has both faults.
