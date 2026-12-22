# Decision: endpoint policy for every Relationship Type

Status: implemented on `arena/8cd7eab2-siraj-research`. Supersedes §3.3 of
[relationship-consolidation.md](relationship-consolidation.md) (seeding, "types
with no pairs accept anything"). §3.2 rules still apply.

## Problem

After the 14 legacy pair DocTypes were removed, `Relationship` was the only
place that constrained which record kinds may be linked. On a fresh site all 34
seeded types had zero `Relationship Type Allowed Pair` rows, and the controller
accepted any endpoints for a type with no rows. Endpoint typing was therefore
unenforced.

## Decision

1. **Registry.** `setup/reference_data/relationship_pairs.json` lists the
   allowed `(subject, object)` DocTypes for each Relationship Type code. It is
   reviewed data, versioned with the code.
2. **Fail closed.** `Relationship.validate` refuses any link whose type has no
   pair rows ("Pairs not configured"). Nothing is unrestricted by default.
3. **Applied everywhere.** `setup/master_data.py` applies the registry on
   install, and `patches/v2_13/seed_relationship_allowed_pairs.py` applies it on
   upgrade. Both call `siraj_research.relationship_pairs.apply_registry`, which
   fills only empty types and never rewrites a customised row.
4. **Validated.** `validate_registry` rejects unknown endpoints, duplicates,
   non-closed symmetric sets, inverse pairs that are not swaps of their partner,
   and codes missing from `lookups.json`.
5. **Explicit generic.** `other` allows all nine endpoint kinds in both
   directions. It is a deliberate catch-all, not an accidental default.

## Policy summary

Endpoints: Person, Institution, Place, Siraj Event, Source, Military Unit,
Operational Deployment, Training Exercise, Mission.

| Family | Types | Pairs |
|---|---|---|
| Person-person | student/teacher, supervised/by, colleague, collaborator, co-author, corresponded, relative, rival, father/child | Person → Person |
| Person and unit | member/has member, director/directed by, employed by/employs, founder/founded by, board member, graduated from | Person ↔ Institution, Person ↔ Military Unit |
| Succession and partnership | succeeded/succeeded by | Person, Institution, Military Unit (same kind) |
| Partnership | partner of | Person, Institution (same kind) |
| Affiliation | affiliated with | Person → Institution or Military Unit; Institution and Military Unit among themselves |
| Location | located in / contains | Person, Institution, Military Unit, Siraj Event, Place → Place (and inverse) |
| Participation | participated in / had participant | Person, Institution, Military Unit → Siraj Event, Operational Deployment, Training Exercise, Mission (and inverse) |
| Citation | cites / cited by | any kind ↔ Source |
| Generic | other | all pairs |

The demo data's 24 relationships all fall inside this policy; the demo load
test checks that.

## Review status

The matrix was derived from the legacy pair set (the 14 default pairs in the
consolidation doc), the demo edges, and the Relationship Type labels. It is a
reasoned default, not a signed-off business rule. Domain reviewers should confirm
or change individual types by editing the JSON and running the tests; the
registry is validated on every install and upgrade.

## Verification

- `tests/test_relationship_pairs.py`: registry validity (pure) and installed
  types matching the registry on a freshly seeded site, with refusal of an
  invalid endpoint and acceptance of a valid one on `employed_by`. No Allowed
  Pair rows are created by hand.
- `tests/test_relationship_enforcement` (existing): a type without pairs
  refuses links.
- Upgrade: an existing site with 34 unconfigured types was migrated; all 34
  were filled and the patch is idempotent.
