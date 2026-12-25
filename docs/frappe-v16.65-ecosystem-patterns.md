# Comparative patterns from Frappe ecosystem apps (v16 desk review supplement)

**Purpose.** This supplement adds concrete patterns from ERPNext and HRMS to the Frappe v16.65.0 desk/workspace review, then maps the useful patterns to Siraj Research. It is an inspection of public source, not a runtime compatibility certification.

## Evidence and version boundary

Inspected the public `version-16` branch snapshots of `frappe/erpnext` and `frappe/hrms` as checked out during this review:

- ERPNext: commit `316a03a7b660b672b40f23c75c920128a924669e`.
- HRMS: commit `5853ecbd9564134305cd8ea47323f2c273f4840a`.
- Framework target discussed by the project: Frappe v16.65.0, `314dec450f578db4f4cd1987b152563648b32010`.

The ERPNext/HRMS hashes identify the exact inspected snapshots; they are **not asserted to be app release pins paired to the framework SHA**. Their `version-16` branch heads can move. Before adopting an integration or deploying a combination, pin compatible exact app commits and run them together on a target Bench. Findings below are based on repository source and JSON assets, not live site behavior.

## What ERPNext and HRMS show about Frappe's app model

### 1. Apps own multiple domain modules, each with its own navigation context

In the inspected ERPNext tree, 15 workspace records span areas such as Accounts, Buying, CRM, Manufacturing and Stock; HRMS has 9 across HR Setup, Leaves, Expenses, Payroll, Recruitment, Performance and related domains. Both keep workspace and sidebar assets under their modules and ship an app-level `Dock` at the app root.

The pattern is **one app identity, several task/domain shells**, not one giant workspace. Each shell has an explicit destination, icon and title. ERPNext's dock includes many module sidebars (with selected entries initially hidden); HRMS similarly has distinct dock destinations for its functional areas.

**Transfer to Siraj Research:** keep one app dock entry to the current research shell while the project remains one cohesive research module. If the app later grows into genuinely distinct operational domains (for example, Data Stewardship, Research Operations, and Analysis), separate module sidebars/workspaces and deliberate dock destinations may scale better than continually expanding the single 45-item navigation. Avoid adding dock buttons for categories that are only headings inside the same user's workflow.

### 2. Workspaces combine discovery, action, status and guidance

ERPNext's workspace data combines large, categorized card/link collections with onboarding, selected charts and number cards; the inspected set has 15 workspaces, 57 number-card blocks, 16 chart blocks and 9 onboarding blocks. HRMS uses fewer links in its inspected workspaces, but still assembles onboarding, charts, number cards and operational content; the inspected set has 9 workspaces, 27 number-card blocks, 9 chart blocks and 9 onboarding blocks. Both use card-break groupings and workspace content blocks to place these components on one page.

A repeated pattern is: onboarding at the top, a chart or key metric, then compact status cards, then categorized navigation/action destinations. ERPNext Accounting uses multiple card groups (financial statements, receivables/payables, registers, compliance, banking, setup, etc.). HRMS Expenses places onboarding, an expense chart and monthly total/approved/rejected claim cards together.

**Transfer to Siraj Research:** use a small, role-appropriate “what needs action?” region before the large domain catalogue. The current workspace already has the ingredients: onboarding, filtered quick lists, actionable cards and status charts. For example, a research operations view could group persons awaiting review, sources needing assessment, datasets processing/failed, and events lacking place links; the detailed registry catalogue remains a separate card group. Metrics should answer explicit operational questions and respect role/data-group permissions.

### 3. Role and module composition matter more than dashboard volume

Frappe separates app-level dock entries, module-level sidebars, workspace page content, and each underlying DocType/report's permissions. ERPNext's extensive financial/report navigation is paired with report permissions, regional setup, and domain-specific operations; HRMS divides sensitive personnel operations across functional modules. These structures illustrate that a workspace is a task map, not the security perimeter.

**Transfer:** keep the Siraj primary workspace broadly useful but verify every destination and aggregate against server permissions. If role-specific pages are introduced, use them to reduce noise (review queue for Reviewers, curation/import actions for Administrators), not to hide records that the user could still access by URL/API. Continue the repository's separate tests for SIRAJ roles and Data Group boundaries.

### 4. Onboarding is a first-class workflow element

Both apps attach `module_onboarding` to workspaces. Their content blocks surface it directly alongside navigation and metrics, treating initial setup and process guidance as part of the work surface. This is stronger than placing a generic help link in a corner.

**Transfer:** Siraj's checked-in configuration follows that pattern with a focused seven-record checklist (five required first-records, two optional) plus on-demand Form Tours; see [onboarding-setup.md](onboarding-setup.md). Preserve the distinction between mandatory minimum setup and specialist/advanced research workflows. Add measurable completion checks only when they validate the actual action; “step complete” should not be represented as proof of dataset correctness, access review, or migration safety.

