# Desk navigation: the v16 sidebar and the tree-view controls

This note explains two desk-navigation changes: the app now ships a **curated
`Sidebar`** for Frappe v16, and the **tree views finally have their create
controls** (the "Add" button that was missing on *Place* and its relatives).

Everything here is app content or client code. It adds no schema, no patch and
no data operation of its own; the sidebar JSON reaches a site the same way every
other shipped document does, through `bench migrate`.

---

## 1. The sidebar

### What shipped

```
siraj_research/siraj_research/sidebar/siraj_research/siraj_research.json
```

A `Sidebar` record — `name` = `title` = `Siraj Research`, `module` =
`Siraj Research`, `app` = `siraj_research`, `standard` = 1 — holding 45 items:
3 pinned destinations, 8 sections, 37 links.

### Why a file and not site configuration

Frappe v16 replaced the old `Workspace Sidebar` fixture with the `Sidebar`
doctype, and `frappe/model/sync.py` lists `("desk", "sidebar")` in
`IMPORTABLE_DOCTYPES`. The ordinary module walk therefore imports

```
<app>/<module>/sidebar/<scrub(name)>/<scrub(name)>.json
```

which is exactly the path above (`scrub("Siraj Research")` → `siraj_research`;
see `exported_file_path` in `frappe/modules/export_file.py`). On import the
document is inserted with `flags.ignore_validate`, so `validate_standard` —
which otherwise requires developer mode — does not block a normal site.

Before this file existed the module had **no** sidebar, so the desk *computed*
one from whatever the module holds. That is the alphabetical wall of seventy-odd
DocTypes, child tables included, that made the desk unusable for browsing.

### The ordering, and the rules it follows

| # | Item | Destination |
|---|------|-------------|
| 1 | Home | Workspace `Siraj Research` |
| 2 | SIRAJ Explorer | Page `siraj-explorer` |
| 3 | SIRAJ Diagnostics | Page `siraj-diagnostics` |
| 4 | **Registry** | Person, Institution, Place, Siraj Event, Relationship, Source |
| 5 | **Administrative Geography** | Governorate, District, Municipality, Village, Community, Gazetteer Place |
| 6 | **Spatial Data** | Admin Boundary, Boundary Dataset, Natural Earth Vector Pack |
| 7 | **Military & Operations** | Military Unit, Armament, Mission, Operational Deployment, Training Exercise |
| 8 | **Reference Data** *(closed)* | Event Type, Relationship Type, Place Type, Source Type, Institution Type, Person Category, Person Status |
| 9 | **Access & Governance** *(closed)* | Data Group, Shared Record |
| 10 | **Configuration** *(closed)* | SIRAJ Settings, Geo Settings |
| 11 | **Insights** | Entity Relationship Graph, Military Force Structure, Data Quality & Verification Summary |

The rules the layout encodes:

- **The six registry DocTypes come first and in the workspace's own order.** The
  registry is the app's front door; the shell and the workspace must not
  disagree about it, and `tests/test_sidebar.py` fails if they do.
- **Child tables never appear.** `Evidence`, `Person Child`, `Admin Boundary
  Geom` and the rest have no list or tree route of their own; a sidebar link to
  one is a dead end. They stay reachable from their parent forms.
- **Nothing is listed that the user may not open.** Frappe filters every item
  through `is_item_allowed` at boot (`frappe/desk/utils.py`): DocType rows need
  read permission, pages and reports need their own grants. The JSON lists the
  *possible* destinations; the boot payload decides per user.
- **Labels are written once, in English, and translated by the framework.** See
  the section below — the record holds one language, `translations/ar.csv` holds
  the other.
- **Rarely used sections start closed** (`keep_closed: 1`), so the daily
  registry, geography and military sections stay above the fold.
- **Ordering inside a section is workflow order, not alphabetical**: create the
  record, then its reference data, then its configuration, then its reports.

### Labels, language, and why the data is English-only

`Sidebar Item.label` is a plain `Data` column, and `sidebar_item.html` prints it
verbatim (`{{ item.label }}`) — the desk never runs it through `__()` the way it
does for DocType names in lists, forms and reports. There is no translated
column, and `Sidebar`/`Sidebar Item` carry no `label_ar`.

