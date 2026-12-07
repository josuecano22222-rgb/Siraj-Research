# Deploy runbook — SIRAJ 2.4.x (offline geography + map extent)

Everything below runs **on the bench machine**, in the bench directory. There
are no downloads from the internet, no uploads, and no manual file copies: the
geography ships inside the app.

Replace `site1.local` with your site name (check with `ls ~/frappe-bench/sites`).

Set the two variables once per shell, then copy the blocks in order:

```bash
cd ~/frappe-bench
SITE=site1.local
APP=~/frappe-bench/apps/siraj_research
TAG=v2.10.2            # the release you are deploying — keep this current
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

`shapely` is the **only** library the offline map needs: it decodes the
stored WKB, builds the STRtrees, answers point-in-polygon and packs the browser
package. `pyproj` and `pyogrio`/`fiona` are needed **only to import a
shapefile** — an offline bench can leave them out indefinitely:

```bash
./env/bin/python -c "import pyproj; print('pyproj', pyproj.__version__)"     # optional
./env/bin/python -c "import pyogrio; print('pyogrio', pyogrio.__version__)"  # optional
```

If the command fails:

```bash
cd ~/frappe-bench
./env/bin/pip install "shapely>=2"               # required
./env/bin/pip install pyproj pyogrio             # only before a shapefile upload
```

---

## 1. Get the code

The app tracks `github.com/josuecano22222-rgb/Siraj-Research`. **Use the remote
name the clone actually has** — reference benches clone it as `upstream`, not
`origin`, and `git fetch origin` then fails with
`fatal: 'origin' does not appear to be a git repository`. The block below
detects it.

```bash
cd ~/frappe-bench/apps/siraj_research

REMOTE=$(git remote | head -1)
echo "remote: $REMOTE"                       # upstream on the reference bench
git remote -v | head -2
git rev-parse --is-shallow-repository        # true on reference benches
```

### Fetch the release tag

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)

git fetch --tags "$REMOTE" || git fetch --unshallow "$REMOTE"
git tag --list 'v2.[4-6].*' | sort -V
git checkout "$TAG"
```

A shallow clone (`… (grafted, HEAD, tag: v2.3.1)`) is fine: fetching the tag
brings that commit and its tree. If the fetch is refused, run
`git fetch --unshallow "$REMOTE"` once (full history, ~a few MB) and repeat.

### Prove the code actually landed — before building anything

```bash
cd ~/frappe-bench/apps/siraj_research
git log --oneline -1
git describe --tags
grep -n '__version__' siraj_research/__init__.py
test -f siraj_research/api/geo_extent.py     && echo "geo_extent   OK"
test -d siraj_research/offline_data/admin_pack_v1 && echo "pack         OK"
test -f siraj_research/offline_admin.py      && echo "offline_admin OK"
test -f siraj_research/world_pack.py         && echo "world_pack  OK"
test -d siraj_research/offline_data/world_pack_v1 && echo "world pack  OK"
grep -c 'install-offline-pack' siraj_research/commands.py
grep -c 'install-world-pack' siraj_research/commands.py
test -f siraj_research/civil_catalogue.py    && echo "catalogue   OK"
test -d siraj_research/offline_data/civil_catalogue_v1 && echo "civil pack  OK"
```

Every line must print `OK`, and `__version__` must read `"2.10.2"` — the world
pack and the civil catalogue ship inside the app, so a missing
`civil_catalogue.py` means the checkout is stale and every later command would
run old code. If they do not, **stop here**: do not migrate, do not build. The
symptoms are a missing module and an unknown command, and a migrate run with old
code is what turns a stale checkout into a broken site.

One command proves the commands themselves came along (run it after
`bench build`, from `~/frappe-bench`):

```bash
bench --site site1.local siraj-research civil-catalogue-status --help | grep -q -- --summary \
  && echo "commands    OK"
```

Expected `git log --oneline -1` for this release:
`v2.9.4 … a migrate that cannot run backwards`.

### The branch here is on another history — reset, never merge

`git switch <branch>` moves the working tree to whatever the *local* branch
points at, which can be years behind the release you just fetched. On a bench
whose app was installed from a tag checkout, the local branch may not even share
the release's history:

