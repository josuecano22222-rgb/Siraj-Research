# Local Frappe v16 validation handoff

**Purpose:** Re-run the repository checks and, when a correctly pinned disposable Bench is available, the Frappe-backed release tests. This guide is for the operator's own machine; none of its results have been observed from that machine yet.

**Target:** Frappe v16.62.2 SHA `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`, Python 3.14, Node 24, MariaDB 10.11 (the configured integration-workflow baseline).

## Safety boundary

- Run Bench tests only on a **dedicated disposable test site** with synthetic/test data, or on an isolated clone that you explicitly authorize. Never run them on a production site or a Bench that points to production data.
- Creating a fresh test site and installing the app are database operations. `install-app` runs app setup/patch code and seeds reference data. Do this only in a separate test Bench/site that can be discarded.
- **Do not run `bench migrate`, the Research Event table-drop patch, a production install/update, or a restore as part of this validation handoff.** Migration rehearsal is a separate gate in `V16_MIGRATION_PLAN.md` and requires a verified database-plus-files restore point and your explicit authorization.
- Do not use synthetic fixture insertion helpers or Data Group provisioning commands on an existing site. Do not share credentials, private data, site config files, database dumps or unredacted logs.

## 1. Verify the source and local tools

Use the pushed branch `arena/528970d5-siraj-research`, not `main`. For a fresh clone:

```bash
git clone --branch arena/528970d5-siraj-research --single-branch https://github.com/josuecano22222-rgb/Siraj-Research.git
cd Siraj-Research
```

If you already have a clean clone, fetch and check out that branch without discarding local work. Do not reset/clean a dirty checkout. Confirm `V16_LOCAL_VALIDATION.md` and the migration changes are present before testing. If you downloaded a ZIP instead, skip Git-only commands and report that.

```bash
export APP_ROOT="$HOME/path/to/Siraj-Research"   # replace with the actual checkout path
export RESULTS_DIR="$HOME/siraj-v16-results-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$RESULTS_DIR"
cd "$APP_ROOT"
```

Keep the exported variables in the same shell session for the later steps. If
you open a new shell, re-export `APP_ROOT`, `RESULTS_DIR`, and (for Bench
steps) `BENCH_ROOT`, `BENCH_CLI_VENV`, and `TEST_SITE`; activate the CLI venv
before using the `bench` command.

```bash
python3.14 --version
node --version
npm --version
```

Expected runtime majors are Python `3.14.x` and Node `v24.x`. For a Git checkout, record branch, `HEAD`, and the working-tree status; compare it with the delivered source rather than requiring a clean tree:

```bash
git branch --show-current
git rev-parse HEAD
git status --short
```

A fresh clone should be on `arena/528970d5-siraj-research`; `git status --short` should show no unexpected edits. If the branch is different or the expected migration files are absent, fetch/check out the pushed branch and report any mismatch rather than testing an older `main` tree. Do not reset or clean local changes you have not reviewed.

## 2. Run the pure-Python suite in an isolated environment

This creates its virtual environment and logs **outside** the repository. It does not import a live Bench or touch a site/database.

```bash
set -o pipefail
python3.14 -m venv "$RESULTS_DIR/venv"
"$RESULTS_DIR/venv/bin/python" -m pip install --upgrade pip
"$RESULTS_DIR/venv/bin/python" -m pip install pytest cryptography shapely ruff==0.17.6 PyYAML==6.0.4

cd "$APP_ROOT"
PYTHONPATH="$APP_ROOT" "$RESULTS_DIR/venv/bin/python" -m pytest tests/ -q 2>&1 \
  | tee "$RESULTS_DIR/python-root-tests.log"
```

Current expected baseline for this repository snapshot is **651 passed, 308 subtests passed, 0 failures**. A different result under Python 3.14 is important evidence; save the complete output and do not adjust exclusions to make it green.

Validate Python syntax, app JSON, and the workflow YAML locally:

```bash
set -o pipefail
"$RESULTS_DIR/venv/bin/python" - <<'PY' 2>&1 | tee "$RESULTS_DIR/static-parse.log"
import ast
import json
from pathlib import Path
import yaml

python_files = list(Path("siraj_research").rglob("*.py")) + list(Path("tests").rglob("*.py"))
json_files = list(Path("siraj_research").rglob("*.json"))
workflow_files = list(Path(".github/workflows").glob("*.yml"))
for path in python_files:
    ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
for path in json_files:
    json.loads(path.read_text(encoding="utf-8"))
for path in workflow_files:
    yaml.safe_load(path.read_text(encoding="utf-8"))
print(f"PASS: {len(python_files)} Python, {len(json_files)} app JSON, {len(workflow_files)} workflow YAML files")
PY
```

