# Legacy-name HTTP 500: finding and decision (v2.13.0)

## Reproduction (verified)

Site `pairs-m118.test` (disposable, MariaDB 11.8, v2.13.0), requested through
Frappe's WSGI app as Guest:

| Request | Status | Body |
|---|---|---|
| `GET /api/resource/Person Event/PROBE` | 500 | `{"exc_type":"ImportError"}` |
| `GET /api/resource/Siraj Event Person/PROBE` | 500 | `{"exc_type":"ImportError"}` |
| `GET /api/resource/Totally Unknown Thing/PROBE` (never existed) | 500 | `{"exc_type":"ImportError"}` |
| `GET /api/resource/Person/NOPE` | 403 | PermissionError (Guest) |

The site has no `DocType` row and no table for either legacy name, so the
failure is not a stale database record.

## Root cause (verified in source)

Frappe `frappe/model/document.py` `import_controller` (L115–L141) looks up the
`DocType` row. If none exists it defaults the module to `Core` and calls
`load_doctype_module`, which raises `ImportError` (`frappe/modules/utils.py`
L306–L318). Nothing checks for the DocType's existence before the import, so
any unknown DocType name returns 500 through `/api/resource`.

This is Frappe core behaviour. It is not specific to the removed legacy names,
and no Siraj code path is involved.

## Decision (user, 2026-12-21)

The user chose "keep the 500 status, fix the underlying exception."

## Status

**Not resolved.** The underlying exception is raised inside Frappe. Making the
request succeed with a 500 status and no exception would require either a patch
to Frappe (not permitted: no bypassing framework mechanisms) or an app-level
route override (which would change the status code, contrary to the decision).
Options for the user are listed in the release report.