```text
Your branch and 'upstream/arena/…' have diverged,
and have 451 and 25 different commits each, respectively.
fatal: Not possible to fast-forward, aborting.
__version__ = "2.2.0"
```

Do **not** merge and do **not** rebase: the 451 commits are an older line, not
work to keep. Put the branch on the release, keeping the old tip recoverable:

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)

git status --short          # must be empty; if not: git stash push -m before-update
git tag "rescue/$(date +%F)-$(git rev-parse --short HEAD)"   # keeps the old tip
git fetch "$REMOTE"
git reset --hard "$REMOTE/arena/528970d5-siraj-research"

git log --oneline -1                                   # the release commit
grep -n '__version__' siraj_research/__init__.py       # "2.9.4"
test -f siraj_research/civil_catalogue.py && echo "catalogue OK"
```

`git reset --hard` here is deliberate and safe *because* `git status` was empty
and the old tip is now a tag. It moves a branch, so HEAD stays attached and
`bench update` keeps working.

**Migrating with an older checkout is now refused.** `before_migrate` runs
`guards.before_migrate()` in Frappe's `pre_schema_updates`, before a single
DocType is synced: if the database has columns this checkout's DocType JSONs do
not define (more than two, and holding rows, excluding custom fields), the
migrate stops with the list of columns and the commands above. On 2026-12-03 the
same mistake ran the 2.2.0 schema sync against a 2.9.1 site and died on:

```text
MySQLdb.DataError: (1264, "Out of range value for column 'area_m2' at row 2")
```

`area_m2` is a bigint in 2.4.5+ precisely because `decimal(21,9)` cannot hold a
country's square metres. It failed, so nothing was lost — the next stale checkout
would not necessarily be so lucky. The escape hatch is explicit and recorded:

```bash
bench --site site1.local set-config allow_siraj_downgrade 1
```

**Option B — the working branch** (gets future commits with `git pull`):

```bash
cd ~/frappe-bench/apps/siraj_research
REMOTE=$(git remote | head -1)
git fetch "$REMOTE"
git checkout arena/528970d5-siraj-research
git pull --ff-only "$REMOTE" arena/528970d5-siraj-research
git log --oneline -3
```

> Local edits? `git stash` first, then re-run. Do **not** `git reset --hard` on
> a tree you have edited by hand.

### A tag checkout leaves a detached HEAD — `bench update` then fails

`git checkout "$TAG"` detaches HEAD. `bench update` starts by asking every app
for its branch (`git symbolic-ref -q --short HEAD`), so on a tag-pinned app it
aborts with:

```text
ERROR: Command 'git symbolic-ref -q --short HEAD' returned non-zero exit status 1
```

This is not an error in the app and nothing is corrupted — but the update stops
halfway: frappe is reset, `migrate` never runs. Two things follow.

**Defuse it before any update.** Return the app to a branch (the branch and the
tag currently point at the same commit, so nothing changes in the code):

```bash
cd ~/frappe-bench/apps/siraj_research
git switch arena/528970d5-siraj-research      # or: git switch -c <any-branch> "$TAG"
git log --oneline -1                          # must still be the release commit
git diff --stat "$TAG" HEAD                   # must be empty
```

**If an update already aborted, finish it** (idempotent — patches already
applied are skipped):

```bash
cd ~/frappe-bench
bench --site "$SITE" migrate
bench build --app siraj_research
bench --site "$SITE" clear-cache
bench restart
```

## 2. Build and migrate

```bash
cd ~/frappe-bench
bench setup requirements siraj_research             # positional, NOT --app
bench build --app siraj_research                    # asset build (JS/CSS)
bench --site "$SITE" migrate                        # REQUIRED: v2.4.5 widens area_m2 to bigint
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
  "version": "b17b7642a4ccf0f0",
  "feature_count": 95,
  "per_level": {"0": 6, "1": 89},
  "unresolved": [],
  "gaps": ["IQ-KR: …", "NL-BQ1: …", "NL-BQ2: …"],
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

## 3b. The world layer (new in 2.6.0) — chunked, resumable

