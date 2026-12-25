# Onboarding configuration — the native Frappe v16 layers

This is SIRAJ's applied version of the Frappe onboarding blueprint: what ships,
why each layer was chosen, and where v16.65 differs from the blueprint's
v15-oriented advice. The tutorial content itself lives in
[`siraj_research/docs/onboarding/`](../siraj_research/docs/onboarding/README.md).

**Decision in one line:** a Desk app gets **Layer 1 (Module Onboarding)** for
site setup, **Layer 2 (Form Tours)** for per-user coaching, and one reusable
floating panel (`SirajOnboarding`) that presents Layer 1 in the workspace and
launches those tours field by field. No Setup Wizard, no custom progress store:
the panel reads native records and writes through native endpoints.

---

## 1. The three loops, and which one owns each surface

| Loop | Question it answers | Scope | This app's surface |
|---|---|---|---|
| Provisioning | Can anyone work yet? | Site, once | `after_install` + `after_migrate` defaults (`Data Group`, workflow state, indexes). No wizard. |
| Guided doing | Has the module produced its first real records? | Site-wide in v16 | Module Onboarding **SIRAJ Research Setup** on the workspace. |
| Coaching | Does this person know how to fill this form? | Each user, on demand (no stored completion) | Five Form Tours, launched from the checklist or the form's **Menu → Take a guided tour**. |

Keeping these scopes separate is the whole design. The checklist is not a
training course: it hides for everyone once the site has the records. The tours
are not a setup gate: any user can launch one on demand and run it again at any
time. v16 form tours keep no per-user completion record; `User.onboarding_status`
belongs to UI tours (`ui_tour = 1`), which this app does not ship.

### Why no Setup Wizard

The Desk wizard is a first-administrator surface, and current Frappe marks
custom apps `has_setup_wizard = 0`. This app already provisions what must exist
before anyone works: `after_install` and `after_migrate` create the default Data
Group, workflow state and indexes. There is no mandatory question a first admin
must answer before creating a Source, so a custom setup page would add a
maintenance surface without removing a blocker.

### Why no custom per-user tracker

v16 derives completion from the data (`Onboarding Step.is_work_done()`): a
`Create Entry` step counts when a matching record exists, an `Update Settings`
step only when the named Single field holds the expected value. That is the
completion rule this app wants, and it also pre-ticks steps on an existing site.
Per-user training is a separate loop, and Form Tours serve it on demand. They do
**not** record completion for form tours: `track_steps` and
`User.onboarding_status` are UI-tour features. A custom `Onboarding Progress`
DocType (blueprint §1.6) would therefore be the only per-user record; it buys
admin reporting and a notion of individual completion that nothing here needs
yet. Add one only when that reporting requirement exists — and mirror the
derived rules above if you do.

---

## 2. What ships

| Record | Path | Purpose |
|---|---|---|
| Module Onboarding `SIRAJ Research Setup` | `siraj_research/siraj_research/module_onboarding/siraj_research_setup/` | The seven-record checklist. |
| Onboarding Steps (15) | `siraj_research/siraj_research/onboarding_step/*/` | Seven mapped steps; eight retained-but-unmapped (see §5). |
| Form Tours (5) | `siraj_research/siraj_research/form_tour/*/` | `Source essentials`, `Place essentials`, `Person essentials`, `Institution essentials`, `Event essentials`. |
| Tour menu | `siraj_research/public/js/form_tours.js` | **Menu → Take a guided tour** on the five forms; never starts on load. |
| Hook wiring | `siraj_research/hooks.py` (`doctype_js`) | Loads the menu on exactly those five DocTypes. |
| Floating panel | `public/js/siraj-onboarding-panel.js` | `SirajOnboarding` — checklist card (bottom-right) + guided field tour overlay. |
| Panel config | `public/js/siraj-onboarding-config.js` | The app's `window.SIRAJ_ONBOARDING_CONFIG` (onboarding name, workspace route, heading, intro, storage key). |
| Panel styles | `public/css/siraj-onboarding.css` | `.siraj-onboarding*` and `.siraj-tour*`; loaded from `app_include_css`. |
| Panel data API | `api/onboarding.py` | `get_onboarding`, `skip_all`; wraps native step details with the caller's `can_action`. |
| Workspace block | `workspace/siraj_research/siraj_research.json` | **None.** The floating panel replaces the native block; adding it back would show two checklists. |
| Tutorials | `siraj_research/docs/onboarding/*.md` | Bilingual field-level guides; step descriptions link to them by path. |