That leaves three options, and only one of them is right:

| Option | What the user sees | Verdict |
|--------|--------------------|---------|
| `"Registry · السجل"` in the data | Both languages, always, in every locale | No — duplicated literals, and English users get Arabic clutter |
| English in the data, no translation | English only, in an otherwise Arabic desk | Incomplete |
| **English in the data, Arabic in `ar.csv`, translated at render** | The active locale only | **This is what ships** |

So:

1. `sidebar/siraj_research/siraj_research.json` holds English labels only —
   `Registry`, `Administrative Geography`, `Spatial Data`, `Military & Operations`,
   `Reference Data`, `Access & Governance`, `Configuration`, `Insights`.
2. `translations/ar.csv` holds the Arabic for those eight words, alongside the
   Arabic for every button, message and DocType name the app already translates.
   DocType, page and report labels need no new rows: they are already there, so
   `Person` renders as `شخص` in an Arabic desk and as `Person` in an English one,
   from one row.
3. `public/js/siraj-nav-i18n.js` (bundled) wraps
   `frappe.ui.Sidebar.prototype.load_sidebar_data` and maps the rows it is about
   to draw through `__()`. That is the same translation the rest of the desk
   uses, so it follows the active locale and a language switch needs no cache
   flush.

Two deliberate limits on that shim:

- **It copies, it does not rewrite the payload.** `frappe.boot.module_sidebars`
  stays English because the sidebar editor derives an unlinked row's identity
  from its label (`SidebarManager.key_of` → `[type, label].join("|")`); localising
  the payload would make an Arabic user's saved arrangement name rows the server
  does not have.
- **It only touches the `Siraj Research` shell**, so other apps' sidebars are
  unaffected.

Adding a destination is therefore two edits: the English label in the JSON, the
Arabic row in `ar.csv`. `tests/test_sidebar.py` fails if either is missing, and
`tests/test_nav_i18n.js` checks the render path.

### Changing it

**Bump `"modified"` in the file whenever you change anything else in it.** That
is not decoration: for every doctype except `DocType`, the importer has no stored
hash, so `import_file_by_path` skips the file whenever its `modified` is not
newer than the row's (`is_db_timestamp_latest` → `continue`). A label edit with
an unchanged timestamp therefore looks like a deploy that did nothing. Frappe's
own export always writes the current time for exactly this reason.

Edit the JSON, bump `modified`, and re-run the migration; or edit the record on
a developer-mode site and let v16 export it back to the same path. To force one
file through without touching the timestamp:

```bash
bench --site <site> execute frappe.reload_doc --args "['Siraj Research','sidebar','Siraj Research']"
bench --site <site> clear-cache
```

(`force=True` as a fourth argument overrides the timestamp gate entirely.) Per-site differences do not
belong here — use a `Custom Sidebar` (site-wide or per user), which is the
mechanism v16 provides for that.

`bench --site <site> console` is the quick check that the shell resolved:

```python
from frappe.desk.doctype.sidebar.sidebar import get_sidebar_bases, resolve_sidebar
print(get_sidebar_bases("Siraj Research"))
```

---

## 2. Why the tree view had no "Add" button

### The mechanism, exactly

`frappe.views.TreeView` (`frappe/public/js/frappe/views/treeview.js`) builds the
page's primary action in `set_primary_action()`:

```js
if (!this.opts.disable_add_node && this.can_create) { … }
```

`this.can_create` comes from `frappe.boot.user.can_create` / `in_create`. The
flag comes from the DocType's tree settings, which this app supplies in
`place_tree.js` and `military_unit_tree.js`. Both files set:

```js
disable_add_node: true,
```

That flag exists for a good reason: without it, the framework's action calls
`frappe.desk.treeview.add_node`, a name-and-parent dialog that inserts a skeleton
row and skips the naming series, the six-level admin chain, the display-name
rule, and — for Military Unit — the commander, holdings and ancestor rules.

The mistake was the asymmetry that followed:

