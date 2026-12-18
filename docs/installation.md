# The Installation Odyssey

> **Scope and safety — disposable fresh installs only.** This is a fresh-install
> walkthrough, not an upgrade, migration, or deployment runbook. Its Frappe v16
> commands have **not** been validated on a target Bench. Commands such as
> `install-app`, `bench migrate`, site `execute`, imports, and cleanup can write
> database state or run patches; `bench migrate` is not a dry run and is not
> inherently safe. Do not run this document against production, staging, or any
> existing-data site. For local/source and disposable Bench tests, use
> [`../V16_LOCAL_VALIDATION.md`](../V16_LOCAL_VALIDATION.md). For an existing
> site, stop here and use the gates in [`../V16_MIGRATION_PLAN.md`](../V16_MIGRATION_PLAN.md),
> [`../V16_DEPLOYMENT_GUIDE.md`](../V16_DEPLOYMENT_GUIDE.md), and
> [`../V16_ROLLBACK_GUIDE.md`](../V16_ROLLBACK_GUIDE.md); no migration is
> authorized by this guide.

> **Archived session log (not a current procedure):**
> [`from-scratch-runbook.md`](from-scratch-runbook.md) records an earlier
> reinstall → feature branch → import → bootstrap sequence for historical
> context; it includes state-changing commands and is not target-v16 evidence.

> A complete system has just been reformatted. Nothing exists yet — no bench,
> no apps, no geography, no memory of the hierarchy. This guide walks the whole
> journey from bare metal to a fully offline-capable Siraj Research station,
> in the exact order the commands must run. Read it once end-to-end; execute it
> one act at a time.

---

## Prologue — What you are building

Three layers arrive in order, and each one depends on the last:

| Layer | What it gives you |
| --- | --- |
| **Bench** | Frappe + ERPNext skeleton, MariaDB, Redis, worker |
| **Apps** | `siraj_research` only (research core, hierarchy, maps, offline) |
| **Geography** | OSM boundary imports, offline tile packs, geo package, permanent network lock |

The site runs **fully offline** once Act IV finishes. Online access is only
required during preparation.

---

## Act I — Foundations

### 1. Runtime prerequisites and system packages

Frappe v16 requires Python `>=3.14,<3.15`, Node.js `>=24`, Redis `>=6`, and
MariaDB `>=10.6`. The Frappe v16.65.0 source baseline declares Python
`>=3.14,<3.15` and Node `>=24`; the CI integration job uses MariaDB 10.11.
Some OS repositories still provide older Python/Node versions, so install the
required runtimes from an approved package source. Install system packages:

```bash
sudo apt-get update
sudo apt-get install -y \
  git python3.14-dev python3.14-venv python3-pip \
  mariadb-server redis-server nodejs npm yarn \
  cron curl wget software-properties-common
```

Verify the installed versions before creating the bench:

```bash
python3.14 --version
node --version
redis-server --version
mariadb --version
```

Do not continue if Python is outside `>=3.14,<3.15` or Node is below 24.
Verify the MariaDB and Redis versions against the Frappe v16 installation
requirements before using a production or staging site.

Enable and start services:

```bash
sudo systemctl enable --now mariadb redis-server cron
```

### 2. Database root (if MariaDB was freshly installed)

```bash
sudo mysql_secure_installation
```

Use an approved, unique local credential and enter it interactively when the
installer prompts. Do not set a shared/hard-coded password such as `root`, put
credentials in shell history, or reuse a production credential.

### 3. Bench CLI

```bash
python3.14 -m pip install frappe-bench
bench --version
```

### 4. Initialise the v16 bench

```bash
cd ~
bench init frappe-bench --frappe-branch v16.65.0 --python python3.14
cd frappe-bench
bench get-app erpnext --branch version-16
```

### 5. Create a disposable test site

Only on a dedicated, empty test Bench (never a production or existing-data
site), create a new site. Enter unique credentials at the interactive prompts;
do not put passwords in the command line, a script, or shell history.

```bash
bench new-site siraj-v16-test.local
bench --site siraj-v16-test.local install-app erpnext
```

---

## Act II — The Apps arrive

Both custom apps track **`main`**. Only merges into `main` should ever reach
the bench.

### 6. Get the apps

```bash
cd ~/frappe-bench/apps
git clone https://github.com/josuecano22222-rgb/Siraj-Research.git siraj_research
git -C siraj_research checkout main
git -C siraj_research pull --ff-only origin main
```

This guide updates **only** `siraj_research`. Other apps on the bench are left alone.

> **Rule:** never `reset --hard` to `main` while a feature branch is still
> unmerged. Check first:
>
> ```bash
> git -C ~/frappe-bench/apps/siraj_research log --oneline -3
> ```
>
> If the top commit is older than the release you expect, merge the open PR
> first, then pull.

