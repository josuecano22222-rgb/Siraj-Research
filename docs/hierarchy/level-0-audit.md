# Level 0 audit: country set, labels, coordinates

Date: 2026-12-21. Evidence: `docs/hierarchy/evidence/country-label-audit-2026-12.json`. Status: **OPEN** (XK decision and label policy need owner input).

## 1. Country set

- `countries.json` has 249 records, unique codes, identical to ISO 3166-1 alpha-2 (pycountry 26.2.16: 249). No extra or missing ISO codes.
- Installed Country set was reported as 250 (ISO 249 + XK). That is the source of the XK gap: `XK` is not in `countries.json`, so fresh installs have 249 Country records.
- `XK` is used elsewhere: `country_admin_config.py` (name "Kosovo"), `world_pack_v1` manifest and features, `civil_catalogue_v1`, `admin_level_names_v1`.
- **Conflict in the governorate reference**: Kosovo's units are filed under `RS` (`RS-KM`, "Autonomous Province of Kosovo and Metohija"). Zero governorate records use `XK`.

### Intended representation (recommendation)

`XK` is a user-assigned code, not ISO 3166-1. The application already uses it (world pack, civil catalogue). Options:

| Option | What it means | Risk |
|---|---|---|
| A. Application Country `XK`, label neutral ("Kosovo"), marked non-ISO; Kosovo units under `XK` | Matches the pack and catalogue. Needs `RS-KM` to be moved or mirrored. | Changes linked data for `RS-KM` records if moved. |
| B. Keep Kosovo under `RS` only | Matches governorate reference. Pack and catalogue become inconsistent. | Unresolved conflict with pack. |
| C. Both, with one canonical | Mirrors data. | Duplicate units, ambiguity. |

Recommendation: **A**, with the label "Kosovo" and a note that it is an application identifier, not an ISO code and not a statement on recognition. This is a recognition-sensitive decision. **It needs explicit owner approval and is not applied in this audit.** No claim of international recognition is made.

## 2. Label differences (code-level comparison)

pycountry 26.2.16: 35 bundled labels differ from the ISO name, common name or official name. (The earlier note said 47. That count was not reproduced; the figure depends on the comparison and is replaced by this one.)

| Category | Count | Examples | Proposed action |
|---|---|---|---|
| Abbreviation or "&" / "St." style | 16 | AG "Antigua & Barbuda"; KN "St. Kitts & Nevis"; TT "Trinidad & Tobago" | Keep label. Add ISO name as alias. |
| Common or official-name variant | 15 | BN "Brunei" (ISO "Brunei Darussalam"); CV "Cape Verde" (ISO "Cabo Verde"); CI "Côte d’Ivoire" (curly apostrophe) | Keep label. Add ISO name as alias. |
| Contested or political name dimension | 4 | PS "Palestine" (ISO "Palestine, State of"); RU "Russia"; TR "Turkey" (ISO "Türkiye"); MM "Myanmar (Burma)" | Keep label. Add ISO name as alias. Naming choice is an owner decision. |

Full list: `evidence/country-label-audit-2026-12.json`.

### Why labels are not renamed

- `Governorate.country` is a Link to Country by **name** (for example "Philippines"), not by code. Renaming a Country changes the key of every linked record.
- ISO names are authoritative for codes, but the application's labels are its own convention. Matching works through aliases.
- Recommendation: add ISO short names as aliases and test that they do not collide with other countries (`civil_catalogue` alias guard). No renaming in this release.

Not yet done: alias addition and collision test (OPEN).

## 3. Representative coordinates

- Countries: the Country DocType has **no latitude/longitude fields** (the inventory lists every DocType that has both, and Country is absent despite 249 rows). Country points therefore cannot be stored today without a schema change. That is a design decision, not a data gap.
- Coverage standard (proposed, see `zero-coordinate-inventory.md`): one authoritative representative point per Country, plus per level-1 and level-2 Governorate. Source order: official boundary dataset, then official gazetteer. Boundary-derived points are `derived`, not verified.
- Current state: no Country point store. Governorate points: 4,034 level-1/2 missing, 5 non-zero unverified.
- No arbitrary centroid is used or proposed for Country points.

Status: OPEN (Country point store decision; XK decision; label alias addition).
