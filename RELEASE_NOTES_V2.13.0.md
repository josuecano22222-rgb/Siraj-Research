# SIRAJ Research v2.13.0

**Tag:** `v2.13.0` · **Date:** 2026-12-21 · **Predecessor:** [`v2.12.7`](RELEASE_NOTES_V2.12.7.md)

This release closes leaks between the two sections, lets SIRAJ do its whole work without
the internet, and runs on MariaDB and on PostgreSQL. The 14 relationship pair DocTypes are removed (rows are not copied; see below). The full
list of findings with evidence is in
[docs/audits/2026-12-production-readiness.md](docs/audits/2026-12-production-readiness.md) and
[docs/audits/2026-12-database-compatibility.md](docs/audits/2026-12-database-compatibility.md).

## Read this before you update

1. **Back up the site with its files**, and try the update on a copy.
2. **Replace the Stadia API key** if you have entered one in *Geo Settings*. Every user
   with a SIRAJ role could read it. After the update nobody can, but the old key is known.
3. **Check who has seen what.** Until now a member of one section could read records of
   the other one that were shared or assigned to them, IDs and titles through tags, and
   private points that had been copied into governorates and districts. The update removes
   those shares and copies; it cannot undo that they were read.
4. **`setup` no longer changes existing users.** It used to reset their passwords and
   enable disabled accounts whenever it was run. If you ran it, check the accounts.
5. **A period that ends before it starts is refused.** Records that already hold one keep
   it, but cannot be saved until it is corrected.
6. **Legacy relationship rows stop the update.** If any of the 14 pair DocTypes holds rows,
   `migrate` stops before it changes anything and lists the counts. Nothing is copied into
   `Relationship`. Export and review those rows, decide with the data owner whether they are
   needed, and record that decision. Only then remove them. The procedure is in
   [docs/decisions/legacy-pair-removal.md](docs/decisions/legacy-pair-removal.md).

Then:

```bash
bench --site <site> backup --with-files
git -C apps/siraj_research fetch --tags && git -C apps/siraj_research checkout v2.13.0
bench --site <site> migrate
bench build --app siraj_research
bench restart
```

`migrate` can be repeated. It prints what it changed: shares removed, restricted points
removed, towns moved from district to municipality (Palestine), and on PostgreSQL
countries merged.

## Security

* A record belongs to one section. Sharing, assigning and tagging respect that now, as
  lists, searches and reports already did.
* The coordinates of a private Place no longer end up in the geography that both sections see.
* A script in the name of a person ran in the tooltip of the Explorer. Names are shown as text.
* The offline map package was open to visitors who had not logged in.
* MapLibre 5.24.2 replaces 5.2.0, which had a critical vulnerability (GHSA-jrc7-96c5-q579).

## Without the internet

* The boundaries of the whole world are part of the app: 239 countries and 4,476
  first-level units, with 777 names completed. The server draws a map from them when no
  tile is at hand, so no map is blank any more.
* *Geo Settings → Offline use* shows what is on this server and what is not, and prepares
  the site with one button. An interrupted download continues where it stopped.
* The app asks a server on the internet only when that is allowed and useful. A dead
  server is noticed after one failed request, not in every form.
* The app no longer downloads OpenStreetMap tiles in advance; their terms forbid it.

[docs/offline-first.md](docs/offline-first.md) has the details.

## MariaDB and PostgreSQL

* A new site on PostgreSQL lacked 541 governorates and 61 districts, had 44 countries
  twice, and had no index on the section of 26 of 27 record types. Now it equals a site on
  MariaDB, and an update repairs existing sites.
* Two researchers who save at the same moment each get a proper answer. On PostgreSQL,
  and on MariaDB from 11.6, one of them got a server error, even for unrelated records.
* An import reports every row that the database refuses. One such row no longer costs
  its whole batch, and MariaDB no longer shortens a name without saying so.
* An update from a version before 2.4.5 no longer stops on PostgreSQL with
  `invalid input syntax for type bigint`: the area of boundaries is stored as a whole number
  first.
* Charts and the counts of the list sidebar that group records show the largest groups first
  on PostgreSQL too. Before, the order was undefined there.
* Every change is tested on MariaDB 10.11 and 11.8 and on PostgreSQL 15 and 18.

**Frappe itself calls its PostgreSQL support experimental.** [docs/databases.md](docs/databases.md)
says what that means, what differs, and how to install, update, back up and restore.

## Relationships

* `Relationship` is the only relation DocType. The 14 pair DocTypes (for example
  `Person Institution`, `Siraj Event Person`) are removed. Their rows are **not** moved.
* The Allowed Pair registry defines which types may link which DocTypes. A type with no
  allowed pair refuses every link. Inverse, symmetric, self-link and existence rules are
  checked on save. A new site and an updated site get the same registry.
* Entity forms (Person, Institution, Place, Military Unit, Siraj Event) show a
  *Relationships* panel that lists the relations of that record in both directions, with the
  inverse label on the incoming side (for example *Employed by* → *Employs*). It shows only
  what the viewer's section can read.
* The Connections links that pointed at the removed pair DocTypes are gone. The remaining
  Connections are ordinary Link fields and still work.
* Sections (Data Groups) stay as they are: a membership is a native User Permission.

## Corrected

* A successor in a command role could not be saved, nor could Places in the Netherlands
  and Palestine. Command roles, deployments and relationships are checked even if two
  people save at the same moment.
* New records got numbers like `MIL-DEP-YYYY-0004`. An unset location no longer counts as
  a point at 0, 0. A point at sea no longer gets the country 80 km away.
* The search forgot the minus of `-33.5°`. A region in the search names its country.
* Lists repeated some records on the next page and never showed others: of the 4,006
  governorates, 588 did not appear.
* The menu of a new site was incomplete until its first `migrate`.
* Reports open for section administrators and officials, who were refused.
* "Decompose full name", the actions of the Natural Earth pack, and the "Place" of an
  unmapped connection work. The history shows changed rows of tables.
* The importer reads OCHA, geoBoundaries and GADM files correctly.
* Customize Form works on Place and Military Unit, and Telecom Provider can be saved.

## Faster

With 5,000 people and as many relationships in each section: map 17.3 s → 0.4 s,
relationships 25.7 s → 0.5 s, search 28.4 s → 0.1 s, report 38.7 s → 0.6 s.

## For developers

* `siraj_research/database.py` is the only module that treats the engines differently;
  `tests/test_database_rules.py` guards that.
* `connectivity.py` is the only way to a server outside.
* The workflow *Frappe v16 Integration* runs every Bench test on four databases, updates a
  site from the last release, restores a backup and removes the app. Its last job, **Frappe
  v16 on every database**, is the check to require for `main`; an administrator of the
  repository has to switch that on.
