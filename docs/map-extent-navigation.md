# Selecting a unit moves the map (the other direction)

SIRAJ's map is bidirectional:

* **point → chain.** A click resolves the coordinates into country →
  governorate → … and fills the form
  ([`docs/offline-admin-pack.md`](offline-admin-pack.md) is the geography half).
* **unit → extent.** Selecting an administrative unit fits the map to that
  unit and shows its box.

The second direction is what this document covers. It exists because half a
bidirectional map is a trap: a user who picks "Ramallah and al-Bireh" expects
to see Ramallah and al-Bireh, not the whole Levant with a pin somewhere in it.

## What the user sees

* Pick a value in any administrative **Link** field (`country`, `governorate`,
  `district`, `province`, `locality`, …) and the map fits that unit, draws a
  dashed highlight box, and the status line reads *Showing Ramallah and
  al-Bireh. Extent 42.5 × 30.1 km.*
* Press **Geography → Zoom to unit** to do the same for whatever is currently
  selected (the deepest filled level wins).
* Selecting a unit that has no geometry yet says so — *No boundary is stored
  for this unit yet.* — instead of silently doing nothing.

A **map click never zooms.** Resolution fills the chain programmatically, and
a programmatic fill must not move the map under the user's cursor. The client
tracks that with a suppression counter around `applyAdminChain`; only a real
gesture (a dropdown pick, the toolbar button) focuses an extent.

## How the extent is found

`siraj_research/api/geo_extent.py` → `admin_extent(pcode=… | doctype=…, name=…)`
answers from what the site already has, in this order:

| # | Source | `source` in the payload |
| --- | --- | --- |
| 1 | `Admin Boundary` polygon bbox of the **active** dataset | `admin_boundary` |
| 2 | the same, from any other dataset | `admin_boundary_other` |
| 3 | the row's own `bbox` text (a selected `Governorate`/`District` document) | `record_bbox` |
| 4 | the seeded `Governorate` registry bbox (the polygon fallback) | `governorate_bbox` |
| 5 | the bundled Natural Earth 1:10m country polygon | `natural_earth` |

Nothing here needs shapely, pyproj or a network call: bboxes are columns the
importers already write. A unit with no geometry at any step returns
`found: false` with a reason — the client stays quiet rather than inventing a
box around the country.

Because the source is in the payload, the UI (and anyone debugging a bench)
can tell a real polygon from a configuration.

## The zoom is real Mercator

`zoom_for_bbox()` reproduces what `map.fitBounds` would choose, using the same
pixel geometry (256 px tiles, Web-Mercator y), so the server can answer
before the map exists — cacheable, testable, and identical on every client:

```
z_longitude = log2(usable_width  / (256 · lon_span / 360))
z_latitude  = log2(usable_height / (256 · mercator_y_span / 2π))
zoom        = clamp(floor(min(z_longitude, z_latitude)), 3, 15)
```

`usable_*` is the viewport minus 12 % padding. The latitude term matters: a
degree of latitude and a degree of longitude are different numbers of pixels
away from the equator, and boxes at Israel's latitude are noticeably taller
than they are wide in screen terms. A degenerate box clamps to 15, the whole
world to 3.

`tests/test_geo_extent.py` checks the formula against the pixel arithmetic
directly (one degree at the equator at `z` is `256·2^z/360` pixels), so a
refactor cannot quietly shift every zoom by one level.

## Verification

On a bench:

```bash
bench --site site1.local execute siraj_research.api.geo_extent.admin_extent \
  --kwargs "{'pcode': 'PS-RBH'}"
```

The payload separates the country **link value** from its **display name**:
`country` is the `Country` document name (Frappe ships "Palestinian Territory,
Occupied" for PS) while `country_code` / `country_name` carry the ISO code and
the human label ("Palestine"), so an extent and a resolved chain never disagree
about what the country is called.

Expect `{"found": true, "level": 1, "source": "admin_boundary",
"bbox": [34.85, 31.83, 35.30, 32.10], "center": [31.96, 35.08], "zoom": 11, …}`.
Try `PS` (a country → zoom 7), a district of Israel, `PS-BTH` (Bethlehem —
`found: true`, `source: "admin_boundary"`, `zoom: 11`), `NL-BQ1` (a remaining
gap: `found: true` with `source: "governorate_bbox"`), and `PS-XXX` which must
answer `found: false`.

In the browser: open any form with a map, pick a governorate in the
administrative field, and watch the map fit; then click elsewhere on the map
and confirm the chain refills **without** the map zooming.

Gates that run without a bench:

```bash
PYTHONPATH=. python -m pytest tests/test_geo_extent.py -q
node tests/test_map_extent_wiring.js
```
