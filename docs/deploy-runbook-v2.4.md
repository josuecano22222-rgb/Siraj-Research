# Deploy runbook — SIRAJ v2.4.2 (offline geography + map extent)

Everything below runs **on the bench machine**, in the bench directory. There
are no downloads from the internet, no uploads, and no manual file copies: the
geography ships inside the app.

Replace `site1.local` with your site name (check with `ls ~/frappe-bench/sites`).

Set the two variables once per shell, then copy the blocks in order:

```bash
cd ~/frappe-bench
SITE=site1.local
APP=~/frappe-bench/apps/siraj_research
```

---

## 0. Pre-flight (paste the output back)

```bash
cd ~/frappe-bench
echo "### bench"; bench version
echo "### app path"; ls -d "$APP" && git -C "$APP" remote -v | head -2
echo "### current commit"; git -C "$APP" log --oneline -1
echo "### shapely"; ./env/bin/python -c "import shapely, sys; print('shapely', shapely.__version__, 'python', sys.version.split()[0])"
echo "### site"; ls sites | grep -v -e assets -e apps.txt -e common_site_config -e '^$'
```

`shapely` must print a version. If the command fails:

```bash
cd ~/frappe-bench && ./env/bin/pip install "shapely>=2"
```

---

## 1. Get the code

The app tracks `github.com/josuecano22222-rgb/Siraj-Research`. Two equivalent
options — pick **one**.

**Option A — the release tag (recommended, pinned):**

```bash
cd ~/frappe-bench/apps/siraj_research
git fetch --tags --prune origin
git checkout v2.4.2
git log --oneline -1
git describe --tags
```

**Option B — the working branch (gets future commits with `git pull`):**

```bash
cd ~/frappe-bench/apps/siraj_research
git fetch origin
git checkout arena/528970d5-siraj-research
git pull --ff-only origin arena/528970d5-siraj-research
git log --oneline -3
```

Expected: `git log` shows `v2.4.2 … silent bench commands fixed` at the top,
above `v2.4.1 … selecting an administrative unit fits the map` and
`v2.4.0 … bundled offline administrative pack`.

> If `git` complains about local changes: `git -C ~/frappe-bench/apps/siraj_research stash`
> and re-run. Do **not** `git reset --hard` on a tree you have edited by hand.

---

## 2. Build and migrate

```bash
cd ~/frappe-bench
bench setup requirements --app siraj_research       # only installs if requirements changed
bench build --app siraj_research                    # asset build (JS/CSS)
bench --site "$SITE" migrate                        # safe: no schema change in 2.4.x
bench --site "$SITE" clear-cache
bench restart                                       # workers must load the new Python
```

`bench restart` is required: `bench migrate` does not reload RQ workers, and a
stale worker resolves points with the old code.

---

## 3. Load the geography (v2.4.0 content)

```bash
cd ~/frappe-bench
bench --site "$SITE" siraj-research install-offline-pack
```

It prints a JSON summary. Expected shape:

```json
{
  "dataset": "SIRAJ-OFFLINE-ADMIN",
  "pack": "siraj-offline-admin-1",
  "version": "65f493a8c9632478",
  "feature_count": 95,
  "per_level": {"0": 6, "1": 89},
  "unresolved": [],
  "gaps": ["IQ-KR: …", "NL-BQ1: …", "NL-BQ2: …", "PS-BTH: …", "PS-JEM: …"],
  "coverage": {"EG": {"level1_polygons": 27, "missing": [], "complete": true}, "…": {}},
  "activation": {"active": "SIRAJ-OFFLINE-ADMIN", "previous": null},
  "export": {"written": true, "polygons": 95, "…": "…"}
}
```

Re-running it is safe: when the pack is already imported it answers
`{"skipped": "up_to_date", …}` and writes nothing. Use `--force` to re-import,
`--no-activate` to leave `Geo Settings` alone, `--no-export` to skip rebuilding
the browser package.

---

## 4. Verify (paste all of this back)

