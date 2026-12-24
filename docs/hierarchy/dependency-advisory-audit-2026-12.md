# Python dependency advisory audit (2026-12, candidate after d2f9a8d)

Status: PARTIAL. The declared offline set is clean. The Frappe v16.65.0 transitive set is
NOT audited in this pass (OPEN). Nothing was upgraded blindly.

## What the app declares

- `pyproject.toml` declares no runtime Python dependencies. The geospatial packages are
  optional and listed as comments. Frappe is managed by bench.
- `siraj_research/requirements-offline.txt`: `shapely>=2,<3`, `pyproj>=3.6,<4`,
  `pyogrio>=0.7,<1`. This is the file the CI `Dependencies` workflow audits.
- CI test installs: `pytest cryptography werkzeug requests redis pillow`.

## Results (audit venv, Python 3.11, `pip-audit 2.10.1`)

| Scope | Installed versions | Result |
|---|---|---|
| `requirements-offline.txt` (CI equivalent) | shapely 2.2.0, pyproj 3.7.2, pyogrio 0.13.0 | No known vulnerabilities (`evidence/pip-audit-requirements-offline-2026-12.txt`) |
| Audit venv incl. CI test packages | pillow 13.0.0, setuptools 66.1.1, cryptography 51.0.1, Werkzeug 3.1.9, requests 2.34.2, redis 8.2.1, pytest 9.2.0 | 8 findings in 2 packages (`evidence/pip-audit-audit-venv-2026-12.txt`) |

### Finding 1 — pillow 13.0.0, CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9)

- Issue: `ImageMath` integer divide/modulo does not guard against `INT32_MIN / -1`, which
  can crash the process when a crafted TIFF yields such a value.
- Affected range: the advisory lists no fixed version in the database at audit time.
- Use in the app: pillow is imported by `tile_cache.py` and `local_map.py` (tile and map
  image handling). The app does not call `ImageMath` (grep of `siraj_research` and `tests`).
  The vulnerable operation is therefore not reachable from the app as written.
- Severity: as listed by the advisory. Not assessed further.
- Decision: no upgrade is available, so none is made. Track the advisory; re-audit when a
  fixed release exists; keep `ImageMath` out of the code.

### Finding 2 — setuptools 66.1.1 (seven advisories, PYSEC-2025-49, PYSEC-2026-1918, PYSEC-2026-3447, GHSA-xmj3-9gf7-h52w)

- Fixed versions listed: 78.1.1, 70.0.0, 83.0.0, 84.1.0. Version 84.1.0 is the lowest
  version that covers all listed advisories.
- Use in the app: setuptools is build tooling in the audit venv. The app does not depend
  on it at runtime and does not pin it.
- Decision: upgrade the CI or developer build tooling to setuptools 84.1.0 or later.
  This is not an application change and was not applied here; it needs a CI run.

## Not audited (OPEN)

- The transitive dependency set of Frappe v16.65.0 (installed through bench). The bench
  environment has no pip, so a separate resolved set is needed before it can be audited.
- Node packages: `npm audit` on the lock file reported 0 vulnerabilities earlier in this
  PR. The two JavaScript advisories checked earlier are recorded in the release report.

## Compatibility decisions

- Pillow: no upgrade possible until upstream publishes a fix; decision recorded.
- setuptools: upgrade of CI tooling requires a CI run to confirm; not decided here.
