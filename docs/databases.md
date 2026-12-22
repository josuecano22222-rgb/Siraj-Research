# MariaDB and PostgreSQL

SIRAJ runs on both engines from one code base. There is nothing to configure in the
app and nothing to change in its code: Frappe reads the engine from `db_type` in the
`site_config.json` of the site.

[The compatibility report](audits/2026-12-database-compatibility.md) lists every
difference that was found, its cause, the fix and the evidence.

## Supported versions

| Engine | Versions | Tested for every change | Remarks |
| --- | --- | --- | --- |
| MariaDB | 10.6 to 11.8 | 10.11 and 11.8 | The range that Frappe v16.65.0 accepts without a warning |
| PostgreSQL | 15 to 18 | 15 and 18 | 14 passed too, but gets no more security fixes since November 2026 |

**Frappe itself calls its PostgreSQL support "in development and considered
experimental"**, and says so whenever a site is created. SIRAJ passes the same tests on
both engines, but its reports, forms, backups and updates run through Frappe. Without a
reason for PostgreSQL, choose MariaDB. PostgreSQL 19 and MySQL are untested, and SQLite
is only good for a look at the app.

## Choose the engine when the site is created

The engine belongs to the site and stays with it. One bench can hold sites of both.

```bash
# MariaDB
bench new-site <site> --db-type mariadb

# PostgreSQL
bench new-site <site> --db-type postgres --db-host <host> --db-port 5432 \
  --db-root-username postgres --db-root-password <password>

# then, on either
bench --site <site> install-app siraj_research
bench build --app siraj_research
```

**Changing `db_type` later converts nothing.** The site then looks for its tables in an
empty database, or in one of the wrong engine. See [Moving a site](#moving-a-site-to-the-other-engine).

### The database server

| | MariaDB | PostgreSQL |
| --- | --- | --- |
| Text | `character-set-server=utf8mb4`, `collation-server=utf8mb4_unicode_ci` | `UTF8` |
| Order of names | from the collation | from the locale of the server; `initdb --locale-provider=icu --icu-locale=und` sorts Arabic and Latin names as MariaDB does. With `C`, capital letters come before small ones |
| Isolation | leave the default | leave the default |
| Programs on the bench | `mariadb`, `mariadb-dump` | `psql`, `pg_dump`; `pg_dump` must not be older than the server |
| Connections | web workers + background workers + 10 | the same |

No extension is needed on PostgreSQL. Leave autovacuum on: after a large import it
brings the statistics up to date that the queries need.

## Update

The same command on both, after a backup:

```bash
bench --site <site> backup --with-files
bench --site <site> migrate
```

On PostgreSQL, `migrate` does three more things, each of which can be repeated:

* It merges the countries that SIRAJ up to 2.12.7 added beside Frappe's own ("Turkey"
  beside "Türkiye") and moves their records over. Then it adds the provinces that were
  left out because of them.
* It creates the indexes that Frappe creates only on MariaDB.
* It adds a rule that MariaDB has by itself: no two names, and no two values of a unique
  field, that differ only in upper and lower case. If records contradict it, the update
  goes on without that rule and prints `SIRAJ: the name of these … records differs only
  in case`. Merge or correct them and run `migrate` again.

If an update fails, restore the backup. PostgreSQL takes back the statements of the
patch that failed; MariaDB cannot take back a changed table.

## Back up and restore

```bash
bench --site <site> backup --with-files

bench new-site <copy> <the options above>
bench --site <copy> restore <…-database.sql.gz> \
  --with-public-files <…-files.tar> --with-private-files <…-private-files.tar>
bench --site <copy> migrate
```

A backup can only be restored on the engine it comes from. On PostgreSQL the server
writes `must be member of role …` to its log for every table; the tables then belong to
the new site, as they should.

**A backup counts once it has been restored.** This compares every table of two sites:

```bash
cd ~/frappe-bench/sites
../env/bin/python ../apps/siraj_research/tools/compare_sites.py <site> <copy>
```

Run it right after `restore` and before `migrate`, which renews the menus.

## Moving a site to the other engine

There is no tested way to convert a site, and Frappe offers none. What is possible:

* **Start again** while there are few records: a new site on the other engine, then
  *Data Export* and *Data Import* per DocType, in this order: Data Group, Place, Person,
  Institution, Military Unit, Source, Siraj Event, and the records that link them. The
  registry of countries and divisions comes with the installation. Comments, versions,
  files and assignments do not travel this way.
* Tools that copy tables between engines, such as pgloader, know nothing of Frappe's
  column types and sequences. Try one on a copy only, compare the result with
  `compare_sites.py`, and keep the old site.

## What differs on PostgreSQL

Everything else gives the same answer. That was tested with 1,384 answers of lists,
searches, reports, charts, maps and profiles on the same data.

