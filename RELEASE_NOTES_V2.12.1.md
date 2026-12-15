# SIRAJ Research 2.12.1 — locale-correct labels and form map fixes

Released 2026-12-15. Build stamp: `2026-12-15.v2.12.1`. Current: v2.12.1.

## Locale and translation fixes (A-21..A-23)

- The Person form's hierarchy panel now follows `frappe.boot.lang`: level
  captions (Country / Governorate / … vs الدولة / المحافظة / …) and record
  names switch with the Desk language, Copy copies the active language, and
  offline rows carry real Arabic level labels instead of raw field names.
- The cascade chain summary, the coordinate map's "Resolved to …" status
  line, and country-specific form field labels (Province / المقاطعة) select
  their language the same way.
- The duplicate-primary-phone error no longer mixes a raw English sentence
  into a translated wrapper: the helper returns a count and the controller
  formats the whole message through `ar.csv`.

## Form map fixes (A-24)

- The coordinate map's Leaflet z-indexes (panes, dock, popovers) are now
  contained in a stacking context, so the map no longer paints over the
  sticky form tabs and navbar while scrolling.
- Mouse-wheel zoom works on the form coordinate map, matching every other
  map in the app; the dock's +/- buttons keep working.

## Validation

- Python suite: 1,166 tests, 3 skipped, 412 subtests passed.
- JavaScript suite: all files green, including the new
  `tests/test_hierarchy_i18n.js` (29 assertions) and the extended
  `tests/test_country_visibility.js` (71 assertions).
- `git diff --check`: passed.
