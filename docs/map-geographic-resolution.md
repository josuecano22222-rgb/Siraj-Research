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

## Country-Driven Administrative Geography

Different countries have different administrative structures. SIRAJ does **not**
apply a one-size-fits-all six-level hierarchy to every country. Instead, each
country declares only the administrative levels that are relevant to its own
structure.

### The Country Admin Config

The authoritative configuration lives in `siraj_research/country_admin_config.py`
(`COUNTRY_ADMIN_CONFIG`). Each entry declares:

| Key | Meaning |
|---|---|
| `levels` | Ordered list of administrative levels for the country. |
| `id` | Stable internal identifier (e.g. `governorate`, `municipality`). |
| `label_en` / `label_ar` | Bilingual display labels (country-specific). |
| `doctype` | The SIRAJ DocType that serves as the container for this level. |
| `field` | The Link field name on content DocTypes. |
| `parent` | The `id` of the parent level (or `null` for country). |
| `resolvable` | Whether this level has boundary polygon data for resolution. |
| `boundary_level` | The level of the DocType, and of its rows in `Admin Boundary` (a municipality is 3 in every country). |

Existing DocTypes (Governorate, District, Municipality, Village, Community)
serve as **generic containers** with country-specific labels. For example, the
NL Governorate level is labelled "Province" (`label_en: "Province"`).

### Configured Countries

| Country | Code | Levels | Notes |
|---|---|---|---|
| Israel / Palestine | `IL` | Country → Governorate → District → Municipality → Village → Community | Full 6-level chain. Community is not boundary-resolvable. |
| Egypt | `EG` | Country → Governorate → District → Municipality → Village | 5 levels. No community. |
| Iraq | `IQ` | Country → Governorate → District → Municipality → Village | 5 levels. No community. |
| Lebanon | `LB` | Country → Governorate → District → Municipality | 4 levels. No village/community. |
| Netherlands | `NL` | Country → Governorate → Municipality | 3 levels. Governorate labelled "Province". No district/village/community. |

### How It Works

1. **Boot payload**: `record_icons.boot_session()` injects
   `country_admin_config.countries` into `frappe.boot.siraj_record_meta`.
2. **Client consumption**: `siraj-record-meta.js` exposes
   `window.sirajCountryAdmin` with helpers (`getCountryConfig`,
   `getCountryLevels`, `getApplicableFields`, `getLevelLabels`,
   `getResolvableLevels`, `isCountryConfigured`).
3. **Field visibility**: When a country is selected on the form,
   `coordinate_map.js` and `siraj-geopoint.js` filter `admin_fields` to only
   the levels applicable to that country via `getApplicableFields()`.
   Fields that don't apply are never populated.
4. **Coordinate resolution**: The resolver (`geo_resolve.py`), hierarchy
   linking (`geo_hierarchy.py`), and UI (`geo_hierarchy_ui.py`) all accept
   an optional `country_code` parameter that restricts resolution, linking,
   and display to only the country-configured levels.
5. **Server backstop**: `geo_doc_events.auto_fill_hierarchy` detects the
   selected country and restricts auto-fill to country-configured levels.

### Unknown Countries

When a country code is not in `COUNTRY_ADMIN_CONFIG`, the system returns a
**country-only fallback** — only the `country` level is processed. The system
never silently applies the full existing hierarchy to an unconfigured country.
This prevents fabricating administrative divisions that don't exist in the
country's real structure.

### Extending the Config

To add a new country, add an entry to `COUNTRY_ADMIN_CONFIG` in
`siraj_research/country_admin_config.py`. The configuration is validated by
`test_country_admin_config.py` (structural consistency) and
`test_country_resolution_chain.py` (behavioral chain filtering). No JS
`if` statements are needed — the data-driven config is consumed by both
client and server.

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
- **Country-filtered** by `COUNTRY_ADMIN_CONFIG` (see above) so only
  applicable levels are populated for each country.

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