The detail pack covers six countries. This second, coarser dataset answers
clicks everywhere else on the planet (239 countries, 4 488 first-level units,
Natural Earth 1:10m, public domain). It goes into the database only: it never
becomes the active dataset and never rebuilds the browser package, so the map
payload stays the small detail pack.

The import touches 4 727 rows. Run it in chunks of 1 000 — each chunk commits,
and the next one resumes from what is already written (`pcode` is the key, so
nothing is redone). Until the last chunk, the dataset reads `Running` and the
resolver ignores it: a half-imported world layer can never answer a click.

```bash
cd ~/frappe-bench
for i in 1 2 3 4 5 6; do
  echo "### 3b.$i import chunk"
  bench --site "$SITE" siraj-research install-world-pack --limit 1000
done
```

Then confirm the layer is complete and ask the site what it now holds:

```bash
echo "### 3b.final world layer status"
bench --site "$SITE" siraj-research world-pack-status
```

Pass looks like:

| Step | Pass looks like |
| --- | --- |
| Chunk output | `"written"` > 0 (except a rerun, where `"skipped"` > 0), `"status": "Running"`, `"remaining"` decreasing by ~1 000 |
| Final status | `pack_ok: true`, `dataset.import_status: "Complete"`, `dataset.feature_count: 4727`, `rows: 4727`, `countries: 239`, `active_is_world: false`, `active_dataset: "SIRAJ-OFFLINE-ADMIN"` |

Re-running `install-world-pack` with no `--limit` finishes whatever is left in
one go; `--force` rewrites every polygon (only needed after a pack upgrade).

If your bench is slow and a chunk times out, just run the same `for` loop again:
the skipped rows are counted, not rewritten.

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

echo "### 4.12 a click outside the detail pack: Tokyo (expect JP + JP-13, world_pack_fallback)"
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 35.6762, "longitude": 139.6503}'

echo "### 4.13 precedence: Ramallah must still come from the detail pack (PS-RBH, no world fallback)"
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 31.9038, "longitude": 35.2034}'

echo "### 4.14 map fit for a world unit that owns outlying islands (expect fit largest_part, zoom 10)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "JP-13"}'

echo "### 4.15 on-demand outline of a world unit (expect found, <= 2000 points, area_retained > 0.9)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_outline \
  --kwargs '{"pcode": "JP-13"}'

echo "### 4.16b the box that was drawn, next to the unit's true extent (expect bbox max lon < 145, bbox_all max lon > 150)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_outline \
  --kwargs '{"pcode": "JP-13"}' | grep -o '"bbox[_a-z]*": \[[^]]*\]'

echo "### 4.17 how deep the geography goes (expect PS proof_depth 1, frontier level 2, 61 catalogued)"
bench --site "$SITE" siraj-research depth-status --country PS

echo "### 4.18 a unit below the boundary depth (expect found false, reason no_geometry_for_code, fallback PS-JEN)"
bench --site "$SITE" execute siraj_research.api.geo_extent.admin_extent \
  --kwargs '{"pcode": "PS-JEN-JN"}'

echo "### 4.19 a click that reports its own depth (expect reached 1, frontier level 2)"
bench --site "$SITE" execute siraj_research.api.geo_resolve.resolve_point \
  --kwargs '{"latitude": 31.9, "longitude": 35.2}' | grep -o '"depth": {[^}]*}'

echo "### 4.16 Country-link audit of the world dataset (read-only; writes nothing)"
bench --site "$SITE" siraj-research world-audit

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

echo "### 4.11 browser package served over HTTP (expect 200 on :80 through nginx)"
# :8000 is gunicorn, and gunicorn does NOT mount /assets in production -- only
# the dev server applies frappe's SharedDataMiddleware. A 404 there says
# nothing about the asset. nginx (:80) is what the browser talks to.
for P in 80 8000; do
  printf 'port %s: ' "$P"
  curl -sk -o /dev/null -w 'status=%{http_code} bytes=%{size_download}\n' \
    -H "Host: $SITE" "http://127.0.0.1:$P/assets/siraj_research/data/geo-package.json"