| Tree | Framework action | Replacement supplied | Result |
|------|------------------|----------------------|--------|
| Military Unit | disabled | yes (`onload` → `set_primary_action`) | Add present |
| **Place** | disabled | **none** | **no Add at all** |

Row-level "Add Child" was also missing on leaves, because its condition is
`me.can_create && node.expandable && !node.hide_add`, and `expandable` is
`is_group` — a Place row that had never been marked a group could not spawn a
child, and nothing ever marked it.

### "…and from certain other DocTypes as well?"

Three different causes, and only the first is a defect:

1. **Suppressed without replacement** — the Place case above. Fixed.
2. **The role genuinely cannot create.** `SIRAJ Viewer` has read-only DocPerms,
   so no Add button is correct, for that role, on every DocType. Check with:
   ```bash
   bench --site <site> console <<'PY'
   u = "someone@example.com"
   for dt in ("Person", "Place", "Military Unit", "Source"):
       print(dt, frappe.has_permission(dt, "create", user=u), frappe.get_roles(u))
   PY
   ```
3. **The DocType has no create at all** — child tables (`istable`) are edited
   inside their parent, and singles (`issingle`) have a single form, not a list.
   Neither shows Add anywhere, in any app.

### The fix

**`siraj_research/public/js/siraj-tree-actions.js`** (imported first by
`siraj.bundle.js`, so it is defined before any `*_tree.js` meta code) is now the
single implementation of a SIRAJ tree's controls:

- `add_primary_action(view, doctype, label)` — the page action ("New Place",
  "New Military Unit"), plus the same `ctrl+b` shortcut the framework installs
  for its own action. It returns `false` instead of installing when
  `can_create` is false.
- `standard_toolbar(doctype, { parent_field })` — "Open record" and "Add child".
  "Add child" pre-fills the parent and `is_group: 0`, and works on leaves as
  well as groups.
- Every path routes to `Form/<doctype>/new-<slug>` — the same route the desk
  uses for any new document — so validation, permissions and mandatory fields
  run exactly as they do from a list view. Nothing inserts from the tree.

Both tree files now call those helpers. If the bundle ever fails to load, the
`disable_add_node` flag falls back to `false`, which restores the framework's own
action instead of silently losing Add — the failure mode this bug was made of.

**`siraj_research/utils/tree_group.py`** closes the second half: a tree only
renders children of nodes whose `is_group` is set
(`frappe.desk.treeview.get_children`), so `Place.validate` and
`MilitaryUnit.validate` promote the parent on save via
`promote_parent_group(doc, parent_field)`. It runs inside `validate`, so a
rejected save rolls the promotion back with it. The flag is sticky: removing the
last child does not demote the parent, exactly as Frappe's own tree behaves.

Controls after this change:

| Tree | Page action | Row actions | Notes |
|------|-------------|-------------|-------|
| Place | **New Place** (+ `ctrl+b`) | Open record, Add child, Edit, Move to…, Rename, Delete | Add child pre-fills `parent_place` |
| Military Unit | **New Military Unit** (+ `ctrl+b`) | Open record, Add child, Edit, Move to…, Rename, Delete | Add child pre-fills `parent_unit` |

Edit / Move to… / Rename / Delete come from the framework's row menu and appear
according to the user's write/delete permissions; the page header also carries
Reload, the List/Tree switcher, Expand/Collapse and Print.

---

## 3. Putting it on the bench

The sidebar is a shipped document, so it needs a migration; the tree code is
client code, so it needs a build. Both are app-content operations, not a data
migration of your research data — but `bench migrate` is still a state-changing
command, so run it on a disposable or backed-up site only.

```bash
# 1. get the code
cd ~/frappe-bench/apps/siraj_research
git remote -v                      # Bench names this remote `upstream`, not `origin`
git fetch --depth 1 upstream +arena/528970d5-siraj-research
git checkout -f FETCH_HEAD
git rev-parse HEAD

# 2. build the client bundle (tree controls) and sync the shipped documents (sidebar)
cd ~/frappe-bench
bench build --app siraj_research
bench --site siraj-v16-test.local migrate
bench --site siraj-v16-test.local clear-cache
bench restart
```