### 7. Register and install

```bash
cd ~/frappe-bench
bench get-app ./apps/siraj_research
bench --site siraj-v16-test.local install-app siraj_research
```

---

## Act III — Updates and migrations (not a runbook)

Earlier versions of this guide gave a generic `git reset --hard origin/main`
plus `bench migrate` update recipe. That recipe is withdrawn; no command
sequence here authorizes a site migration. `git reset --hard` discards local
app changes. `bench migrate` applies schema changes and pending patches, which
may mutate or delete data; it is not a dry run or inherently safe.

For repository checks and disposable Bench test commands, use
`../V16_LOCAL_VALIDATION.md`; it intentionally does not run `bench migrate`.
A fresh `install-app` is still a database operation and may run app setup or
patch code, so use only the disposable fresh site described in that guide.

For any existing site, stop and follow the exact-target, backup, clone-rehearsal
and explicit-authorization gates in `../V16_MIGRATION_PLAN.md`,
`../V16_DEPLOYMENT_GUIDE.md`, and `../V16_ROLLBACK_GUIDE.md`. Do not run the
legacy demo-data cleanup or a code reset based on this historical narrative.

---

## Act IV — Geography awakens (online preparation)

This act needs **internet**. After it completes, the site never calls an
external host again.

### 8. Activate a boundary dataset

In Desk: **Boundary Datasets** → confirm status `Complete`, then set it active
in **Geo Settings → Active boundary dataset** (e.g. `OSM-IL-PS`).

From CLI, the equivalent:

`Geo Settings` is a **Single**, so `frappe.client.set_value` requires `name`:

```bash
bench --site siraj-v16-test.local execute frappe.client.set_value \
  --kwargs '{"doctype":"Geo Settings","name":"Geo Settings","fieldname":"active_boundary_dataset","value":"OSM-IL-PS"}'
```

Or set it from Desk: **Geo Settings → Active boundary dataset**.

Verify:

```bash
bench --site siraj-v16-test.local execute frappe.client.get_value \
  --kwargs '{"doctype":"Geo Settings","fieldname":"active_boundary_dataset"}'
```

### 9. Import boundaries (per region)

Download a Geofabrik extract while online, then:

If the dataset row already shows **Complete**, skip to step 10.

To (re)build hierarchy from an already-imported boundary dataset:

```bash
bench --site siraj-v16-test.local execute siraj_research.geo_bulk.sync_boundary_hierarchy \
  --kwargs '{"dataset_code":"OSM-IL-PS","create_missing":True}'
```

`bench --kwargs` is evaluated as **Python**: booleans are `True` / `False`,
never JSON `true` / `false`.

To convert a raw Geofabrik PBF first (requires `osmium-tool`):

```bash
bench --site siraj-v16-test.local execute siraj_research.geo_bulk.prepare_osm \
  --kwargs '{"input_path":"/home/frappe/frappe-bench/geodata/osm/ile-rus.osm.pbf","output_dir":"/home/frappe/frappe-bench/geodata/osm","run":True}'

# then import the GeoJSON that prepare_osm printed as "output"
bench --site siraj-v16-test.local execute siraj_research.geo_bulk.import_osm \
  --kwargs '{"dataset_code":"OSM-IL-PS","file_path":"/home/frappe/frappe-bench/geodata/osm/ile-rus-boundaries.geojson","level":0}'
```

For a whole new country in one shot, use **Act IV-b** (`setup_region`).

Expected status on Boundary Dataset: **Complete** with a non-zero boundary count.
A `Failed / 0` row means the PBF was missing — do not leave it behind:

```bash
bench --site siraj-v16-test.local execute \
  frappe.delete_doc \
  --args '["Boundary Dataset", "OSM-LB"]'
```

### 10. Export the offline geo package

```bash
bench --site siraj-v16-test.local execute \
  siraj_research.api.geo_package.export_offline_package
```

Expected JSON:

```json
{"written": true, "dataset": "OSM-IL-PS", "version": 2,
 "polygons": 1128, "etag": "OSM-IL-PS:2.2"}
```

### 11. Bootstrap wheels, tiles, hierarchy — then lock offline

```bash
bench --site siraj-v16-test.local execute \
  siraj_research.offline_bootstrap.prepare_offline_site \
  --kwargs '{"dataset": "OSM-IL-PS", "max_zoom": 11}'
```

Watch progress from another terminal:

```bash
tail -f ~/frappe-bench/logs/web.log | grep -i bootstrap
```

If it runs long, open **Geo Settings → Offline Bootstrap** and press
**Stop Offline Bootstrap**. Cached tiles are kept; the offline lock is not
applied on a stopped run.

