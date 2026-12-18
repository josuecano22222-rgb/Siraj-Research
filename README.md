### Siraj Research

Research platform with a global administrative hierarchy
(Country → Governorate → District → Municipality → Village → Community),
bilingual fields, deterministic P-Codes, offline-first maps, and fully local
operation after setup.

**Current release: [`v2.12.7`](RELEASE_NOTES_V2.12.7.md)** — the relationship-dialog Data Group prefill fix (A-33), following the
group-less-site heal, repaired coordinate-map test suite, and completed audit remediation; contextual 11-entry SIRAJ Dock, Sidebars, Home dashboard; release details and validation gates in the release notes, full history in [`CHANGELOG.md`](CHANGELOG.md).
Shipped geo data covers **Israel and Palestine (IL/PS) only**; coordinates
are stored exactly as entered, never rounded.

### Frappe v16 validation and installation

The current compatibility target is Frappe v16.65.0 (Python 3.14, Node 24). **The repository has not yet been certified on a target Bench, and this README is not authorization to migrate an existing site.** Start with [`V16_LOCAL_VALIDATION.md`](V16_LOCAL_VALIDATION.md) for the ordered local/source checks and disposable Bench test gates; its commands have not been validated on your machine. Review [`V16_MIGRATION_PLAN.md`](V16_MIGRATION_PLAN.md), [`V16_DEPLOYMENT_GUIDE.md`](V16_DEPLOYMENT_GUIDE.md), and [`V16_ROLLBACK_GUIDE.md`](V16_ROLLBACK_GUIDE.md) before any site operation.

[`docs/installation.md`](docs/installation.md) is an unvalidated v16 fresh-install walkthrough; [`docs/from-scratch-runbook.md`](docs/from-scratch-runbook.md) is an archived log for an older checkout. Both include state-changing commands that create sites, install apps, run patches, or import/clean data. Use them only for a dedicated disposable environment; never run them against a production, staging, or existing-data site. A fresh `install-app` and any `bench migrate` execute database operations; `migrate` is not a dry run.

Desk navigation — the dock, the v16 sidebar and the tree-view create controls — is documented in [`SIDEBAR_AND_TREE_VIEW.md`](SIDEBAR_AND_TREE_VIEW.md); the workspace, widget and import contract is in [`docs/workspace-v16.md`](docs/workspace-v16.md).

For an existing site, do not use generic pull/reset/migrate snippets. First complete the exact-target Bench tests and a separately authorized migration rehearsal on an isolated clone restored from a verified database-plus-files backup. The Research Event table-drop patch and site-specific `after_migrate` effects require explicit review.

### Sync after a merge to main

Do not use `git reset --hard` or `bench migrate` from this README as an upgrade recipe. For existing sites, follow the gates in `V16_MIGRATION_PLAN.md` and `V16_DEPLOYMENT_GUIDE.md`; a release owner must approve the site-specific clone rehearsal, verified restore point and cutover plan first.

### Contributing