| | MariaDB | PostgreSQL |
| --- | --- | --- |
| Filter *Equals* | `ali` finds `Ali` and `Àli` | exactly as typed |
| Filter *Like*, search in a Link field | ignores case and accents: `Zurich` finds `Zürich` | ignores case only |
| Search of the Explorer | the same on both: it ignores case and Arabic spelling variants (`احمد` finds `أحمد`) and respects Latin accents | |
| Two names that differ only in accents, vowel marks or a space at the end | refused | two records |
| Suggestions of a Link field | names that start with the typed text come first | the same, if the case matches too |
| Records with an equal sort value | in some order | in another one |
| A character with the code 0, which some PDF files contain | stored | refused; the form shows a server error |
| The first two records of a new number series, saved at the same moment | both saved | the second gets a server error; saving again works |

The REST API pages through records by their default order. Several DocTypes share one
sort value among many records, so on both engines a page can repeat a record and skip
another. Ask for `order_by=name asc`; the lists of the Desk do that by themselves.

## Rules for developers

`siraj_research/database.py` is the only module that may treat the engines differently.
`tests/test_database_rules.py` checks the rules marked with ✓.

**Do**

* Use `frappe.get_list`, `frappe.db.get_value`, `frappe.qb` and documents. Frappe
  translates them.
* Look up a country with `countries.country_by_code` or `country_by_name`.
* Write many rows with `database.insert_rows`. A row that does not fit costs only
  itself, on both engines the same one. ✓
* Put `with database.all_or_nothing():` around a statement that may fail and whose
  error you handle. PostgreSQL refuses every statement after a failed one, and a
  `commit` then silently stores nothing.
* Name an index yourself (`frappe.db.add_index(doctype, fields, index_name=…)`): on
  PostgreSQL a name exists once per site, not once per table.
* Call `doc_validation.lock_for_rule_check` before you check a rule that spans several
  records, then read them with `for_update=True`.
* End an `order_by` with `name` when the rows are paged or cut off. Give an empty value a
  number (`{"IFNULL": ["area_m2", 0], "as": "area"}`): PostgreSQL sorts it first in
  descending order, MariaDB last.
* Give an aggregate without `group_by` an `order_by` of `None`. Frappe adds the default
  order, and PostgreSQL refuses it.
* Show grouped counts only through the overrides of `api/charts.py` and `api/listview.py`.
  Frappe's own grouped counts lose their order on PostgreSQL (DB-14).

**Do not**

* ask for `db_type` elsewhere ✓
* write SQL that one engine does not know: `IFNULL`, `SHOW INDEX`, `INSERT IGNORE`, `ON
  DUPLICATE KEY`, `ILIKE`, `::text`, `GROUP_CONCAT`, `DATE_FORMAT` … ✓
* use `link_filters` in a DocType. Frappe cannot read it back from PostgreSQL, and then
  no field can be added to that DocType. Use `public/js/siraj-link-filters.js`. ✓
* catch an exception of the database and go on without `all_or_nothing`
* compare text and rely on the database to ignore case
* turn a number (Check, Int, Float, Currency, Percent) into a Long Int, Date, Datetime or
  Time by editing the DocType alone. Frappe then gives the column an empty text as its
  default, and PostgreSQL stops the update. Change the column in a patch under
  `[pre_model_sync]` first, as `patches/v2_13/store_boundary_area_as_whole_number.py` does.

New tables need nothing special: `install-app` and `migrate` add the indexes.

## Test on both

```bash
bench new-site maria.test --db-type mariadb
bench new-site postgres.test --db-type postgres --db-host 127.0.0.1 --db-root-username postgres
for site in maria.test postgres.test; do
  bench --site $site install-app siraj_research
  bench --site $site set-config allow_tests true
  bench --site $site run-tests --module siraj_research.tests.test_database
done
```

[V16_LOCAL_VALIDATION.md](../V16_LOCAL_VALIDATION.md) runs the other modules. A test that
passes on one engine says nothing about the other. The workflow *Frappe v16 Integration*
runs everything on all four databases: installation, every test, the updates from the
last release and from V2.0.0, backup, restore and removal. It ends in one check,
**Frappe v16 on every database**. To keep changes out that fail on any of them, an
administrator of the repository has to require this check once, under *Settings →
Branches → main*.

In `siraj_research/tests/`, `test_database.py` holds one test per difference, and
`test_patches.py` runs the update patches on records as an older version stored them. Add
a test when you find another difference or write another patch.

## Troubleshooting on PostgreSQL

| Message | Cause | What to do |
| --- | --- | --- |
| `current transaction is aborted` (`InFailedSqlTransaction`) | An earlier statement failed | Look for the first error above it in the log |
| `could not serialize access` (`SerializationFailure`) | Two transactions changed one record, outside a request or job of SIRAJ | Run it again; nothing was stored |
| `duplicate key … tabSeries_pkey` | Two people opened a number series at the same moment | Save again |
| `duplicate key … _lower_…` | A name that differs from another only in case | Use the existing record |
| `pg_dump: error: server version mismatch` | `pg_dump` is older than the server | Install the client of the server's version |
| `SIRAJ: the … of these … records differs only in case` | Records from before 2.13 | Merge them, then run `migrate` again |
| `invalid input syntax for type …` in a request | A filter compares a number or date with text | Correct the filter; MariaDB finds nothing instead |
| `invalid input syntax for type bigint: ""` in `migrate` | A site from before 2.4.5 is updated to a version before 2.13 | Update to 2.13 directly |
