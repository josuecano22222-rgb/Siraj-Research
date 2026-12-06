# SIRAJ 2.8.0 — depth, stated instead of implied

`__version__ = "2.8.0"` · build stamp `2026-12-03.v2.8.0` · 2026-12-03

A country's configuration names up to six levels. The boundary data proves one.
Until now everything between those two numbers was left to be inferred from empty
fields — and "the app identified my governorate but not my village" looked
identical to "the app is broken". This release makes depth a reported fact.

## The four facts

| Fact | Source | What it means |
| --- | --- | --- |
| **declared** | the country's configuration | the levels the form asks for, in the country's own words |
| **catalogued** | `setup/reference_data/*.json` | records that exist with a code and a bilingual label |
| **proven** | the boundary datasets | what containment can *prove* |
| **determinable** | the click | the deepest level an answer reaches, and by which method |

The catalogue that ships inside the app is deeper than the geometry:

| Level | Records | Countries |
| --- | --- | --- |
| 1 — governorate / province / prefecture | 4 006 | 200 |
| 2 — district / county / department | 1 411 | 22 |
| 3–5 — municipality / village / community | 80 | 6 |

```bash
bench --site site1.local siraj-research depth-status --country PS
```

```json
{"country": "PS", "configured": true,
 "declared": [0, 1, 2, 3],
 "declared_labels": ["Country", "Governorate", "Municipality", "Village"],
 "catalogued": {"1": 16, "2": 61, "3": 1, "4": 7, "5": 2},
 "geometry_levels": [0, 1], "proof_depth": 1,
 "frontier": {"level": 2, "label": "Municipality", "catalogued": 61,
              "declared": true, "geometry": false, "reason": "no_geometry"},
 "beyond_frontier_total": 71}
```

That is the honest sentence, computed rather than assumed: *four levels
configured, two with boundary data, sixty-one municipalities catalogued and not
yet drawn.*

## A click now says how deep it got

```json
"depth": {"configured": true, "reached": 1, "proof_depth": 1,
          "approximate": [],
          "frontier": {"level": 2, "label": "Municipality",
                       "catalogued": 61, "geometry": false,
                       "reason": "no_geometry"}}
```

`reached` is what the chain returned. `approximate` lists the levels filled by
the labelled nearest-record fallback — a suggestion with a distance, never a
proof. The two are never added together.

## Selecting below the boundary depth is no longer a dead end

```bash
bench --site site1.local execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-JEN-JN"}'
```

`PS-JEN-JN` (Jenin district) has no polygon. The answer:

```json
{"found": false, "reason": "no_geometry_for_code", "geometry": false,
 "record": {"level": 2, "doctype": "District", "pcode": "PS-JEN-JN",
            "name_en": "Jenin"},
 "fallback": {"found": true, "pcode": "PS-JEN", "via": "ancestor",
              "levels_up": 1, "requested": "PS-JEN-JN", "bbox": [35.0, 32.2, 35.5, 32.6]},
 "depth": {"proof_depth": 1, "frontier": {"level": 2, "catalogued": 61}}}
```

The map frames Jenin governorate, draws it dashed, and the status line reads:

> No boundary is stored for PS-JEN-JN — showing PS-JEN instead. Boundary data
> reaches level 1 of 3; 71 deeper units are catalogued without geometry.

The unit asked about is still `found: false`. A step up is named, never
disguised as the thing itself.

## The picker speaks the country's language

`region_children` now takes `country` and returns the country's own level name
(Japan → *Prefecture*, Algeria → *Wilaya*, Ukraine → *Oblast*) plus
`has_geometry` per child, so a child that cannot move the map is marked instead
of silently doing nothing.

## What this release does not do

It does not add level-2 polygons. Doing that without a public-domain boundary
source would mean inventing geography, and the frontier exists precisely so
nobody has to guess whether it was done. Import another level into a dataset
and `depth-status` moves the frontier on its own — `proof_depth` follows the
data, not the form.

## Deploying

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git fetch --tags "$REMOTE"
git checkout v2.8.0
grep -n '__version__' siraj_research/__init__.py     # "2.8.0"

cd ~/frappe-bench
SITE=site1.local
bench build --app siraj_research       # REQUIRED: coordinate_map.js changed
bench --site "$SITE" clear-cache
bench restart                          # new CLI command + new module
```

No schema change, no migration, no re-import.

Verification:

```bash
echo "### 4.17 depth (expect PS proof_depth 1, frontier level 2, 61 catalogued)"
bench --site "$SITE" siraj-research depth-status --country PS

echo "### 4.18 below the depth (expect found false + fallback PS-JEN)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-JEN-JN"}'

echo "### 4.19 a click's own depth"
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 31.9, "longitude": 35.2}' | grep -o '"depth": {[^}]*}'

echo "### unchanged guards"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-RBH"}'
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "JP-13"}'
```

## Gate

`1008 passed`, 414 subtests, ruff clean; Node `test_map_extent_wiring.js` 42/0,
`test_country_visibility.js` 66/0, `test_country_index.js` 47/0.
