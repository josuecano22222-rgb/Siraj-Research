# Country field visibility

*Why selecting a country used to empty the form, and the rules that now
govern which administrative fields a form shows.*

Applies to every DocType that carries the location block: Person,
Institution, Place, Siraj Event, Military Unit, Operational Deployment,
Governorate, District, Municipality, Village, Community, Gazetteer Place —
and to any custom DocType that maps the same fieldnames.

---

## 1. Symptom

On *some* DocTypes, choosing (or typing) a value in **Country** made every
field below it disappear — the whole administrative block, and on some forms
everything down to the last field.

It was **sticky**: clearing the country brought the fields back but not the
collapsed sections/tabs, and the next reload of a record with that country
reproduced it immediately.

It was **country-dependent**: a Person whose country was Israel or the
Netherlands kept its fields; the same Person switched to Jordan, Syria, the
United States, Germany, France… lost them. That is why it looked like "some
DocTypes" rather than "every form".

## 2. Root cause

Four defects compounded. None of them is a Frappe bug; three are ours and one
is our use of Frappe's layout refresh.

### 2.1 An ISO code was invented from the spelling of the country name

Frappe's `Country` records are named with human labels ("Israel",
"Palestinian Territory, Occupied", "United States"), not codes. To map a name
to a code the client and the server both did this:

```js
// public/js/siraj-record-meta.js (before 2.3.1)
if (COUNTRY_NAME_TO_CODE[raw]) return COUNTRY_NAME_TO_CODE[raw];
for (const [name, iso] of Object.entries(COUNTRY_NAME_TO_CODE)) { … }
return raw.toUpperCase().slice(0, 2);      // ← the defect
```

`COUNTRY_NAME_TO_CODE` knew twelve spellings. Everything else fell through to
the two-letter truncation:

| Country on the record | Code used | Code meant |
| --- | --- | --- |
| United States | `UN` | *no such country* |
| Germany | `GE` | Georgia |
| Switzerland | `SW` | *no such country* |
| Spain | `SP` | *no such country* |
| China | `CH` | Switzerland |
| Poland | `PO` | *no such country* |
| Sudan | `SU` | *no such country* |

`getCountryConfig(code)` found no entry for those codes, so it returned the
"country-only" fallback — by design, because SIRAJ must never fabricate a
hierarchy. The fallback was correct. **What the form did with it was not.**

### 2.2 "No declared hierarchy" was treated as "hide every level"

```js
// siraj-country-visibility.js (before 2.3.1)
const isApplicable = configuredLevels.has(chainKey);
if (isApplicable) { … } else { frm.set_df_property(fieldname, 'hidden', 1); }
```

For a country with no configuration entry `configuredLevels` was
`{"country"}`, so `governorate`, `district`, `municipality`, `village` and
`community` were all hidden — five fields, in a row, directly underneath
`country`, on **every** form. For roughly 240 of the world's 249 countries.

Nothing distinguished "this country genuinely has no districts" (a data fact
somebody declared) from "we do not know this country's structure" (the normal
state for almost every country on earth).

### 2.3 Frappe collapses the section, then the tab, once a block empties

Hiding a field is not a local operation. `frm.set_df_property(name, 'hidden',
1)` calls `frm.refresh_field(name)`, which runs the layout refresh
(`frappe/public/js/frappe/form/form.js`):

```js
refresh_field(fname) {
    if (this.fields_dict[fname] && this.fields_dict[fname].refresh) {
        this.fields_dict[fname].refresh();
        this.layout.refresh_dependency();
        this.layout.refresh_sections();      // ← here
    }
}
```

and `layout.refresh_sections()` (`layout.js`) hides every section that has
nothing visible left in it:

```js
this.wrapper.find(".form-section:not(.hide-control)").each(function () {
    const section = $(this).removeClass("empty-section visible-section");
    if (section.find(".frappe-control:not(.hide-control)").length) {
        section.addClass("visible-section");
    } else if (section.parent().hasClass("tab-pane") || section.parent().hasClass("form-page")) {
        section.addClass("empty-section");   // display: none
    }
});
...
this.is_tabbed_layout() && this.refresh_tabs();
```

`Tab.refresh()` (`tab.js`) then hides the tab itself when none of its
sections is left visible:

```js
hide = !this.wrapper.find(".form-section:not(.hide-control, .empty-section), …").length;
this.toggle(!hide);   // tab_link and pane both get .hide
```

So hiding the five fields did not remove five fields. It removed the
*sections* that contained them — including any field in those sections that we
never touched — and then the *tab* those sections lived in. On layouts where
the administrative chain is the tail of the location tab (Place, Military
Unit, the hierarchy master DocTypes, custom DocTypes built the same way) the
visible form simply ended at Country.

### 2.4 It persisted, and the labels were never restored

`set_df_property` writes to the **shared** `df` object from `frappe.meta`, so
`hidden` survived every later refresh. `restoreDefaultLabels()` was a stub:

```js
// before 2.3.1 — a loop with an empty body and a comment
// We can't easily recover the original label, so we leave it.
```

so a form that had once been Dutch kept saying "Province" after the country was
changed to Jordan. And because the module had no idempotence, every refresh
wrote every property again, re-running the layout refresh (2.3) each time.

### 2.5 Palestine was Israel

`COUNTRY_NAME_TO_CODE` mapped `palestine`, `palestinian territory, occupied`,
`state of palestine` and `israel/palestine` **all to `IL`**. A Palestinian
record therefore got the Israeli six-level chain and Israeli labels, and — once
`PS` was added to `COUNTRY_ADMIN_CONFIG` in 2.3.0 — its own configuration was
still unreachable by name.

## 3. What the module does now

`public/js/siraj-country-visibility.js` follows five rules. They are stated as
invariants in the file and enforced by `tests/test_country_visibility.js`.

1. **Hide only what a configured country declares absent.** A field is hidden
   when, and only when, the selected country has an entry in
   `COUNTRY_ADMIN_CONFIG` *and* its ordered chain does not contain that field's
   level.
2. **An unknown or unconfigured country hides nothing.** Absence of knowledge
   is not evidence. The form keeps every field, and the resolver keeps writing
   only what it can actually resolve (`get_applicable_fields` still returns
   `country` for such countries — that part is unchanged and correct).
3. **A field that holds a value is never hidden.** Hiding data hides the data
   from the person who has to correct it.
4. **Layout is never touched.** Section/Column/Tab Breaks are skipped by
   fieldtype, and `country`, `place_name`, `location` and the coordinate
   fields are always visible. Because `country` (and normally `place_name`)
   remain visible, the location section **can never become empty**, so
   `refresh_sections()` can never mark it `.empty-section` and `Tab.refresh()`
   can never hide the tab. The collapse cascade of 2.3 is structurally
   impossible, not merely avoided.
5. **Nothing is written when nothing changes.** `setHidden()` compares the
   current `df.hidden` first, so an unchanged form issues zero
   `set_df_property` calls, zero layout refreshes and zero re-renders. A second
   pass returns `{hidden: [], shown: [], labelled: []}`.

Labels are applied from the country's level labels and restored from the
DocType's own label on clear (captured once per form in a `WeakMap`), and
`restoreDefaults(frm, cfg)` does it explicitly.

`applyCountryVisibility` returns a summary — `{country, code, configured,
hidden, shown, labelled}` — so a support ticket can be answered from the console:

```js
SirajCountryVisibility.refreshVisibility(cur_frm)
// {country: "Jordan", code: "JO", configured: false, hidden: [], shown: [], labelled: []}
```

## 4. Country identity: one index, both sides

`country_admin_config.country_index()` builds a `folded name → ISO alpha-2`
map from three layers, later layers winning:

| Layer | Source | Why |
| --- | --- | --- |
| 1 | bundled `setup/reference_data/countries.json` | 249 ISO 3166-1 countries: `label_en`, `label_ar`, ISO3 |
| 2 | `COUNTRY_ALIASES` + `COUNTRY_ADMIN_CONFIG` names | what Frappe fixtures, CLDR, UN documents and users actually type: `USA`, `UK`, `Holland`, `State of Palestine`, `Türkiye`, `Ivory Coast`, `Burma`, `XK` |
| 3 | this site's `Country` table | the only authority for the exact string stored on a record |

It is injected into `frappe.boot.siraj_record_meta.country_admin_config.index`
by `record_icons.boot_session()`, and the browser normalises with the *same*
table (`window.sirajCountryAdmin.normalizeCountryCode`), so the two sides can
no longer disagree about what "Palestine" means.

Matching rules (`_fold` / `foldCountryKey` — lowercase, accents stripped,
punctuation collapsed):

* exact folded name, ISO alpha-2, or ISO3 → that code;
* otherwise the **longest whole-word alias** contained in the input, so
  `"Ramallah, State of Palestine (PS)"` → `PS` while `"Niger"` never matches
  inside `"Nigeria"`;
* otherwise `""` — **never a guess**. `"ZZ"`, `"UN"`, `"Atlantis"` and a plain
  typo all return `""`, which downstream means "hide nothing".

The Python side exposes the same behaviour as `normalize_country_code()`
(`_normalize_code` remains as an alias) and `get_country_config()` now returns
`{"code", "name_en", "name_ar", "configured": false}` for unconfigured
countries instead of the code as a name.

### Extending it

* **A new country hierarchy** — append to `COUNTRY_ADMIN_CONFIG` with `code`,
  `name_en`, `name_ar` and `levels` in chain order (`boundary_level` is the level
  of the DocType, so a skipped tier leaves a gap). Nothing in the JS needs to change: the boot
  payload carries it and the form starts hiding only the levels that country
  does not declare.