### 5. Frappe's app-owned JSON is meant to be declarative, modular and importable

Both apps ship `Dock`, `Sidebar`, `Workspace`, `Number Card`, `Dashboard Chart` and onboarding records as app files in Frappe's import conventions. Each module can own its workspace navigation and widget assets while the app root owns the dock. This mirrors Frappe's metadata/import approach rather than requiring a bespoke dashboard controller for every page.

**Transfer:** the 2.11.0 Siraj packaging approach (workspace/sidebar per module, app-rooted dock, explicitly importable Number Cards/charts/Custom HTML Block) follows the same general convention. Keep stable names and unique labels; preserve Arabic coverage for all new visible strings. Treat app records as versioned source and site customizations as a separate overlay with its own upgrade/reset policy.

### 6. Example metrics are domain-scoped, not universally reusable

HRMS expense cards show totals by current month and approval status; ERPNext accounting cards and charts correspond to financial statements and transactions. Those names signal a useful design rule: a metric should be meaningful within the module's workflow and reporting period, not merely a global count. Some figures involve sensitive data and must be permission-aware.

**Transfer:** prefer Siraj indicators with clear population and time semantics: “datasets in flight” can distinguish queued/running/failed; “persons in review” should use the actual workflow state; “sources to assess” should explain the missing assessment. For geographic/relationship summaries, state whether counts represent records, unique entities, or validated relationships, and whether archived/inactive records are included. Align filters on cards, charts and destination lists so users can investigate the same population.

## Recommended Siraj desk architecture (derived from the comparison)

1. **Keep the current app-level dock intentionally simple.** One `Siraj Research` rail entry is sensible for the current module. Add another only for a separately permissioned and maintained app shell.
2. **Separate task-oriented surfaces only when user workflows diverge.** Candidate future surfaces: (a) shared research registry/discovery, (b) data import/stewardship, (c) review/quality operations. Start as sections/cards; split to role-specific workspaces only when the default page becomes noisy.
3. **Use an action-first operational band.** Quick Lists for small, filterable backlogs; Number Cards for compact totals; charts for distributions/trends. Keep the underlying DocType/report route one click away. Do not duplicate a list in several widgets with subtly different filters.
4. **Pair setup with context.** Keep the existing onboarding block and make each instruction link directly to its setup destination or explanation. Keep optional specialist capabilities out of the required completion gate.
5. **Keep domain navigation modular.** Retain card breaks by research domain, with descriptions that say what each record means. Promote only high-frequency tasks into the sidebar; use workspace cards for broader catalogues and less frequent reference pages.
6. **Keep visibility and authorization separate.** Test navigation visibility, data query permission, aggregate results, report access and API access independently for every SIRAJ role and Data Group boundary.
7. **Treat composition as source plus overlays.** App JSON owns the standard surface; site/user layer edits are intentional arrangements. Avoid site layout snapshots that freeze app content unless upgrade divergence is accepted and managed.
8. **Measure before adding.** For each proposed metric, record owner, query definition, filter window, permission context, expected performance, Arabic label, empty state and route to investigate. Remove widgets that do not lead to an action or decision.

## Cross-application integration guidance

Frappe apps coexist in one Bench and share framework services, but sharing a framework does not automatically make their data models or roles equivalent. ERPNext and HRMS are useful references for conventions; do not couple Siraj Research to either app unless a concrete user workflow requires it.

- **Optional integrations:** if ERPNext/HRMS are installed, integrate through stable DocType/API boundaries and explicit hooks/fixtures, with the app dependency declared only if the app cannot function without it. Do not assume those apps are installed on all Siraj sites.
- **Permission mapping:** map SIRAJ roles to narrowly scoped read/create/action permissions on the external records. Never grant a general role because its label sounds similar, and do not infer the Frappe role grants needed without checking each target DocType.
- **Navigation mounting:** if a future companion app needs its own dock entries mounted beneath the Siraj shell, use Frappe v16's supported `mount_on` convention after testing install/uninstall order and site/user hiding. Do not have Siraj mutate another app's standard sidebar/dock records.
- **Data provenance:** if research records reference ERPNext/HRMS objects, define lifecycle, deletion/rename behavior, retention, and import/export ownership. Prefer explicit link fields and controlled adapters over copying mutable fields into research records.
- **Deployment:** pin the full Bench matrix (Frappe, ERPNext, HRMS, Siraj, Python/Node/DB) and test install, migrate, assets, permissions, and uninstall/rollback paths together on disposable environments. A compatible-looking version-16 branch is not proof of compatibility with Frappe 16.65.0.

## Limitations

This is a targeted comparison of workspace, dock and desk structures in the inspected ERPNext and HRMS source snapshots. It is not an exhaustive review of their business logic, APIs, permissions, tests, or every Frappe ecosystem application. The source snapshots are identified by commit so the comparison can be reproduced; verify later revisions and exact supported app/framework combinations before relying on details. No database migration, external app installation, or runtime certification was performed.