All records are **standard app JSON**, not fixtures. `form_tour`,
`onboarding_step` and `module_onboarding` are on Frappe's importable list, so
`bench migrate` upserts them on install and every upgrade. Do not move them to
`fixtures`: fixtures re-import on every migrate and can overwrite site changes.

---

## 3. The checklist

Order is presentation only; there is no dependency graph. Required steps gate
completion, optional ones never do.

| # | Step | Action | Completion rule | Gate |
|---|---|---|---|---|
| 1 | Set up your geography and settings | Update Settings → Geo Settings | `active_boundary_dataset` is non-empty (server-validated on save) | Optional |
| 2 | Create your first Source | Create Entry + Source tour | A Source exists | Required |
| 3 | Add a Place | Create Entry + Place tour | A Place exists | Required |
| 4 | Register a Person | Create Entry + Person tour | A Person exists | Required |
| 5 | Add an organization | Create Entry + Institution tour | An Institution exists | Required |
| 6 | Add an event | Create Entry + Event tour | A Siraj Event exists | Required |
| 7 | Review data quality | View Report | Report opened | Optional |

Why this shape:

* **Seven records.** The blueprint's content rule is 4–7 steps per module. The
  ten tutorials remain the reference documentation; the checklist is the five
  first real records plus one administrator prerequisite and one closing review.
* **Step 1 is a validated settings step, not a page visit.** It mirrors the
  ERPNext Stock pattern (Stock Settings first). The widget routes to
  `Geo Settings` and hooks its `after_save`; the server check in
  `Onboarding Step.throw_if_unfinished()` refuses a wrong value, so the user
  stays on the form with the reason instead of ticking a step they did not do.
* **The prerequisite is optional.** `Geo Settings` is writable only by
  `SIRAJ Administrator` and `System Manager`. Because v16 progress is site-wide,
  a required administrator step would make the checklist unfinishable for every
  Researcher and Reviewer. Optional keeps the gate honest and still advertises
  the setup work; the Place tour explains that coordinates can be entered
  exactly even before boundary data is imported.
* **No click-through gates.** `View Report` (and `Go to Page`) complete on open,
  so both are optional. Ticks that matter come from records or validated saves.
* **No `Complete Onboarding` hub.** There is one module and one onboarding;
  the action exists for multi-module hubs, not here.

### The floating panel

`SirajOnboarding` is the presentation layer, not a second tracker. It is
configured once in `public/js/siraj-onboarding-config.js`:

```js
window.SIRAJ_ONBOARDING_CONFIG = {
  onboarding: "SIRAJ Research Setup",   // Module Onboarding record
  workspace: "siraj-research",          // route the card appears on
  heading: "Getting started",
  intro: "…",
  storage_key: "siraj-onboarding",      // per-user localStorage prefix
};
SirajOnboarding.start(window.SIRAJ_ONBOARDING_CONFIG);
```

On the configured workspace it renders bottom-right from `get_onboarding`:
title, intro, progress meter (`n of m required steps`), and one row per step
with its description, completion state, `Optional` label and, when the caller
can finish it, a **Start Step** action on the next recommended row. Controls:
collapse, close, **Skip all**, and **Hide for a day** (24 h). The next
recommended step is the first unfinished step with `can_action`; optional steps
after it stay listed but do not hold the count. Starting a step reuses the
record's own `action`/`route`/`route_options`/`show_form_tour`; the guided overlay
(`SirajOnboardingTour`) only highlights fields and calls the same native save.

