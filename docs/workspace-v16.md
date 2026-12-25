# The workspace, the dock and the sidebar (Frappe v16.65)

This is the reference for the app's desk surface: what ships, how Frappe
imports it, what each file must contain, and which checks stop a broken page
from reaching a site. It describes the shape consumed by **Frappe v16.65.0**
(`314dec450f578db4f4cd1987b152563648b32010`).

The page is app content, not site configuration. A site may rearrange what it
sees through a `Custom Workspace` / `Custom Sidebar`; the files here remain the
base layer that a migrate restores.

---

## What ships

| File | Doctype | How it reaches a site |
| --- | --- | --- |
| `siraj_research/siraj_research/workspace/siraj_research/siraj_research.json` | `Workspace` | module walk (`frappe/model/sync.py`) |
| `siraj_research/siraj_research/sidebar/siraj_research/siraj_research.json` | `Sidebar` | module walk |
| `siraj_research/dock/siraj_research/siraj_research.json` | `Dock` | **app-rooted** walk (`APP_ROOTED_DOCTYPES`) |
| `siraj_research/siraj_research/module_onboarding/siraj_research_setup/…json` | `Module Onboarding` | module walk |
| `siraj_research/siraj_research/onboarding_step/*/*.json` | `Onboarding Step` | module walk |
| `siraj_research/siraj_research/form_tour/*/*.json` | `Form Tour` | module walk |
| `siraj_research/siraj_research/number_card/*/*.json` | `Number Card` | module walk + `importable_doctypes` |
| `siraj_research/siraj_research/dashboard_chart/*/*.json` | `Dashboard Chart` | module walk + `importable_doctypes` |
| `siraj_research/siraj_research/custom_html_block/*/*.json` | `Custom HTML Block` | module walk + `importable_doctypes` |

Two details decide whether a file is found at all:

1. **The dock lives at the app root.** v16 resolves it from
   `<app>/dock/<scrub(name)>/<scrub(name)>.json`, not inside the module. Its
   record name is the app name, and it is standard (`standard: 1`, `user: ""`).
2. **The field guide is imported through a hook.** `Custom HTML Block` is not
   in Frappe's own import list, so `hooks.py` adds it to
   `importable_doctypes`. Without that line the workspace would name a block
   that no site has.

---

## The workspace record

The v16 fields this app sets, and why:

| Field | Value | Why it matters |
| --- | --- | --- |
| `type` | `Workspace` | distinguishes a page from the legacy `Link`/`URL` workspace rows |
| `standard` | `1` | marks the row as app content; v16 protects it from site edits, keeps it out of orphan cleanup while its file exists, and routes site changes to a `Custom Workspace` |
| `public` | `1` | one shared page, permission-filtered per user |
| `for_user` | `""` | a shared page has no owner |
| `module` | `Siraj Research` | the module whose files import it |
| `module_onboarding` | `SIRAJ Research Setup` | v16's page-level onboarding link; `content` carries **no** `onboarding` block because the floating panel renders it |
| `icon`, `indicator_color` | `book`, `blue` | launcher appearance |
| `sequence_id` | `1.0` | ordering among workspaces |
| `roles` | `[]` | visibility is decided by the DocType/page permissions of each block |

`content` must be a JSON **string** that parses to a list. v16 also sanitizes
it on write: each string is cleaned as HTML, then `<` and `>` are stored as
`\u003c` / `\u003e` so the outer sanitizer cannot mistake the JSON for markup.
The shipped file keeps readable markup, exactly as Frappe's own workspace files
do; the sanitizer rewrites it on import.

### Blocks

The page uses only block types registered by
`frappe/public/js/frappe/views/workspace/blocks/index.js`:

| Type | `data` key | Notes |
| --- | --- | --- |
| `header` | `text` | raw HTML; must be bilingual because it renders without `__()` |
| `paragraph` | `text` | raw text/HTML; bilingual for the same reason |
| `onboarding` | `onboarding_name` | hidden when complete or the user lacks a role |
| `spacer` | — | `col: 12` |
| `shortcut` | `shortcut_name` | matches a `shortcuts[].label` |
| `number_card` | `number_card_name` | matches a `number_cards[]` row and a shipped card |
| `chart` | `chart_name` | matches a `charts[]` row and a shipped chart |
| `quick_list` | `quick_list_name` | matches a `quick_lists[].label` |
| `custom_block` | `custom_block_name` | matches a `custom_blocks[].label` |
| `card` | `card_name` | matches a `links[]` **Card Break** label |

