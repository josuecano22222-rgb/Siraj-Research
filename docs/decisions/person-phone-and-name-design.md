# Person: Phone-Number Table & Name Components — Design Note

Status: **PROPOSED — awaiting approval before any implementation.**

## Goal

Two advanced features on the **Person** DocType, designed for precision and
fast filtering:

1. **Replace the free-text mobile-number field(s) with a structured table** —
   one row per phone number, carrying the number, a normalized form, the
   telecom provider, the geographic location (country), a primary flag and the
   phone type.
2. **Name components** — separate first / second / third / last name fields in
   both Arabic and English; the full name is computed from the components and
   the display name is derived from it.

The project has not been used and contains no data, so this is a clean-room
implementation with full freedom to choose the best approach.

## 1. Phone-number table

**New child DocType: `Person Phone Number`** (a Table field `phone_numbers` on
Person, replacing the current `Small Text` field).

| Field | Type | Notes |
|---|---|---|
| `phone_number` | Data | The number as entered, verbatim. |
| `normalized_number` | Data | Standardized digits-only E.164-style form, derived on save for matching/search. |
| `telecom_provider` | Link → `Telecom Provider` | Governed vocabulary (see below). |
| `geographic_location` | Link → `Country` | The country the number is associated with. |
| `is_primary` | Check | At most **one** primary row per Person (enforced in the controller). |
| `phone_type` | Select | `Mobile \n Landline \n Fax \n Other`. |

**Validity level:** `permlevel: 1` — phone numbers are personal identifiers, so
the whole table sits at permission level 1 (visible to Reviewer + only),
matching the existing `phone_numbers` / `personal_id_number` convention. The
permlevel-1 fields are hidden from the default view for Viewer/Researcher.

**New master DocType: `Telecom Provider`** — a small governed vocabulary with
a seeder (`_seed_telecom_providers`) that is idempotent and seeded on install.
The seed list is intentionally empty: no carrier list is guessed or seeded for
a region; the operator supplies the values by populating `TELECOM_PROVIDERS`.

**Migration:** no migration patch is shipped. The project has no legacy data
(no `Person` rows exist), so moving the old `phone_numbers` text into the new
`Person Phone Number` rows has nothing to act on. The `[pre_model_sync]` patch
that would have done this was dropped because Frappe v15's database backend
has no `column_exists` and the patch aborted `migrate` before model sync; with
no data to migrate, there is no need to run it at all.

**What is replaced:** `Person.phone_numbers` (Small Text) becomes the Table
field. The spouse / father / mother `*_phone_numbers` fields on Person are
**kept as-is** for this iteration (they describe related people, not the
subject) — replacing them would expand scope beyond the request. The child
DocTypes `Person Child / Sibling / Grandchild` each keep their own
`phone_numbers` Small Text field unchanged.

## 2. Name components

**New fields on Person** (bilingual, in both Arabic and English):

| Field | Type | Notes |
|---|---|---|
| `first_name_en` / `first_name_ar` | Data | Given name. |
| `second_name_en` / `second_name_ar` | Data | Middle / second component. |
| `third_name_en` / `third_name_ar` | Data | Third component. |
| `last_name_en` / `last_name_ar` | Data | Fourth / family / last component. |

**Computed, read-only:**

| Field | How it is derived |
|---|---|
| `full_name_en` | Join the present English components (first → second → third → last) with single spaces; **skip missing parts, never double spaces**. |
| `full_name_ar` | Same, from the Arabic components. |
| `display_name` | English full name, else Arabic full name (the existing rule, now driven by the components). |

The existing `name_en` / `name_ar` fields remain as the **as-recorded / source**
name and are not removed. `full_name_*` is the structured, filterable form;
`display_name` continues to be Frappe's `title_field` so links, list views and
global search keep showing one readable name.

**Full-name rules (tested):**
- Components joined with single spaces; missing parts skipped (no double
  spaces, no empty segments).
- `display_name` derived from the full name (English preferred, else Arabic).
- Duplicate phone rows (same `normalized_number`) rejected.
- Only **one** primary phone row allowed.
- Normalization applied to phone numbers on save.
- `permlevel: 1` phone fields hidden from the default view.

## 3. Search

- **Profile endpoints** (`entity_profile`, `relationship_profile`) expose the
  phone table and the name components to real user data.
- **Phone search** accepts **any numeric format** — the query is normalized to
  digits before matching against `normalized_number`, so `+970 59 123 4567`,
  `0591234567` and `970591234567` all find the same row.
- **Name search** uses the `search_index` on the name-component fields
  (and `full_name_*`), so filtering by any component works.
- **Static JSON tests** cover the new DocTypes (`Person Phone Number`,
  `Telecom Provider`) schemas.

## 4. Implementation plan

- **Tests first:** pure-Python tests for full-name composition, display-name
  derivation, duplicate rejection, single-primary enforcement, normalization,
  permlevel hiding, and phone numeric-format search. Static JSON schema tests
  for the two new DocTypes.
- **DocTypes:** `Person Phone Number` (controller + `__init__`),
  `Telecom Provider` (with initial values), Person field additions, migration
  patch, list-view filters, `search_index` on name components.
- **Arabic search normalization helper** for name matching.
- **`ar.csv`** entries (LF line endings) for all new labels/options.
- **Workspace link** to the design note.
- **Consistent field ordering** in `field_order` matching `fields`.

## 5. Out of scope

- Replacing the spouse / father / mother / child / sibling / grandchild phone
  fields (kept as-is).
- Touching map search / filtering (separate concern, per instructions).
- Modifying the `display_name` utility's general contract (only the Person
  call site changes to feed it the new full-name fields).