Everything the panel writes is native: `frappe.desk.desktop.update_onboarding_step`
for a tick, `siraj_research.api.onboarding.skip_all` for **Skip all**. Progress
is site-wide in v16, which is why **Skip all** asks for confirmation and says so;
it never touches Source/Place/Person records. **Hide for a day** and collapse
are per-user browser state in `localStorage` (`<storage_key>:…:<user>`), not a
server setting. Completion hides the card and shows a one-time toast; the
Module Onboarding record remains the source of truth.

The component is reusable outside this app: pass another `onboarding` name,
workspace and copy, or call `SirajOnboarding.start` from any Desk page. The
`Module Onboarding` record must still exist, and the panel only offers steps the
caller is allowed to update. For a field tour, the step needs
`show_form_tour: 1` + `form_tour`; the overlay reads the standard `Form Tour`
record and never invents steps client-side.

### Role matrix

`allow_roles` = System Manager + SIRAJ Administrator + SIRAJ Reviewer + SIRAJ
Researcher. **SIRAJ Viewer is deliberately absent.**

| Role | Required data steps | Optional Geo Settings step | Form tours |
|---|---|---|---|
| SIRAJ Viewer | cannot create records | read-only | yes (coaching only) |
| SIRAJ Researcher | create Source/Place/Person/Institution/Event | read-only, so step is optional | yes |
| SIRAJ Reviewer | create the same records | read-only, so step is optional | yes |
| SIRAJ Administrator | create the same records | write, so can complete it | yes |
| System Manager | implicit access to every onboarding | write | yes |

Frappe lets `System Manager` see every onboarding whatever `allow_roles` says.
Always test with the lowest role (`SIRAJ Researcher`), because System Manager
hides permission mistakes. Viewers still get the guided tours from the form
menu; they cannot be given a checklist whose required steps they can never
finish.

---

## 4. Form Tours (Layer 2)

| Tour | Reference DocType | Steps | Focus |
|---|---|---|---|
| Source essentials | Source | 4 | title, type, date-as-stated, reliability |
| Place essentials | Place | 6 | Arabic name, type, exact lat/lon, real-0,0 check, source |
| Person essentials | Person | 6 | names, date-as-stated, precision, marital gate, source |
| Institution essentials | Institution | 5 | Arabic name, type, founding date, precision, seat |
| Event essentials | Siraj Event | 5 | Arabic title, type, start-as-stated, precision, place |

Each tour is `is_standard = 1`, `module = Siraj Research`, and
`save_on_complete = 1`, so its last step ends in a save. Steps target real
fieldnames; `FormTour.before_save()` derives `label` and `fieldtype` from the
DocType metadata, and `tests/test_onboarding.py` asserts the shipped values have
not drifted.

### How a tour launches

1. **From the checklist.** A `Create Entry` step with `show_full_form = 1` and
   `show_form_tour = 1` opens a new document, then runs
   `frm.tour.init({ tour_name: step.form_tour })`. Saving completes the step and
   returns to the workspace.
2. **From the form menu.** `public/js/form_tours.js` adds
   **Menu → Take a guided tour** on the five DocTypes. This is the
   always-available way back after the site-wide checklist retires. It never
   auto-starts a tour.

Do **not** add `frm.tour.start()` to every `onload`. That is the most common
Form Tour mistake: it nags every user on every document. A menu item is opt-in
and repeatable, which is the whole point of the coaching layer.

No tour step asks the user to open a dialog. Driver's overlay sits above
modals, so a step that opens an attach/upload dialog can cover the very dialog
it asks for (the known nested-dialog rough edge). The Source tour therefore
ends on the reliability rating and leaves the scan attachment to the form.

### Per-user state: there is none for form tours

v16 form tours (`ui_tour = 0`) are **stateless**. They do not write completion,
and `track_steps` is only shown for UI tours. `User.onboarding_status` is the
store for **UI tours** and SPA onboarding; `reset_tour` clears those entries.
This app ships no UI tours and never writes that field.

Every launch therefore starts at step 1 — there is no “resume” for a form tour,
and nothing to reset. If per-user training records are ever required, model them
explicitly rather than inferring them from a tour run; if you do write
`User.onboarding_status`, merge under a reserved key server-side and clear the
user's boot cache — never replace the whole JSON from the browser. Form Tour's
**Show Tour** button opens a preview on demand and writes no state either.

