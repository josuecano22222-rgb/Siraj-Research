# Sequential-tier mapping analysis (level 1 correction)

Reproduce: `python tools/tier_mapping_audit.py --iso-dir <pycountry databases>`
(read-only; output saved to `/tmp/audit/tier_mapping.json`, scratch).

## Method

ISO 3166-2 gives a `parent` for second-level subdivisions only. A bundled
governorate whose ISO entry has a `parent` is second-tier and does not belong at
level 1 under the approved sequential-tier policy. Top-tier units have no parent.

## Results (verified)

- Bundled governorates: 4,006.
- Second-tier by ISO parent: **417**, in 11 countries:
  PH 82, IT 80, MA 62, ES 46, BF 45, ID 36, DO 31, FJ 14, BE 10, GQ 8, IQ 3.
- ISO top-tier units missing from the bundle: **ES-NC** only (Navarra, community).
- Shipped `districts.json` rows whose governorate is second-tier: **126**
  (MA 108, IQ 18).

Checks against the ISO top-tier count: ES 19 (17 communities, 2 cities) and
IT 20 and PH 17 match the sequential model.

## Blockers (not resolved here)

1. **No level field.** The Governorate DocType has `admin_level_type`
   (free text) and `parent_pcode`, but no integer level (`governorate.json`).
   Sequential tiers need an explicit level field, with a patch and backfill.
   This is a schema change, not only a data move.
2. **Dependent districts.** 126 shipped districts point at second-tier
   governorates. Moving those governorates out of level 1 changes the parent
   chain of these districts, and the rule that lower levels stay locked then
   applies to them. Their reparenting needs the level-1 gate decision first.
3. **Deleting governorate rows** on installed sites needs the guard pattern
   used for legacy removal: refuse when any Place, Entity, District or other
   Link references the row. Not yet written.
4. **ISO parent is not universal.** It marks Iraq's 3 second-tier codes and
   Azerbaijan's rayons as top-tier (no parent). The rule must be checked
   country by country before any move.
5. **Netherlands** constituent countries (NL-AW, NL-CW, NL-SX) have no ISO
   parent and are typed `Country` in ISO; the parent rule does not catch them.

## Status

Level 1 is **not closed**. No data was moved, deleted or reclassified.
Next action: decide the level-field design and the reparenting rule for the
126 dependent districts before any patch is written.
