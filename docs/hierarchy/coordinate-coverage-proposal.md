# Coordinate coverage and storage proposal (for approval; nothing implemented)

Status: PROPOSAL. No coordinate is populated, no field is added, no bulk write is
planned. Each step below needs an explicit approval.

## 1. Entity types

| Entity | Needs a representative point? | Reason |
|---|---|---|
| Country | Decision needed (§5 options) | The Country DocType is Frappe core (`frappe/geo/doctype/country`, Frappe v16.65.0) with fields country_name, date_format, time_format, time_zones and code: no coordinates. Map search reads Country only for name and code (`map_search.py` line 701) |
| Governorate (L1, L2) | Yes | Map search and picker; on `ci2_m118.test`: 4,044 zero pairs of 4,049 Governorate rows (inventory, `zero-coordinate-inventory.md`) |
| District, Municipality, Village, Community | Only where a source point exists | Often inherited from a polygon centre or a Gazetteer place |
| Gazetteer Place | Yes when it is a place | Point is the record itself |
| Admin Boundary | Centroid columns already exist (Float, no NULL) | Derived from the polygon; never invented |

## 2. Kinds of point (each stored value must say which kind it is)

- **Centroid** — geometric centre of an existing polygon (computed from geometry).
- **Representative point** — a point guaranteed to lie inside the polygon (for example
  `shapely.representative_point`). Used when a centroid lies outside an irregular shape.
- **Independently verified location** — a point taken from an authoritative gazetteer or
  official register, with source and date. This is the only kind that counts as
  verified.

A derived point is never presented as a verified location.

## 3. Source and provenance requirements

Every stored point needs: source name, source version or date, method (centroid,
representative point, or verified), and the reviewer. Acceptable sources: the polygon
the record is linked to (for derived points); an official gazetteer or register with a
licence that allows storage (for verified points). Not acceptable: a country-level
document used as a point; a name match; an aggregate count.

## 4. Missing and confirmed-origin values

- Missing: the storage sentinel `(0, 0)` with `coordinate_origin_confirmed = 0`. The
  shared contract (`utils.coordinates.pair_state`) treats it as unset.
- Partial pair (one value only): reported as `partial`, never completed.
- Invalid (out of range, not a number): `invalid`, never written.
- Confirmed origin: only when a person confirms that `(0, 0)` is the real location
  (a point in the Gulf of Guinea). Any zero that is not confirmed stays unset.
- A single zero (for example `(0, 31.5)`) is a real location and is not treated as missing.

## 5. Storage options for Country-level coordinates

| Option | Description | Schema change | Recommendation |
|---|---|---|---|
| A | Derive on read from a level-0 Admin Boundary centroid linked to the country (no such link is verified for every country yet) | None | Preferred first step, once the link and its provenance are checked for each country |
| B | Add `latitude`, `longitude`, `coordinate_origin_confirmed`, `coordinate_source` to Country | Yes (new fields, migration, fresh/upgrade matrix) | Only after A is shown insufficient, and with approval |
| C | Separate reference table for country points | Yes (new DocType) | Not recommended; duplicates Admin Boundary |

## 6. Validation and coverage reporting

- Country membership: a point must fall inside the country polygon, or inside the country's
  bounding box when no polygon exists; a point outside is reported, not written.
- Plausibility: within −90..90 and −180..180; not the sentinel unless confirmed.
- Coverage report: per entity type, counts by state (usable, unset, partial, invalid),
  by kind (centroid, representative, verified) and by source. Aggregate counts are a
  summary, never the evidence for a single record.
- The report is read-only and reproducible (see `zero-coordinate-inventory.md`).

## 7. Migration implications

- No bulk population. Each batch needs a named source, a dry run and an approval.
- Existing rows are not rewritten to a new sentinel. A cleared row must reset
  `coordinate_origin_confirmed` (already implemented in the patch and `_correct_copies`).
- Option B needs a patch, a fresh install and an upgrade on each of the four databases.

## Decisions requested

1. Approve the entity list in §1 (in particular whether Country needs a point at all).
2. Choose storage option A, B or C for Country (recommendation: A first). Option A is only a read path; it adds no field.
3. Approve the provenance fields in §3 and the coverage report in §6 as the acceptance
   standard before any population is requested.