---

## 5. Deprecating a step without losing data

Eight earlier step records remain shipped but are **not in the checklist**:
`Open the SIRAJ workspace`, `Configure SIRAJ Settings`, `Configure Geo Settings`,
`Import a geographic dataset`, `Add a military unit`, `Add a relationship`,
`Set up imports and supporting data`, `Try the map search`.

They are retained on purpose. Frappe's standard-doc import is upsert-only:
removing a JSON file does **not** delete the row on an existing site, and
renaming a step orphans progress silently because the name is the ID. The safe
sequence is:

1. add the replacement step;
2. remove the old step from `Module Onboarding.steps`;
3. keep the old record until a release explicitly deletes it with a patch.

The old tutorials stay in `siraj_research/docs/onboarding/` and the Dock
Sidebar still exposes every DocType, so nothing becomes undiscoverable.

One operational consequence of the same importer: when a standard record's
file changes, `bench migrate` deletes and re-inserts the row. Editing a shipped
step therefore clears that step's site-wide `is_complete`/`is_skipped`. v16
re-derives it from the data on the next workspace load, so this is self-healing
for `Create Entry`/validated `Update Settings` steps. Form Tour records are
stateless for users, so a re-import only changes the tour definition; there is no
per-user tour progress to lose.

---

## 6. Where v16.65 differs from the blueprint

These are verified against `frappe/frappe@version-16`, not assumed:

| Blueprint advice | v16.65 reality | What this app does |
|---|---|---|
| `Module Onboarding` needs `documentation_url`, `subtitle`, `success_message` | v16 removed all three; the DocType carries `title`, `module`, `is_complete`, `steps`, `allow_roles` | Docs links live in step descriptions. Do not add removed keys. |
| `Watch Video` action with `video_url` | Action list is Create Entry, Update Settings, Show Form Tour, View Report, Go to Page, View Docs, Complete Onboarding. `intro_video_url` still exists. | No video step; no video assets to ship. |
| Form Tour step field `next_condition` | Field is `next_step_condition` (Code) + `has_next_condition` (Check) | Omitted; these tours do not force input before advancing. |
| Deleting a step folder + migrate removes the record | `frappe.model.sync` imports/updates only; it does not delete missing standard docs | Unmap and retain (§5). |
| Optional steps are v16-only; v15 progress is site-wide | v16 module-onboarding progress is still site-wide (`Step.is_complete`); what changed is derivation and the workspace block | Checklist describes site setup; per-user coaching is Form Tours. |
| Floating “Getting Started” panel | v16 renders an Onboarding **workspace block** inline, one open step, with Skip / Import affordances; the card in the supplied mockups is not built in | The workspace block is removed; `SirajOnboarding` renders the mockup's bottom-right card and field tooltip from the same native records. |
| `useOnboarding` for SPAs | Not applicable | Desk-only app. |

The supplied v15-era mockups describe the intended presentation, not a native
v16 surface: v16 shows the checklist inline and its Form Tour runner uses
driver.js. This app implements the card and the dimmed field tooltip itself
(`SirajOnboarding`, no driver.js) while leaving ticks, saving and tour records
native. The trade-off is maintenance of ~600 lines of JS/CSS; the gain is one
non-blocking, configurable card on any workspace instead of a full-width block.

---

## 7. Changing the configuration

To add a first-record step:

1. Create `siraj_research/siraj_research/onboarding_step/<slug>/<slug>.json` with
   a stable `name`/`title`, `action: Create Entry`, `reference_document`, and —
   for a complex form — `show_full_form: 1`, `show_form_tour: 1`,
   `form_tour: "<tour name>"`.
2. Add the step to `Module Onboarding.steps` with `is_optional` (0 only if every
   role in `allow_roles` can create that DocType).
3. If it has a tour, ship the `form_tour/<slug>/<slug>.json` record and add the
   DocType to the `FORM_TOURS` map in `public/js/form_tours.js` and the
   `doctype_js` loop in `hooks.py`.