```bash
cd ~/frappe-bench

echo "### 4.1 build stamp"
bench --site "$SITE" execute siraj_research.api.diagnostics.build_info

echo "### 4.2 pack + dataset + coverage"
bench --site "$SITE" siraj-research offline-pack-status

echo "### 4.3 extent of a governorate (expect found:true, level:1, zoom:11)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-RBH"}'

echo "### 4.4 extent of a country (expect found:true, level:0, zoom:7)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS"}'

echo "### 4.5 extent of a documented gap (expect found:true, source governorate_bbox)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-BTH"}'

echo "### 4.6 unknown unit (expect found:false, reason no_geometry_for_code)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-XXX"}'

echo "### 4.7 point -> chain, Ramallah (expect country PS + governorate PS-RBH)"
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 31.9038, "longitude": 35.2034}'

echo "### 4.8 point -> chain, Tel Aviv (expect IL + IL-TA)"
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 32.0853, "longitude": 34.7818}'

echo "### 4.9 full linked hierarchy (creates/reuses the link rows)"
bench --site "$SITE" execute siraj_research.geo_hierarchy_ui.hierarchy_for_point \
  --kwargs '{"latitude": 31.9038, "longitude": 35.2034}'

echo "### 4.10 browser package on disk"
python3 - <<'PY'
import json, pathlib
p = pathlib.Path.home() / 'frappe-bench/apps/siraj_research/siraj_research/public/data/geo-package.json'
print('exists:', p.exists(), 'bytes:', p.stat().st_size if p.exists() else 0)
if p.exists():
    d = json.loads(p.read_text())
    polys = d.get('polygons') or []
    print('format:', d.get('package_format') or d.get('format'), 'version:', d.get('version'), 'etag:', d.get('etag'))
    print('polygons:', len(polys), 'levels:', sorted({x.get('level') for x in polys}),
          'places:', len(d.get('places') or []))
    print('sample:', sorted({x.get('pcode') for x in polys if x.get('level') == 1})[:12])
PY

echo "### 4.11 browser package served over HTTP (expect 200 + a size)"
curl -sk -o /dev/null -w 'status=%{http_code} bytes=%{size_download}\n' \
  -H "Host: $SITE" "http://127.0.0.1:8000/assets/siraj_research/data/geo-package.json"
```

### What each result must show

| Step | Pass looks like |
| --- | --- |
| 4.1 | `"build": "2026-12-03.v2.4.2"` (and `"version": "2.4.2"`) |
| 4.2 | `pack_ok: true`, `dataset.import_status: "Complete"`, `dataset.feature_count: 95`, `rows: 95`, `active_boundary: "SIRAJ-OFFLINE-ADMIN"`, `coverage` IL 6/6, PS 14/16, EG 27/27, LB 8/8, IQ 18/19, NL 16/18 |
| 4.3 | `found: true`, `level: 1`, `source: "admin_boundary"`, `zoom: 11`, bbox `[34.85, 31.83, 35.30, 32.10]` |
| 4.4 | `found: true`, `level: 0`, `zoom: 7` |
| 4.5 | `found: true`, `source: "governorate_bbox"` — a **gap resolved by bbox is correct**, not a failure |
| 4.6 | `found: false`, `reason: "no_geometry_for_code"` |
| 4.7 | `country_code: "PS"`, chain contains `PS-RBH` |
| 4.8 | `country_code: "IL"`, chain contains `IL-TA` |
| 4.9 | `levels` with country + governorate rows that have `status: "linked"` (not `"gap"`) |
| 4.10 | `exists: True`, `polygons` ≥ 95, `levels` includes `0` and `1` |
| 4.11 | `status=200` and `bytes=` a number in the hundreds of KB |

---

## 5. One-shot collector (all of the above in a single file)

If you would rather paste one file than ten outputs:

