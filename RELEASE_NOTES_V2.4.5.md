# SIRAJ v2.4.5 — area_m2 fits a country

**Tag:** `v2.4.5` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.4.5`

The next bench failure, one layer deeper: the dataset was created (v2.4.4 fixed
the 120-character `source`), then the first polygon insert died —

```
MySQLdb.DataError: (1264, "Out of range value for column 'area_m2' at row 1")
```

`Admin Boundary.area_m2` was a `Float`, which Frappe maps to **`decimal(21,9)`**:
21 digits with 9 decimals leaves 12 integer digits, i.e. a ceiling of
**999,999,999,999.999999999 m² = 1,000,000 km²**. Egypt is **1,006,261 km²**, and
Egypt is the first feature alphabetically in the pack. Any country over a
million km² would have hit it.

## Fixed

* **`area_m2` is now `Long Int`** — square metres in a 64-bit integer, ceiling
  ~9.2 × 10¹⁸ m². Areas are written as **whole** square metres (`round()`), and
  the upload importer rounds too, so a float never reaches the column.
* **The import no longer depends on `migrate` having run.** `_area_capacity()`
  reads the real column type from `information_schema`. On a bench that still
  has the decimal column, values above the ceiling are stored **`NULL`** and
  listed in the command output (`area_overflow`) and the dataset's
  `import_log`. Never truncated — "Egypt = 1,000,000 km²" would be a lie, and
  clamping country areas is exactly the kind of quiet inaccuracy this project
  refuses. The exact figure always remains in the pack (`area_km2`).

## Tests added

| Test | What it pins |
| --- | --- |
| `test_area_column_is_a_bigint` | the DocType declares `Long Int`; `decimal(21,9)` capacity is exactly `1e12` |
| `test_egypt_would_overflow_a_decimal_column` | Egypt's area > 1e12 m² and `≈ 1.006 M km²`; `_area_value` returns `None` for a decimal column, the exact int for bigint |
| `test_area_value_keeps_none_and_rounds` | `None` stays `None`; `1234.6 → 1235` |
| `test_import_survives_a_decimal_area_column` | fake bench with a **decimal** column: 95 rows written, `area_overflow == ["EG"]`, log says so |
| `test_import_writes_every_area_on_a_migrated_column` | fake bench with a **bigint** column: every area stored, Egypt exact at 1.006e12 |

Pack suite: **41** tests. Whole suite: **825** passed, 414 subtests.

## Deploy

`migrate` is now **required** (schema change), and the order matters:

```bash
cd ~/frappe-bench
SITE=site1.local
APP=~/frappe-bench/apps/siraj_research
TAG=v2.4.5

cd "$APP"
REMOTE=$(git remote | head -1)
git fetch --tags "$REMOTE"
git checkout "$TAG"
grep -n '__version__' siraj_research/__init__.py         # "2.4.5"

cd ~/frappe-bench
bench build --app siraj_research
bench --site "$SITE" migrate                             # area_m2 decimal -> bigint
bench --site "$SITE" clear-cache
bench restart                                            # sudo

bench --site "$SITE" siraj-research install-offline-pack
bench --site "$SITE" siraj-research offline-pack-status
```

If you skip `migrate`, the import still completes — with Egypt's area stored
as `NULL` and `area_overflow: [{"pcode": "EG", "area_km2": 1006261.0}]` in the
output. That is a signal to run `migrate` and re-run with `--force`, not a
failure.

Expected `install-offline-pack`:

```json
{"dataset": "SIRAJ-OFFLINE-ADMIN", "pack": "siraj-offline-admin-1",
 "version": "65f493a8c9632478", "feature_count": 95,
 "per_level": {"0": 6, "1": 89}, "unresolved": [],
 "area_overflow": [], "area_capacity_m2": 9.223372036854776e18,
 "activation": {"active": "SIRAJ-OFFLINE-ADMIN", "previous": null},
 "export": {"written": true, "polygons": 95, "places": 0, "etag": "…"}}
```

The site already carries a `Boundary Dataset` row marked `Failed` from the
previous attempt; the import updates it in place — no cleanup needed.

## Gate

```
$ PYTHONPATH=. python -m pytest tests/ -q
825 passed, 414 subtests passed
$ node tests/test_map_extent_wiring.js   → 21 passed, 0 failed
$ node tests/test_country_visibility.js  → 66 passed, 0 failed
$ node tests/test_country_index.js       → 47 passed, 0 failed
```
