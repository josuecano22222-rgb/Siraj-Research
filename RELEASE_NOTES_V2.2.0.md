# SIRAJ Research v2.2.0 — Release Notes

**Tag:** `v2.2.0` (annotated on `main`)
**Date:** 2026-11-24
**Previous release:** `v2.1.0`

v2.2.0 adds structured phone-number management for Person, separate
name-component fields with bidirectional composition/decomposition, governorate
geo fill with provenance, a creative map Filter Builder, and Natural Earth
vector map layers. It also consolidates all branch work (the arena fork,
PR #22, and the governorate-geo / map-search commits) into `main`.

## Highlights

### 1. Person phone-number table

The free-text mobile-number field is replaced by a structured child table.

- **`Person Phone Number`** child DocType (istable, permlevel 1) — one row per
  phone number with: `phone_number` (as recorded), `normalized_number`
  (computed on save), `telecom_provider` (Link), `geographic_location`
  (Link), `is_primary`, `phone_type`.
- **`Telecom Provider`** master DocType — unscoped vocabulary for mobile /
  landline operators. Ships empty; add providers after upgrade.
- **Normalization** strips spaces, dashes, and parentheses; keeps leading
  `+`; converts leading `00` to `+`. Empty/letter-containing numbers are
  rejected. Duplicate normalized numbers on a single Person are rejected.
  At most one primary number per Person is enforced.

### 2. Person name components

Separate first / second / third / last name fields in both Arabic and English.

- Read-only `full_name_en` / `full_name_ar` are computed on save by
  `build_full_names()` via `compose_full_name` (joins present parts in order
  with single spaces, skipping blanks).
- `display_name` is derived from `full_name_en` → `full_name_ar` → `name_en`
  → `name_ar` via `set_display_name`.
- Arabic search normalization (alef variants → bare alef, ة→ه, ى→ي, strip
  tashkeel/tatweel) is **matching only** — stored text is never rewritten.

### 3. Name decomposition (the reverse of composition)

`decompose_full_name` splits a full-name string back across the four
name-component fields.

- **`edges` strategy** (default): first token → `first_name`, last token →
  `last_name`, middle tokens fill `second_name` then `third_name`; excess
  middle tokens are joined into `third_name` so nothing is lost.
- **`sequential` strategy**: tokens fill first → second → third → last in
  order; overflow is joined into `last_name`.
- **Honorific stripping** removes leading/trailing titles (English `Mr.`,
  `Dr.`, `Prof.` with or without trailing period; Arabic `الأستاذ`,
  `الدكتور`, `السيد`, … via folding). The Arabic definite-article prefix
  (`ال`) is **not** a title and survives. Can be disabled with
  `strip_honorifics=False`.
- **Patronymic gluing**: Arabic `بن` / `ابن` / `بنت` are glued to the
  following token so the patronymic stays one unit.
- **Round-trip**: `compose_full_name(*decompose_full_name(x).values())`
  reproduces `x` exactly for plain space-separated names with no honorifics
  or patronymics. Honorific stripping is information-losing (the title is not
  stored), so exact reversibility does not hold for inputs where stripping
  changes the source.

**UI:** a "Decompose full name into components" button on the Person form
opens a dialog to pick the strategy (edges/sequential) and whether to
overwrite. The controller method `decompose_name_components` is whitelisted;
by default it fills only blank component fields (preserving manual edits);
`overwrite=True` replaces all four. The decomposed components are saved.

> **Cultural note:** the `edges` strategy is a positional heuristic, not a
> cultural inference. For names with multi-token family names, it cannot
> distinguish given name from family name with certainty.

### 4. Governorate geo fill with provenance

- Auto-populate country and governorate for records in coverage holes.
- Honors the `coordinate_origin_confirmed` zero-pair convention.
- Pins Gaza on-land.
- Geo helpers imported from the package module (`siraj_research.api.governorate_geo`).
- See `docs/decisions/governorate-geo-fill-design.md`.

**Known limitation:** only 51 of 4006 rows are filled until the 50m/10m
admin-1 data and the geoBoundaries import are completed.

### 5. Map Filter Builder

A creative map-search filter UI with presets, multi-select chips, and a
summary. See `docs/map-search.md`.

### 6. Natural Earth vector layer

`Natural Earth Vector` DocType with catalog, country choropleth, country
profile, manifest, index, layer, status, and provision endpoints. Bundled
110m geoJSON layers ship in `siraj_research/public/natural_earth/`.

## Changed

- **Version** — `2.1.0` → **`2.2.0`** (`siraj_research/__init__.py`,
  `package.json`; `pyproject.toml` takes the version dynamically).
- **`Person.phone_numbers` → `phone_table`** — the free-text mobile-number
  field is replaced by the structured child table. Existing phone data must
  be migrated manually.
- **`Telecom Provider` ships empty** — no seeded providers.

## Fixed

- **`search_fields` length** — trimmed to 104 chars (≤ Frappe v15 140-char
  limit) so `bench migrate` no longer aborts with
  `CharacterLengthExceededError` before the Person schema syncs.
- **`decompose_name_components` persistence** — now calls `self.save()` so
  decomposed components persist; previously discarded by the form reload.
- **PR #22 test regressions** — restored two-arg `get_entity_profile` call
  and `00970591234567` duplicate-phone test input.
- **`test_display_name.py` mock** — added `frappe.whitelist` stub.

## Known issues

- `test_api_data_group_isolation.py`: `test_02` and `test_04` error on a
  local bench with existing data; CI passes on a fresh site.
- Governorate geometry fills only 51 of 4006 rows until the 50m/10m
  admin-1 data and geoBoundaries import are completed.
- Pre-existing failures listed in `docs/decisions/baseline.md` remain open
  (`test_master_data`, `test_test_data`, `test_treeview`, `test_visualization`,
  static `test_no_inline_svg` / `test_doctype_integrity` debt).

## Upgrade notes

1. **Pull and migrate:**
   ```bash
   git -C apps/siraj_research pull
   bench --site <site> migrate
   ```
   This syncs `Person Phone Number`, `Telecom Provider`, the Person
   `phone_table` and name-component fields, and the trimmed `search_fields`.

2. **Migrate phone numbers:** `Person.phone_numbers` (free-text) is replaced
   by the `phone_table` child table. Existing phone entries must be re-entered
   into the new table; no automatic migration is shipped.

3. **Add telecom providers:** `Telecom Provider` starts empty — add provider
   records after upgrade.

4. **Rebuild and restart:**
   ```bash
   bench build --app siraj_research
   bench --site <site> clear-cache
   bench restart
   ```
