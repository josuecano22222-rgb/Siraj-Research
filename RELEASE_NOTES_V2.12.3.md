# SIRAJ Research 2.12.3 — map overlay i18n and safe error text

Released 2026-12-15. Build stamp: `2026-12-15.v2.12.3`. Current: v2.12.3.

Second pass of the widget/page JS deep-read sweep (ledger item 4).

## Map overlay translations (A-29)

- `siraj-map-advanced.js` shipped English-only UI on an otherwise
  translated Desk: stats chips (Records / Selected / Visible / Links and
  the type labels), the multi-select bar, the command palette chrome
  (placeholder, footer, empty state) and its global command list. The
  Explorer palette commands and the donut/bar chart type labels had the
  same gap. Everything now goes through `__()` with 16 new `ar.csv` rows.
- A translator shim keeps the pure node tests running outside the Desk.

## Safe error text (A-28)

- Geo Settings' "Online setup failed" / "Could not stop bootstrap"
  dialogs and the Explorer geography catch stringified raw rejection
  objects (`[object Object]` — the A-25 class). They now surface real
  message text only; Frappe's request layer still shows server details.

## Verify after deploy

```bash
bench --site site1.local clear-cache
# hard-refresh the Explorer in an Arabic Desk: stats chips, palette
# (Ctrl-K) and chart legends must be Arabic; Geo Settings failures must
# never show [object Object].
```
