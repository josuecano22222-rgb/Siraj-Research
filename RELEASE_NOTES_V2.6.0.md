# SIRAJ 2.6.0 — the map is global

`__version__ = "2.6.0"` · build stamp `2026-12-03.v2.6.0` · 2026-12-03

Until 2.5.1 a click outside the six configured countries ended in
`over_water_or_no_data`: the site answered "on land, country unknown" from a
coarsened country outline and left the administrative chain empty. The detail
pack was complete for Israel and Palestine and silent for the other 233
countries.

2.6.0 adds a second dataset that answers those clicks — every country, every
first-level unit, offline.

## What is now covered

| Layer | Dataset | Coverage | Lives in |
| --- | --- | --- | --- |
| Detail | `SIRAJ-OFFLINE-ADMIN` (`admin_pack_v1`) | 6 countries, 97 polygons, governorate/district precision | database **and** browser package |
| World | `SIRAJ-OFFLINE-WORLD` (`world_pack_v1`) | 239 countries + 4 488 first-level units | database only |

The world pack is 6 215 542 bytes gzipped (sha256 `b5aab8a13b693e35…`), built
from Natural Earth 1:10m admin-0 and admin-1 (`SIMPLIFY_LEVEL0=0.005`,
`SIMPLIFY_LEVEL1=0.003`, 4 decimals). Every one of the 4 488 units carries an
ISO 3166-2 code; 4 481 carry an Arabic name. The 91 documented gaps are
duplicate listings that were merged with `unary_union` — merging by "keep the
largest part" silently deleted territory, which is why it is not done — and
malformed Natural Earth codes (`AE-X01~`, `-99-X17~`) that cannot be stored as
a durable key.

Verified against the artifact at both levels:

| Click | Country | First-level unit |
| --- | --- | --- |
| Tokyo | `JP` | `JP-13` |
| Paris | `FR` | `FR-75` |
| Lagos | `NG` | `NG-LA` |
| São Paulo | `BR` | `BR-SP` |
| Sydney | `AU` | `AU-NSW` |
| Delhi | `IN` | `IN-DL` |
| New York | `US` | `US-NY` |
| Cairo | `EG` | `EG-C` |
| Moscow | `RU` | `RU-MOS` |
| Beijing | `CN` | `CN-BJ` |
| Cape Town | `ZA` | `ZA-WC` |
| Mexico City | `MX` | `MX-DIF` |
| Jakarta | `ID` | `ID-JK` |
| Reykjavík | `IS` | `IS-0` |
| Ulaanbaatar | `MN` | `MN-1` |
| Ramallah | `PS` | `PS-WBK` (world) / **`PS-RBH`** (detail — this is what the site returns) |

## Why it cannot break what already works

Three rules are enforced in code and pinned by tests:

1. **The detail layer answers first.** `resolve_point` consults the world pack
   only inside the branch that runs when no active-dataset polygon contains the
   point. A Ramallah click never reaches it.
2. **The world layer is never exported.** `import_world_pack` does not activate
   a dataset and does not touch `geo-package.json` or its etag. The browser
   payload stays the small detail pack — level 0 of the world pack alone is
   1.8 MB gzipped, level 1 is 4.4 MB, and shipping that would undo 2.4.7.
3. **Only the clicked country's units are loaded.** A single-country STRtree
   costs kilobytes; the 4 488 world units in one index would cost hundreds of
   megabytes on a small bench.

A half-imported world layer answers nothing: the resolver requires
`import_status = Complete`, so a chunked import in progress leaves clicks with
the detail pack instead of returning gaps.

## Deploying

```bash
cd ~/frappe-bench
SITE=site1.local
TAG=v2.6.0
```

Then follow `docs/deploy-runbook-v2.4.md` from step 1. New in this release,
step 3b imports the world layer in chunks of 1 000 (each chunk commits and
resumes; 4 727 rows total), and steps 4.12–4.13 verify both halves:

* 4.12 — Tokyo resolves to `JP` + `JP-13` with
  `fallback_dataset: "SIRAJ-OFFLINE-WORLD"`.
* 4.13 — Ramallah still resolves to `PS-RBH` with **no** `fallback_dataset`
  key.

## Known limits

* Natural Earth leaves 19 polygons without an ISO code (Somaliland, Northern
  Cyprus, the sovereign base areas, Guantánamo, Kashmir…). They are not
  invented into a country; a click there returns the nearest country within
  80 km, flagged `nearest_country` with `country_distance_m` and `on_land:
  false`. In thinly mapped areas that neighbour can be a different state than
  the de-facto administration (Hargeisa reports Ethiopia at 52 km rather than
  Somalia): the flag and the distance are the honest part, and a site that
  needs better must add a detail pack for that country.
* Puerto Rico and Sint Maarten have no first-level units in the source; the
  country itself resolves.
* The world layer is coarse: good for "which country/province is this", not for
  a street-level border.
* A country whose record is missing from the site's `Country` list keeps its
  polygon with an empty country link rather than an invalid one.

## Data licence

Natural Earth 1:10m cultural vectors — public domain (CC0 1.0). Attribution
that must stay visible: **"Made with Natural Earth."**
