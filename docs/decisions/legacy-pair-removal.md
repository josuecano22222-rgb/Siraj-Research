# Removal of the 14 legacy relationship pair DocTypes

**Status:** implemented on `arena/8cd7eab2-siraj-research`, not merged. Decision
made by the user: remove without copying. Rows are never copied, migrated,
merged or moved into `Relationship` or any other table.

## What is removed

| DocType | Table |
|---|---|
| Person Event, Person Institution, Person Location, Person Military Unit | `tabPerson …` |
| Institution Event, Institution Location, Institution Military Unit | `tabInstitution …` |
| Military Unit Event, Military Unit Institution, Military Unit Location | `tabMilitary Unit …` |
| Siraj Event Person, Siraj Event Institution, Siraj Event Location, Siraj Event Military Unit | `tabSiraj Event …` |

Each pair DocType had two child tables, `Evidence` and `External Identifier`.
Those tables are shared with other DocTypes and are kept. Only rows whose
`parenttype` is one of the 14 names count as legacy data.

## Dependencies removed or changed

| Where | Change |
|---|---|
| `siraj_research/doctype/<14 directories>/` | Deleted (json, py, js, tests) |
| `siraj_research/hooks.py` `SCOPED_DOCTYPES` | 14 names removed |
| `siraj_research/public/js/data_group_scope.js` | 14 names removed |
| `siraj_research/public/js/siraj-review-list.js` | 14 names removed |
| `person.json` (5 removed), `place.json` (4), `institution.json` (6), `military_unit.json` (6), `siraj_event.json` (7; now `links: []`) | Connections `links` to legacy pairs removed |
| `siraj_research/sidebar/siraj_research/siraj_registry.json` | 14 sidebar items removed |
| `siraj_research/translations/ar.csv` | 14 rows removed |
| `siraj_research/setup/demo_content.py` | `ASSOCIATIONS` (demo-only, about 70 rows of pair data) removed |
| `siraj_research/setup/demo_data.py` | Association loop removed. The 20 tag/teardown tuples naming the pairs removed. |
| `siraj_research/tests/test_api_data_group_isolation.py` | Cross-group probe changed from `Siraj Event Person` to a `Relationship` insert |
| `tests/test_demo_data_structure.py` | `ASSOCIATIONS` assertions replaced by an AST check that no seeder references a legacy name |
| `docs/audits/2026-12-python-function-inventory.csv` | 33 rows describing the deleted files removed |
| `siraj_research/docs/onboarding/07-events.md` | Participant and unit guidance now points at `Relationship` |
| `docs/decisions.md` | Superseded note added; history kept |

Deliberately kept:

- `patches/v1_0/fix_doctype_cleanup.py` names the pairs only in historical
  filters on `Custom Field` and `Property Setter`. It never reads or writes a pair
  DocType. Historical upgrades still run it unchanged.
- `docs/decisions/baseline.md` and `docs/decisions/relationship-consolidation.md`
  are dated records. The second is marked as superseded for the removal path.

## The procedure (in patch order)

Both patches are in `patches.txt` under `[post_model_sync]`, after
`complete_hierarchy_ancestors`. Shared logic is in
`patches/v2_13/legacy_pair_guard.py`.

1. **`v2_13/retire_legacy_pair_doctypes`**: calls `assert_no_legacy_rows`. If any
   legacy parent row, `Evidence` row or `External Identifier` row exists, it raises
   and changes nothing. It then checks other DocTypes for Link, Table or
   Dynamic Link fields that still point at a legacy name. If there are any, it
   stops. Otherwise it deletes `Property Setter` and `Custom Field` rows that
   target a legacy name, and deletes the 14 DocType records. Frappe's patch runner
   commits this patch before the next one.
2. **`v2_13/drop_legacy_pair_tables`**: refuses unless MariaDB or PostgreSQL. It
   checks the rows again, then runs `DROP TABLE IF EXISTS` for each legacy table.
   Frappe does not drop tables when a DocType is deleted, so this explicit DDL is
   needed.

Neither patch runs an `INSERT`, `UPDATE`, `REPLACE` or `insert()`. Neither writes to
`Relationship`. A test checks this in the source (see
`tests/test_legacy_pair_removal.py`).

## The irreversible step and the authorization gate

- **The `DROP TABLE` is irreversible** once committed. There is no automatic
  backup or undo in the patch. Take a site backup before `migrate`, as usual.
- **Sites that still hold legacy rows fail the migration** with a message listing
  the exact counts, for example `Person Event=1, Evidence:Person Event=1`. Nothing
  is deleted or transferred. The migration cannot continue until the rows are
  removed or otherwise dealt with.
- **Removing those rows is a data decision and needs authorization.** The
  patch never does it. Before authorizing, export the rows, review them and
  confirm that the data is no longer needed. There is no transfer into
  `Relationship`. Deleting rows is a separate, explicit operator action on a
  verified copy first.

## Operator procedure

1. `bench --site <site> backup --with-files`.
2. Run the count query in `legacy_row_report()` (or `bench --site <site> console`:
   `from siraj_research.patches.v2_13.legacy_pair_guard import legacy_row_report;
   print(legacy_row_report())`). An empty dict means the migration can proceed.
3. If the report is not empty, stop. Obtain a data-removal decision from the data
   owner and record it. Do not copy the rows into `Relationship`.
4. Run `bench --site <site> migrate`.
5. Check: `legacy_row_report()` is `{}`, and no table or DocType named in
   `LEGACY_PAIR_DOCTYPES` remains.

## Verification (2026-12-21)

Environment: separate local MariaDB 11.8 and PostgreSQL 15 servers. Sites were
built from the old code with `git archive HEAD` and new code from the working tree.
No production site was used.

| Check | MariaDB 11.8 | PostgreSQL 15 |
|---|---|---|
| Legacy site (old code), 1 parent row + 1 `Evidence` child row, migrated with new code | Refused, exit 1, counts reported, data and DocType unchanged, `Relationship` 0 | Same |
| After the rows were removed on the disposable site, migrate | Exit 0, both patches recorded, 0 legacy tables, 0 legacy DocTypes | Same |
| Fresh install (new code) | No legacy tables or DocTypes | Same |
| `tests/test_legacy_pair_removal.py` (11 tests) on upgraded site | 11 OK | 11 OK |
| Same module on fresh install | 11 OK | 11 OK |
| `load-demo-data` on fresh install | 24 `Relationship` rows | 24 `Relationship` rows |
| `remove-demo-data` on fresh install | Exit 0 | not run |
| `test_demo_data`, `test_api_data_group_isolation` (33), `test_database`, `test_patches` on fresh install | OK | OK |

Limitation: the test that checks no code requires a removed name is a static
AST check on string literals. It cannot prove that a name is never built dynamically.

## Demo data

The demo association fixture (`ASSOCIATIONS`) created about 70 pair-DocType rows
with the `[DEMO]` tag. It is removed. Demo `Relationship` rows (24) remain. Those
rows do not cover the removed pair links, so the demo has less relation variety than before.

## Not done

- No live site was migrated. Production sites with legacy rows must be
  handled under the procedure above.
- The Connections panel of Person, Place, Institution and Military Unit no longer
  lists the pair DocTypes. There is no replacement Connections entry for
  `Relationship`. Frappe's Connections require a single Link field; `Relationship`
  uses Dynamic Links, so it is not added automatically. A filtered `Relationship` list
  is the replacement, and it has not been tested in a browser.
