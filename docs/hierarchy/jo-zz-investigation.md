# JO-ZZ read-only investigation

Date: 2026-12-21. Site: `upg118.test` (MariaDB 11.8, upgraded from v2.12.7). Read-only SELECT statements only (`docs/hierarchy/evidence/jo-zz-readonly-upg118-2026-12.json`). Nothing was deleted, merged, reclassified or moved.

## Findings

| Item | Value | Note |
|---|---|---|
| Governorate | `JO-ZZ`, label "Audit Governorate", label_ar generic "محافظة" | Generic label, not an official name |
| Country / level | Jordan, admin_level 0, no parent | Level 0 under a country: not a valid governorate depth |
| Coordinate | 31.0, 37.0; origin not confirmed; `last_verified_on` empty | Round, placeholder-like values |
| Source | `source_dataset` AUDIT-JO, `source_kind` Manual | Test/audit provenance, not an authoritative source |
| Creator / modifier | gd1@example.com (owner and modified_by) | example.com test account |
| Created / modified | 2026-12-22 04:20:37 (both equal) | Never modified. Date is one day after today (2026-12-21): clock or fixture anomaly |
| Version history | none recorded for JO-ZZ | No audit trail of changes |
| Child district | `JO-ZZ-01` "Audit District", 30.5, 36.5, AUDIT-JO, Manual | Round placeholder values |
| Places | PLC-0001 "GD Safehouse" (owner gd1, Data Group GD, 30.123456, 36.654321); PLC-0002 (owner gc1, Data Group GC) | Test-looking names; both Data Groups created 2026-12-22 04:20:35 |
| Test users | gd1@example.com (created 04:20:35), gc1@example.com (04:20:35) | Created with the records |
| Inbound references | District 1 (JO-ZZ-01), Place 2 (PLC-0001, PLC-0002) | Relationship references: 0 |
| Official code? | No | ISO 3166-2 for Jordan: 12 codes (JO-AJ, AM, AQ, AT, AZ, BA, IR, JA, KA, MA, MD, MN). No JO-ZZ |
| In reference data | No | Not in `governorates.json` |

## Classification

**Unverified legacy/manual site record, with audit/test provenance.** It is not an official Jordanian unit, and nothing in the record supports one. The evidence points to an audit fixture (AUDIT-JO dataset, example.com accounts, placeholder coordinates, generic label) created on the same timestamp as its Data Groups.

## Live use

The data does not show whether any user workflow depends on JO-ZZ. Two Places reference it and both are owned by test accounts in Data Groups GD and GC. Whether either is used in a live workflow on a real site cannot be determined from this site. That needs a read-only inventory on each real site.

## Decision

1. Preserve JO-ZZ, JO-ZZ-01, PLC-0001, PLC-0002 and their Data Group links on all sites. No deletion, merge, reclassification or move.
2. Keep JO-ZZ out of fresh-install reference data. It is not in `governorates.json` and must not be added.
3. Any real-site remediation (for example relinking the two Places or retiring JO-ZZ) needs separate, site-specific, explicit owner approval.
4. Survival through the upgrade is not evidence of legitimacy.

Status: investigation complete for `upg118.test`. Real-site inventory: OPEN.
