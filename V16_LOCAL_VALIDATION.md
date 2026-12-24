# Running the tests

Target: Frappe v16.65.0, Python 3.14, Node 24, MariaDB 10.11 (and 11.8) and PostgreSQL 15 and 18; see docs/databases.md. The workflows in
`.github/workflows/` run the same commands.

## Without a site

These need only the repository. They change no database.

```bash
python3.14 -m venv /tmp/siraj-tests && . /tmp/siraj-tests/bin/activate
pip install pytest cryptography werkzeug requests redis pillow ruff==0.17.6 \
  -r siraj_research/requirements-offline.txt
PYTHONPATH=. python -m pytest tests/ -q
ruff check .

npm ci
npm run test:js
```

The connection tests start an HTTP server on this machine that is slow, wrong or
silent. They do not use the internet.

## In a browser

```bash
npm install --no-save puppeteer-core@24.2.0
CHROME_PATH="$(command -v google-chrome)" npm run test:browser
```

## With a site

> Use a **new test site** that holds nothing you want to keep. The tests create users
> and records and commit some of them.

```bash
bench init --frappe-branch v16.65.0 --python python3.14 ~/siraj-test-bench
cd ~/siraj-test-bench
bench get-app siraj_research /path/to/Siraj-Research
bench new-site siraj.test
bench --site siraj.test install-app siraj_research
bench build --app siraj_research
bench --site siraj.test set-config allow_tests true
bench --site siraj.test set-config --parse siraj_work_offline 1   # no request leaves the bench
```

Redis must run (`bench start` in a second terminal). One module:

```bash
bench --site siraj.test run-tests --module siraj_research.tests.test_offline_use
```

All modules, each in a process of its own as in the workflow:

```bash
cd apps/siraj_research
for file in $(find siraj_research/tests siraj_research/siraj_research -name 'test_*.py' | sort); do
  module=$(echo "${file%.py}" | tr / .)
  (cd ~/siraj-test-bench && bench --site siraj.test run-tests --module "$module") || echo "FAILED $module"
done
```

`run-tests --app` ignores `--module`, so do not combine them.

**Only `frappe` and `siraj_research` on the site.** With ERPNext and HRMS installed,
Frappe loads the test records of `Company`. ERPNext then creates an Employee without
the number that HRMS requires, and every module stops with `MandatoryError` before a
test of this app has run.

## An update from the previous release

Install the previous tag on a test site, switch the app to the new version, and
migrate. The workflow *Frappe v16 Integration* does this for every change:

```bash
git -C apps/siraj_research checkout <previous tag>
bench new-site upgrade.test && bench --site upgrade.test install-app siraj_research
git -C apps/siraj_research checkout <new version>
bench --site upgrade.test migrate
bench --site upgrade.test run-tests --module siraj_research.tests.test_meta_loads
```

For a site with real data, rehearse the update on a restored copy first:
[V16_DEPLOYMENT_GUIDE.md](V16_DEPLOYMENT_GUIDE.md).

## By hand

* Open a list, a form, a tree and the Explorer in Arabic and in English.
* Log in as a member of each section. Search for a record of the other one, open its
  address, and export a list.
* Disconnect the network. Open the Explorer and a form with a location: the map
  shows a notice, and a click still finds the country and its first-level unit.
* *Geo Settings → Offline use* names every resource and where it is.