This app uses `pre-commit` for code formatting and linting. Please
[install pre-commit](https://pre-commit.com/#installation) and enable it:

```bash
cd apps/siraj_research
pre-commit install
```

### CI

GitHub Actions runs on pull requests:

- **CI** — the complete root pure-Python suite (no test-module exclusions), pure-Node tests, JSON/syntax/diff validation and Ruff on changed files.
- **Linters** — JSON/syntax and dependency audit.
- **Frappe v16 Integration** — target Bench install/build and a curated 17-module server-test release gate on Python 3.14, Node 24 and MariaDB 10.11. This is not the exhaustive `bench run-tests --app siraj_research` suite; see `V16_LOCAL_VALIDATION.md` for the broader local sweep.

Workflow definitions are not test results. Check the actual run for the delivered commit; no target-runtime result is claimed by this repository text alone.

### Quiet administrative boundary review

Coordinate resolution silently fills empty administrative fields. When an
existing value conflicts with the detected boundary, SIRAJ never opens a modal
automatically—not during create, edit, refresh, map movement, or resolver
updates. Instead, a highlighted **Geography → Review boundary suggestions**
button appears while differences remain. The comparison opens only when the
user presses that button. Choosing **Keep existing** preserves researched
values; **Replace with detected** applies the boundary result.

### License

mit

### Strict Data Group isolation

The app enforces section isolation across core user-entered SIRAJ research
records and includes **Shared Record** as a compact verification DocType. An
idempotent setup command provisions two five-member sections.

> **Data-writing administrative procedure — not a test command.** It creates
> user accounts, roles and permissions, and runs site operations. Do not run it
> on a production or existing-data site as part of v16 validation. Use only a
> dedicated disposable site after reviewing the helper and authorizing its
> effects. This provisioning is not needed to run `V16_LOCAL_VALIDATION.md`.

```bash
# After this app is registered in a dedicated test Bench; do not run `bench new-app` for this checkout.
bench --site TEST_SITE install-app siraj_research
# Disposable test site only: migrate syncs schema and runs patches; not a dry run.
bench --site TEST_SITE migrate
# Use a disposable synthetic password only; this argument may enter shell/process logs.
bench --site TEST_SITE execute siraj_research.setup.install.setup \
  --kwargs '{"password":"REPLACE-WITH-A-DISPOSABLE-TEST-PASSWORD"}'
bench --site TEST_SITE set-config allow_tests true
bench --site TEST_SITE run-tests --app siraj_research \
  --module siraj_research.siraj_research.doctype.shared_record.test_shared_record
```

Use the module-based test command above on the supported Frappe v16 runtime.
The integration CI provisions Frappe v16.65.0 on Python 3.14 and Node 24; no
production-site migration or compatibility certification is implied by the
presence of this test command.

The setup creates `GD` and `GC`, users `gd1@example.com` … `gd5@example.com`
and `gc1@example.com` … `gc5@example.com`, and one native Data Group User
Permission per user. Members receive **Group Member** plus the existing
**SIRAJ Administrator** role, giving full SIRAJ research CRUD and SIRAJ app
configuration access without Frappe System Manager, User, Role, or permission
administration. It is idempotent for its intended disposable test setup and
updates previously provisioned users; that does not make it appropriate for an
existing or production site. It also turns **Disable Document Sharing** on and
leaves **Apply Strict User Permissions** off.

Core records—including people, institutions, places, sources, events,
relationships, military records, deployments, missions, appointments and their
association records—are section-scoped. Geography, taxonomies, lookup masters,
and SIRAJ settings remain shared between both sections.

The setup also creates a **SIRAJ Official** Role Profile. Assign that Role
Profile to a supervisor who must see and manage both GD and GC; do not assign
it to ordinary section members. An official should either have no Data Group
User Permission or have permissions for both GD and GC. When promoting an
existing section member, add the other section's Data Group User Permission.
Administrator remains unrestricted. Officials must select GD or GC when
creating a scoped record, and no record can be moved between groups afterward.
Blank-group records remain visible only to Administrator.

Existing scoped records have no group after the migration and therefore become
visible only to Administrator and SIRAJ Officials until an official assigns a
group through a controlled migration. This is intentional fail-closed behavior;
the application never guesses ownership of historical records.

Isolation is enforced in three server layers: permission query conditions for
collection/search/count/report/export paths, a deny-only document permission
hook for direct access/print/API paths, and a `before_validate` event that
server-stamps and locks `data_group`. Administrator remains unrestricted;
missing memberships and blank groups fail closed.

#### Protecting another DocType

1. Add a required, read-only Link field named `data_group`, with options
   `Data Group` (also mark it `no_copy` and `search_index`).
2. Grant the ordinary role-level operations needed by **Group Member** and
   leave **If Owner** disabled. Do not grant Share.
3. Add the DocType name to the single `SCOPED_DOCTYPES` list in
   `siraj_research/hooks.py`; that registers all three enforcement layers.
4. On a dedicated disposable development site only, sync metadata with `bench --site TEST_SITE migrate` and clear cache, then add cross-group tests. This is a state-changing schema/patch operation, not a dry run; do not run it on an existing or production site without the separate migration gates and explicit authorization.
5. Ensure custom reports/APIs use Frappe permission-aware document/query APIs;
   never use raw SQL, `frappe.get_all`, or `ignore_permissions=True` in request
   paths.
