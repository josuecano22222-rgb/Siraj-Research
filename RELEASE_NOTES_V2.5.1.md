# SIRAJ v2.5.1 — one country, one name

**Tag:** `v2.5.1` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.5.1`

v2.5.0 delivered what it promised on the bench:

| Check | Result |
| --- | --- |
| import | `feature_count 97`, `per_level {"0": 6, "1": 91}`, `unresolved []`, `gaps` 3 |
| coverage | **`PS 16/16 complete`**, `IL 6/6`, `EG 27/27`, `LB 8/8` |
| export | `polygons 97`, `etag "SIRAJ-OFFLINE-ADMIN:3.2"`, `asset.readable true` |
| Bethlehem | `PS-BTH`, `provenance ["polygon_containment"]` |
| Jericho | `PS-JRH`, `provenance ["polygon_containment"]` |
| `PS-BTH` extent | `found: true`, `source: "admin_boundary"`, `zoom: 11` |

Both previously missing governorates now resolve from real polygons. The
original request — *load all data for Israel and Palestine* — is met: 6/6 and
16/16.

## The one inconsistency left in that output

```json
// resolve_point, Ramallah
"country": {"pcode": "PS", "name_en": "Palestine", …}

// admin_extent, PS-BTH
"country": "Palestinian Territory, Occupied"
```

Both are correct in their own role: `country` is a **Link** to the `Country`
DocType, and Frappe's country list names that document "Palestinian Territory,
Occupied". But printed next to a chain that says "Palestine", the same UI shows
two names for one country.

`extent_payload` now returns three, unambiguous fields:

| Field | Meaning | Example |
| --- | --- | --- |
| `country` | the `Country` **document name** — for Link writes | `"Palestinian Territory, Occupied"` |
| `country_code` | ISO alpha-2 declared by the P-code | `"PS"` |
| `country_name` | human label from the shipped reference countries | `"Palestine"` |

Nothing is invented: the code is read from the P-code, the label from
`setup/reference_data/countries.json`. A P-code with an unknown prefix still
reports its structural code but gets **no** fabricated name.

## Deploy

The pack is unchanged, so this is a `build` + `restart` deploy — the import
reports `up_to_date` and still re-exports.

```bash
cd ~/frappe-bench
SITE=site1.local; APP=~/frappe-bench/apps/siraj_research; TAG=v2.5.1

cd "$APP"
REMOTE=$(git remote | head -1); git fetch --tags --force "$REMOTE"
git checkout "$TAG"
grep -n '__version__' siraj_research/__init__.py                   # "2.5.1"
grep -n 'country_name' siraj_research/api/geo_extent.py | head -3   # found

cd ~/frappe-bench
bench build --app siraj_research
bench --site "$SITE" clear-cache
bench restart
bench --site "$SITE" siraj-research install-offline-pack
```

Expect:

```json
{"skipped": "up_to_date", "feature_count": 97,
 "export": {"written": true, "polygons": 97, "etag": "SIRAJ-OFFLINE-ADMIN:3.2",
            "asset": {"readable": true}}}
```

Then the same extent, with the country now named for display:

```bash
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-BTH"}'
```

Must now contain all three:

```json
"country": "Palestinian Territory, Occupied",
"country_code": "PS",
"country_name": "Palestine",
"source": "admin_boundary",
"zoom": 11
```

And the counterpart in Israel, so the mapping is not Palestine-specific:

```bash
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "IL-TA"}'
```

`country_code: "IL"`, `country_name: "Israel"`.

## Gate

```
pytest tests/ -q                       906 passed, 414 subtests
node tests/test_map_extent_wiring.js   21 passed, 0 failed
node tests/test_country_visibility.js  66 passed, 0 failed
node tests/test_country_index.js       47 passed, 0 failed
ruff (touched files)                   clean
```