For a Git checkout containing the delivered base commit, run the changed-file Ruff gate against the **working tree**, including untracked Python files. This differs from the CI commit-to-commit diff when your delivered edits are not committed yet:

```bash
cd "$APP_ROOT"
BASE=497eda3bae09cf27d3d2d9d04bb6b9076cb4b32d
if git cat-file -e "$BASE^{commit}" 2>/dev/null; then
  mapfile -t PYFILES < <(
    {
      git diff --name-only --diff-filter=ACMR "$BASE" -- '*.py'
      git ls-files --others --exclude-standard -- '*.py'
    } | sort -u
  )
  if ((${#PYFILES[@]})); then "$RESULTS_DIR/venv/bin/ruff" check "${PYFILES[@]}"; fi
  "$RESULTS_DIR/venv/bin/ruff" check --isolated --select F821 siraj_research/api siraj_research/utils
  git diff --check "$BASE" -- . ':(exclude)patches'
else
  echo "Base commit unavailable; skip this Git-diff linter block and report that fact."
fi
```

The diff whitespace check covers tracked changes; the Python Ruff list includes untracked Python files. Do not substitute `ruff check siraj_research tests` for the changed-file gate: the repository has unrelated whole-tree Ruff findings outside this migration diff.

## 3. Run JavaScript tests under Node 24

This installs the repository's declared development dependencies without saving or changing a package lockfile. `node_modules` is ignored by Git.

```bash
set -o pipefail
cd "$APP_ROOT"
node --version
npm install --no-save --no-package-lock --ignore-scripts 2>&1 \
  | tee "$RESULTS_DIR/npm-install.log"
npm run test:js 2>&1 | tee "$RESULTS_DIR/javascript-tests.log"
```

Expected baseline: the `test:js` script passes. If Node is not v24, record the version and treat the run as diagnostic only, not the target-runtime result.

## 4. Frappe-backed tests — disposable target Bench only

The configured `.github/workflows/server.yml` uses Python 3.14, Node 24, MariaDB 10.11 and Frappe SHA `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`. Do **not** point these commands at a live or production-backed site. The setup below creates a new local Bench and site, and `install-app` writes database state and runs app setup/patch code; use only a separate disposable environment. Do not run `bench migrate` as part of this validation.

### Create a new disposable Bench and site

These commands assume a dedicated Linux test machine with the Frappe prerequisites already installed and a disposable MariaDB instance running. Do not point them at a database service or Redis instance that holds production data. Keep the Bench path new and empty; do not reuse an existing Bench or data directory.

```bash
set -Eeuo pipefail
export BENCH_ROOT="$HOME/frappe-v16-test-bench"           # new disposable Bench path
export BENCH_CLI_VENV="$HOME/.venvs/frappe-bench-cli-v16"  # isolated Bench CLI environment
export TEST_SITE="siraj-v16-test.local"                    # new disposable site

python3.14 --version
node --version
yarn --version
mariadb --version
mariadb --host 127.0.0.1 --user root --password \
  -e "SELECT VERSION(), @@character_set_server, @@collation_server;"
redis-server --version
test -f "$APP_ROOT/siraj_research/hooks.py"
test ! -e "$BENCH_ROOT" || { echo "Bench path already exists; choose a new disposable path." >&2; exit 1; }
test ! -e "$BENCH_CLI_VENV" || { echo "CLI venv already exists; choose a new path." >&2; exit 1; }

mkdir -p "$HOME/.venvs"
python3.14 -m venv "$BENCH_CLI_VENV"
source "$BENCH_CLI_VENV/bin/activate"
python -m pip install --upgrade pip
python -m pip install frappe-bench
bench --version

bench init --skip-assets --frappe-branch v16.62.2 \
  --python "$(command -v python3.14)" "$BENCH_ROOT"
test "$(git -C "$BENCH_ROOT/apps/frappe" rev-parse HEAD)" = \
  "5cd95b920cbf849abe4064a8f83b882d2f9f4ff2"

cd "$BENCH_ROOT"
bench get-app siraj_research "$APP_ROOT"
# Fail fast if the Bench clone is not the exact checkout under test.
test "$(git -C apps/siraj_research rev-parse HEAD)" = "$(git -C "$APP_ROOT" rev-parse HEAD)"
bench setup requirements --dev
bench new-site "$TEST_SITE"                  # enter disposable credentials interactively
bench --site "$TEST_SITE" install-app siraj_research
bench build --app siraj_research
bench --site "$TEST_SITE" set-config allow_tests true
```

