# SIRAJ v2.5.0 — Palestine, complete

**Tag:** `v2.5.0` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.5.0`

v2.4.8 closed the last behavioural defect: the bench reports
`"name_ar": null` for Tel Aviv with `name_en` intact, Arabic preserved for
Ramallah, `index_version 2`, `etag …:2.2`, `pack_ok: true`.

Reading that report to the end showed one unfinished item, and it is the very
first thing you asked for — *load all data for Israel and Palestine*:

```
"PS": {"expected_units": 16, "level1_polygons": 14,
       "missing": ["PS-BTH", "PS-JEM"], "complete": false}
```

## What was missing

The OSM export (`country-levels`, iso2 medium) publishes 14 of the 16
Palestinian governorates. So **Bethlehem** resolved from a bounding box and
**Jericho governorate** (`PS-JEM`) had no geometry at all. Israel was already
complete at 6/6.

## What this release does

**Replaces the whole PS level-1 layer from one coherent source** —
geoBoundaries `gbOpen` ADM2 for PSE (OCHA COD-derived, **CC-BY-4.0**), which
carries all 16 ISO 3166-2 units. Topping up the two missing units was rejected:
a country whose units come from two generalisations gets slivers and double
assignments wherever they disagree by a few hundred metres. One source, one
tiling.

The two sides agree closely — independent evidence that the supplement is sound:

| Unit | gbOpen km² | OSM km² | Δ |
| --- | --- | --- | --- |
| `PS-BTH` | 654.0 | — | new |
| `PS-JEM` | 349.1 | — | new |
| `PS-HBN` | 996.2 | 995.4 | +0.1 % |
| `PS-RBH` | 839.4 | 857.6 | −2.1 % |
| `PS-JEN` | 586.6 | 579.4 | +1.2 % |
| `PS-NBS` | 600.4 | 568.7 | +5.6 % |

Union of the 16: **6 013 km²** against the known ~6 020 km² of the occupied
Palestinian territory. Zero pairwise overlap inside PS.

## East Jerusalem: a dual claim, reported

The P-coded Jerusalem governorate excludes the annexed municipal area (the OCHA
convention), while the OSM Israeli Jerusalem district covers it. So:

* the Old City → `IL` / `IL-JM` (unchanged from v2.4.8 — no regression);
* Al-Ram → inside **both** `IL-JM` and `PS-JEM`.

`resolve_point` keeps the smallest containing polygon as primary (the finer
claim) and **now lists every other containing polygon** in `candidates` with
`contains: true`, alongside `ambiguous: true` and `boundary_ambiguity`.
Previously it reported only the boolean, so a caller could not tell *whose*
other claim it was. No claim is silently erased.

## Pack

| | v2.4.8 | v2.5.0 |
| --- | --- | --- |
| features | 95 (6 + 89) | **97 (6 + 91)** |
| bytes | 63 692 | 82 897 |
| sha256 | `b17b7642…` | `ba7861aea5d408b61…` |
| coverage | PS 14/16 | **PS 16/16, IL 6/6** |
| gaps | 5 | **3** (`IQ-KR`, `NL-BQ1`, `NL-BQ2`) |

Names now come from the app's own `setup/reference_data/governorates.json`, so
the map chain and the seeded `Governorate` rows can never disagree — and the
Arabic names stay Arabic (`PS-RBH` → "Ramallah and al-Bireh" / "رام الله والبيرة").

## Deploy

No schema change. New sha → real re-import, which bumps `index_version` 2 → 3.

```bash
cd ~/frappe-bench
SITE=site1.local; APP=~/frappe-bench/apps/siraj_research; TAG=v2.5.0
cd "$APP"
REMOTE=$(git remote | head -1); git fetch --tags --force "$REMOTE"
git checkout "$TAG"
grep -n '__version__' siraj_research/__init__.py                        # "2.5.0"
sha256sum siraj_research/offline_data/admin_pack_v1/pack.geojson.gz
# ba7861aea5d408b6f328e6ed08416a215f786080e2ef6a2da55d24dfd40301d9

cd ~/frappe-bench
bench build --app siraj_research
bench --site "$SITE" clear-cache
bench restart
bench --site "$SITE" siraj-research install-offline-pack
```

Pass:

```json
{"feature_count": 97, "per_level": {"0": 6, "1": 91}, "unresolved": [],
 "version": "ba7861aea5d408b6",
 "coverage": {"PS": {"level1_polygons": 16, "missing": [], "complete": true},
              "IL": {"level1_polygons": 6, "missing": [], "complete": true}},
 "gaps": ["IQ-KR: …", "NL-BQ1: …", "NL-BQ2: …"],
 "export": {"written": true, "polygons": 97, "etag": "SIRAJ-OFFLINE-ADMIN:3.2",
            "asset": {"readable": true}}}
```

The two clicks that were impossible before, plus the two that must not regress:

```bash
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 31.7054, "longitude": 35.2024}'   # Bethlehem -> PS-BTH
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 31.8667, "longitude": 35.4500}'   # Jericho -> PS-JRH
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 31.9038, "longitude": 35.2034}'   # Ramallah -> PS-RBH
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 32.0853, "longitude": 34.7818}'   # Tel Aviv -> IL-TA
```

Bethlehem must now report `provenance: ["polygon_containment"]`, not
`governorate_bbox` — that is the difference this release buys.

And the extent of the formerly-missing unit:

```bash
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-BTH"}'
```

Expected `found: true`, `level: 1`, `source: "admin_boundary"`, `zoom: 11`
(previously `governorate_bbox`).

## Gate

```
pytest tests/ -q                       901 passed, 414 subtests
node tests/test_map_extent_wiring.js   21 passed, 0 failed
node tests/test_country_visibility.js  66 passed, 0 failed
node tests/test_country_index.js       47 passed, 0 failed
ruff (touched files)                   clean
```