Then hard-reload the desk (`Ctrl+Shift+R`) so the new bundle is picked up.

### Verifying

```bash
# the Sidebar record exists and is app-backed
bench --site siraj-v16-test.local console <<'PY'
import frappe
doc = frappe.get_doc("Sidebar", "Siraj Research")
print(doc.standard, doc.module, len(doc.items))
print([i.label for i in doc.items if i.type == "Section Break"])
PY
```

In the UI:

1. Open any desk page — the left shell shows Home, SIRAJ Explorer, SIRAJ
   Diagnostics, then **Registry** with the six registry DocTypes in
   workspace order.
2. Open **Place → Tree**: the header now carries **New Place**, and the row menu
   offers **Open record** and **Add child**.
3. From a Place row, **Add child** opens the real form with `parent_place`
   pre-filled; on save the parent flips to `is_group` and the child appears
   under it.
4. Sign in as a `SIRAJ Viewer`: no Add button, and the sections that user cannot
   read are absent — that is the permission filter, not a missing control.

---

## 4. Tests

| Check | What it pins |
|-------|--------------|
| `tests/test_sidebar.py` | loader path and record shape; every link resolves to a shipped DocType/Page/Report/Workspace; no child tables; section structure; unique labels and destinations; registry order equal to the workspace's; both singles reachable; sidebar ⊆ workspace links; labels are English-only and every label has an `ar.csv` row |
| `tests/test_nav_i18n.js` | the render-time shim: translated rows (including nested children), boot payload untouched, other apps' shells untouched, idempotent, shim present in the bundle |
| `tests/test_tree_navigation.js` | per-tree settings; the primary action, its route and `ctrl+b`; `Open record` and `Add child` behaviour and permission conditions; graceful fallback when the helper is missing; and the repo invariant that *no* `_tree.js` may suppress the framework action without supplying a replacement |
| `tests/test_tree_group_promotion.py` | `promote_parent_group` on roots, self-parents, missing parents, existing groups; and that both controllers call it from `validate` |

```bash
python -m pytest tests/test_sidebar.py tests/test_tree_group_promotion.py -q
node tests/test_tree_navigation.js
node tests/test_nav_i18n.js
/tmp/v16check/bin/ruff check siraj_research tests
```

---

## 5. v2.11.0 — the dock, editor roles, and the v16 navigation contract

Frappe v16.65 splits desk navigation into three layers, and this app now ships
all three:

| Layer | File | Role |
|-------|------|------|
| Dock | `siraj_research/dock/siraj_research/siraj_research.json` | the app's rail; one standard entry opens the `Siraj Research` sidebar |
| Sidebar | `siraj_research/siraj_research/sidebar/siraj_research/siraj_research.json` | the curated 45-item shell inside that rail |
| Workspace | `siraj_research/siraj_research/workspace/siraj_research/siraj_research.json` | the landing page: queues, shortcuts, insights, field guide and every DocType |

The dock is **app-rooted**: v16 reads `<app>/dock/<app>/<app>.json`, and an app
without one is absent from the rail even when its sidebar and workspace are
present. The record is `standard: 1`, `user: ""`, `name` = `app` =
`siraj_research`, and its one row is a `Sidebar` link with its own icon and
title.

Two v16 sidebar fields are now set as well:

- `allowed_item_types` — `Workspace`, `Page`, `DocType`, `Report`, `Dashboard`,
  `URL`, `Section`, `Spacer`. This narrows what a site-wide or personal
  `Custom Sidebar` may add; the shipped rows are unaffected.
- `editor_roles` — `SIRAJ Administrator` and `System Manager`, the roles that
  may curate the site-wide arrangement.

The app screen route moved to the v16 desk route: `hooks.py` declares
`/desk/siraj-research`, not the legacy `/app/...` path (`/app/*` still
redirects, so old bookmarks keep working).

The full block, filter and import contract is in
[`docs/workspace-v16.md`](docs/workspace-v16.md). It is enforced by
`tests/test_dock.py` and `tests/test_v16_workspace_contract.py`, which join the
sidebar and workspace suites in CI.
