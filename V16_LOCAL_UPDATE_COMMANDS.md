# Local update commands — Siraj Research 2.11.0 / Frappe v16.65.0

**Scope and safety:** this is a copy/paste procedure for a **fresh disposable test site only**. The repository's deployment gates do not authorize `bench migrate` on a production, staging, or existing-data site. `bench migrate` changes schema/data; do not run it against any such site. No real v16.65.0 Bench runtime has been certified in this work.

The changes are currently on `arena/cc9f045d-siraj-research` and that branch is not pushed. First push it from the repository checkout. Then fetch it into the Bench app checkout. Replace `/path/to/...` and `test.local` with your actual paths/site. Run one command at a time and stop on any error.

## 1. Push the change branch (from this repository checkout)

```bash
git status --short
git push -u origin arena/cc9f045d-siraj-research
```

This only publishes the feature branch; it does not merge it into `main` or deploy it. If your release process instead merges the work to a published release branch, use that approved branch name in the Bench commands below.

## 2. Check the disposable Bench (from the Bench directory)

```bash
cd /path/to/frappe-bench
bench version
python3 --version
node --version
bench --site test.local list-apps
```

For the target described by this repository, use the v16.65.0 framework commit `314dec450f578db4f4cd1987b152563648b32010`, Python `>=3.14,<3.15`, and Node `>=24`. The local test run in this repository used Python 3.11 / Node 22 and does **not** certify this runtime. Check your framework checkout before proceeding:

```bash
cd apps/frappe
git rev-parse HEAD
git status --short
cd ../..
```

Do not reset a dirty checkout. Resolve and review local changes before updating. The expected Frappe SHA is the commit above; if it differs, stop and use a separately reviewed Bench matching the target.

## 3. Back up the disposable test site

```bash
bench --site test.local backup --with-files
```

Confirm the generated database and files backups exist in `sites/test.local/private/backups/` before continuing. This is a precaution, not a substitute for a verified restore. Do not interpret it as authorization to migrate an existing site.

## 4. Fetch the branch into the Bench app checkout

```bash
cd /path/to/frappe-bench/apps/siraj_research
git status --short
git fetch origin arena/cc9f045d-siraj-research
git checkout -B arena/cc9f045d-siraj-research FETCH_HEAD
git rev-parse --short HEAD
git status --short
cd /path/to/frappe-bench
```

`checkout -B` resets/repoints the *local branch in this app checkout* to the fetched remote tip. Use it only when that checkout is dedicated to this test and has no changes to preserve. Otherwise stop, preserve the local work, and use a clean separate Bench/app checkout.

## 5. Install or update on a disposable site

For a fresh disposable test site where the app is **not installed**:

```bash
bench --site test.local install-app siraj_research
```

For a disposable test site where the app is already installed and contains data, migration is state-changing. Proceed only if it is truly disposable, you have explicit authorization for that test migration, and the backup above is verified/restorable:

```bash
bench --site test.local migrate
```

Do not run both commands by habit: install only when absent; migrate only for the explicitly authorized disposable-site update. The migration invokes patches and the app's `after_migrate` hook (`sync_insight_widgets`), so inspect its output and stop on any error or unexpected effect.

## 6. Build assets and refresh the test site's cache

```bash
bench build --app siraj_research
bench --site test.local clear-cache
bench --site test.local clear-website-cache
```

If the build reports missing dependencies, do not work around the target runtime requirements with a system Node/Python version. Provision the correct environment and repeat in a clean test Bench.

## 7. Verify the result

```bash
bench --site test.local list-apps
bench --site test.local doctor
```

Then log in to the disposable site's Desk and verify, with representative SIRAJ roles as well as System Manager:

- the Siraj Research dock/rail entry opens the app sidebar and workspace;
- the workspace cards, shortcuts, quick lists, charts, number cards, onboarding and SIRAJ Field Guide render;
- Arabic labels and the bilingual field guide are present when Arabic is selected;
- role-restricted content and links are not visible or accessible to unauthorized roles;
- sidebar routes, report links, GIS/map entry points, and app routes resolve;
- `bench --site test.local migrate` output and logs contain no failed patches or unexpected widget/layout changes (only for the authorized disposable migration path).

The repository's static suites can also be run from the project checkout, but they are not substitutes for this target Bench/browser check:

```bash
cd /path/to/Siraj-Research
python3 -m pytest tests -q
npm run test:js
```

## 8. Rollback (test site only)

If the test migration has started and fails, stop writes/jobs to that test site. Do not attempt a code-only downgrade or rerun an older migration. Restore the complete pre-update test database **and matching files** using the organization's tested restore procedure, then return the app and Frappe checkouts to their recorded pre-update revisions. Use `V16_ROLLBACK_GUIDE.md` for the controlled recovery sequence. No production/staging rollback is authorized by this runbook.

## Exact command sequence (condensed)

After the branch has been pushed, the usual disposable fresh-site sequence is:

```bash
cd /path/to/frappe-bench
bench version
python3 --version
node --version
bench --site test.local list-apps
cd apps/siraj_research
git status --short
git fetch origin arena/cc9f045d-siraj-research
git checkout -B arena/cc9f045d-siraj-research FETCH_HEAD
git rev-parse --short HEAD
git status --short
cd /path/to/frappe-bench
bench --site test.local backup --with-files
bench --site test.local install-app siraj_research
bench build --app siraj_research
bench --site test.local clear-cache
bench --site test.local clear-website-cache
bench --site test.local list-apps
bench --site test.local doctor
```

For a disposable site that already has the app, replace `install-app` with the explicitly authorized `bench --site test.local migrate` command; do not execute both. The `install-app` / `migrate` distinction is material, and neither is permission to operate on an existing production, staging, or other protected site.
