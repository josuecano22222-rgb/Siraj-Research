# Decision: keep Data Group (the "groups" feature) for v2.13.0

Status: accepted for v2.13.0. Date: 2026-12-21.

## What "groups" means in this application

The custom **Data Group** DocType (`siraj_research/siraj_research/doctype/data_group/`) is the
isolation boundary between the two research sections. Every scoped record carries a
`data_group` value. The request asked whether this can be replaced by Frappe's own mechanisms
(Users, Roles, Role Profiles, User Permissions). This record answers that with evidence.

## What already uses native Frappe mechanisms

- **Membership** is a native **User Permission** (`allow = Data Group`, `for_value = <group>`).
  `siraj_research/setup/install.py` (around lines 297–310) creates it, and
  `siraj_research/permissions.py` `get_user_data_group()` reads it.
- **Authorization** is native Roles (`SIRAJ Viewer`, `SIRAJ Researcher`, `SIRAJ Reviewer`,
  `SIRAJ Official`).

So the feature is not a second authorization system. It is a data-level attribute with
native membership.

## Why the app rule cannot be dropped

Verified in the installed framework (Frappe v16.67.1, `/tmp/ref2/frappe1667/frappe/permissions.py`,
function `check_user_permission_on_link_fields`): the User Permission check iterates only
`meta.get_link_fields()`, the static `Link` fields. It does not check `Dynamic Link` fields.

`Relationship` endpoints (`subject`, `object`) are `Dynamic Link` fields. Without the app's
rule, a researcher in group GD could link a record to a record of group GC by pointing a Dynamic
Link at it, and native User Permissions would not reject it.

The app enforces this in `siraj_research/permissions.py` `validate_same_data_group_links`
(HD-4, all roles), and tests cover it in `siraj_research/tests/test_api_data_group_isolation.py`
(34 tests passing on MariaDB 11.8 and PostgreSQL 15 at commit `3d557cb`).

Removing Data Group would mean either giving up that cross-group guarantee for Dynamic Links or
reimplementing it under another name. Both would weaken security and change application
semantics, which the release brief forbids.

## Consequence

Data Group is retained. It is not a candidate for removal. The Groups question is closed for
v2.13.0. A future change could replace the per-record field with a different model only with a
separate decision and migration plan.

## Limits

- Not verified: whether a future Frappe release adds Dynamic Link support to User Permissions.
  The check was done on v16.67.1 only.
