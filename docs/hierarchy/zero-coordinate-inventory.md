# Zero-coordinate inventory (read-only)

Date: 2026-12-21. Source: bench `ci2_m118.test` (MariaDB, code at `79294e4` plus the uncommitted classifier, which is part of the commit that accompanies this file). Read-only: SELECT statements only; no coordinate values are written to this repository.

Reproduce:

    bench --site <site> execute siraj_research.setup.zero_coordinate_inventory.run
    bench --site <site> execute siraj_research.setup.zero_coordinate_inventory.write_records_csv --kwargs '{"path": "/tmp/zc.csv"}'

Evidence: `evidence/zero-coordinate-summary-ci2-2026-12.json`, `evidence/zero-coordinate-records-ci2-2026-12.csv` (one row per record: doctype, name, admin_level, category).

## Totals (5,544 records across 5 DocTypes)

| DocType | Rows | (0,0) | Real non-zero pair |
|---|---|---|---|
| Governorate | 4,049 | 4,044 | 5 |
| District | 1,355 | 1,355 | 0 |
| Municipality | 68 | 68 | 0 |
| Village | 69 | 69 | 0 |
| Community | 3 | 3 | 0 |
| **Total** | **5,544** | **5,539** | **5** |

Other DocTypes with coordinate fields (Place, Person, Institution, etc.) hold no rows on this site.

Earlier notes said 4,002 zero-coordinate rows. That figure is out of date: the current count is 4,044 Governorates and 5,539 across all DocTypes. The number changed as reference rows were added; the earlier figure was not reproduced.

## Category totals

| Category | Count | Meaning |
|---|---|---|
| placeholder_zero_missing_required | 4,034 | Governorate, level 1 (3,620) or level 2 (414). Stored (0,0); no location. Map policy needs a point. |
| placeholder_zero_not_required_by_current_policy | 1,495 | District 1,355, Municipality 68, Village 69, Community 3. Stored (0,0). Current code does not require a point. |
| unlevelled_record_classification_pending | 10 | Governorate with no level: NL-AW, NL-CW, NL-SX (constituent countries); ID-JW, ID-KA, ID-NU, ID-ML, ID-SL, ID-SM, ID-PP (Indonesian island groupings). |
| legitimate_but_unverified_coordinate | 5 | IQ-AR, IQ-BA, IQ-BG, IQ-KA (Iraq), PS-TKM. Non-zero, but no source recorded. |
| invalid_coordinate | 0 | No value outside ±90 / ±180. |
| missing_coordinate (NULL) | 0 | Frappe Float columns are NOT NULL and default 0. |
| one_zero | 0 | No record with exactly one zero. |

Important: in storage, "placeholder" and "missing" are the same thing. The stored (0,0) is the only representation of "no location". The taxonomy therefore separates them by whether the current policy needs a point.

## Zero is a sentinel: code paths that interpret it

| Code path | Behaviour | Status |
|---|---|---|
| `utils/coordinates.map_point` | (0,0) is None unless `coordinate_origin_confirmed` | Correct |
| `utils/coordinate_sentinel.py` (new) | Pure classification, tested (`tests/test_coordinate_sentinel.py`) | New |
| `api/governorate_geo.geo_field_empty` / `plan_fill` | (0,0) is empty unless origin confirmed; fill-only-empty | Correct |
| `geo_hierarchy.py` ~L379 (`upsert` fill) | Treats 0 as empty, ignores `coordinate_origin_confirmed` | GAP: a confirmed real (0,0) would be overwritten |
| `world_pack.py` ~L347 | Writes `centroid or 0`: creates a sentinel from a missing centroid | GAP: unknown becomes (0,0) |
| `patches/v2_13/clear_private_points_from_hierarchy.py` | Writes 0 for NULL | Writes sentinel; intended for privacy clearing |
| `api/location_cascade.py` | `map_point(..., origin_confirmed)`; returns `place_no_coordinates` | Correct |
| `api/map_search.py` ~L466 | `map_point` filter before ranking | Correct |
| `api/entity_profile.py` ~L273 | Returns coordinates only when `located` | Correct (checked location flag) |
| `public/js/siraj-geopoint-core.js` `isZero` / `recordPoint` | (0,0) is null unless origin confirmed | Correct |
| `api/geo_package.py` `_pack_places` | Filters `IS NOT NULL` only; (0,0) passes | GAP for Gazetteer Place (no zero rows on this site; latent) |
| `api/geo_resolve` haversine over Gazetteer Place | No zero filter | Latent, same as above |

## Impact by surface

- **Maps:** the 4,034 level-1/2 Governorates with (0,0) are not plotted by `map_point`-based views. Governorate maps show only the 5 real points (plus any with confirmed origin). This is the largest user-visible effect.
- **Coordinate autofill:** level-1/2 Governorates are filled only from boundary geometry (`plan_fill`) and only when empty. The `geo_hierarchy` GAP can overwrite a confirmed origin; none is set on this site.
- **Geographic lookup and boundary resolution:** `resolve_location_chain` cannot start from a zero-pair place (returns `place_no_coordinates`). Boundary resolution uses polygons, not the stored point, so it is not affected by the sentinel.
- **API responses:** `entity_profile` and `location_cascade` do not return (0,0) as a location. The Governorate API returns 0 values for unset fields, which clients must treat as absent.
- **Distance calculations:** the only distance code over stored points is `_haversine` over Gazetteer Place (`geo_resolve`). It has no zero filter; no Gazetteer rows exist on this site.
- **Search and filtering:** `map_search` excludes zero-pair records from record candidates. Governorate list filters on latitude/longitude would treat 0 as a real value; not checked exhaustively.

## Legitimate exceptions and unverified values

- The 5 non-zero rows have no recorded source. Their writer was not identified in the reference import (`master_data.py` writes no coordinates). The likeliest origin is a boundary-derived representative point, which is not an authoritative coordinate. Status: UNVERIFIED.
- The 10 unlevelled rows need classification before any coordinate. They are not administrative subdivisions of their parent country in the sense of the level model (see the Level-1 plan).

## Proposed remediation (no bulk update)

1. Coverage standard: every Governorate at level 1 and 2 needs one representative point from an authoritative source (or an explicit "no point available" exception). Districts, municipalities, villages and communities: optional, unless a feature needs them.
2. Source order: official boundary dataset representative point, then official gazetteer coordinate. A boundary-derived point is recorded as `geo_precision = derived`, never as verified.
3. Per record: write `source_dataset` and `coordinate_origin_confirmed` only when a source is recorded. No centroid defaults.
4. Close the two GAPs in code: `geo_hierarchy` fill must respect `coordinate_origin_confirmed`; `world_pack` must not write 0 for a missing centroid (write NULL-equivalent: leave unchanged). Add tests for both.
5. Gazetteer Place: add the zero-pair filter to `_pack_places` and to the haversine candidate query before any data arrives.
6. Migrate in batches of audited records (per country), with dry-run output, reviewed before writing. No bulk update of 5,539 rows.

Status: OPEN. The inventory is complete for the bench site. Real-site inventories are not done.
