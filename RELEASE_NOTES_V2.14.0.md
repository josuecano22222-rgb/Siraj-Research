# SIRAJ Research v2.14.0

**Tag:** `v2.14.0` · **Date:** 2026-12-25 · **Predecessor:** [`v2.13.0`](RELEASE_NOTES_V2.13.0.md)

v2.14.0 makes setup visible while people work. The native Module Onboarding
checklist is now a compact floating card in the workspace, and each step can
open a dimmed, field-by-field tour beside the control it explains. Progress is
still stored by Frappe: the panel reads the same standard records and writes
through the same endpoints, so there is no second tracker to reconcile.

## Before you update

If you are on **v2.12.7 or earlier**, read
[`RELEASE_NOTES_V2.13.0.md`](RELEASE_NOTES_V2.13.0.md) first. The v2.13.0
changes were merged into `main` but never tagged; this release includes all of
them, including the backup, Data Group, legacy-pair-row and PostgreSQL checks.

If your site uses a **Custom Workspace** copied from the standard SIRAJ
Research workspace, remove its `onboarding` content block after updating.
The standard workspace no longer has one, and an old copy would show a second
checklist beside the floating card.

## What changed

### The checklist is a floating card

- The card appears bottom-right of the SIRAJ Research workspace, on top of the
  page instead of occupying a full-width block. It shows a title, a short
  introduction, a progress meter, the required-step count and every step with
  its description and `Optional` label.
- The next unfinished step gets a distinct background and a **Start Step**
  button. Starting a step uses the step's own action: open the full form, open
  the settings form, open a report, or follow a page link.
- **Collapse**, **Close**, **Skip all** and **Hide for a day** work as expected.
  Collapse and hide are per-user browser state; **Skip all** updates the
  site-wide native progress after a confirmation that says so.
- The card updates when you return to the workspace. When every required step
  is done it retires itself and shows a one-time completion notice.

### Guided steps explain the field beside it

- A guided step dims the page, highlights the relevant field and opens a
  tooltip next to it with the step title, concise instructions, dots and
  `Step n of m`.
- **Back** and **Next** move through the tour; **Escape** or the close button
  dismisses it and returns to the checklist. On the last step, **Save & finish**
  saves the form first, then returns and ticks the checklist row.
- Tours are the standard `Form Tour` records. The same five tours remain
  available from **Menu → Take a guided tour** on Source, Place, Person,
  Institution and Siraj Event.

### Reusable by another module

`SirajOnboarding.start(options)` accepts another module onboarding and workspace:

```js
SirajOnboarding.start({
  onboarding: "Stock Setup",
  workspace: "stock",
  heading: "Let's set up Stock",
  intro: "Five short steps.",
  storage_key: "stock-onboarding",
});
```

Task names, descriptions, completion rules and tour steps come from
`Module Onboarding`, `Onboarding Step` and `Form Tour` records. Only the app's
own copy lives in `public/js/siraj-onboarding-config.js`.

### The checklist it presents

- **Set up your geography and settings** — optional; validates
  `Geo Settings.active_boundary_dataset` on save.
- **Create your first Source**, **Add a Place**, **Register a Person**,
  **Add an organization**, **Add an event** — five required first records,
  each opening its full form and guided tour.
- **Review data quality** — optional closing review.

`SIRAJ Viewer` leaves `allow_roles`: it is read-only, so every required step
was unreachable. Viewers keep the form tours. Researchers and Reviewers still
see the administrator geography step, marked read-only rather than hidden.

Eight earlier step records stay shipped but unmapped; none is renamed. The
deprecation path is unmapping, not deletion.

### Under the hood

- New `api/onboarding.py`: `get_onboarding` wraps native `get_step_details`
  with the caller's `can_action`; `skip_all` skips through Frappe's own
  `update_onboarding_step`. Both are in the endpoint registry, HTTP-method
  policy and bench isolation suite.
- The native `onboarding` workspace block is removed. Keeping both surfaces
  would render two checklists.
- `tests/test_onboarding.py`, `tests/test_onboarding_panel.js` and the updated
  workspace/whitelist contracts pin the behaviour. The Arabic catalogue gains
  91 rows for the panel and tour copy.

## Upgrade

```bash
bench --site <site> backup --with-files
git -C apps/siraj_research fetch --tags
git -C apps/siraj_research checkout v2.14.0
bench --site <site> migrate
bench build --app siraj_research
bench --site <site> clear-cache
bench restart
```

No new patches, schema changes or data migrations in this release. `migrate`
imports the new and updated standard records: the Module Onboarding, its seven
step maps, the five Form Tours and the geography step. **`bench build` is
required** because the JS bundle and CSS changed; hard-refresh the browser
afterwards.

## Verification

- Source stamps read `2026-12-25.v2.14.0` across `__init__.py`,
  `record_icons.py`, `siraj-record-meta.js`, `siraj-map.js` and
  `siraj_explorer.js`; `package.json` reads `2.14.0`.
- Pure-Python gates: `pytest tests/` — 1519 passed, 1468 subtests passed.
- Node gates: `npm run test:js` — 89 passed, including six jsdom tests for the
  panel.
- `ruff check .` — clean. Translation audit — 2557 rows, no coverage gaps, no
  CSV findings.
- Manual bench checklist (lowest intended role, not Administrator):
  [docs/onboarding-setup.md §8](docs/onboarding-setup.md). It covers fresh
  install, Viewer, hide-for-a-day, skip-all, guided-step completion and tour
  dismissal.

## Full changelog

See [`CHANGELOG.md`](CHANGELOG.md) for the complete history. The onboarding
design and its v16 deviations are in
[`docs/onboarding-setup.md`](docs/onboarding-setup.md); decisions are recorded
in [`siraj_research/docs/decisions.md`](siraj_research/docs/decisions.md).
