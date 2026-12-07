# v2.9.6 — Links that point at nothing

`__version__ = "2.9.6"` · build `2026-12-03.v2.9.6` · 2026-12-03

## What the console said

```
Governorate: IL-D did not match any results.
Village / locality: V-M-IL-D-RAMAT-NEGEV-REGIONAL-COUNCIL-4013 did not match any results.
Municipality: M-IL-D-RAMAT-NEGEV-REGIONAL-COUNCIL did not match any results.
POST …/api/method/siraj_research.api.geo_extent.admin_extent → 500 (INTERNAL SERVER ERROR)
```

The first three are **not** a SIRAJ message. They are Frappe saying the honest
thing about a Link: the value on the form is not the name of any document in
this site. The value came from a dataset — `IL-D`, `M-IL-D-…`, `V-…-4013` are
OpenStreetMap-style codes — that was imported at some point and is no longer
here. Two of the three fields are not even DocTypes this app stores as documents
for a foreign unit, by design: since v2.7.0 a unit outside the configured
countries is *detected*, not registered, so a Link to it cannot exist.

The fourth line is SIRAJ's fault. `admin_extent` was asked about a unit that is
not there and answered with an unhandled failure instead of an answer.

## What changed

**`dangling-links`** — a read-only report by default:

```
bench --site site1.local siraj-research dangling-links
bench --site site1.local siraj-research dangling-links --apply     # re-point what is provable
bench --site site1.local siraj-research dangling-links --clear     # also unset what is not
```

It reads the app's own DocType files, so it covers every Link into Country,
Governorate, District, Municipality, Village and Community — 45 fields across 15
DocTypes — and reports, per field: the number of rows, the number of distinct
values, a five-row sample, and how many of those values are the `pcode` or `code`
of a document that *does* exist. Those are re-pointed at that document's name by
`--apply`. A value that answers to nothing is unset only under `--clear`, and
never guessed: `IL-D` on a site whose governorates are stored under other codes
is a question for a person.

**`admin_extent` answers instead of failing.**

| situation | before | now |
| --- | --- | --- |
| the unit has no document | 500 (or a blank failure) | `{found: false, reason: "document_not_found"}` |
| the DocType cannot be a selection | passed to the resolver | `{found: false, reason: "unsupported_doctype"}` |
| anything raises while looking it up | bare 500, `err.message` undefined | `{found: false, reason: "server_error", error: {type, message}}` + traceback in the Error Log |
| the caller sends `{doctype, name}` as one object | bound to `pcode`, lookup failed | accepted |
| `Municipality` / `Village` / `Community` | not a known selection DocType | known |

The map's console now prints which of those came back, so the next occurrence
names itself.

## Deploying

Follow `docs/deploy-runbook-v2.4.md` (tag `v2.9.6`). Nothing in this release
touches the schema or the catalogue; `bench migrate` is not required, but it is
harmless. After a `bench build` and `bench restart`, the console line must read

```
[SIRAJ] build 2026-12-03.v2.9.6
```

Then, on the site that showed the messages:

```
bench --site site1.local siraj-research dangling-links
```

and read it before deciding between `--apply` and `--clear`. If the count is 0,
the messages came from a record whose Link was cleared since — open the record
again; it will be silent.

## Gates

1 074 passed / 414 subtests (was 1 065 / 414) · JS 66 across 21 files · ruff
clean. New: `tests/test_links.py` (5), `tests/test_geo_extent.py` (+4).
