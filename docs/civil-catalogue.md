# The civil catalogue: every published level, stored

SIRAJ's hierarchy is six DocTypes — **Country → Governorate → District →
Municipality → Village → Community**. Before this release the app could *name*
those levels for 194 countries, but only the bundled boundary pack could fill
them, and a boundary proves one level. Everything below it was an empty field.

This release stores the whole published tree instead: **421 822 records across
194 countries**, every level the source publishes, in the DocTypes that already
exist. No new DocType, no schema migration, no re-import of anything already
stored.

| Fact | Value |
| --- | --- |
| Pack | `siraj-research` bundle `siraj-civil-catalogue-1` v1.0.0 |
| Source | [openadmindata.org](https://openadmindata.org) (`github.com/open-admin-data/*-administrative-divisions`) |
| Licence | **CC BY 4.0** — attribution is stored in the manifest and shown in the UI |
| Countries | 194 of 195 repositories (Nauru publishes no country code in its README) |
| Records | 421 822 |
| By source level | level 1: 3 192 · level 2: 56 928 · level 3: 110 930 · level 4: 250 772 |
| Bundle size | 7.5 MB, 195 files (`manifest.json` + one `xx.json.gz` per country) |
| Geometry | **none** — names, parents, identifiers and centroids only |

Largest: Indonesia 88 295, Thailand 88 187, Philippines 43 771, Egypt 6 108,
Brazil 5 599, Azerbaijan 4 668, Benin 4 404, Viet Nam 3 355, United States 3 192,
Argentina 2 930. Smallest: Palestine 18, Israel 23, Iraq 413, Lebanon 1 644,
Netherlands 468, Japan 1 644, Kenya 1 787.

## The three decisions

### 1. A source level is matched by its *name*, not its position

Countries do not agree on what level 2 means. Palestine's level 1 is a *Region*
(a concept SIRAJ does not have); Egypt's level 3 is a *Shiyakha*. Positional
mapping would file both somewhere wrong and call it success.

So for every country SIRAJ already configures, the source's `level_name.en` is
matched against the labels the app uses for that country:

| Country | Source levels | Stored as | Not stored |
| --- | --- | --- | --- |
| Palestine | Region, Governorate | Governorate ← level 2 | Region (2 records) |
| Egypt | Governorate, Markaz, Shiyakha | Governorate ← 1, District ← 2 | Shiyakha (5 716) |
| Lebanon | Governorate, District, … | Governorate ← 1, District ← 2 | level 3 (1 610) |
| Israel | District, … | District ← level 1 | level 2 (17) |
| Netherlands | Province, Municipality | Governorate ← 1, Municipality ← 2 | — |

A level that has no home is **reported, never forced**. It appears in
`unmapped` with its own name and record count, and the Country form shows it as
a grey row — "Region · 2 published · 0 stored" is information, not an error.

Everywhere else the mapping is positional, and the source's own level name is
kept in `admin_level_type`, so a Thai *Tambon* is a Municipality whose
`admin_level_type` still reads `Tambon`.

### 2. Identity comes from the source, codes come from SIRAJ

Only **Governorate** carries a `source_feature_id` column; District,
Municipality, Village and Community do not, so the importer asks each DocType
only for the columns it has (asking MySQL for a missing one is error 1054, which
is how 2.9.0's first full run died). Every row's `source_feature_id` is the
identifier the source publishes
(`JP13`, `PS0101`, a 10-digit BPS code). Those are **never** used as SIRAJ
P-codes — they are a different namespace, and a P-code is what the rest of the
app joins on.

Codes are derived from the parent P-code plus a slug: `PS-RBH-AL-BIREH`,
`JP-13-TOKYO-SHINJUKU`-style, capped at 64 characters with a `-2` suffix on
collision. Deterministic, so the same bundle always produces the same codes.

Re-running is therefore safe. For each record, in order:

1. **same `source_feature_id`** → the row already exists: matched, not written.
   If that row was created by an earlier import and a reference twin exists, the
   twin is followed instead (`matched_by: {"twin": 1}`) and the artefact is
   listed in `duplicates`;
2. **same normalised name at the same level** → matched (`exact`). The same parent
   outranks a stranger, an ambiguous name never matches, and reference aliases
   count as names — `PS-RBH` is "Ramallah and al-Bireh", alias "Ramallah";
3. **the P-code this record would be given already exists** → matched (`pcode`);
4. **one name is a word-prefix of the other and only one row fits** → matched
   (`contained`): "Ramallah" ⊂ "Ramallah and al-Bireh";
5. anything else → created.

A hand-made `PS-JEN` keeps its name and gains `source_feature_id: PS0101` and
`label_ar: جنين`. It is not renamed, not duplicated.

### 3. The tree is walked, not assumed

Palestine's governorates hang off *Regions*, which SIRAJ does not store. Their
real parent is the country, and the importer walks up until it finds something
that exists. The same walk fills every ancestor Link a row needs
(`country`, `governorate`, `district`, `municipality`, `village`), so a Village
carries its whole chain rather than one pointer.

Two edge cases are handled explicitly and reported:

* **Orphans** — 151 records whose ancestors the source never publishes at all
  (Mali: 149 arrondissements without a parent link; South Sudan: 2). Skipped by
  default, counted in `orphans`, listed by id and name. `--place-orphans` keeps
  them under the country with a note in `description_en` saying exactly that;
  nothing is invented either way.
* **Filtered ancestors** — `--levels 2` alone will not attach a district to the
  country because its governorate was excluded; it is reported as
  `parent_not_imported` instead.
* **Repeated names inside one parent** — Egypt has districts that share a name
  within a governorate. A row created during a run is claimed by the record that
  made it, so 392 source records are 392 rows, and a second run creates none.

## Duplicates left by an earlier run

An import can only fail this way once: 2.9.0 did not read the reference aliases
and created a second "Ramallah". `civil-catalogue-duplicates` finds such rows
across every country and proves what removing them would cost:

```bash
bench --site site1.local siraj-research civil-catalogue-duplicates --country PS
bench --site site1.local siraj-research civil-catalogue-duplicates --country PS --apply
```

A row is removed only when it was created by this importer (`source_kind:
Imported`), has **no children** and **no geometry**, and stands beside a row the
site already had. Anything else is reported as `blocked` and left alone. Without
`--apply` nothing is written.

Two rows this importer created *next to each other* are the case it will not
merge: which of the two is the record is a judgement, not a fact. They are
listed under `needs_review` with their P-codes and creation stamps instead, and
`--apply` leaves them where they are.

## The reconciliation

The command prints a ledger, and it balances:

```text
bundle_records   421 822
accounted_for    421 822   created 414 326 + unmapped 7 345 + orphans 151
```

7 345 records sit at levels SIRAJ has no DocType for (Regions, Shiyakhas,
Israeli sub-districts). They are *known*, not lost: they are in the bundle, in
the manifest counts, and in every report. With `--place-orphans`, stored rises
to 414 477 and orphans fall to zero.

## Commands

```bash
# What the pack publishes versus what this site stores, per country.
bench --site site1.local siraj-research civil-catalogue-status
bench --site site1.local siraj-research civil-catalogue-status --country PS

# Totals, plus only the countries that still owe rows (a 194-country dump is long).
bench --site site1.local siraj-research civil-catalogue-status --summary

# See exactly what would happen. Writes nothing.
bench --site site1.local siraj-research civil-catalogue-import --country PS --dry-run

# Store one country, every published level.
bench --site site1.local siraj-research civil-catalogue-import --country PS

# Store every country in the pack (commits per 100-row chunk; re-runnable).
bench --site site1.local siraj-research civil-catalogue-import

# Levels 1–2 only, 5 000 rows per country, keeping orphans under the country.
bench --site site1.local siraj-research civil-catalogue-import --levels 1,2 \
  --limit 5000 --place-orphans

# A Country row that does not exist yet.
bench --site site1.local siraj-research civil-catalogue-import --country NR \
  --create-countries --dry-run
```

Palestine, end to end, on a site with the Country row already present:

```text
$ bench --site site1.local siraj-research civil-catalogue-import --country PS
{
  "pack": "siraj-civil-catalogue-1",
  "dry_run": false,
  "totals": {
    "countries": 1,
    "created": 16,
    "matched": 0,
    "updated": 0,
    "skipped": 0,
    "bundle_records": 18,
    "unmapped_records": 2,
    "orphan_records": 0,
    "accounted_for": 18,
    "balanced": true
  },
  "countries": [ { "country": "PS", "by_level": {
      "1": {"doctype": "Governorate", "source_level": 2, "created": 16} },
      "unmapped": {"1": {"label": "Region", "records": 2, "reason": "level_not_declared"}} } ]
}
```

A second run reports `"created": 0, "matched": 16`.

## What each row carries

| Column | Value |
| --- | --- |
| `name`, `code`, `pcode` | the derived P-code (`PS-JENIN`) |
| `label_en` / `label_ar` | the source's English and local name — Arabic **only when the local name is Arabic** |
| `parent_pcode` | the nearest stored ancestor |
| `country`, `governorate`, `district`, … | Link fields for the whole chain |
| `admin_level_type` | the source's own level name (`Prefecture`, `Tambon`, `Shiyakha`) |
| `latitude` / `longitude` | the source centroid |
| `source_kind` | `Imported` |
| `source_feature_id` | the source identifier, never a SIRAJ code |
| `sort_order`, `disabled`, `is_system` | `10 × position`, `0`, `0` |

Writes go through `frappe.db.bulk_insert` in 100-row chunks with per-row
fallback, so one bad row cannot abort a country; each chunk commits. A run
interrupted halfway leaves a consistent prefix, and re-running completes it
without duplicating anything.

### How to read a status row

Three numbers, and the difference between them is the whole point:

| field | means |
| --- | --- |
| `published` | every record the source prints for that country (Palestine: 18) |
| `placeable` | the published records that sit at a level SIRAJ has a DocType for (16) |
| `stored_placeable` | how many of those this site holds |
| `missing` | `placeable − stored_placeable`, never below zero — **the number to act on** |
| `unplaceable` | published records with no SIRAJ level (2 Regions, Egypt's 5 716 Shiyakhas); reported, never imported, never counted as missing |
| `surplus` | stored rows the pack does not publish at that level, per level |

`missing` deliberately ignores the unplaceable levels. Before v2.9.2 it did not,
so Egypt — 27 governorates and 365 districts stored, 5 716 Shiyakhas that can
never be stored — read `"missing": 5569` forever, and an operator re-running the
import could never clear it.

`surplus` is the other direction and it exists because a clamped `missing` hides
it: a site holding **512** districts against 365 published reads `"missing": 0`,
which looks healthy. It is not. On Egypt that is 147 rows, usually duplicates
left by an import that ran before the v2.9.1 identity fixes:

```bash
bench --site site1.local siraj-research civil-catalogue-status --country EG   # surplus { "2": 147 }
bench --site site1.local siraj-research civil-catalogue-duplicates --country EG
bench --site site1.local siraj-research civil-catalogue-duplicates --country EG --apply
```

That command answers in the same units as the report, so the two can no longer
disagree:

| field | means |
| --- | --- |
| `surplus` | stored rows beyond what the pack publishes, per level (`{"2": 147}`) |
| `rows` | duplicates it can prove and remove (`safe_to_merge` / `blocked`) |
| `review` | same-label groups it will **not** merge, with every member's P-code, `source_kind` and creation |
| `unexplained` | up to 25 rows per surplus level whose name the pack does not publish, with `provenance`, `parent_pcode`, `source_kind` and `source_dataset` |
| `unexplained_counts` | exact counts behind that sample: `{"2": {"not_from_the_catalogue": 147}}` |

`provenance` answers the only question that matters when the rows turn out not to
be duplicates:

* `not_from_the_catalogue` — the row has **no `parent_pcode`**. This importer
  always writes one, so the row predates the catalogue: it came from the OSM
  boundary import, a spreadsheet or somebody's hands.
* `unmatched_name` — it has a P-code parent but the pack publishes nothing under
  that name. Either it is extra data or the pack spells the record differently.

Only levels that hold **more** rows than the pack publishes are examined, so a
country whose Governorate names are spelled differently by the pack ("Asyut" vs
"Assiut") does not fill the report with rows that are not surplus at all.

A group of same-named rows is only a surplus when it holds **more** rows than the
pack publishes under that name (Egypt publishes some district names many times
over). Hand-made rows are not duplicates and are never touched: the command only
proposes rows it can prove share an identity, and says why it refuses the rest.

## The hierarchical links an import must write

Every imported row carries its whole chain as Links — a District its Governorate,
a Municipality its District and its Governorate, a Village all four. Until 2.9.3
the importer labelled each ancestor one level too high, and `bulk_insert` does not
validate Links, so nothing complained: imported Districts had **no** Governorate
and imported Municipalities had a **District's** name in the Governorate field.

The P-code already says where each row belongs, so the repair is a fact, not a
guess:

```bash
bench --site site1.local siraj-research civil-catalogue-repair-links --country EG
bench --site site1.local siraj-research civil-catalogue-repair-links --country EG --apply
```

It works from each row's own `parent_pcode` — never by splitting a code, which
would fail on long names because P-codes are length-capped. Only rows with
`source_kind: Imported` are touched; a row somebody placed by hand is reported as
`skipped_manual` and left exactly as it is. A rehearsal is the default.

## In the desk

Open any **Country** and the form carries a *Civil catalogue* section:
`Published 16 · Stored 16 · Missing 0`, a line per level, the unmapped source
levels, the licence and attribution. Two actions:

* **Preview what would be stored** — a dry run, for everyone who may read.
* **Store this country** — only for System Manager, only for countries under
  5 000 records. Larger countries show the exact bench command instead, because
  88 000 rows in an HTTP request is a timeout, not an import.

The same data is available over the API:

```text
GET  /api/method/siraj_research.api.civil_catalogue.coverage?country=PS
GET  /api/method/siraj_research.api.civil_catalogue.levels
POST /api/method/siraj_research.api.civil_catalogue.preview   country=PS
POST /api/method/siraj_research.api.civil_catalogue.run       country=PS
```

`run` requires write permission on Country and refuses any country above
`MAX_INLINE_ROWS` (5 000).

## Offline, and honest about it

The pack is inside the app: no download, no upload, no runtime call to
openadmindata.org. It is the second-largest thing the app ships and it is
verified like the others:

```bash
bench --site site1.local execute siraj_research.civil_catalogue.verify --kwargs '{"deep": True}'
```

`deep: true` re-hashes all 195 files (7.5 MB) and compares them to the manifest.
`verify()` without arguments only checks the manifest and file presence.

## Rebuilding the pack

`tools/build_civil_catalogue.py` regenerates the bundle from the 195 public
repositories through the GitHub API (the contents API returns an empty body for
files over 1 MB, so it uses the git tree + blob API):

```bash
GH_TOKEN=… python tools/build_civil_catalogue.py --cache ~/.cache/siraj-oad --deep all
```

`--only JP,PS` builds a subset; `--deep all` includes the per-province village
files (level 4) instead of only the `all-<level>.json` summaries. The result is
byte-stable per source revision, and the manifest records each country's
`records`, `levels`, `counts`, `file`, `bytes`, `sha256` and `sources`.

## Attribution

> Administrative divisions derived from Open Admin Data (https://openadmindata.org), CC BY 4.0.

The attribution line is stored in the manifest, printed by the status command,
returned by the API (`coverage.attribution`) and displayed under the Country
panel. CC BY 4.0 requires it wherever the data is shown; nothing in this app
shows the catalogue without it.