4. Add Arabic rows to `siraj_research/translations/ar.csv` for every new source
   string (step title/description, tour title/step title/description, menu
   label). `tests/test_translations.py` fails without them.
5. Run `bench migrate` and reload Desk. `siraj_research/setup/install.py` does
   not need a patch for new records.

To retire a step, see §5. Never rename a shipped step or tour: names are IDs
(step names also key site-wide progress; tour names are link targets).

To point the panel at a different module, edit `siraj-onboarding-config.js` (or
call `SirajOnboarding.start` with an overridden config) and give it a distinct
`storage_key` if both should be dismissible independently. Add any new copy to
`ar.csv` — the panel's defaults use literal `t("…")` calls so the translation
audit sees them. Do not add a workspace `onboarding` block back while the panel
is enabled.

Admin reset of the checklist is the native **Reset** button on the Module
Onboarding form (`reset_progress`, site-wide, write permission required). It is
a support action, not a per-user restart.

---

## 8. Verification

Pure-Python contracts (no bench):

```bash
PYTHONPATH=. python -m pytest \
  tests/test_onboarding.py \
  tests/test_workspace.py \
  tests/test_v16_workspace_contract.py \
  tests/test_translations.py -q
```

Node contracts for the menu and the panel:

```bash
node --test tests/test_form_tours.js tests/test_onboarding_panel.js
```

What the tests pin:

* the checklist holds 4–7 mapped steps and references shipped records;
* required steps are `Create Entry` / validated `Update Settings`, never
  click-through actions;
* every allowed role can perform every required step;
* every `Create Entry` step ships a tour whose `reference_doctype` matches, whose
  fieldnames exist, and whose labels/fieldtypes agree with the DocType;
* the JS menu mapping equals the shipped tours, binds once, and never starts a
  tour on load;
* every visible string has an Arabic row;
* v16-removed Module Onboarding fields are not reintroduced.

### Manual checklist on a bench

Run this as the **lowest intended role**, not Administrator. `enable_onboarding`
must be on in System Settings or the panel's data source renders nothing for
anyone.

| Check | How | Expected |
|---|---|---|
| Fresh install | `bench migrate`, log in as `SIRAJ Researcher`, open `/desk/siraj-research` | floating *Getting started* card bottom-right with 7 steps, 0 of 5 required done; no native onboarding block above the widgets |
| Existing site | same, on a site that already has a Source/Place/Person | those steps arrive ticked (derived from records), not from old progress |
| Viewer | log in as `SIRAJ Viewer` | no floating card (not in `allow_roles`); **Menu → Take a guided tour** still opens each tour |
| Step 1 validation | open *Set up your geography and settings*, clear the active dataset, save | server error names the field; the step does not tick |
| Step 1 success | pick a dataset, save | returns to the workspace, step ticks, required count unchanged |
| Tour from a step | *Create your first Source* | full new-source form opens, tour starts at step 1, last step saves, step ticks |
| Skip one | press **Skip** on either optional step in the native Module Onboarding form | optional step marked skipped, required count unaffected |
| Skip all | **Skip all** → confirm in the floating card | card hides (site-wide complete), records untouched; reload stays hidden |
| Hide for a day | **Hide for a day** | card becomes a pill; after 24 h (or clearing localStorage) it returns |
| Guided step | **Start Step** on a required row | page dims, field tooltip shows `Step n of m`, Back/Next work, Done returns to the checklist and the tick follows the record |
| Tour ✕ / Esc | close the overlay mid-tour | returns to the checklist; no save, no tick |
| Tour replay | on any of the five forms: **Menu → Take a guided tour** | tour starts at step 1; no “resume”, because form tours store no state |
| Reset | as Administrator: **Reset** on *SIRAJ Research Setup* | ticks cleared site-wide; Source/Place/Person records untouched |
| Re-import | edit a shipped step JSON, `bench migrate`, reload | that step's tick clears, then re-derives on the next workspace load |

The last two checks are the operational traps: reset affects progress only, and
a standard-record re-import deletes/re-inserts the step row (see §5).
