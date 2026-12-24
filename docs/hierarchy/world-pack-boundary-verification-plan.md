# World-pack boundary verification plan (status: OPEN)

Neither world pack is regenerated. The 316 `world_pack_v1` conflicts stay unresolved.
The 270 name-consistent polygons are NOT boundary-verified. The 45 Burkina Faso polygons
cannot establish current units. DO-07 remains unresolved.

## 1. Resolver paths covered by the pair contract (this pass)

| Path | Coordinate handling | Test |
|---|---|---|
| `geo_resolve` centroid (Admin Boundary) | `usable_pair`; no (0,0) point | bench `test_coordinate_resolution` |
| `geo_resolve` alignment (`reference_alignment`) | aligned rows only; reference levels and parents | `tests/test_reference_alignment.py` |
| `geo_import` centroid (`_point`) | usable centroid, else polygon centroid | existing import tests |
| `world_pack._correct_copies` | copied centre moved only when it is the exact old usable centre; cleared with origin reset | bench `test_coordinate_pair_writes` |
| `map_search` hierarchy search and child listing | `_centroid_pair` per pair; origin flag selected | `tests/test_geo_coverage_fallback.py` (TestCentroidPair) |
| `map_search` Governorate gazetteer anchor | first usable pair in population order (top 50) | `tests/test_geo_coverage_fallback.py` |
| `geo_package` gazetteer packing | usable pair; confirmed origin packed; unset dropped | bench `TestGazetteerPackFilter` |
| `geo_hierarchy` link fill | fill unset pair as a whole; never overwrite usable | bench `test_coordinate_pair_writes` and `tests/test_geo_hierarchy.py` |
| `governorate_geo` fill | predicates follow the pair | bench and `tests/test_coordinate_pair_writes` |
| `clear_private_points` patch | cleared row resets origin flag | bench `test_patches` |

Not covered by new tests in this pass (OPEN):
- `geo_resolve._coverage_hole_chain` and reverse lookup fallbacks: they read the query
  point, not stored rows. The zero query point produces a warning (`zero_pair`) and is not
  stored; the fallback behaviour is not changed by this pass.
- `correct_world_pack_provinces` patch: filters `latitude != 0` (one-zero rows excluded).
  It has already run on existing sites; no change is made to it here.
- `clear_private_points` restricted-point set excludes a confirmed-origin (0,0) restricted
  point. Recorded as a residual limitation; no existing site is known to hold one.

## 2. Verification plan per country (no step is complete until recorded per record)

For each polygon: (a) identify the official unit by code and name in an authoritative
source; (b) confirm the polygon's `pcode` and `name` refer to that unit; (c) confirm the
boundary date against the source's effective date; (d) record source, date, reviewer.

| Country | Conflicts | Step | Source needed |
|---|---|---|---|
| Italy | 92 | province and special-status identity; parents | ISTAT official list and effective dates |
| Philippines | 78 | region and province identity against PSA 3Q-2026 | PSA PSGC (already compared 18/18 and 82/82 by name and code) |
| Spain | 50 | province identity and autonomous-community parents | INE/official codes |
| Burkina Faso | 45 | cannot establish current units; keep historical geometry | Décret 2025-1012 units; boundary source for 17 regions and 47 provinces |
| Dominican Republic | 31 | planning regions vs administrative units; DO-07 identity | ONE / official register; resolve "La Estrelleta" vs "Elías Piña" |
| Belgium | 10 | province identity; Brussels outside provincial division | official codes |
| Equatorial Guinea | 7 | region and province identity | INEGE |
| Iraq | 3 | governorate identity and Halabja status | Law 7/2025 text and Gazette 4824 (primary text not retrieved) |

## 3. Migration impact

No pack is regenerated. Each correction needs: a dry run on a disposable site, a named
source per record, an approval, and a rerun of the four-database migration check.

## 4. Remaining resolver limitations

- Name matches are not verification (287 of 316 conflicts are name-consistent only).
- 99 reference L2 records have no pack polygon (for example MA's 75 districts and FJ-01–14).
  They keep no geometry and must not be given one.
- Interim runtime alignment (`reference_alignment`) is a safeguard, not a correction.
