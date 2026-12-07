# SIRAJ 2.9.5 — 147 rows that are not duplicates

`__version__ = "2.9.5"` · build stamp `2026-12-03.v2.9.5` · 2026-12-03

2.9.4's tools met a real site. The repair worked — **410 286 rows got their
parents back**, `skipped_manual: 6`, and Egypt's 292 linked Districts all point at
a Governorate that exists. The 147-row surplus answered its question too, and two
defects fell out of the answer.

## What the 147 are

Egypt stores 512 Districts; the pack publishes 365. `civil-catalogue-duplicates`
found **nothing to merge**, and that is correct:

| evidence | reading |
| --- | --- |
| labels: "Cairo Centre", "Al-Gamaliya", "Hurghada", "Damanhour", "Mansoura", "Shibin el-Kom" | the pack publishes none of these |
| the pack's own spellings: "Assiut", "Fayoum", "Menia", "Suhag", "Kafr El-Shikh" | a different transliteration set |
| `parent_pcode` is empty on 220 of the 512 | this importer always writes one — those rows predate it |
| `creation` 2026-12-04 01:44 | written by the earlier import, not by the catalogue |

220 pre-catalogue rows, 73 of them matched to published records under another
spelling, 147 of them outside the pack entirely. They are somebody else's rows
(the OSM boundary import or hand work), not a second copy of anything. Whether
they stay is a data-governance decision — the pack does not publish them, and
nothing in SIRAJ will delete them.

## 1. Fixed: the surplus report examined levels that had no surplus

Egypt's District level holds 147 extra rows. The report answered with nine
**Governorate** rows — "Asyut", "Beheira", "Faiyum", "Kafr El Sheikh", "Minya",
"Monufia", "Qalyubia", "Sharqia", "Sohag" — whose only sin is that the pack spells
them "Assiut", "Behera", "Fayoum", "Kafr El-Shikh", "Menia", "Menoufia",
"Kalyoubia", "Sharkia", "Suhag". Level 1 stores exactly what the pack publishes.

`unexplained` is now scoped to the levels that actually hold more rows than the
pack publishes, and capped at 25 rows per level instead of 25 rows per report.

## 2. Added: provenance, so "not a duplicate" is an answer

Every `unexplained` row carries:

| field | means |
| --- | --- |
| `provenance` | `not_from_the_catalogue` (no `parent_pcode` — the row predates this importer) or `unmatched_name` (has one, but nothing is published under that name) |
| `source_dataset` | what the row says it came from (`OSM-EG`, a boundary dataset, nothing) |
| `source_kind`, `pcode`, `parent_pcode`, `creation` | the rest of its identity |
| `unexplained_counts` | the exact count per level and provenance, beside the sample |

On this site that reads:

```json
"unexplained_counts": {"2": {"not_from_the_catalogue": 147}}
```

## 3. Fixed: `unresolved` said nothing

`civil-catalogue-repair-links` counted 220 Egyptian rows as `unresolved`, which
sounds like a problem it failed to solve. It is not: a row with no `parent_pcode`
was never this importer's row, so there is no P-code chain to follow. The field is
now `no_parent_code` and the documentation says exactly that.

## Upgrade

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git status --short                 # empty (yarn.lock is untracked by design — leave it)
git fetch --tags "$REMOTE"
git switch arena/528970d5-siraj-research
git pull --ff-only "$REMOTE" arena/528970d5-siraj-research
grep -n '__version__' siraj_research/__init__.py    # must read "2.9.5"

cd ~/frappe-bench
bench --site site1.local migrate
bench build --app siraj_research
bench --site site1.local clear-cache
bench restart
```

Then re-read the same two commands — nothing needs repairing again, and the
report now explains itself:

```bash
bench --site site1.local siraj-research civil-catalogue-duplicates --country EG
bench --site site1.local execute siraj_research.civil_catalogue.repair_links --kwargs '{"country_codes": ["EG"]}'
```

The repair should print `would_fix: 0, no_parent_code: 220`.

## Compatibility

* No schema change, no data migration, bundle untouched.
* `find_duplicates()` gains `unexplained_counts` and per-row `provenance`,
  `parent_pcode`, `source_dataset`; `unexplained` stays a list, now scoped per level.
* `repair_links()` returns `no_parent_code` instead of `unresolved`.
* Nothing is deleted by any of this.

## Gate

**1 065 passed, 414 subtests**; `tests/test_civil_catalogue.py` 49; JS 66
assertions across 21 files; ruff clean on every touched file.
