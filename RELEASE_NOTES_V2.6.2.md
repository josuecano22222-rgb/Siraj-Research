# SIRAJ 2.6.2 — Tokyo is not the North Pacific

`__version__ = "2.6.2"` · build stamp `2026-12-03.v2.6.2` · 2026-12-03

## What the bench showed

Selecting `JP-13` returned:

```json
{"found": true, "bbox": [138.9228, 24.2121, 153.9856, 35.8773],
 "center": [30.04, 146.45], "zoom": 5,
 "span": {"width_km": 1451.5, "height_km": 1298.6},
 "source": "admin_boundary_other"}
```

Every number was true: Tokyo Metropolis includes the Izu and Ogasawara islands,
so its territory really does reach 24°N and 154°E. But a form that has just
resolved "Tokyo" then shows empty ocean at zoom 5, 1 200 km from the city. The
extent was correct and useless.

## The rule now

`admin_extent` fits the **largest polygon part** when all three hold:

1. the unit is sub-national (`level >= 1`) — a country's full extent *is* its
   extent, so Indonesia and the Philippines keep their archipelago boxes;
2. its stored box is wider than 3° — below that there is nothing to trim, and
   no geometry is read at all (so `PS-RBH` at 0.45° costs exactly what it did);
3. the main part's box covers less than half of the stored box — Queensland
   is 12° wide because it is 12° wide, and keeps its full extent.

The payload now says which rule answered and never hides the whole territory:

| Field | Meaning |
| --- | --- |
| `fit` | `"stored"` (the row's own box) or `"largest_part"` |
| `bbox` | what to fit |
| `bbox_all` | the untrimmed box, present only when something was trimmed |

`JP-13` on the bench should now read:

```json
{"found": true, "bbox": [138.923, 35.49, 139.886, 35.877],
 "center": [35.6835, 139.4045], "zoom": 10,
 "span": {"width_km": 87.1, "height_km": 43.1},
 "fit": "largest_part", "source": "admin_boundary_other"}
```

`PS-RBH` must stay exactly as it is today: `bbox [34.85, 31.83, 35.30, 32.10]`,
`zoom: 11`, `fit: "stored"`, no `bbox_all`.

Side effect worth knowing: units whose box crossed the antimeridian (Alaska)
also become usable, because their main part no longer spans 358° of longitude.

## Deploying

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git fetch --tags "$REMOTE"
git tag --list 'v2.6.*' | sort -V
git checkout v2.6.2
grep -n '__version__' siraj_research/__init__.py    # "2.6.2"

cd ~/frappe-bench
SITE=site1.local
bench restart                                        # Python only; no migrate
```

Then runbook step 4.14 (and 4.3 as the guard):

```bash
echo "### 4.14 a world unit with outlying islands"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent --kwargs '{"pcode": "JP-13"}'

echo "### 4.3 a detail unit: must be unchanged"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent --kwargs '{"pcode": "PS-RBH"}'
```

Nothing else changes: the world pack, its manifest, the resolver, the browser
package and the detail dataset are untouched, and `world-pack-status` keeps
reporting 4 727 rows.

## Gate

`961 passed`, 414 subtests, ruff clean. The four new tests pin the rule in both
directions — island-trailed unit trimmed, mainland-shaped unit and country
kept — and one asserts that a small unit never triggers a geometry read.