A run is complete when the summary shows `failed: 0`. Incomplete runs skip
the lock (`skipped: incomplete_downloads`) — rerun while online to finish.

### 10e. How deep the geography goes (v2.8.0)

Four different questions hid behind one word, "supported":

| Fact | Source | Meaning |
| --- | --- | --- |
| **declared** | the country's configuration | the levels the form asks for, with their own labels |
| **catalogued** | `setup/reference_data/*.json` | records that exist with a code and a bilingual label — 4 006 first-level units across 200 countries, 1 411 second-level across 22, 80 deeper units across 6 |
| **proven** | the boundary datasets | what containment can *prove* — currently level 1 everywhere |
| **determinable** | the click | the deepest level an answer reaches, and by which method |

```bash
bench --site site1.local siraj-research depth-status
bench --site site1.local siraj-research depth-status --country PS
```

The table prints, per country, the declared levels, the catalogue counts, the
levels with geometry, and the *frontier*: the first level below what a boundary
can prove, with `no_geometry` or `no_geometry_and_no_records` as the reason.

**A click now reports its own depth.** `resolve_point` carries a `depth` block:

```json
"depth": {"configured": true, "declared": [0, 1, 2, 3],
          "geometry_levels": [0, 1], "proof_depth": 1, "reached": 1,
          "approximate": [],
          "frontier": {"level": 2, "label": "Municipality", "catalogued": 61,
                       "geometry": false, "reason": "no_geometry"},
          "beyond_frontier_total": 71}
```

`reached` counts levels the chain actually returned; `approximate` lists the
levels filled by the labelled nearest-record fallback — a suggestion, never a
proof.

**Selecting a unit below the boundary depth is no longer a dead end.** If the
selected unit has no polygon of its own, `admin_extent` answers
`found: false` with `geometry: false`, the catalogued `record`, and a
`fallback`: the nearest ancestor that *does* have a boundary, with
`via: "ancestor"`, `levels_up` and `requested`. The map frames that ancestor,
draws it dashed, and says which step up it took — the status line reads
"No boundary is stored for PS-JEN-JN — showing PS-JEN instead." followed by
"Boundary data reaches level 1 of 3; 71 deeper units are catalogued without
geometry." No boundary is invented for the unit asked about.

**The picker speaks the country's vocabulary.** `region_children` accepts
`country` and returns `level_name` from the per-country reference (Japan →
Prefecture, Algeria → Wilaya) plus `has_geometry`, so a child that cannot move
the map is marked as such instead of failing quietly.

### 10f. Storing every published level (v2.9.0)

The boundary pack proves a country and its first level. The civil catalogue
stores the rest: **421 822 records across 194 countries**, every level the
source publishes, from openadmindata.org (CC BY 4.0), inside the app — no
download, no runtime call. Details in
[`docs/civil-catalogue.md`](civil-catalogue.md).

```bash
bench --site site1.local siraj-research civil-catalogue-status --country PS
bench --site site1.local siraj-research civil-catalogue-import --country PS --dry-run
bench --site site1.local siraj-research civil-catalogue-import --country PS
bench --site site1.local siraj-research civil-catalogue-status --country PS
```