Proceed only if the **server** reports MariaDB 10.11 and the expected `utf8mb4` charset/collation used by CI. If it does not, stop and use a dedicated test instance with the matching configuration; do not change global settings on a shared database service. Keep MariaDB credentials local and enter them at the prompt; do not use production credentials or put passwords in shell history. This site must contain no operational data and must not route integrations to production. For a local development Bench, open a second terminal, activate the Bench CLI environment, and start the Bench-managed Redis/workers before testing:

```bash
export BENCH_ROOT="$HOME/frappe-v16-test-bench"
source "$HOME/.venvs/frappe-bench-cli-v16/bin/activate"
cd "$BENCH_ROOT"
bench start
```

Leave that terminal running while the tests run; stop it with Ctrl-C when finished. If your isolated Bench uses separately managed Redis services, ensure those exact services are running instead of starting duplicates.

### Known hazard: sites that also have ERPNext/HRMS installed

A site carrying `erpnext` and `hrms` cannot run this gate as-is. Frappe's deprecated test-record preload walks link fields from the app's DocTypes, reaches `Company`, imports `erpnext/.../company/test_company.py`, and that import executes ERPNext's `BootStrapTestData()`. ERPNext inserts a `_Test Employee` without `employee_number`, which HRMS v16 requires, so the run aborts with `MandatoryError: [Employee, _Test Employee]: employee_number` before any `siraj_research` test module loads. The CI job avoids this because its site installs only `siraj_research`.

Confirmed on 2026-12-03: running the full 17-module loop against `site1.local` (which has ERPNext/HRMS) failed **all 17 modules with this identical traceback, before any app test executed**. `test_api_static` printed only its start line and produced no test result. That run is therefore no evidence about the app, positive or negative.

ERPNext's bootstrap inserts records while it runs, so treat any site where a test attempt was made as dirty. Check for leftovers read-only and restore a backup rather than hand-deleting rows:

```bash
bench --site site1.local mariadb -e "SELECT COUNT(*) FROM tabEmployee WHERE LEFT(name, 5) = '_Test';"
bench --site site1.local mariadb -e "SELECT COUNT(*) FROM tabCompany WHERE LEFT(name, 5) = '_Test';"
```

If `bench restart` reports `frappe-bench-node-socketio: ERROR (spawn error)`, web service is partially down and the site may be unreachable; inspect `sudo supervisorctl status` and the socketio log before continuing.

Use a site with `frappe` + `siraj_research` only. Do not relax HRMS mandatory fields, patch ERPNext test utilities, or drop apps from a site that holds real data to get past it. Test runs also insert and commit `_Test …` records, so never point them at a site you intend to keep.

### If you already have an existing Bench

You do not need `bench init` again. Adding the app to an existing Bench is fine, but the site you test on must be **new** and must have only `frappe` + `siraj_research` installed (see the hazard note above):

```bash
cd ~/frappe-bench
bench get-app siraj_research https://github.com/josuecano22222-rgb/Siraj-Research.git \
  --branch arena/528970d5-siraj-research
git -C apps/siraj_research rev-parse HEAD     # expect 347cce86ef5348b66407ecc96aa2be110787e65d
bench setup requirements --dev
bench new-site siraj-v16-test.local
bench --site siraj-v16-test.local install-app siraj_research
bench build --app siraj_research
bench --site siraj-v16-test.local set-config allow_tests true
bench restart
```

Installing the app into a site that already holds data (`install-app` on, for example, `site1.local`) is a separate state-changing action: run `bench --site <site> backup --with-files` first, and treat any follow-up `bench migrate` as the authorized migration gate rather than part of this validation.

If a test site with the app already exists, do not recreate it.

Do not run `bench init`, `bench new-site`, or `install-app` again if the test site already exists and the app is installed. Verify the existing environment first:

