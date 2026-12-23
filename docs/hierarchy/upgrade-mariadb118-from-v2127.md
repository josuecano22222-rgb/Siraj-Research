# MariaDB 11.8.9 upgrade from v2.12.7 (partial evidence, gate still OPEN)

Recorded: 2026-12-21, session on branch `arena/8cd7eab2-siraj-research`.

## What was run

- Engine: MariaDB 11.8.9 (`11.8.9-MariaDB`), port 3318.
- Bench: `/tmp/bench7`. App code: committed tree of `1572d1c` ("Governorate depth: refuse unverified auto-created records (GB-WSM)"). Verified by byte comparison of `geo_hierarchy.py`, `setup/master_data.py` and `governorate.json` against `1572d1c` (match 3/3; `dfe1a8d` matches 2/3). `bsync_b7.sh` copies committed HEAD only, so uncommitted edits are not included. This run therefore includes the Action 235 refusal.
- Start state: `v2127_legacy.sql` (v2.12.7 with legacy rows and dumps, 369 tables), restored by direct MariaDB client after the frappe `restore` command failed on a missing root-password prompt (Action 246 rerun).
- Migrate: `bench migrate` on `upg118.test`, exit 0, no traceback.

## Earlier failed attempts (not evidence)

- Action 246 first run: `restore` and `migrate` failed (`/tmp/bench7/logs` missing). `UPG_DONE` was written but no valid result.
- Rerun after `mkdir logs`: `restore` still rc=1 (password prompt, stdin closed). `migrate` ran on an empty site, rc=0. Not evidence.

## Results after the valid migrate

| Check | Result | Note |
|---|---|---|
| Server | MariaDB 11.8.9 | |
| Legacy link tables | 14 removed (`Person/Institution/Location/Military Unit/Event` link tables and `Siraj Event *` link tables) | Dump has no INSERT rows for any of the 14, so they were empty. Drop lost no data. |
| `tabRelationship` | 2 rows before, 2 after | Pre-upgrade count now captured. Earlier 24 (10.11) came from a different legacy state. |
| `tabRelationship Type` | 34 | Matches the earlier verified value. |
| `tabGovernorate` | 4,008 | 4,007 committed + `JO-ZZ`. |
| `JO-ZZ` | Preserved from legacy dump (`AUDIT-JO` fixture, Manual source) | Not in shipped data. Not deleted (no silent discard). Needs owner decision. |
| `admin_level = 2` | 414 | Matches derivation. |
| Unset `admin_level` (NULL or 0) | 7 | Expected: the 3 Iraq KR governorates, 3 NL constituent countries, and `JO-ZZ`. Pending decisions. |
| `GB-WSM` | 0 | No stray Westminster row. |

## Not done (gate requirements still open)

- Fresh-install versus upgraded comparison on MariaDB 11.8 (this run covers only the upgraded side).
- Governorate and Relationship tests on this upgraded site (not run here).
- Full CI replay on this site.
- Root suite on `1572d1c` (the three Action 240 regressions were addressed in `dfe1a8d`/`1572d1c`; the root suite result on those commits is not re-recorded here).

## Limitations

- Restore used the MariaDB client directly, not `bench restore`. The restored data is the same dump, so the state is equivalent, but the restore path itself is not tested here.
- `JO-ZZ` origin is an audit fixture. Whether it should be deleted on real sites needs site-specific authorization.
