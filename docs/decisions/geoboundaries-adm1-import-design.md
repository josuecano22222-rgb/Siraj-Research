# geoBoundaries ADM1 Import — Design Note (proposal)

Status: **PROPOSED — awaiting approval before any import.** This note describes
how to import **geoBoundaries ADM1** as an `Admin Boundary` dataset so that
Governorate geo coverage can reach beyond the Natural Earth 110m tier. **No
import is executed until the specific dataset and its license are approved.**

## Why

The Governorate geo fill currently resolves only **51/4006** rows because the
only provisioned Natural Earth tier is **110m** (51 US features). The remaining
**3955** governorates belong to countries absent from the NE 110m admin-1
layer. Provisioning NE 50m/10m is one path; importing **geoBoundaries ADM1**
(first-level administrative divisions, global) via the existing boundary
import is the complementary, site-authoritative path that also feeds the
`Admin Boundary` DocType the fill command already reads.

## Source

- **geoBoundaries** (https://www.geoboundaries.org/) — global administrative
  boundaries. The **ADM1** (first-level) shapefile/GeoJSON per country.
- Imported through the **existing boundary import** flow (the `Admin Boundary`
  DocType + `geometries` child table already produced by `boundary_import`),
  not a new provisioning implementation.

## License — recorded, not assumed

The `Boundary Dataset` DocType has a `license_id` Select
(`CC-BY-4.0`, `CC-BY-SA-4.0`, `CC-BY-NC-SA-4.0`, `ODbL-1.0`, `Public Domain`,
`Other (see notes)`). **The license actually applying to the downloaded
geoBoundaries data must be recorded** on the `Boundary Dataset` record at import
time:

- geoBoundaries aggregates data from multiple sources; the license **varies per
  country**. The per-country geoBoundaries metadata includes a `LICENSE_NAME` /
  `LICENSE_URL` field.
- The import must set `license_id` to the value recorded in that metadata
  (or `Other (see notes)` with the exact license text in `import_log`). **No
  license is assumed or guessed.**

## Crosswalk to ISO 3166-2 — a reviewed CSV, no name fuzzing

geoBoundaries uses its own `shapeID` / GID pcodes (e.g. `ADM1_XXX_YYY`), which
are **not** ISO 3166-2 codes. The Governorate `code` field is ISO 3166-2
(e.g. `JO-AM`, `US-MN`), and the fill command matches Admin Boundary
`pcode == governorate.code` exactly. Therefore a **crosswalk** is required:

- A **reviewed CSV** mapping `geoBoundaries_pcode -> ISO_3166_2` (one row per
  ADM1 feature, e.g. `ADM1_JO_01,JO-AM`).
- **No name fuzzing.** The crosswalk is built by a **human reviewer** from the
  ISO 3166-2 official list and the geoBoundaries feature metadata; matching is
  on stable codes only, never on `label_en`/`label_ar`/name similarity.
- The crosswalk CSV is stored in the app (e.g.
  `siraj_research/setup/reference_data/geoboundaries_adm1_iso31662_crosswalk.csv`)
  and the boundary import uses it to set each `Admin Boundary.pcode` to the
  ISO 3166-2 code. A pcode with no crosswalk row is **not imported** (reported,
  never guessed).

## Import shape

1. Create a `Boundary Dataset` record: `code` (e.g. `geoboundaries-adm1`),
   `level=1`, `license_id` = the recorded license, `source`/`url` = the
   geoBoundaries download, `encoding`/`srid` as produced by the import.
2. Run the **existing boundary import** for that dataset; it populates
   `Admin Boundary` rows (`level=1`, `pcode` from the crosswalk, `dataset` link,
   `source_id` = geoBoundaries feature id, `geometries` child table).
3. The Governorate geo fill then resolves `pcode == code` at `level==1` from
   these imported rows **first** (higher precedence than NE), filling the
   remaining empty Governorate rows.

## Precedence after import

`imported Admin Boundary > NE 10m > NE 50m > NE 110m` (unchanged). Imported
geometry is site-authoritative and full-resolution; a filled row records
`source_kind="Imported"`, `source_dataset` (the Boundary Dataset link),
`source_scale="admin-boundary"` and `source_feature_id` (the Admin Boundary
`source_id`). A higher-precedence result is never overwritten.

## Approval gate

**This note is a proposal.** Before any download or import:

1. Confirm the specific geoBoundaries ADM1 release/version and its **per-country
   license**.
2. Approve the **crosswalk CSV** (reviewed, code-only, no name fuzzing).
3. Explicitly authorize the import. No import runs until then.

## Out of scope

- No change to the Governorate geo fill command itself (it already reads
  imported Admin Boundary geometry via `_load_admin_boundary_geoms`).
- No NE 50m/10m provisioning (separate decision).
- No edits to unrelated DocTypes or the camera archive (reference only).