done
```

### What each result must show

| Step | Pass looks like |
| --- | --- |
| 4.1 | `"build": "2026-12-03.v2.10.2"` (and `"version": "2.10.2"`) |
| import | `"export": {"written": true, "polygons": 95, "etag": "SIRAJ-OFFLINE-ADMIN:2.2", …}` — a new pack sha forces a real re-import, and `index_version` 1 → 2 is what makes browsers re-fetch |
| import | `feature_count: 97`, `version` `ba7861aea5d408b6` (not `b17b7642…`), `per_level {"0": 6, "1": 91}`, `unresolved: []`, `gaps` = 3 (IQ-KR, NL-BQ1, NL-BQ2) |
| import | `feature_count: 97`, `per_level {"0": 6, "1": 91}`, `unresolved: []`, `area_overflow: []` after `migrate` (or `[{"pcode": "EG", …}]` if the column is still decimal) |
| 4.2 | `pack_ok: true`, `dataset.import_status: "Complete"`, `dataset.feature_count: 97`, `rows: 97`, `active_boundary: "SIRAJ-OFFLINE-ADMIN"`, `coverage` IL 6/6, **PS 16/16**, EG 27/27, LB 8/8, IQ 18/19, NL 16/18 |
| 4.3 | `found: true`, `level: 1`, `zoom: 11`; `source: "admin_boundary"` after the import (before it: `governorate_bbox`) |
| 4.4 | `found: true`, `level: 0`, `zoom: 7–8` (the exact number follows the stored polygon; before the import the configured/Natural-Earth box gives 8) |
| 4.5 | `found: true`, `source: "admin_boundary"`, `zoom: 11`, `country: "Palestinian Territory, Occupied"` (the Country link) **and** `country_name: "Palestine"` (display) |
| 4.6 | `found: false`, `reason: "no_geometry_for_code"` |
| 4.7 | `country_code: "PS"`, chain contains `PS-RBH` |
| 4.8 | `country_code: "IL"`, chain contains `IL-TA` |
| 4.9 | `levels` with country + governorate rows that have `status: "linked"` (not `"gap"`) |
| 4.12 | `admin_chain.country.pcode: "JP"`, `admin_chain.governorate.pcode: "JP-13"`, `fallback_dataset: "SIRAJ-OFFLINE-WORLD"`, `warnings` contains `world_pack_fallback` |
| 4.13 | `admin_chain.governorate.pcode: "PS-RBH"` and **no** `fallback_dataset` key — the detail layer answers first |
| 4.15 | `found: true`, `dataset: "SIRAJ-OFFLINE-WORLD"`, `points` ≤ 2000, `bytes` under 400 000, `area_retained` > 0.9, geometry type `Polygon`/`MultiPolygon` |
| 4.17 | one row per configured country; **PS** shows `proof_depth: 1`, `declared: [0,1,2,3]`, `frontier.level: 2` with `catalogued: 61`, `beyond_frontier_total: 71`; **NL** shows `declared: [0,1,2]` and frontier `Municipality` |
| 4.18 | `found: false`, `reason: "no_geometry_for_code"`, `geometry: false`, `record.doctype: "District"`, `fallback.pcode: "PS-JEN"`, `fallback.levels_up: 1`, and a `depth` block. If `record` is absent the District was never seeded — run the master-data seed, then repeat |
| 4.19 | a `depth` object with `reached: 1`, `proof_depth: 1`, `frontier.label: "Municipality"`, `beyond_frontier_total: 61+` |
| 4.16b | two boxes, and they differ: `bbox` ends below 145 °E, `bbox_all` above 150 °E. One box for both was the v2.7.0 defect — a client framing on it would zoom to the Pacific |
| 4.16c | a Tokyo click prints `Prefecture`, not `Governorate`; a Ramallah click still prints `Governorate` (registered configuration wins) |
| 4.16 | `total: 4727`, `with_country` + `missing_country` = 4727, `clean: true` — or a short `table` naming each exception and its recommended action; nothing is written either way |
| 4.14 | `found: true`, `source: "admin_boundary_other"`, `fit: "largest_part"`, `bbox: [138.923, 35.49, 139.886, 35.877]`, `zoom: 10`, and `bbox_all` holding the untrimmed box (Tokyo Metropolis reaches the Ogasawara group) |
| 4.10 | `exists: True`, a size close to 190 000 bytes; the export payload also carries `"asset": {"readable": true, "url": "/assets/siraj_research/data/geo-package.json"}` |
| 4.10 | `exists: True`, `polygons` ≥ 95, `levels` includes `0` and `1` |
| 4.11 | `port 80: status=200` with a size; `port 8000: status=404` is **normal** in production (gunicorn serves no `/assets`) |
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
   `[SIRAJ] build 2026-12-03.v2.4.5`.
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

## 6b. If something below looks wrong

| Symptom | Cause | Fix |
| --- | --- | --- |
| `fatal: 'origin' does not appear to be a git repository` | the clone's remote is named `upstream` | use `REMOTE=$(git remote \| head -1)` as in §1 |
| `error: pathspec 'v2.4.x' did not match any file(s)` | the tag was never fetched (wrong remote name, or fetch refused on a shallow clone) | `git fetch --unshallow "$REMOTE"` then re-fetch |
| `No such command 'install-offline-pack'` | the app on disk is still 2.3.x | re-run §1's "prove the code landed" block |
| `ModuleNotFoundError: No module named 'siraj_research.api.geo_extent'` | same: old code | as above |
| `Error: No such option: --app` on `bench setup requirements` | this bench takes apps positionally | `bench setup requirements siraj_research` |
| `bench restart` asks for a sudo password | supervisor is system-owned | enter it, or run `sudo supervisorctl restart frappe-bench-web: frappe-bench-workers:` |
| `install-offline-pack` prints nothing | you are on v2.4.1 or older (Click discards return values) | v2.4.2+ prints JSON; check `grep -n '__version__' siraj_research/__init__.py` |
| `"export": {"written": true, "polygons": 95, …}` but `:80` returns 404 | the file is written but `sites/assets/siraj_research` does not expose it (stale or absent link) | v2.4.7 repairs the link during export and reports `"asset": {"readable": …}`; run `ls -l ~/frappe-bench/sites/assets/ | grep siraj` to see it |
| export says `"error": "missing_dependencies", "missing": ["pyproj", …]`, or resolve says `server missing geospatial libs: pyproj,pyogrio` | v2.4.5 and older gated the read paths on the upload stack | v2.4.6 asks `geometry_ok` (shapely) for resolve/export/hierarchy and keeps `deps_ok` for uploads; install the hint it prints |
| `MySQLdb.DataError: (1264, "Out of range value for column 'area_m2'")` | the column is still `decimal(21,9)`, which stops at 1M km² (v2.4.4 and older) | v2.4.5 stores exact-or-NULL, so it completes even before `migrate`; run `bench --site "$SITE" migrate` to store every area |
| `NameError: name 'siraj_research' is not defined` right after a `bench execute` traceback | a **cascade** of the `ModuleNotFoundError` above, not a second problem | fix the checkout; do not touch `--kwargs` quoting |
| `build_info` still shows the old stamp | the browser/worker is serving cached assets or old code | `bench build --app siraj_research && bench --site "$SITE" clear-cache && bench restart`, then hard-reload |

## 7. Rollback

```bash
cd ~/frappe-bench/apps/siraj_research
git checkout v2.3.1          # last release before the 2.4.x line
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

* `IQ-KR`, `NL-BQ1`, `NL-BQ2` have **no polygon** in the bundled pack (absent
  from every bundled source). They resolve via configured bounding boxes and
  report `source: "governorate_bbox"`.
* The Old City of Jerusalem resolves to `IL`/`IL-JM`, not `PS-JEM`: the P-coded
  Jerusalem governorate excludes the annexed municipal area (the OCHA
  convention). Points such as Al-Ram are inside **both** polygons and come back
  `ambiguous: true` with the rival listed in `candidates` (`contains: true`).
  That is the data, reported, not a bug.
* `PS` → `zoom: 7` is coarse by design: that zoom frames the whole territory.
* `resolve_point` for a point in the sea returns `on_land: false` and an
  empty chain — correct, not a bug.
