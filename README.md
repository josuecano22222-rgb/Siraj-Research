# Siraj Research

A research registry and map explorer for the [Frappe Framework](https://github.com/frappe/frappe).
It records people, institutions, places, events, sources, military units and the
relationships between them, in Arabic and English, and shows them on maps, in
networks and in structure views. It works without the internet.

**Release: [2.14.0](RELEASE_NOTES_V2.14.0.md)** · [Changelog](CHANGELOG.md)

| Requires | Version |
| --- | --- |
| Frappe Framework | v16.65.0 (tested) |
| Python | 3.14 |
| Node.js | 24 |
| MariaDB | 10.11 and 11.8 (tested), 10.6 or newer |
| PostgreSQL | 15 and 18 (tested); Frappe calls its PostgreSQL support experimental |

## What it contains

* **Six administrative levels** — country, governorate, district, municipality,
  village, community — with bilingual names and P-codes. A point on a map, a typed
  coordinate or a linked place fills them.
* **Boundaries for the whole world**: 239 countries and 4,476 first-level units, and
  finer ones for Israel, Palestine, Egypt, Iraq, Lebanon and the Netherlands. OCHA,
  GADM, geoBoundaries, OpenStreetMap and GeoNames files can be imported.
* **Sections (Data Groups)** that cannot see each other's records.
* **Guided setup** — a reusable floating *Getting started* card (progress,
  next-step highlighting, Skip all, Hide for a day) and a dimmed field tour
  with Back/Next, over a focused seven-record checklist and five Form Tours;
  bilingual tutorials: [docs/onboarding-setup.md](docs/onboarding-setup.md).
* **Offline use** by design: [docs/offline-first.md](docs/offline-first.md).

Coordinates are stored as they were entered.

## Install

On a bench with the versions above:

```bash
bench get-app https://github.com/josuecano22222-rgb/Siraj-Research.git
bench --site <site> install-app siraj_research
bench build --app siraj_research
```

Then open *Geo Settings → Offline use* and press **Prepare offline use**. It
imports the boundaries that the app contains; no connection is needed.

[docs/installation.md](docs/installation.md) is the long version, starting from an
empty server.

## Update

`bench migrate` changes the database and cannot be undone. Back up the site with
its files, try the update on a copy, and then:

```bash
bench --site <site> backup --with-files
git -C apps/siraj_research pull
bench --site <site> migrate
bench build --app siraj_research
bench restart
```

The release notes of each version say what an update changes.
[V16_DEPLOYMENT_GUIDE.md](V16_DEPLOYMENT_GUIDE.md) and
[V16_ROLLBACK_GUIDE.md](V16_ROLLBACK_GUIDE.md) have the details. The app refuses to
migrate with an older checkout than the one that the site has seen.

## Sections and access

Records of a section are visible to its members and to Officials. Geography,
vocabularies and settings are shared by all.

* 27 DocTypes are scoped (`SCOPED_DOCTYPES` in `siraj_research/hooks.py`). Each has
  a `data_group` that the server sets and that nobody can change later.
* Lists, counts, reports, exports, links and searches are filtered by permission
  queries. A permission hook guards direct access. A record without a section, or a
  user without one, sees nothing.
* Scoped records cannot be shared, and the links from shared reference data to
  records of a section are visible to Officials only.
* A supervisor of both sections needs the role profile **SIRAJ Official** and either
  no User Permission for Data Group or one for each section.

On a test site, `siraj_research.setup.install.setup` creates the sections `GD` and
`GC` with five members each. All ten accounts start with the same password: change
the passwords before the site holds real data.

```bash
bench --site <test-site> execute siraj_research.setup.install.setup \
  --kwargs '{"password": "<initial password>"}'
```

To protect another DocType:

1. Add a required, read-only Link field `data_group` to `Data Group`, with `no_copy`
   and `search_index`.
2. Give **Group Member** the permissions it needs, without Share and without *If Owner*.
3. Add the DocType to `SCOPED_DOCTYPES`; that registers all layers.
4. Add tests that try to reach a record of the other section.
5. Use Frappe's permission-aware APIs in request paths. Raw SQL, `frappe.get_all`
   and `ignore_permissions=True` bypass the sections.

## When a coordinate and a field disagree

Resolving a point fills empty fields. A value that is there stays, and the button
**Geography → Review boundary suggestions** appears; no dialog opens by itself.

## Development

```bash
pre-commit install          # Ruff and file checks
python -m pytest tests/     # no bench needed
npm ci && npm run test:js
```

[V16_LOCAL_VALIDATION.md](V16_LOCAL_VALIDATION.md) explains all suites, including those
that need a site or a browser. GitHub Actions runs on every pull request:

* **CI**: the Python and Node suites, the browser tests, Ruff and file checks.
* **Frappe v16 Integration**: installs the app on Frappe v16.65.0 on MariaDB 10.11 and 11.8
  and on PostgreSQL 15 and 18, runs every server test on each, and upgrades a site from the
  previous release and from V2.0.0. The workflow has not yet run on GitHub.
* **Dependencies**: known vulnerabilities in the libraries, once a week as well.

| Topic | Document |
| --- | --- |
| Offline use, downloads, map providers | [docs/offline-first.md](docs/offline-first.md) |
| Administrative hierarchy | [docs/global-admin-hierarchy.md](docs/global-admin-hierarchy.md), [docs/hierarchy-cascade.md](docs/hierarchy-cascade.md) |
| Explorer | [docs/siraj-explorer.md](docs/siraj-explorer.md) |
| Map packs | [docs/offline-map-packs.md](docs/offline-map-packs.md) |
| Workspaces, sidebars and trees | [docs/workspace-v16.md](docs/workspace-v16.md), [SIDEBAR_AND_TREE_VIEW.md](SIDEBAR_AND_TREE_VIEW.md) |
| State of the project | [docs/audits/2026-12-production-readiness.md](docs/audits/2026-12-production-readiness.md) |

## License

MIT. The boundaries of the detailed pack are © OpenStreetMap contributors (ODbL 1.0);
Natural Earth is in the public domain. Libraries keep their own licenses under
`siraj_research/public/vendor/`.