```bash
export BENCH_ROOT="$HOME/path/to/disposable-v16-bench"  # actual test-only Bench path
export TEST_SITE="your-disposable-test-site"             # disposable site only

cd "$BENCH_ROOT"
bench version
"$BENCH_ROOT/env/bin/python" --version
node --version
git -C apps/frappe rev-parse HEAD
git -C apps/siraj_research rev-parse HEAD
bench --site "$TEST_SITE" list-apps
```

The Frappe SHA must be `5cd95b920cbf849abe4064a8f83b882d2f9f4ff2`; Python must be 3.14 and Node 24. Confirm the app checkout is the pushed branch under test and the site is disposable. If anything differs, stop and report it. Do not reset/overwrite a dirty app checkout or install the app into an existing-data site as a shortcut.

Run the exact curated server-test module set from `.github/workflows/server.yml`. The loop records one log per module, continues after a failure so the full matrix is visible, and exits nonzero if any module fails:

```bash
cd "$BENCH_ROOT"
mkdir -p "$RESULTS_DIR/bench-modules"
bench --site "$TEST_SITE" set-config allow_tests true
# Keep iterating after a failed module even if the setup shell used `set -e`.
set +e
modules=(
  test_api_data_group_isolation
  test_api_static
  test_audit_api
  test_auto_fill_defaults
  test_location_cascade_api
  test_role_visibility
  test_quality_scoring
  test_demo_data
  test_map_search_api
  test_person_family
  test_person_phone_name
  test_person_name_decompose
  test_natural_earth_vector
  siraj_research.siraj_research.doctype.shared_record.test_shared_record
  siraj_research.siraj_research.doctype.siraj_event.test_siraj_event
  siraj_research.siraj_research.doctype.relationship.test_relationship
  siraj_research.siraj_research.doctype.relationship.test_relationship_enforcement
)
status=0
for module in "${modules[@]}"; do
  if [[ "$module" == siraj_research.* ]]; then
    target="$module"
  else
    target="siraj_research.tests.$module"
  fi
  safe_name=${module//./_}
  echo "=== $module ==="
  bench --site "$TEST_SITE" run-tests --module "$target" 2>&1 \
    | tee "$RESULTS_DIR/bench-modules/${safe_name}.log"
  rc=${PIPESTATUS[0]}
  if ((rc != 0)); then status=1; fi
done
exit "$status"
```

### Broader Frappe test sweep

The server workflow runs the curated 17-module release gate above, not every app/DocType test module. After that gate passes, a broader exploratory sweep may be run **only on the same disposable test site**:

```bash
set -o pipefail
cd "$BENCH_ROOT"
bench --site "$TEST_SITE" run-tests --app siraj_research 2>&1 \
  | tee "$RESULTS_DIR/bench-all-app-tests.log"
```

This broader sweep may surface test modules outside the curated gate. Do not skip, hide or reinterpret failures; send the first traceback and full log for triage. This command is not safe on production and does not perform a site migration by itself.

## 5. Manual browser/behavior checklist

On the disposable site, record each as **PASS / FAIL / NOT RUN**, with the browser version and sanitized screenshots/logs if useful:

- App launcher/workspace, Desk route, list/form navigation, Arabic/English labels and workspace links.
- A new Place and Military Unit, their trees and parent/child navigation; do not bulk-edit or import real data.
- Map/explorer views with synthetic records; note any console errors, missing assets, broken legends or layout issues.
- Representative reports, number cards/dashboard charts, print preview and exports using synthetic data only.
- Permission matrix with disposable test users: Administrator, ordinary SIRAJ roles, same-Data-Group and cross-Data-Group access; verify cross-group records are not revealed.
- `resolve_location_chain`: GET remains read-only even if `create_missing=1`; POST creation behavior follows the authorized request. Use the Frappe API tests first; avoid manual production requests.
- No integration call should reach production services; keep external credentials unset or use explicit sandbox endpoints.

Do not seed synthetic fixture data on an existing site. The fixture helper is intentionally blocked and its documented side effects apply even on local systems.

## 6. What to send back

Share the source branch/commit, Python/Node/Frappe/MariaDB/Redis versions, the complete summary output for Python and JavaScript, each Frappe module's pass/fail summary, and the manual checklist. If anything fails, include the first full traceback plus its module log. Tell me whether the Bench/site was a fresh disposable site or an isolated clone; do not send passwords, tokens, site configuration, database backups or production records.

A green local test run advances the evidence, but production remains blocked until the authorized clone migration rehearsal, data/customization comparison, restore test and release-owner approval in `V16_MIGRATION_PLAN.md` are complete.
