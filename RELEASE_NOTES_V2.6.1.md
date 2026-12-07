# SIRAJ 2.6.1 — the world import runs

`__version__ = "2.6.1"` · build stamp `2026-12-03.v2.6.1` · 2026-12-03

## What was wrong

`install-world-pack` died on its first chunk, before writing a single polygon:

```
frappe.exceptions.ValidationError: Licence cannot be "CC0 1.0". It should be one of
"", "CC-BY-4.0", "CC-BY-SA-4.0", "CC-BY-NC-SA-4.0", "ODbL-1.0", "Public Domain", "Other (see notes)"
```

The world dataset was created with `license_id = "CC0 1.0"`. That is an
accurate description of Natural Earth and **not** a value the `Boundary
Dataset` Select offers — its own wording for the same licence is `Public
Domain`. The document was rejected before the dataset row existed.

Nothing else was wrong. `world-pack-status` on that bench already reported
`pack_ok: true`, `bytes: 6215542`, `counts {"level_0": 239, "level_1": 4488}`
— the shipped pack was intact and its sha256 verified; only the insert of its
dataset row failed.

## What changed

* `DATASET_LICENSE = "Public Domain"`.
* `tests/test_world_pack_schema.py` (7 tests) — the DocType JSON is the
  fixture, not a stub. Every value the importer writes is checked against the
  shipped schema: `license_id` against the Select's options, `import_status`
  against its options, every Data field against its column length over **all
  4 727 features** (not a sample), every key against a real field, `area_m2`
  against `Long Int`. v2.6.0's suite was green because a stub document
  validates nothing; this makes that impossible to repeat.

Nothing else moved: the pack file, its manifest, the resolver, the browser
package and the detail dataset are byte-identical to 2.6.0.

## Deploying on top of 2.6.0

The bench in the failing run is at 2.6.0, with `bench restart` already done and
the detail pack untouched (`skipped: up_to_date`, 97 features, etag
`SIRAJ-OFFLINE-ADMIN:3.2`). None of that needs redoing.

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git fetch --tags "$REMOTE"
git tag --list 'v2.6.*' | sort -V
git checkout v2.6.1
grep -n '__version__' siraj_research/__init__.py   # "2.6.1"

cd ~/frappe-bench
bench restart                                       # the patch is Python only
bench --site site1.local siraj-research install-world-pack --limit 1000
```

Then continue with the chunk loop, exactly as in the runbook (step 3b):

```bash
cd ~/frappe-bench
for i in 1 2 3 4 5; do
  echo "### chunk $i"
  bench --site site1.local siraj-research install-world-pack --limit 1000
done
bench --site site1.local siraj-research world-pack-status
```

Pass: `pack_ok: true`, `dataset.import_status: "Complete"`,
`dataset.feature_count: 4727`, `rows: 4727`, `countries: 239`,
`active_is_world: false`, `active_dataset: "SIRAJ-OFFLINE-ADMIN"`.

Then steps 4.12 and 4.13 (Tokyo → `JP` + `JP-13` with `fallback_dataset`;
Ramallah → `PS-RBH` with no `fallback_dataset`).

The first chunk on a bench that has nothing imported writes 1 000 polygons and
reports `"written": 1000`, `"status": "Running"`, `"remaining": 3727`. If a
chunk is interrupted, run the loop again: written rows are counted, not redone.

## Why this cannot silently regress again

`tests/test_world_pack_schema.py` reads
`siraj_research/siraj_research/doctype/boundary_dataset/boundary_dataset.json`
and `.../admin_boundary/admin_boundary.json` and fails if:

* a Select value written by the importer is not one of that field's options;
* a Data value exceeds the column length, over every feature in the pack;
* the importer writes a field name that does not exist;
* `area_m2` arrives as anything but a whole number.

Local gate for this patch: `956 passed`, 414 subtests, ruff clean.
