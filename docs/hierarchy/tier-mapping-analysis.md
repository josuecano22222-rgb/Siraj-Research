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

## Status of the blockers (updated)

1. **No level field: resolved.** `Governorate.admin_level` added with validation
   and a backfill (see `gate-levels-0-1.md`, "Applied 2026-12-21").
2. **Dependent districts: resolved as retained.** Reconciliation in
   `district-parent-reconciliation.json`: 0 reparented; 0 authoritatively
   verified (blocker for the gate).
3. **Deleting governorate rows: not needed.** The reclassification changes a
   field only; no row is deleted, so no deletion guard is required.
4. **ISO parent is not universal: partly resolved.** Iraq's three KR units are
   unresolved, not moved. Azerbaijan's rayons have no ISO parent and stay at
   level 1 as ISO defines them; this is not yet checked against AZ's own law.
5. **Netherlands constituent countries: unresolved.** Level unset; disposition
   needs a decision.

Reproduce the counts: `tools/tier_mapping_audit.py`, `tools/derive_governorate_levels.py --check`,
`tools/district_parent_audit.py`.
