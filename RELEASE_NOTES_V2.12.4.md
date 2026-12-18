# SIRAJ Research 2.12.4 — one fixed default Data Group, everywhere

Released 2026-12-15. Build stamp: `2026-12-15.v2.12.4`. Current: v2.12.4.

Requester-directed change: the Data Group must not be user-selectable; a
single, fixed default applies to all users, and it appears at the top of
every list instead of the bottom.

## One default, managed in one place (A-30)

- The Data Group doctype gains an **`is_default`** flag. Its controller
  keeps exactly one group flagged (flagging moves the flag off the others)
  and the first group saved flags itself, so a fresh site needs no setup.
  A post-model-sync patch flags the oldest group on `bench migrate`.
- `get_default_data_group()` (server-internal, shipped to the browser via
  `frappe.boot.siraj_default_data_group`) resolves: flagged group →
  oldest group → none.
- The insert stamp now fills a blank `data_group` with that default for
  every role (members without a User Permission no longer fail with
  "A Data Group membership is required" when a default exists). HD-4's
  same-group validation is untouched.

## Never selectable, never blank

- Forms: `data_group` is **always read-only** — the Official-on-new-record
  picker exception is gone; brand-new records pre-fill the default from
  boot so the required field is never empty.
- The Explorer relationship dialog keeps its read-only field and now
  resolves: From record's group (HD-4) → the fixed default. The empty
  required box from the screenshot can no longer appear while a default
  exists.

## The default sorts first

- `Data Group.sort_field` changed from `modified desc` (which pushed the
  oldest — usually the default — to the bottom) to
  **`is_default desc, modified desc`**, which `search_link`, list views
  and every link dropdown order by. The flagged default is now the first
  entry wherever a Data Group list is expanded.

## Verify after deploy

```bash
bench --site site1.local migrate   # adds is_default + runs the patch
bench --site site1.local clear-cache
# hard-refresh: open any record form → Data Group is read-only and shows
# the default; expand a Data Group dropdown/filter → it is first; the
# relationship dialog shows a populated Data Group.
```

Pins: `tests/test_default_data_group.py` (8 assertions) and the updated
`tests/test_data_group_scope.js`.
