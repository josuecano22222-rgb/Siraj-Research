# SIRAJ 2.7.0 — auditable, legible, visible

`__version__ = "2.7.0"` · build stamp `2026-12-03.v2.7.0` · 2026-12-03

2.6.x made the world answer a click. This release closes the three questions
that answer left open: are the Country links sound, what do we show when a unit
has no registered hierarchy record, and how is a world unit *drawn* without
shipping 6.2 MB to the browser.

## 1. Country-link audit — read-only

```bash
bench --site site1.local siraj-research world-audit
```

Classifies every one of the 4 727 world polygons into exactly one state and
prints the table:

| State | Meaning |
| --- | --- |
| valid | `country` points at a `Country` document whose `code` matches the P-code prefix |
| missing | no `country` value, and the ISO code has no `Country` document |
| orphan | `country` holds a value, but no such document exists |
| mismatch | the link resolves, but that Country's `code` disagrees with the P-code prefix — the dangerous one, because nothing looks empty |

It writes nothing, creates no `Country` records and commits nothing. Whether an
unmatched territory *should* exist as a document is your decision; the audit
reports it and stops.

## 2. Hierarchy — Option A, with Option C on top

The world layer identifies the country and the first-level unit; it does **not**
create `Governorate`/`District` documents for 4 488 foreign units. Instead the
answer carries the detection:

```json
"detected": [
  {"level": 0, "level_label": "Country", "code": "JP", "name_en": "Japan",
   "dataset": "SIRAJ-OFFLINE-WORLD", "status": "detected"},
  {"level": 1, "level_label": "Governorate", "code": "JP-13", "name_en": "Tokyo",
   "dataset": "SIRAJ-OFFLINE-WORLD", "status": "detected"}
]
```

and the map status line reads: *Detected Japan (JP) / Tokyo (JP-13) —
Governorate · SIRAJ-OFFLINE-WORLD*. Inside the six configured countries,
`detected` is empty because the registered hierarchy fills the Link fields
itself. Option B (seeding hierarchy records) remains unimplemented and
unauthorised.

## 3. Outlines on demand — visualization without the payload

The browser package stays the small detail pack. When a unit is selected, the
form asks for *that unit's* outline:

```bash
bench --site site1.local execute siraj_research.api.geo_extent.admin_outline \
  --kwargs '{"pcode": "JP-13"}'
```

Rules that make it cheap and honest:

* parts below 1 % of the unit's area are dropped first, so Canada keeps its
  continental coastline instead of spending every vertex on Arctic islands;
* the rest is simplified to ≤ 2 000 points, rounded to 5 decimals;
* the payload reports `points`, `bytes`, `tolerance_deg`, `parts_used`,
  `parts_total` and **`area_retained`** — a caller never has to guess how much
  shape was traded for size.

Measured from the shipped pack:

| Unit | Parts kept | Points | Size | Area retained | Build |
| --- | --- | --- | --- | --- | --- |
| PS | 2 / 2 | 110 | 2.0 KiB | 100.0 % | 1 ms |
| JP-13 | 10 / 23 | 157 | 3.0 KiB | 99.2 % | 1 ms |
| France | 3 / 22 | 1 907 | 32.4 KiB | 99.3 % | 6 ms |
| Indonesia | 74 / 264 | 1 989 | 36.3 KiB | 98.9 % | 40 ms |
| Canada | 30 / 412 | 1 891 | 35.4 KiB | 97.5 % | 204 ms |

Against 1.8 MB (level 0) and 4.4 MB (level 1) gzipped for the world pack, and
with no network: the geometry comes from this site's own tables. Basemap tiles
stay a separate capability.

## Deploying

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git fetch --tags "$REMOTE"
git tag --list 'v2.7.*' | sort -V
git checkout v2.7.0
grep -n '__version__' siraj_research/__init__.py    # "2.7.0"

cd ~/frappe-bench
SITE=site1.local
bench build --app siraj_research      # REQUIRED: coordinate_map.js changed
bench --site "$SITE" clear-cache
bench restart
```

No `migrate` (no schema change), no re-import (the dataset is untouched).

Verification — the four commands that matter:

```bash
echo "### 4.15 outline (expect found, points <= 2000, area_retained > 0.9)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_outline --kwargs '{"pcode": "JP-13"}'

echo "### 4.16 audit (expect total 4727, clean true or a short table)"
bench --site "$SITE" siraj-research world-audit

echo "### 4.14 fit unchanged (expect fit largest_part, zoom 10)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent --kwargs '{"pcode": "JP-13"}'

echo "### 4.3 detail guard (expect zoom 11, fit stored)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent --kwargs '{"pcode": "PS-RBH"}'
```

Then a click in Tokyo should print a status line naming Japan / Tokyo and the
dataset — that is Option C, and it is the only browser-visible change.

## Gate

`981 passed`, 414 subtests, ruff clean; Node `test_map_extent_wiring.js` 37/0,
`test_country_visibility.js` 66/0, `test_country_index.js` 47/0.

New tests: `tests/test_geo_audit.py` (10), `tests/test_geo_outline.py` (8),
`detected` structure in the resolver suite (2), outline and detected wiring in
the map suite (10 checks), plus the whitelist and bench-suite registration the
project requires of every new endpoint.
