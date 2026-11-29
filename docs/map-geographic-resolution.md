# Map-Based Geographic Resolution

## Overview

Every DocType that carries a `geo_point` Geolocation field supports map-based
coordinate selection and automatic administrative hierarchy population. When a
user selects a point on the map, or enters coordinates manually, the application
resolves the geographic location against available boundary and gazetteer data
and populates the applicable administrative Link fields.

## DocType Inventory

Twelve DocTypes carry a `geo_point` Geolocation map field. All of them support
map-click coordinate selection, manual coordinate entry, and administrative
hierarchy resolution.

### Content DocTypes

These records describe entities located at a geographic point. Map selection
populates the full administrative chain:

| DocType | Administrative levels populated | place_name field |
|---|---|---|
| Person | Country → Governorate → District → Municipality → Village → Community | `place_name` |
| Institution | Country → Governorate → District → Municipality → Village → Community | `place_name` |
| Place | Country → Governorate → District → Municipality → Village → Community | — |
| Siraj Event | Country → Governorate → District → Municipality → Village → Community | `place_name` |
| Military Unit | Country → Governorate → District → Municipality → Village → Community | `place_name` |
| Operational Deployment | Country → Governorate → District → Municipality → Village → Community | `location` |

### Hierarchy-Master DocTypes

These records **are** an administrative division. Map selection populates only
**ancestor** Link fields — the record's own administrative level is never
assigned as a parent, preventing circular or self-referential relationships:

| DocType | Ancestors populated |
|---|---|
| Governorate | Country |
| District | Country → Governorate |
| Municipality | Country → Governorate → District |
| Village | Country → Governorate → District → Municipality |
| Community | Country → Governorate → District → Municipality → Village |
| Gazetteer Place | Country |

## How Resolution Works

### Map click

1. The Leaflet map editor is mounted on every DocType with `latitude` and
   `longitude` fields (all 12 DocTypes).
2. Clicking the map sets `latitude`, `longitude`, `geocoding_method='map_pick'`,
   and `geometry_source='map_pick'`.
3. The `geo_point` Geolocation field is encoded and synchronized.
4. A debounced (350 ms) resolution pipeline runs:
   - The server-side `hierarchy_for_point` whitelisted method is called
     (authoritative path — creates/reuses hierarchy rows).
   - If that fails, an offline worker path is attempted.
   - If that fails, the legacy `geo_resolve.resolve_point` xcall is used.
5. The resolved chain is applied to the form's administrative fields.

### Manual coordinate entry

Typing coordinates into the `latitude`/`longitude` fields triggers the same
resolution pipeline (600 ms debounce), producing identical hierarchy results.

### Server-side validation (save hook)

The `auto_fill_hierarchy` validate hook runs on every save for all 12 DocTypes.
It fills only **empty** administrative fields — never overwriting researcher
input. This ensures data integrity even when the form-level resolution is
unavailable (e.g., permission-restricted field visibility, network failure).

## Value Preservation

- **Empty fields** are populated immediately with the resolved value.
- **Existing researcher-entered values** are never overwritten by default.
- When the resolver suggests a different value for an already-populated field,
  a diff dialog offers the user a choice: **Replace with detected** or
  **Keep existing**.
- **Read-only or permission-restricted fields** are never written.

## Link Integrity

- Link fields receive only real linked document names (`row.name`).
- Raw P-Codes or labels are **never** written to Link fields — this prevents
  `LinkValidationError` on save.
- A resolved-but-unlinked level (e.g., no create permission) is reported as a
  gap and left empty, not written as an invalid reference.

## Geographic Data Coverage

Resolution depends on the available boundary polygon data:

- **Country** — resolved via ISO code or label; Natural Earth fallback
  available for global coverage.
- **Governorate / District / Municipality / Village / Community** — resolved
  via point-in-polygon containment against the installed `Admin Boundary`
  dataset.
- **Gazetteer Place** — nearest-place name fallback when polygon coverage is
  absent.

### Known limitations

- Governorate geometry fills only a subset of rows until the 50m/10m
  administrative boundary and geoBoundaries import is complete.
- Deeper levels (municipality, village, community) depend on the same dataset
  coverage — gaps are reported, never invented.
- Points in water or outside available polygons produce no hierarchy
  (`on_land: false`).

## Resolution Status Feedback

The system distinguishes these outcomes:

| Status | Meaning |
|---|---|
| **linked** | A real DocType row exists or was created; the Link field is populated. |
| **resolved** | The level was identified but not linked (e.g., no create permission). Not written to Link fields. |
| **gap** | Boundary data unavailable at this level. |
| **on_land: false** | Point is in water or outside all polygons. |
| **invalid coordinates** | Latitude/longitude out of range or non-numeric. |

## Configuration Source of Truth

The server-side `COORDINATE_DOCS` in `siraj_research/record_icons.py` is the
**single authoritative configuration** for coordinate-to-hierarchy behavior.
It declares, for each DocType:

- `map_field` — the Geolocation field name (`geo_point`).
- `lat_field` / `lon_field` — the coordinate field names.
- `uncertainty_field` — the geo-uncertainty field (optional).
- `linked_place_field` — the Place Link field for coordinate cascade.
- `silhouette` — the map pin glyph style.
- `admin_fields` — the mapping of hierarchy chain keys to fieldnames.

This configuration is:

- **Injected at boot** via `boot_session()` into `frappe.boot.siraj_record_meta`.
- **Mirrored** in the client `DEFAULT_COORDS` (`coordinate_map.js`) and
  `COORDINATE_DOCS_FALLBACK` (`siraj-record-meta.js`) for offline/test use.
- **Validated** by `test_coordinate_config.py` against actual DocType schemas.

## Correcting an Existing Hierarchy

Map selection and coordinate entry populate **empty** fields only. To correct
an established hierarchy relationship:

1. Open the DocType form.
2. Clear the field you want to change (or use the diff dialog if offered).
3. Re-select the point on the map or re-enter coordinates.
4. The now-empty field will be populated with the newly resolved value.

Alternatively, edit the Link field directly via the form's field selector.

## Provenance

Each resolved point records:

- `geocoding_method` — `map_pick`, `administrative`, or `polygon_resolver`.
- `geometry_source` — `map_pick`, `polygon_resolver`, or equivalent.
- `coordinate_origin_confirmed` — a Check field that must be confirmed when
  coordinates are exactly (0,0).
