# SIRAJ Research 2.12.2 — live-console triage: relationship save, geo 304, cluster guard

Released 2026-12-15. Build stamp: `2026-12-15.v2.12.2`. Current: v2.12.2.

Three defects observed in a real Bench session on v2.12.1, each root-caused
and fixed with a pure regression pin (`tests/test_live_console_fixes.js`).

## Explorer relationship save fixed (A-25)

- Every "Add relationship" save failed with a 403
  `Linked records must belong to the same Data Group.` The dialog never set
  `data_group`, so the server (correctly, per HD-4) rejected the insert —
  the group is now a read-only field derived from the "From" record and is
  submitted with the document.
- The follow-up toast `Could not save: [object Object]` came from
  stringifying the jqXHR Frappe rejects with; all Explorer error toasts now
  use a safe error-text helper (the server real message was already shown
  by Frappe request layer).

## geo_package.current 304 fast-path (A-26)

- The endpoint rebuilt polygons/places **before** the etag comparison, so
  every poll paid the full pack cost (a cold worker hit the proxy timeout —
  504). It now answers 304 from `index_version` alone.

## Markercluster global-L guard (A-27)

- The vendored factory resolves the *global* `L` at call time; when
  another Leaflet build replaced `window.L` after the lease, the geography
  view threw `L.MarkerClusterGroup is not a constructor`. The loader now
  re-binds the factory to the leased build and re-pins `window.L` on every
  `ensure()`.

## Verify after deploy

```bash
bench --site site1.local clear-cache
# hard-refresh the Explorer; "Add relationship" must save, geography must
# render clusters without console errors, and geo polls must stay 304.
```
