# SIRAJ Research — Release v2.12.6

**Date:** 2026-12-15 · **Tag:** `v2.12.6`

## Highlights

- **Group-less-site heal (A-32).** On a site with no Data Group rows the
  A-30 chain had nothing to fall back to: the boot default stayed empty,
  the relationship dialog's required read-only Data Group could never
  fill, and HD-4 rejected blank link targets. The new post-sync patch
  `ensure_default_data_group` flags the oldest group (or creates the
  flagged `Default` on zero-row sites) and adopts every blank scoped
  `data_group` into it — HD-4 itself is untouched.
- **Coordinate-map test suite repaired and wired (audit open item 8).**
  The harness stubs element sizes (jsdom's 0×0 tripped the map-init
  gate), loads `siraj-basemap.js` (mount previously died silently before
  the input wiring), and exits deterministically instead of hanging.
  One stale zero-pair wording pin was updated to the confirm-flow
  contract. 40/40 assertions pass; the suite now runs in
  `npm run test:js` and the CI Node list (which gained the `npm install`
  step its jsdom dependency needs).

## Changed

- `siraj_research/patches/v2_3/ensure_default_data_group.py` (new) +
  `patches.txt` registration after `set_default_data_group`.
- `tests/test_coordinate_map.js`: size stubs, basemap load,
  `process.exit`, updated run header, zero-pair pin.
- `.github/workflows/ci.yml`: `npm install` step + coordinate-map suite
  in the pure-Node list; `package.json` `test:js` chain extended.
- Version matrix → 2.12.6 (stamps `2026-12-15.v2.12.6`).

## Validation

- Local gates: pytest (full suite), `npm run test:js` (now incl. 40
  coordinate-map assertions), ruff on changed files, `git diff --check`.
- CI: Ruff, Static Validation, Node Unit Tests, Pure-Python, dependency
  check, JSON+Syntax+Diff hygiene, Frappe v16 Bench gate — see the
  ledger CI row for run IDs.
- Live Bench (site1.local): patch executed, `GH` flagged as default,
  `PER-0027`/`PER-0028` adopted — verified by the requester.

## Deploy

```bash
cd ~/frappe-bench
bench --site site1.local migrate      # runs ensure_default_data_group (required)
bench build                           # stamp bump → new bundle
bench --site site1.local clear-cache  # evicts the cached bootinfo
bench restart
```