The grid is 12 columns. A widget's `col` is summed across consecutive blocks;
the desk wraps a full row. `tests/test_v16_workspace_contract.py` fails if a row
overflows, if a name has no row, if a row is never rendered, or if a block type
is unknown.

Every link row also carries the v16 card metadata:

- `icon` — a lucide name such as `database` or `map`;
- `description` — the popover shown on the card's `?`;
- `link_count` — the number of `Link` rows that belong to the Card Break. It is
  used when the desk rebuilds a card, so a stale count corrupts a later edit.

---

## Widgets

### Shortcuts

Each DocType shortcut carries an icon and `stats_filter`. The desk counts the
shortcut with that filter and applies the same filter when the shortcut is
clicked, so the number and the destination cannot disagree. An empty list
(`"[]"`) counts every row and opens the unfiltered list.

### Quick lists (v16, first used in 2.11.0)

A quick list is four recent records plus **View List**, filtered. It has no
standalone document: the row lives in `quick_lists` and the block addresses it
by **label**:

```json
{"document_type": "Person", "label": "Persons in review",
 "quick_list_filter": "[[\"Person\",\"workflow_state\",\"=\",\"In Review\"]]"}
```

Rules enforced by the contract test:

- `label` is unique and is what the block's `quick_list_name` says;
- `document_type` is a shipped DocType;
- every filter names that DocType and a field it really has;
- the four shipped queues are *Persons in review* (`workflow_state`),
  *Sources to assess* (`source_reliability` not set), *Events without a place*
  (`place` not set) and *Datasets in flight* (`import_status` in
  Pending / Queued / Running).

### Number cards and charts

Cards and charts are documents, not inline rows. The contract test resolves
each name to its JSON and checks:

- `is_standard: 1`, `module: Siraj Research`;
- every `filters_json` field exists on `document_type`;
- a `Group By` chart's `group_by_based_on` is a real field;
- charts carry the v16 `empty_state_message`.

The two operational cards added in 2.11.0 are **Persons in Review**
(`workflow_state = In Review`) and **Sources to Assess**
(`source_reliability` not set). Two charts join the distributions: **Persons by
Status** and **Sources by Reliability**.

### Custom HTML block

The field guide is one block, shipped as
`custom_html_block/siraj_field_guide/siraj_field_guide.json`:

- `private: 0`, roles = the four SIRAJ roles + System Manager + Administrator;
- the HTML is bilingual and the CSS is scoped to the block (v16 renders it in a
  shadow root, so global CSS cannot leak either way);
- the workspace matches it **by label** (`SIRAJ Field Guide`), while
  `custom_block_name` is the document name. In this app the two strings are the
  same on purpose, but the label is the identity the renderer uses.

The file is app-owned. A later change to it replaces the shipped block on the
next migrate; site-authored blocks are different records and are untouched.

### Onboarding

`Module Onboarding.steps` carries `is_optional` in v16, and the checklist is
deliberately short: **seven records**. Five required steps are the first real
records (Source, Place, Person, Institution, Event); the administrator-only
geography/settings step and the click-through quality review are optional and
never hold completion. The read-only `SIRAJ Viewer` role is not in
`allow_roles`, because every required step would be unreachable for it.

v16 derives completion from data (`Onboarding Step.is_work_done()`): a
`Create Entry` step ticks when a matching record exists, an `Update Settings`
step only when its field holds the expected value. The geography step validates
`Geo Settings.active_boundary_dataset` server-side; the five data steps open the
full form. Module onboarding progress remains **site-wide** — the first site to
finish hides the checklist for everyone.

