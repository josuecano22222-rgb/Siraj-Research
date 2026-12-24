# Country → Community cascading in Desk forms

Every form that exposes the location hierarchy (Person, Institution, Place,
Siraj Event, Military Unit, Operational Deployment, Explorer,
and the hierarchy DocTypes themselves) now supports two directions of
selection:

- **Downward:** select **Country**, then the **Governorate** dropdown contains
  only governorates of that country. The same restriction continues for
  District → Municipality → Village → Community. The next-level choices are
  also shown as small buttons inside the **Location** section, so the user can
  see the available values without guessing.
- **Global until narrowed:** with **no parent selected**, a level's dropdown
  and the status chips list **every** place at that level across all countries.
  As soon as a parent is chosen the list snaps to that parent's children only.
- **Upward:** select a lower level first (for example a Community or a
  province). The form reads that record's own Link fields and fills Country,
  Governorate, District, Municipality and Village automatically — empty
  higher fields are written immediately; human-entered conflicts open the
  Keep/Replace dialog.

Empty levels stay empty. The system never invents a hierarchy row or writes a
raw code/label into a Link field.

## Where the data comes from

1. **Local bench (authoritative):** `siraj_research.geo_cascade.cascade`
   reads the same hierarchy DocTypes the Link fields point at. It creates
   nothing and makes no external request. This is normal Desk operation.
2. **Offline package (fallback):** if the local API cannot be reached,
   `siraj-cascade-core.js` builds an index from the package that the browser
   keeps in IndexedDB (`siraj-geo.js`; format 2 adds the Country code to each
   polygon row). No OSM, Esri, Nominatim or GeoNames host is contacted.

## Which fields a country shows

The configured chain decides what the *resolver* may fill; it also decides what
the *form* shows — but only for countries that actually declare a chain. An
unknown or unconfigured country hides nothing, a field that already holds a
value is never hidden, and layout breaks plus `country` / `place_name` /
coordinates are always visible, so the location section can never be collapsed
by Frappe's layout refresh. Country names are resolved through a full ISO
3166-1 index on both the server and the browser; nothing is guessed from the
spelling of a name. See
[`country-field-visibility.md`](country-field-visibility.md) for the analysis
and the rules.

## Countries with a configured hierarchy

`country_admin_config.py` decides which levels exist for a country, which
fields they map to, and therefore what can be filled at all.

**Resolution order** (`get_country_config`, the single place the rule lives):

1. An explicit entry in `COUNTRY_ADMIN_CONFIG` (IL, PS, EG, IQ, LB, NL). Its
   labels and resolution flags are curated.
2. Otherwise, the levels the bundled data populates for the country: the
   governorate, district, municipality, village and community levels that have
   records in `setup/reference_data/` (governorates, districts, admin units) or
   in the civil pack (`offline_data/civil_catalogue_v1`). The level order is the
   chain order, and each level is parented on the nearest shallower one. The
   labels are the country's own vocabulary from the civil pack (Japan:
   Prefecture); the SIRAJ default (Governorate, District, …) applies only where
   the vocabulary is silent. 194 further countries are declared this way (200
   in all).
3. Otherwise (49 countries have no bundled records at all, e.g. Antarctica): the
   country level only. Such a country is not configured, its fields are not
   hidden on forms, and cascade and Place validation accept every level (there
   are no records to offer).

A level that the data does not populate is not declared, so it stays hidden.
This follows the Palestine rule below: nothing is invented.

**Known limits of the derived levels.** The derivation takes the data as it
stands, and the data has not been checked against each country's official
structure. Known case to review before release: for Jordan the catalogue's 31
districts sit at level 2, which the civil vocabulary calls *Municipality*, and
its level 3 is *Locality*. The labels follow the vocabulary, so Jordan's
district level currently reads "Municipality". Changing that needs a curated
entry in `COUNTRY_ADMIN_CONFIG`, not a code change.

The browser receives the same resolution through the boot payload
(`record_icons.boot_session`). That payload carries 200 country configs: about
153 KB uncompressed and about 8 KB gzipped, measured on the current tree.

**PS was missing until 2.3.0.** For a point in Palestine the config fell back
to country-only, so `get_applicable_fields("PS", …)` dropped `governorate`
*before* the resolver ever ran, the field was hidden on the form by the same
config, and no amount of boundary data could have filled it. Palestine is now
configured as country → governorate → municipality → village (its 16
governorates are the first subdivision; there is no separate district tier, and
an undeclared level is hidden rather than guessed).

Adding a country is a data edit: append an entry with `levels` in chain order.
A country whose curated entry is not needed only has to appear in the reference
data; the derived default declares it.
`boundary_level` is the level of the DocType (municipality = 3), also when the
country has no tier above it.

## Human values are protected



When an automatically implied ancestor differs from a value already on the
form, a **Keep existing / Replace higher levels** dialog is shown. Empty
fields are filled either way. Changing or clearing a parent clears only the
now-invalid descendant fields, with no silent rewrite of unrelated data.

All hierarchy controls, map controls and the cascade status remain together
in one **Location** section (enforced by `siraj-location-layout.js`).

## Re-export after upgrading

Because the package format changed to 2, re-export the static asset once:

```bash
cd ~/frappe-bench
bench --site frappe.com execute siraj_research.api.geo_package.export_offline_package
```

The browser will then load the new `OSM-IL-PS:2.2` etag on reload.
