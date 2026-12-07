# SIRAJ 2.9.3 — the hierarchy the import never linked

`__version__ = "2.9.3"` · build stamp `2026-12-03.v2.9.3` · 2026-12-03

The bench ran the 2.9.2 report against a site imported by 2.9.1 and asked the
obvious question: *the surplus is 147 districts — so why does
`civil-catalogue-duplicates` say "0 rows"?* Two answers, both defects. One of them
had been quietly wrong in every import this pack has ever done.

## 1. Imported rows were stored without their parents

```text
District      EG-CAIRO-ZEMAM-OUT   governorate: (empty)
```

Every imported row was supposed to carry its whole chain as Links — a District
its Governorate, a Municipality its District *and* its Governorate, a Village all
four. `_ancestor_links()` labelled each ancestor **one level too high**, and
`frappe.db.bulk_insert` does not validate Links, so nothing complained:

| row | should hold | held |
| --- | --- | --- |
| District | `governorate` = its Governorate | nothing |
| Municipality | `district` = its District, `governorate` = its Governorate | `governorate` = **a District's name** |
| Village | `municipality`, `district`, `governorate` | all three, each one level off |

On the bench that is **56 928 Districts, 110 930 Municipalities and 250 772
Villages**. Nothing was lost — the P-code always said where each row belonged —
but the desk could not walk from a Governorate to its Districts, because the link
was never written.

The fix addresses each ancestor from the row's own stored `parent_pcode`, walking
up through each ancestor's own `parent_pcode` rather than splitting a code:
P-codes are length-capped, so a deep Village's code does not end in its parent's.

```bash
bench --site site1.local execute "siraj_research.civil_catalogue.repair_links" \
  --kwargs '{"apply": True}'
```

Rows already on a site are repaired by **`civil-catalogue-repair-links`**
(`--country`, `--apply`): a rehearsal by default, idempotent, and it touches only
`source_kind: Imported` rows — a row somebody placed by hand is counted as
`skipped_manual` and left exactly as it is. New imports write the links directly.

## 2. The duplicates command said "0 rows" to a 147-row surplus

It could only merge a row this importer created *beside a row the site already
had*. Two import artefacts sitting next to each other — precisely the bench case —
matched no rule and produced no output. `safe_to_merge 0, blocked 0, rows []`
reads like a clean bill of health, and it was not one.

The command now answers in the same units as `status()`:

```text
surplus         {"2": 147}     stored rows beyond what the pack publishes
safe_to_merge   0              provable, safe duplicates
needs_review    147            same-label groups it will not merge on its own
unexplained     []             surplus rows whose names the pack never publishes
```

`review` lists every member of the group with its P-code, `source_kind` and
creation stamp, so the operator can see what the 147 actually are before anybody
decides anything. `--apply` still removes only `safe_to_merge` rows; a group of
two import artefacts is a judgement call, not a fact the tool should act on.

A group counts as a surplus only when it holds **more** rows than the pack
publishes under that name: Egypt publishes several district names many times
over, and those repeats are legitimate.

## Upgrade

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git fetch --tags "$REMOTE"
git tag --list 'v2.9.*' | sort -V
git switch arena/528970d5-siraj-research    # or the tag, on a branch (never detached)
git pull --ff-only "$REMOTE" arena/528970d5-siraj-research

grep -n '__version__' siraj_research/__init__.py    # must read "2.9.3"

cd ~/frappe-bench
bench --site site1.local migrate
bench build --app siraj_research
bench --site site1.local clear-cache
bench restart
```

**Prove the code landed before running anything else.** `--summary` was added in
2.9.2; if `bench … civil-catalogue-status --help` does not list it, the app
directory is still on the previous commit and every later command runs old code.

Then, once:

```bash
# The 147, explained.
bench --site site1.local siraj-research civil-catalogue-status --country EG
bench --site site1.local siraj-research civil-catalogue-duplicates --country EG

# The Links, rehearsal first.
bench --site site1.local execute "siraj_research.civil_catalogue.repair_links" \
  --kwargs '{"country_codes": ["EG"]}'
bench --site site1.local execute "siraj_research.civil_catalogue.repair_links" \
  --kwargs '{"apply": True}'
```

The rehearsal prints `would_fix` and the first 40 rows with the exact Links it
would set. The full run is a few minutes on 421 822 rows; it commits per country.

## Compatibility

* No schema change, no data migration, no change to the bundle
  (`siraj-civil-catalogue-1`, 194 countries, 421 822 records).
* Codes, names, labels and the existing rows are untouched — only the Link fields
  those rows were created without are filled in.
* `find_duplicates()` gains `surplus`, `surplus_total`, `needs_review`, `review`
  and `unexplained`; nothing is removed from its return value.
* `--apply` on `civil-catalogue-duplicates` is unchanged: `source_kind: Imported`,
  no children, no geometry, and never a row somebody drew on.

## Gate

**1 055 passed, 414 subtests**; civil catalogue alone 47; JS 66 assertions across
21 files; ruff clean on every touched file. New tests: an imported District points
at a real Governorate, a four-level country (Dominican Republic) carries the whole
chain, the repair rehearses before writing and never touches a hand-made row, and
a surplus surfaces with its groups and its unexplained rows.