* **A nickname** — add it to `COUNTRY_ALIASES[code]`. Prefer this over editing
  the reference dataset, which is a verbatim ISO copy.
* **A site with unusual `Country` names** — nothing to do: the site's own
  table is layer 3 and wins automatically. After changing Country rows, run
  `bench --site <site> clear-cache` (the index is memoised per process and
  rebuilt as soon as the site's rows are readable).

## 5. Deploying and verifying

```bash
cd ~/frappe-bench
git -C apps/siraj_research fetch --depth 1 --force upstream tag v2.3.1
git -C apps/siraj_research checkout -f v2.3.1
bench build --app siraj_research      # rebuilds the JS bundle (build stamp v2.3.1)
bench restart
bench --site site1.local clear-cache
```

Verification, in order:

1. **Server normalisation** — every name resolves, nothing is invented:

   ```bash
   bench --site site1.local execute siraj_research.country_admin_config.normalize_country_code \
     --kwargs '{"value": "Palestinian Territory, Occupied"}'
   # → PS
   bench --site site1.local execute siraj_research.country_admin_config.normalize_country_code \
     --kwargs '{"value": "United States"}'
   # → US   (before 2.3.1: UN)
   bench --site site1.local execute siraj_research.country_admin_config.normalize_country_code \
     --kwargs '{"value": "Atlantis"}'
   # → ""   (never a fabricated code)
   ```

2. **The boot payload carries the index**:

   ```bash
   bench --site site1.local execute siraj_research.record_icons.boot_session \
     --args '[]' 2>/dev/null | head -c 300
   ```

   or, from the Desk console on any page:
   `frappe.boot.siraj_record_meta.country_admin_config.index.names.palestine`
   → `"PS"`.

3. **The form no longer empties** — open a Person, set Country to `Jordan`
   (or `Germany`, `United States`, `France`), then run in the browser console:

   ```js
   SirajCountryVisibility.refreshVisibility(cur_frm)
   // configured: false, hidden: [] — and every field is still on screen
   ```

   Set Country to `Netherlands`: `hidden` lists `district, village, community`
   only, and *nothing else* disappears. Set it to `Palestine`: code `PS`, all
   four Palestinian levels visible, governorate labelled "Governorate".

4. **The stamp is current** — the console prints
   `[SIRAJ] build 2026-12-03.v2.3.1`. If it prints an older stamp the browser
   is serving a cached bundle; hard-refresh (`Ctrl/Cmd+Shift+R`). The
   stale-bundle banner also fires on its own when the server stamp is newer.

## 6. Files

| File | Role |
| --- | --- |
| `siraj_research/country_admin_config.py` | `COUNTRY_ADMIN_CONFIG`, `COUNTRY_ALIASES`, `country_index()`, `normalize_country_code()`, `get_country_config()` |
| `siraj_research/record_icons.py` | `boot_session()` injects `country_admin_config["index"]`; `SIRAJ_BUILD` |
| `siraj_research/public/js/siraj-record-meta.js` | `foldCountryKey()`, `normalizeCountryCode()`, `getCountryConfig()`, `getApplicableFields()`, `countryLabel()` |
| `siraj_research/public/js/siraj-country-visibility.js` | the five rules, `applyCountryVisibility()`, `refreshVisibility()`, `restoreDefaults()` |
| `siraj_research/public/js/coordinate_map.js` | `hierarchyNote()` — describes what actually resolved |
| `tests/test_country_visibility.js` | 66 assertions on hiding scope, values, labels, idempotence, country switching |
| `tests/test_country_index.js` | 47 assertions on name/alias/ISO matching and the "never guess" rule |
| `tests/test_country_index.py` | every reference country round-trips to itself; site table wins; boot payload carries the index |
| `siraj_research/tests/test_country_admin_config.py` | name normalisation + config contract |

## 7. Known limits

* Visibility follows `COUNTRY_ADMIN_CONFIG`. A country without an entry keeps
  every administrative field visible — deliberate, but it does mean the form
  shows `district`/`village`/`community` for countries whose structure SIRAJ
  does not model yet. Adding the entry is a data edit (§4).
* `country` is a Link to Frappe's `Country`; a record whose country string is
  free text (imported data, external identifiers) resolves by layer 3 and then
  by whole-word alias. If it resolves to `""`, nothing is hidden — but it also
  gets no country-specific labels.
* If the boot payload carries no index (a browser running a new bundle against
  a server that has not been restarted, or an older app version), every name
  resolves to `""` and nothing is hidden: degraded, never destructive. Reload
  after `bench restart` and the index arrives.
* The section/tab collapse described in §2.3 is Frappe core behaviour and is
  shared by every app that hides fields. SIRAJ no longer triggers it because
  the anchor fields stay visible; a DocType that hides `country` itself through
  its own `depends_on` could still empty its section.
