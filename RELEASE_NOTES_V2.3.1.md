# SIRAJ Research v2.3.1 — the country field stops emptying the form

**Tag:** `v2.3.1` · **Date:** 2026-12-03 · **Build stamp:** `2026-12-03.v2.3.1`
**Base:** v2.3.0 · **Type:** patch (no schema change, no data migration)

---

## The report

> In some DocTypes, selecting or filling in the *Country* field causes all
> subsequent fields — down to the very last one — to disappear.

It was real, it was ours, and it was not one bug. This release fixes the
cause, not the symptom.

## Why it happened

**1. The app invented an ISO code from the spelling of the country name.**
Frappe stores a country as a label ("United States", "Germany", "Switzerland").
To get a code both the server and the browser truncated the label to two
letters whenever they did not recognise it:

| Country | Code used | What that code actually is |
| --- | --- | --- |
| United States | `UN` | nothing |
| Germany | `GE` | Georgia |
| Switzerland | `SW` | nothing |
| Spain | `SP` | nothing |
| China | `CH` | Switzerland |
| Poland | `PO` | nothing |

Six countries were configured with a real hierarchy (IL, PS, EG, IQ, LB, NL).
For the other ~240, the invented code matched nothing — correctly, because
SIRAJ never fabricates a hierarchy.

**2. "No declared hierarchy" was rendered as "hide every level."** The form
module asked the config which levels a country has, got `{country}` back, and
hid `governorate`, `district`, `municipality`, `village` and `community` —
five fields, in a row, immediately under Country, on every DocType that
carries the location block.

**3. Frappe then took the rest.** Hiding a field runs
`frm.refresh_field()` → `layout.refresh_sections()`, which marks any section
with no visible control `.empty-section` (display: none), and `Tab.refresh()`,
which hides a tab whose sections are all empty. So the five hidden fields took
their *sections* — including fields nobody had hidden — and then their *tab*.
On layouts where the administrative block ends the tab, the visible form
simply stopped at Country.

**4. It stuck.** The `hidden` flag lives on the shared DocType field metadata,
so it survived refreshes; `restoreDefaultLabels()` was an empty stub, so a
country's terminology stuck after the country changed; and the module rewrote
every property on every refresh, re-running the layout pass each time.

**5. Palestine was Israel.** Every Palestine label mapped to `IL`, so a
Palestinian record got the Israeli six-level chain and Israeli labels — and the
`PS` configuration added in v2.3.0 was unreachable by name.

## What changed

`public/js/siraj-country-visibility.js` now obeys five invariants:

1. Hide a field **only** when the selected country is *configured* and its
   chain does not contain that level.
2. An unknown or unconfigured country hides **nothing**.
3. A field that already holds a value is **never** hidden.
4. Layout breaks, `country`, `place_name`, `location` and the coordinate fields
   are never hidden — so the location section can never empty, and the
   section/tab collapse above becomes structurally impossible.
5. Nothing is written when nothing changes (idempotent → no layout-refresh
   storm, no flicker).

Plus:

* **A real country identity index.** `country_admin_config.country_index()`
  builds `name / alias / ISO2 / ISO3 → alpha-2` from the bundled 249-country
  ISO 3166-1 dataset (English + Arabic labels), an alias table (`USA`, `UK`,
  `Holland`, `State of Palestine`, `Türkiye`, `Burma`, `Kosovo`…), and the
  site's own `Country` table, which wins. It ships in
  `frappe.boot.siraj_record_meta.country_admin_config.index`, so the browser
  and the resolver use one table.
* **Nothing is guessed.** `normalize_country_code()` /
  `normalizeCountryCode()` return `""` for anything they cannot identify, and
  the form reads `""` as "hide nothing".
* **Palestine → `PS`** on both sides, with its own four-level chain
  (country → governorate → municipality → village).
* **Labels are restored** when the country is cleared or changes to one without
  that level.
* **`getApplicableFields` keeps `place_name`** (the server always did), so the
  nearest-place label is no longer dropped in the browser.
* **The map note tells the truth.** Without an active boundary dataset the
  server still fills the country (bundled 1:110m) *and* the top administrative
  level (configured bounding boxes). The form no longer says "only the country
  could be resolved" when the governorate did resolve.

Full analysis, extension guide and limits:
[`docs/country-field-visibility.md`](docs/country-field-visibility.md).

## Test results

| Suite | Result |
| --- | --- |
| `pytest tests/` | **768 passed**, 414 subtests |
| `node tests/test_country_visibility.js` | **66 / 66** |
| `node tests/test_country_index.js` | **47 / 47** (new) |
| all Node suites | 28 of 33 pass — same 5 pre-existing failures as v2.3.0 (`test_coordinate_map.js`, `test_explorer_ui.js`, `test_explorer_browser.js`, `test_offline_viewer_browser.js`, `test_list_navigation.js`) |
| `ruff check` | clean on every touched file |

New coverage that fails on v2.3.0 and passes here: unknown country hides
nothing; unconfigured real country (US, DE, JO) hides nothing; a field with a
value stays visible; Section Breaks are never hidden; a second pass issues zero
writes; labels restore on clear; `Palestinian Territory, Occupied` → `PS`;
`United States` → `US`; `Niger` ≠ `Nigeria`; every one of the 249 reference
countries round-trips to itself from its English label, its Arabic label, its
ISO3 code and its ISO2 code.

## Deploy

```bash
cd ~/frappe-bench
git -C apps/siraj_research fetch --depth 1 --force upstream tag v2.3.1
git -C apps/siraj_research checkout -f v2.3.1
bench build --app siraj_research
bench restart
bench --site site1.local clear-cache
```

No patch, no doctype change, no reload-doc needed: only Python and JS assets
change. The bundle is rebuilt by `bench build`, and the browser shows a
"new version installed" banner until it is hard-refreshed.

## Verify

```bash
bench --site site1.local execute siraj_research.country_admin_config.normalize_country_code \
  --kwargs '{"value": "Palestinian Territory, Occupied"}'   # → PS
bench --site site1.local execute siraj_research.country_admin_config.normalize_country_code \
  --kwargs '{"value": "United States"}'                     # → US   (was UN)
bench --site site1.local execute siraj_research.country_admin_config.normalize_country_code \
  --kwargs '{"value": "Atlantis"}'                          # → ""   (never guessed)
```

In the Desk, open a **Person**:

1. Country → `Jordan` (or Germany / United States / France). Every field stays
   on the form. Console: `SirajCountryVisibility.refreshVisibility(cur_frm)`
   → `{code: "JO", configured: false, hidden: []}`.
2. Country → `Netherlands`. Only `district`, `village`, `community` hide;
   governorate is labelled "Province"; nothing else moves.
3. Country → `Palestine` / `Palestinian Territory, Occupied`. Code `PS`; all
   four Palestinian levels visible.
4. Clear the country. Every field returns and the labels revert.

The console should print `[SIRAJ] build 2026-12-03.v2.3.1`; if it prints an
older stamp the browser is on a cached bundle (hard-refresh).