Per-user coaching sits in a second layer: five standard **Form Tour** records
(`Source essentials`, `Place essentials`, `Person essentials`, `Institution
essentials`, `Event essentials`). They launch from each step and from **Menu →
Take a guided tour** (`public/js/form_tours.js`), the always-available way back
after the checklist retires. Form tours keep **no per-user completion record**
(`User.onboarding_status` belongs to `ui_tour` tours), and no tour starts on
form load.

Eight earlier step records stay shipped but unmapped (open workspace, both
settings pages, geography import, military units, relationships, supporting
data, map search). Removing a JSON file does not delete a row on migrate, and
renaming a step orphans progress; unmap first, delete with a patch later. Full
rationale and the role matrix: [onboarding-setup.md](onboarding-setup.md).

---

## The dock and the sidebar

The sidebar is the curated list inside the app's shell. The dock is the rail
that chooses the shell. They are separate records on purpose:

- `dock/siraj_research/siraj_research.json` has one standard entry:
  `Sidebar` → `Siraj Research`. Without this file the app has no rail at all in
  v16, because `docked_apps()` only returns apps that ship a dock (or that a
  site/user layer names).
- `sidebar/…/siraj_research.json` holds 45 items: Home, Explorer, Diagnostics,
  then eight sections (Registry, Administrative Geography, Spatial Data,
  Military & Operations, Reference Data, Access & Governance, Configuration,
  Insights).

v16 additions to the sidebar record this app now sets:

| Field | Value | Effect |
| --- | --- | --- |
| `allowed_item_types` | Workspace, Page, DocType, Report, Dashboard, URL, Section, Spacer | narrows what a site or user may add in a `Custom Sidebar`; shipped rows are unaffected |
| `editor_roles` | SIRAJ Administrator, System Manager | who may curate the site-wide arrangement |

`header_icon` stays a lucide name (`map`). Sidebar labels remain English data
translated at render from `translations/ar.csv`; the reasoning is in
[`../SIDEBAR_AND_TREE_VIEW.md`](../SIDEBAR_AND_TREE_VIEW.md).

---

## Adding to the desk

To add a **DocType** to the page:

1. add a `Link` row under the relevant Card Break and bump that break's
   `link_count`;
2. add a `card` block, or leave the existing card in place;
3. add the DocType to the matching sidebar section if it is a daily
   destination;
4. run the workspace and sidebar suites (below).

To add a **quick list**: append to `quick_lists`, add a `quick_list` block, add
the label to `translations/ar.csv`, and run the contract test. The filter must
name real fields.

To add a **chart or card**: add the JSON document under
`dashboard_chart/…` or `number_card/…`, append its name to the workspace child
table, add its block and translation, then run the tests.

To add a **dock destination**: add a row with `link_type` `Sidebar`,
`Workspace` or `URL` (the only v16 kinds), an `icon` and a `title` of its own.
Every standard row is required to carry both.

---

## Validation

```bash
python3 -m pytest tests/test_workspace.py tests/test_sidebar.py \
  tests/test_dock.py tests/test_v16_workspace_contract.py \
  tests/test_translations.py -q
```

The five suites are pure Python and need no bench:

- **workspace** — every DocType is linked, no duplicate links, every widget
  exists, every card is rendered;
- **sidebar** — v16 path and name rules, resolvable destinations, curated
  order, single-language labels, coverage in `ar.csv`;
- **dock** — app-rooted path, standard metadata, resolvable entries, unique
  destinations, the v16 `/desk` app route, the `importable_doctypes` hook;
- **contract** — v16 block types, grid, metadata, quick-list filters, card
  filters, chart grouping, custom-block packaging, onboarding optionality;
- **translations** — every label, card description, chart name and empty-state
  message has an Arabic row, and every workspace header/paragraph is bilingual.

---

## Limits

- These checks validate the **file contract**, not a running desk. No Frappe
  v16.65.0 site was available in the repository workspace; open the page on a
  disposable target Bench before shipping.
- A standard workspace's layout is app-owned while its file exists. Site edits
  are stored as a `Custom Workspace`; changing the shipped layout does not
  overwrite them, but a site that never customized sees the new layout.
- `Custom HTML Block` is not in Frappe's own import list. Adding it to
  `importable_doctypes` is what makes the field guide reproducible; it also
  means a site should customize a *copy* of the block, not the app-owned row.