The first command prints what the pack publishes per level and what is stored;
the second says exactly what the import would do without writing; the fourth
must show `"missing": 0` and `"surplus": {}` for every level. `missing` counts
only the levels SIRAJ can store (see
[`docs/civil-catalogue.md`](civil-catalogue.md#how-to-read-a-status-row)); a
non-empty `surplus` means the site holds rows the pack does not publish, which is
what `civil-catalogue-duplicates` is for.

A site imported before 2.9.3 also needs its Links repaired once — those rows were
written without their parent (and a municipality's Governorate held a District's
name). The repair is idempotent and rehearses by default:

```bash
bench --site site1.local execute "siraj_research.civil_catalogue.repair_links" \
  --kwargs '{"apply": True}'
```

Palestine is the smallest useful check: **18 published records**, of which 16
governorates are stored and 2 *Regions* are reported as `level_not_declared`
(so the report reads `published 18, placeable 16, missing 0`) —
SIRAJ has no Region level, and the import says so rather than forcing them into
Governorate. Which number you see depends on the site: a site that already holds
the reference governorates reports `"created": 0, "matched": 16` (the normal
case — all 16 are already there); an empty one reports `"created": 16`. A second
import always reports `"created": 0`.

Storing all 194 countries:

```bash
bench --site site1.local siraj-research civil-catalogue-import
```

This writes **414 326 rows** (Japan: 47 prefectures + 1 597 municipalities;
Thailand: 88 187) in 100-row chunks, committing as it goes, so an interrupted
run resumes on re-run. The closing ledger must balance:

```json
"totals": {"created": 414326, "matched": 0, "skipped": 151,
           "bundle_records": 421822, "unmapped_records": 7345,
           "orphan_records": 151, "accounted_for": 421822, "balanced": true}
```

`unmapped_records` are levels SIRAJ has no DocType for (Palestine's Regions,
Egypt's 5 716 Shiyakhas, Israeli sub-districts) — reported, never forced.
`skipped` are the 151 records whose ancestors the source does not publish;
`--place-orphans` keeps them under their country instead.

Verify the pack itself, offline:

```bash
bench --site site1.local execute siraj_research.civil_catalogue.verify --kwargs '{"deep": True}'
```

Expect `{"ok": true, "pack": "siraj-civil-catalogue-1", "countries": 194, "records": 421822}`.

If a 2.9.0 import ran before 2.9.1, it may have created a row beside the
reference row it duplicated (Palestine: a second "Ramallah", because 2.9.0 did
not read the reference aliases). Find and remove it — rehearse first:

```bash
bench --site site1.local siraj-research civil-catalogue-duplicates --country PS
bench --site site1.local siraj-research civil-catalogue-duplicates --country PS --apply
```

`--apply` removes only rows with no children and no geometry; anything else is
reported as `blocked` and left alone.

In the desk, open any **Country**: the *Civil catalogue* section shows
`Published · Stored · Missing` per level, with **Preview** for everyone who may
read and **Store this country** (System Manager, countries under 5 000 records).
Larger countries show the bench command to copy.

### 10d. Entering and storing data: the reference (v2.7.1)

**[Open Admin Data](https://openadmindata.org/)** is the reference for
administrative *vocabulary*: which levels a country has and what they are
called. 194 countries, CC BY 4.0, static JSON, no authentication:

```text
https://openadmindata.org/api/v1/countries.json          # every country's levels
https://openadmindata.org/api/v1/countries/jp.json       # one country, all levels
```

SIRAJ ships a copy of the **level names only**
(`offline_data/admin_level_names_v1.json`, 22 KB, generated by
`tools/build_admin_level_names.py`) so a detected unit is named correctly and no
click ever depends on the network. The credit line the licence requires — "names
derived from Open Admin Data (https://openadmindata.org), CC BY 4.0" — travels
with the file.

What the app takes from it, and what it must never take:

| Takes | Never takes |
| --- | --- |
| Level names (Prefecture, Wilaya, Oblast, Ward) | Its identifiers (`JP35`) — SIRAJ's P-codes (`JP-13`) stay the identifiers |
| Level order | Its geometry — it publishes centroids, not boundaries |
| (for the operator, on screen) names, codes, coordinates | Its record set — no bulk import, no new DocTypes, no re-import |

**Resolution order** for a label, implemented once in
`siraj_research/admin_level_names.py`:

1. a level the country's registered configuration defines → that label
   (Palestine stays `Governorate`, because that is what the operator maintains);
2. the reference vocabulary (Japan level 1 → `Prefecture`);
3. a neutral `Admin level N` — never a wrong institutional name.

Every detected entry reports which of the three applied, as `label_source`, so
the difference is visible rather than assumed. A country missing from the table
is added by re-running the builder, which reads one README per country.

### 10c. Auditing and drawing the world layer (v2.7.0)

**Country-link audit.** `bench --site site1.local siraj-research world-audit`
writes nothing and reports, for every world polygon: a valid Country link, a
missing one, a link to a Country document that does not exist, or ISO codes the
site cannot match — plus the case that looks fine and is not, where the linked
Country's own `code` disagrees with the P-code prefix. An unmatched code is a
data-governance question, not a bug: nothing is invented.

**Detected, not registered.** Outside the six configured countries the world
layer identifies the country and the first-level unit, and the map status line
says exactly what was detected (`Detected Japan (JP) / Tokyo (JP-13) — Prefecture
· SIRAJ-OFFLINE-WORLD`; the label comes from §10d, not from the Palestinian
taxonomy). No `Governorate` documents are created for 4 488 foreign units; the
Link fields stay empty by design, because a Link to a record that does not exist
is not a reference.

**Outlines on demand.** Selecting a unit fetches its own simplified outline
(`api.geo_extent.admin_outline`) instead of shipping the world pack: 1 500–2 000
vertices, 5 decimals, insignificant islands dropped before simplification, and
`area_retained` reported, and two boxes: `bbox` frames the geometry actually
sent, `bbox_all` is the unit's true extent including parts too small to draw
(Tokyo reaches 154 °E through Minami-Torishima; its drawn outline stops at
142 °E). Measured on the bundled pack: Tokyo 3 KiB, France
32 KiB, Canada 35 KiB at 97.5 % area retained — versus 1.8 MB (level 0) and
4.4 MB (level 1) for the whole world. Everything is read from this site's
database; the basemap tiles remain a separate, optional capability.

### 10g. Links that point at nothing (v2.9.6)

A Link is stored as text and nothing validates it on write, so a site can hold
`Place.governorate = "IL-D"` from a dataset that was imported once and is gone
from the bench. The desk then says **"Governorate: IL-D did not match any
results."** every time the form opens, and the map's extent lookup is asked about
a unit that does not exist.

```
bench --site site1.local siraj-research dangling-links
```

It reads the app's own DocType files for every Link into Country / Governorate /
District / Municipality / Village / Community — 45 fields today — and reports
each field that points at nothing: how many rows, how many distinct values, a
sample, and the useful part, how many of those values are the `pcode` or `code`
of a document that *does* exist.

```json
{"checked": 45,
 "findings": [{"doctype": "Place", "field": "governorate", "target": "Governorate",
               "rows": 3, "values": 1, "repointable": 0, "dangling": 1,
               "rows_sample": [{"row": "PL-001", "value": "IL-D", "repoint_to": null}]}],
 "rows_affected": 3, "repointable": 0, "dangling": 1}
```

`--apply` re-points only the provable ones (`IL-D` → the Governorate whose
`pcode` is `IL-D`). `--clear` additionally unsets the values that answer to
nothing; that rewrites data, so run the report first. Neither invents a value:
`IL-D` on a site whose governorates are stored under other codes is a question
for a person, not a guess for a command.

**The map answers instead of failing.** `admin_extent` now returns
`{found: false, reason: …}` for a selection that is not there — `document_not_found`,
`unsupported_doctype`, or `server_error` with the exception's type and message,
plus a traceback in the Error Log — and it accepts the `{doctype, name}` object
the map sends (binding it to `pcode` was one way to get a 500), and it recognises
`Municipality`, `Village` and `Community` as selection doctypes instead of
treating them as unknown. The console says which of the three happened.

### 10b. Worldwide coverage (v2.6.0)

The detail pack answers six countries. The world pack answers everywhere else —
offline, from the database:

```bash
cd ~/frappe-bench
for i in 1 2 3 4 5 6; do
  bench --site site1.local siraj-research install-world-pack --limit 1000
done
bench --site site1.local siraj-research world-pack-status
```

4 727 polygons in chunks of 1 000; every chunk resumes from what is already
written, and the layer answers no clicks until the last chunk marks it
`Complete`. Pass: `dataset.import_status: "Complete"`, `rows: 4727`,
`countries: 239`, `active_is_world: false`.

What it does **not** do: it never becomes the active dataset, never rebuilds the
browser package (`geo-package.json` stays the small detail pack), and never
overwrites a detail boundary — a Ramallah click still returns `PS-RBH`, not the
world layer's coarser `PS-WBK`. Data: Natural Earth 1:10m, public domain,
"Made with Natural Earth.".

**What the lock does** (`lock_offline_mode`):

```text
allow_tile_fetch = 0
online_geocoder_enabled = 0
```

From that moment the live site uses only local bench / same-origin assets.

---

### 10h. More than one spouse (v2.10.0)

`Person` had one `spouse_name` block, which cannot hold a second wife or a
former husband. A marriage is now a **row**: the `Marriages` table in the
person's **Family** tab holds one row per union — its own status (Married,
Divorced, Widowed, Separated), its own dates and place, and optionally the
spouse's own `Person` record. `Marital status` gained **Divorced**, and a
divorce no longer hides the Spouse and Children sections.

With rows present the person-level `marital_status` is derived from them
(Married if any union is ongoing; Divorced if every union ended in divorce;
otherwise left as typed — Widowed and Separated are union facts the field cannot
express). `Current spouse` is derived too: the other partner of the newest
ongoing union. When a row links a `Person`, the same union is written on that
record, matched on `(person, marriage_date)`, and removed when the row is.
Like the Spouse and Children sections, the table hides for a person recorded
as **Single** — and never while rows exist, so a status change cannot hide a
recorded marriage.

An existing dossier keeps its flat `spouse_name` block. To turn what it proves
into a first row:

```
bench --site site1.local siraj-research marriages-backfill
bench --site site1.local siraj-research marriages-backfill --apply
```

A rehearsal is the default; `Single`, Widowed and blank are reported as
`skipped_ambiguous` rather than converted. The full contract is
[`person-family.md`](person-family.md).

## Act V — Verification (the station is ready)

Walk this checklist after every install or sync.

```bash
cd ~/frappe-bench

# 1. build stamp
grep -n SIRAJ_BUILD apps/siraj_research/siraj_research/record_icons.py

# 2. package on disk
python3 -c "import json; p=json.load(open('apps/siraj_research/siraj_research/public/data/geo-package.json')); print(p['dataset'], p['etag'], len(p['rows']))"

# 3. stop control present
grep -n stop_bootstrap apps/siraj_research/siraj_research/doctype/geo_settings/geo_settings.json

# 4. cascade helper wired
grep -n siraj-cascade apps/siraj_research/siraj_research/public/js/siraj.bundle.js
```

Browser smoke test:

1. Hard reload once.
2. Console: `offline geo index ready: ...` — no `geo_package.current` error.
3. Open any form with a **Location** section (Person, Place, Institution, …).
4. Select **Country** → move to the next field → options are that country’s
   Governorates only.
5. Select a **Village** → District / Governorate / Country backfill upward.
6. Map → **Offline basemap** renders; DevTools Network shows no requests to
   `tile.openstreetmap.org`, `server.arcgisonline.com`, or geocoders.
7. Geo Settings shows **Stop Offline Bootstrap**.

---

## Act IV-b — Adding another region (Lebanon, Iraq, Egypt, …)

While still online, download a Geofabrik extract for the country, then run one
command:

```bash
# examples — put PBFs under ~/frappe-bench/geodata/osm/
bench --site siraj-v16-test.local execute siraj_research.geo_bulk.setup_region \
  --kwargs '{
    "dataset_code": "OSM-LB",
    "source_path": "/home/frappe/frappe-bench/geodata/osm/lbn-latest.osm.pbf",
    "label_en": "Lebanon (OSM)",
    "activate": True,
    "export_package": True
  }'
```

> `--kwargs` is Python `eval`, not JSON — use `True` / `False`, not `true` / `false`.
> Absolute paths only (`~` is not expanded inside `--kwargs`).

Repeat for `OSM-IQ` (Iraq), `OSM-EG` (Egypt), or any other Geofabrik region.
`setup_region` will:

1. create the **Boundary Dataset** row if missing;
2. run `osmium` to extract administrative polygons (needs `osmium-tool`);
3. import polygons and materialise Country → Community rows;
4. optionally activate the dataset and re-export the offline geo package.

A failed import with `0` features almost always means the PBF was missing —
delete the dataset row, fix the path, and rerun. Never leave `Failed / 0`
rows behind.

After every new region, re-run **Act V** verification with the new active
dataset etag.

### CLI rules for `siraj_research` (historical examples; disposable site only)

| Avoid | Guidance |
| --- | --- |
| `--kwargs '{... "true"}'` | Python: `"True"` (`--kwargs` is `eval`, not JSON). |
| `frappe.client.set_value` without `name` on Geo Settings | Include `"name":"Geo Settings"` (Singles need it). |
| `prepare_osm --kwargs '{"dataset": ...}'` | Use the actual API parameters (`input_path`, `output_dir`, `run`) or review `setup_region`. |
| `bench update --reset` to refresh this app | Do not use it for app-only work. Follow release-specific, authorized steps. `bench migrate` still changes site state and runs patches; it is not a safe default. |
| Running `setup_region` before it exists on the bench | Verify the exact app revision and available APIs first; older release-specific notes may be stale. |

The following `setup_region` note is release-history from an older checkout;
verify the actual API against the exact app revision before using it.

## Epilogue — no generic update ritual

The previous generic `git reset --hard origin/main` plus `bench migrate`
recipe is withdrawn. A reset discards local app changes; `bench migrate`
executes schema changes and pending patches, and may alter or delete data. It
is not a dry run or an automatically safe app-only update. Do not use a generic
copy/paste update sequence on an existing site.

For an existing site, follow `../V16_MIGRATION_PLAN.md`,
`../V16_DEPLOYMENT_GUIDE.md`, and `../V16_ROLLBACK_GUIDE.md` only after the
exact-target test gates pass, the site-specific effects have been reviewed, a
complete database-plus-files backup has been restored and verified on an
isolated clone, and the release owner explicitly authorizes the rehearsal.

For repository checks and disposable Bench test commands, use
`../V16_LOCAL_VALIDATION.md`. It explicitly excludes site migration. The
older V2.0.0 migration recipe previously in this section is removed; those
historical release notes are not evidence of Frappe v16 compatibility.

Release notes: `RELEASE_NOTES_V2.0.0.md`.

### Release tags

| Tag | Meaning |
| --- | --- |
| `v2.12.7` | Relationship-dialog Data Group prefill race fix (A-33) (2026-12-18) |
| `v2.12.6` | Group-less-site heal (ensure+adopt Data Group patch) + repaired/wired coordinate-map tests (2026-12-15) |
| `v2.12.5` | Data Group list-sort fix: single bare `sort_field` for the v16 SortSelector (2026-12-15) |
| `v2.12.4` | Single fixed default Data Group: not selectable, auto-applied, first in every list (2026-12-15) |
| `v2.12.3` | Map overlay i18n (stats/palette/charts) + safe error text in Geo Settings (2026-12-15) |
| `v2.12.2` | Explorer relationship-save group fix, geo package 304 fast-path, markercluster global-L guard (2026-12-15) |
| `v2.12.1` | locale-correct hierarchy/cascade/form labels, fully translated phone validation, and form-map stacking + wheel-zoom fixes (2026-12-15) |
| `v2.12.0` | contextual 11-entry SIRAJ Dock, dedicated Sidebars with scoped shortcuts, grouped Sidebar navigation, and formal SIRAJ app branding (2026-12-13) |
| `v2.11.0` | the v16.65 desk surface: an app-rooted **Dock**, a standard **Workspace** with four quick lists, a bilingual field-guide custom block, two operational number cards and two charts, card icons/descriptions and accurate `link_count`, sidebar `allowed_item_types`/`editor_roles`, optional advanced onboarding, and a contract suite for every block and filter (2026-12-13) |
| `v2.10.3` | CI green: the whitelisted-endpoint census catches up with the six endpoints v2.9.0 added (56 → 58), a bench test compares marriage dates as text instead of `str`/`date`, and `ar.csv` is LF again (2026-12-03) |
| `v2.10.2` | the Marriages section obeys the marital status like Spouse and Children do — hidden for a person recorded as Single — while the rows themselves keep it visible, and a blank status still shows it (a widow's union is recorded here) (2026-12-03) |
| `v2.10.1` | `marriages-backfill` says why it found nothing: `persons_total`, `examined`, `skipped_no_name` and a `hint` on an empty archive, so "0 rows" is a fact about the data instead of a command that looks broken (2026-12-03) |
| `v2.10.0` | more than one spouse: `Marital status` gains **Divorced** (and stops hiding the family it produced), a marriage becomes a row in the new `Person Marriage` table — its own status, dates and place, the spouse optionally linked to their own record — with `marital_status`/`current_spouse` derived from the rows, the reciprocal row kept on the spouse's dossier, and `marriages-backfill` to give existing single-spouse records their first one (2026-12-03) |
| `v2.9.6` | Links that point at nothing: `dangling-links` finds every administrative Link whose value is no document in this site (45 fields, read from the app's own DocType files), re-points the ones whose value is a real `pcode`/`code` with `--apply`, and names the rest instead of guessing; `admin_extent` answers `{found: false, reason}` — `document_not_found`, `unsupported_doctype`, `server_error` with the exception — instead of a bare 500, accepts the `{doctype, name}` object the map sends, and knows `Municipality`/`Village`/`Community` (2026-12-03) |
| `v2.9.5` | the surplus report tells the truth about provenance: `unexplained` is scoped to the levels that actually hold extra rows (it used to list a country's Governorates whenever any level had a surplus), every row carries `provenance` (`not_from_the_catalogue` when it has no `parent_pcode`) and `source_dataset`, and `repair-links` reports `no_parent_code` instead of the meaningless `unresolved` (2026-12-03) |
| `v2.9.4` | a migrate can no longer run backwards: `before_migrate` refuses a checkout whose DocType JSONs lack columns the database is holding, before any schema sync; the runbook gains the diverged-branch recovery (`git reset --hard` to the release, old tip kept as a tag) after a 2.2.0 checkout was pointed at a 2.9.1 site (2026-12-03) |
| `v2.9.3` | the hierarchy the import never linked: imported Districts carried no Governorate and imported Municipalities carried a District's name there — `civil-catalogue-repair-links` restores the chain from the P-code for rows already on a site; `civil-catalogue-duplicates` now reports a surplus it cannot merge (`needs_review`, `unexplained`) instead of "0 rows" (2026-12-03) |
| `v2.9.2` | `civil-catalogue-status` stops hiding the truth: `missing` counts only levels SIRAJ can store (Egypt's 5 716 Shiyakhas are `unplaceable`, not 5 569 missing), a per-level `surplus` exposes rows the pack does not publish, and `--summary` prints totals plus only the countries still owing rows (2026-12-03) |
| `v2.9.1` | the catalogue meets a real bench: the District `source_feature_id` read that killed the full import (MySQL 1054), a second Ramallah from unread reference aliases, `civil-catalogue-duplicates`, and `--kwargs '{"deep": True}'` (2026-12-03) |
| `v2.9.0` | every published level stored: 421 822 municipal records over 194 countries (openadmindata.org, CC BY 4.0) in Country → Governorate → District → Municipality → Village → Community, `civil-catalogue-import` / `-status`, and a coverage panel on the Country form (2026-12-03) |
| `v2.8.0` | depth is a fact, not an impression: `depth-status`, a `depth` block on every click, ancestor fallback for selections below the boundary depth, and country-vocabulary labels in the picker (2026-12-03) |
| `v2.7.1` | `admin_outline` reports `bbox` (what it drew) separately from `bbox_all` (the true extent); detected units are labelled in their own vocabulary — Tokyo is a **Prefecture**, not a Governorate — from the Open Admin Data reference (2026-12-03) |
| `v2.7.0` | Country-link audit (`world-audit`, read-only), detected-but-unregistered display in the map status line, and on-demand outline fetching so a world unit is drawn without shipping the world pack (2026-12-03) |
| `v2.6.2` | the map fits a unit's **main part**, not its outlying islands: Tokyo Metropolis no longer zooms out to the North Pacific, while a country's archipelago extent is untouched (2026-12-03) |
| `v2.6.1` | fix: the world dataset's `license_id` is `Public Domain` (the Select's own wording), so `install-world-pack` no longer dies on its first chunk; schema-contract tests (2026-12-03) |
| `v2.6.0` | **the map is global**: `world_pack_v1` (239 countries, 4 488 first-level units, Natural Earth 1:10m) imported by `install-world-pack` as the database-only fallback for clicks outside the detail pack; the detail layer always answers first (2026-12-03) |
| `v2.5.1` | extent payload names the country for display (`country_code`/`country_name`) instead of only the Frappe `Country` link value (2026-12-03) |
| `v2.5.0` | **Palestine complete**: 16/16 governorates, `PS-BTH`/`PS-JEM` from geoBoundaries gbOpen ADM2 (CC-BY-4.0), one coherent tiling; rival claims surfaced in `candidates` (2026-12-03) |
| `v2.4.8` | pack repair: `name_ar` holds Arabic or nothing (`IL-TA`, `NL-BQ3` were Hebrew/Dutch); re-import bumps `index_version` so cached packages refresh (2026-12-03) |
| `v2.4.7` | the exported package is verified reachable through `sites/assets` (link repaired, `asset.readable` reported); bootstrap mode falls back to the API instead of dying on a 404 (2026-12-03) |
| `v2.4.6` | shapely alone resolves points and exports the offline package (pyproj/pyogrio are upload-only) · failed gate degrades to bbox instead of dropping the chain (2026-12-03) |
| `v2.4.5` | `area_m2` widened to bigint (decimal overflowed at 1M km²) · import survives an unmigrated column by storing exact-or-NULL, never truncated (2026-12-03) |
| `v2.4.4` | `install-offline-pack` can create its dataset (`source` fits the 120-char column) · import path covered end to end by a fake bench (2026-12-03) |
| `v2.4.3` | Deploy runbook corrected: remote name (`upstream`), shallow clone, positional `setup requirements`, prove-the-checkout step (2026-12-03) |
| `v2.4.2` | Bench commands print their result · operator runbook for the 2.4.x geography deploy (2026-12-03) |
| `v2.4.1` | Selecting an administrative unit fits the map to its extent (`geo_extent`) · Web-Mercator zoom computed server-side · programmatic chain fills never move the map (2026-12-03) |
| `v2.4.0` | Bundled offline administrative pack (95 polygons, IL/PS/EG/IQ/LB/NL) · `install-offline-pack` · map click identifies immediately (2026-12-03) |
| `v2.3.1` | Country field never empties a form · full ISO 3166-1 country index on both sides · Palestine resolves to PS (2026-12-03) |
| `v2.3.0` | Frappe v16 support · curated sidebar and tree-view controls · single-language sidebar labels translated at render time · Explorer identity card · ordered Leaflet/marker-cluster lease (2026-12-03) |
| `v2.2.0` | Person phone table · name components · name decomposition · governorate geo fill · map filter builder (2026-11-24) |
| `v2.1.0` | GD/GC isolation · quiet boundary review · Arabic Desk controls · UI lifecycle fixes (2026-11-23) |
| `V2.0.0` | Family · map search · onboarding · demo data · quality scoring (2026-11-18) |
| `v1.1.0` | Cascading + bootstrap stop control |
| `v1.0.0` | First hierarchy foundation |
| `v1.x.0` | Features |
| `v1.0.x` | Fixes only |

### Development loop (every new change)

1. Branch from latest `main`.
2. One feature per PR, tests included.
3. Review actual results for **Pure-Python**, **Node Unit Tests**, **Static
   Validation**, **Ruff (changed files)**, and the configured Frappe v16
   integration workflow; confirm branch-protection requirements separately.
4. Merge to `main` only through the PR.
5. Tag if it ships.
6. For an existing site, do not run a generic migration command. Follow the
   authorized clone rehearsal and release gates in `../V16_MIGRATION_PLAN.md`.
7. Perform browser/behavior smoke tests only on the disposable target site.

---

*The station is online only while it prepares itself. When preparation ends,
the network door closes — and the hierarchy still cascades.*