```bash
cd ~/frappe-bench
SITE=site1.local
LOG=/tmp/siraj-verify-$(date +%Y%m%d-%H%M).log
{
  echo "================ SIRAJ verification ================"
  date -u
  echo "---------------- 1. versions -----------------------"
  bench version
  git -C apps/siraj_research log --oneline -3
  git -C apps/siraj_research describe --tags || true
  ./env/bin/python -c "import shapely,sys;print('shapely',shapely.__version__,'python',sys.version.split()[0])" || true
  echo "---------------- 2. build stamp --------------------"
  bench --site "$SITE" execute siraj_research.api.diagnostics.build_info 2>&1
  echo "---------------- 3. pack status --------------------"
  bench --site "$SITE" siraj-research offline-pack-status 2>&1
  echo "---------------- 4. extents ------------------------"
  for CODE in PS-RBH PS-BTH PS-XXX IL-TA; do
    echo "--- $CODE"
    bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
      --kwargs "{\"pcode\": \"$CODE\"}" 2>&1
  done
  echo "---------------- 5. points -------------------------"
  bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
    --kwargs '{"latitude": 31.9038, "longitude": 35.2034}' 2>&1 | head -40
  bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
    --kwargs '{"latitude": 32.0853, "longitude": 34.7818}' 2>&1 | head -40
  echo "---------------- 6. package ------------------------"
  python3 - <<'PY'
import json, pathlib
p = pathlib.Path.home() / 'frappe-bench/apps/siraj_research/siraj_research/public/data/geo-package.json'
print('exists:', p.exists(), 'bytes:', p.stat().st_size if p.exists() else 0)
if p.exists():
    d = json.loads(p.read_text())
    polys = d.get('polygons') or []
    print('version:', d.get('version'), 'etag:', d.get('etag'), 'polygons:', len(polys),
          'levels:', sorted({x.get('level') for x in polys}))
PY
  echo "---------------- 7. errors in the log (last 15 min) -"
  tail -n 400 logs/$(ls -t logs | grep -m1 '^web.log' || echo web.log) 2>/dev/null | grep -i -e "siraj" -e "traceback" -e "error" | tail -30 || true
  echo "================ end ==============================="
} 2>&1 | tee "$LOG"
echo
echo "Collected: $LOG"
echo "Send me this file's contents (or upload it): $LOG"
```

Paste the file back — it is plain text, a few hundred lines at most.

---

## 6. Browser check (the only part a command cannot prove)

1. Hard-reload the Desk (`Ctrl+Shift+R`), open the console, confirm
   `[SIRAJ] build 2026-12-03.v2.4.2`.
2. Open any record with a map (**Person**, **Place**, **Event**…).
3. **Click** a point in the West Bank → the administrative fields fill
   (country, governorate) and the map does **not** zoom.
4. **Pick** a governorate in the administrative field → the map fits that
   governorate, draws a dashed box, and the status line reads
   *Showing … Extent N × M km.*
5. Set the browser to **Offline** (DevTools → Network → Offline) and click
   again → the same country + governorate must resolve, because the index is
   local.

Report anything that deviates; a screenshot of the status line plus the
console output is enough.

---

## 7. Rollback

```bash
cd ~/frappe-bench/apps/siraj_research
git checkout v2.3.1          # previous published release
cd ~/frappe-bench
bench build --app siraj_research && bench --site site1.local clear-cache && bench restart
```

The pack is additive: rolling back the code leaves the `SIRAJ-OFFLINE-ADMIN`
dataset and its rows in place, which older code simply ignores. To remove them
as well, on v2.3.1+:

```bash
bench --site site1.local console    # then, inside the console:
# frappe.db.delete("Admin Boundary", {"dataset": "SIRAJ-OFFLINE-ADMIN"})
# frappe.delete_doc("Boundary Dataset", "SIRAJ-OFFLINE-ADMIN", force=True)
# frappe.db.commit()
```

---

## Known, expected results (do not report these as failures)

* `PS-BTH`, `PS-JEM`, `IQ-KR`, `NL-BQ1`, `NL-BQ2` have **no polygon** in the
  bundled pack (absent from the OSM source). They resolve via configured
  bounding boxes and report `source: "governorate_bbox"`.
* `PS` → `zoom: 7` is coarse by design: that zoom frames the whole territory.
* `resolve_point` for a point in the sea returns `on_land: false` and an
  empty chain — correct, not a bug.
