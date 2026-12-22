# Offline first

SIRAJ works from the data on your own server. The internet is an addition: it
brings nicer map pictures, answers of an external geocoder and larger datasets.
Nothing that a researcher does every day waits for it.

One thing is always needed: the browser must reach the Frappe server, on the same
computer or in the local network. SIRAJ is a server application, and records are
stored there and nowhere else. Two copies of the database are never merged, so
there are no synchronization conflicts to resolve.

## What works without the internet

| Function | Local source | What a connection adds |
| --- | --- | --- |
| Records, search, relationships, structures, reports, exports, files | the database of the site | nothing |
| Country and first-level unit of a point, everywhere on Earth | world boundaries of the app (4,715 units, Natural Earth 1:10m) | nothing |
| Deeper units of a point | the active boundary dataset: the detailed pack of the app (IL, PS, EG, IQ, LB, NL) or an own import | a geocoder, when a user asks for it |
| The same without the server | the package in the browser (`geo_package.current`, IndexedDB, Web Worker) | nothing |
| Maps | stored tiles, map packs, and a map that the server draws from its boundaries | tiles of the providers |
| Coordinate systems of imported files | pyproj with the EPSG database (7,199 systems) | nothing |
| Country profiles, choropleths, vector basemap | Natural Earth 1:110m in the app | the 1:50m and 1:10m layers |
| Libraries, fonts, icons, translations | part of the app | nothing |

## Prepare a site

*Geo Settings → Offline use* shows for every resource whether it is on this server,
here but not in use yet, still to be downloaded, or on another server. For each
server it says whether it answers, and why not. Opening the page contacts nobody;
**Check the connection now** does.

**Prepare offline use** starts a background job:

1. It imports the world boundaries, and the detailed pack if no dataset is active.
   It creates the hierarchy records and builds the package for the browsers. These
   steps need no connection.
2. If **Allow downloads** is on, it keeps the Python packages of the geometry
   libraries for a new installation, and downloads the map tiles of the active
   area for the layers whose provider permits that.

The job changes no other setting. If it is stopped or interrupted, start it again:
it continues where it stopped, and nothing is downloaded twice. A provider that
fails is given up to about nine minutes to return; then the job ends with
`complete_with_failures`.

The same from a shell, where `--kwargs` is Python (`True`, not `true`):

```bash
bench --site <site> execute siraj_research.offline_bootstrap.prepare_offline_site \
  --kwargs '{"max_zoom": 11, "lock": True}'
tail -f sites/<site>/private/offline-cache/bootstrap-progress.json
```

`lock` switches on *Work offline* at the end. `bbox` (`[lat_min, lon_min, lat_max,
lon_max]`) or `world: True` replaces the area of the active dataset. A run that
would fetch more than 250,000 tiles per layer is refused before it starts, and the
message names the largest zoom that fits; `allow_huge: True` overrides that.

The detailed world map (Natural Earth 1:50m, 57 MB; 1:10m, 1.1 GB) has its own
page, *Natural Earth Vector Pack*. On a server without a connection, copy the files
into a folder of the site and choose the source `local_mirror`.

## Detailed maps without a connection

The map that the server draws shows land, sea and the borders of its datasets. For
streets or satellite pictures there are three ways:

* **A map pack.** Put `standard.mbtiles` or `aerial.mbtiles` into
  `private/siraj_maps/` of the site. The standard and the satellite map then use it
  before they ask a provider. See [offline-map-packs.md](offline-map-packs.md).
* **An own tile server** in the network, named in `site_config.json`:

  ```json
  "siraj_tile_servers": {
    "standard": {"url": "http://tiles.lan/{z}/{x}/{y}.png", "attribution": "© OpenStreetMap contributors", "download": true}
  }
  ```

* **USGS Topo or NASA MODIS**, whose providers permit to download an area.
  "Prepare offline use" does it once the layer is enabled.

OpenStreetMap, Esri and Stadia do not permit to download an area in advance
([tile usage policy](https://operations.osmfoundation.org/policies/tiles/)). SIRAJ
stores their tiles when somebody looks at them, shares them with all users, and
shows them after they expire if the provider does not answer. Versions before 2.13
downloaded these layers in bulk; that can lead to a ban without notice.

## Switches

| Switch | Effect |
| --- | --- |
| *Geo Settings → Work offline* | SIRAJ contacts no other server. |
| `"siraj_work_offline": 1` in `site_config.json` | The same, and an administrator of the site cannot change it. |
| *Allow downloads* | Whether "Prepare offline use" and the Natural Earth Vector Pack may fetch data. |
| *Allow server to fetch from provider* | Whether maps may fetch new tiles. |
| *Enable online geocoder fallback* | Off by default. If on, a form offers a button that sends the point to the provider. |
| `siraj_tile_servers`, `siraj_geocoder_url` in `site_config.json` | Own servers in place of the public ones. |

Frappe itself asks api.github.com for updates once a week. *System Settings →
Disable System Update Notification* stops that.

## When a connection fails

Every request to another server goes through `siraj_research/connectivity.py`. Only
the Natural Earth download uses `git`, with limits of its own.

* **A request ends.** The time limit covers the name lookup, the connection and an
  answer that trickles in. A map tile holds a web worker for 0.8 seconds at most;
  an answer that comes later is stored for the next look.
* **A failure is remembered.** The server is left alone for 15 seconds, then 30, 60,
  120, 300 and 900, for all users and workers together. After a pause one request
  finds out whether it is back.
* **A failure has a reason:** no internet, no answer, busy, refused, an error, or an
  unusable answer such as the login page of a hotel network. Maps, the geocoder and
  Geo Settings show it.
* **One lost answer is not an outage** while other requests to the server succeed.

What a user sees:

| Condition | Map | Resolving a point |
| --- | --- | --- |
| Slow provider | the drawn map at once, then the tiles as they arrive | not affected |
| Provider gone, refused, or a login page in between | the drawn map with names, and a notice with the reason | the local answer; the geocoder is named with the reason |
| Provider back | the tiles return by themselves and the notice disappears | the geocoder is offered again |
| SIRAJ server slow | what the browser has | after 1.5 seconds the answer of the browser, then that of the server |
| SIRAJ server gone | outlines of the countries and tiles in the browser cache, with a notice | the package in the browser |

## What leaves the server

* **Map providers** learn which tiles were fetched, not by whom. Browsers never
  contact them. The keys of a provider stay on the server and out of the logs.
* **The geocoder** gets coordinates rounded to four decimals (about 10 metres), and
  only when a user presses the button. Public geocoders forbid confidential data:
  for sensitive points use an own server or leave the geocoder off.
* **GitHub and PyPI** get the requests of the downloads above.

## How the data is protected

* Tiles, answers and layers are written to a temporary file and then renamed, so no
  reader sees half of one. An unusable answer is never stored.
* The packs of the app are checked against their SHA-256 before an import. Each
  Natural Earth layer is checked against the content id that its source names.
* An import that stops leaves its dataset `Running`, and an unfinished world pack
  never answers a point.
* The nightly job deletes the oldest tiles above the limit in Geo Settings. It keeps
  areas that were downloaded in advance, and deletes nothing while the site works
  offline.
* Browsers keep the package until a complete newer one has arrived.

## Without any imported dataset

The country is always found, from the 1:110m map in the app, and marked as
approximate near borders. The gazetteer and the bounding boxes of the governorates
are used if the site has them. The form says which data was used.

Units without a polygon stay visible as gaps. They are never invented.

## How this is tested

The suites use a real HTTP server on the test machine that answers slowly, partly,
wrongly or not at all.

| Condition | Test |
| --- | --- |
| Time limits, pauses, reasons, recovery, login pages, broken answers | `tests/test_connectivity.py` |
| Map tiles in every condition, map packs, expiry, the nightly job | `tests/test_tile_cache.py`, `tests/test_local_map.py` |
| Map in the browser: notice, return of the provider, lost server | `tests/test_basemap.js`, `tests/browser/test_explorer.js` |
| Geocoder: stored answers, outage, shared queue | `tests/test_geo_online.py` |
| Resolving a point with a slow or missing server | `tests/test_hierarchy_lookup.js` |
| Interrupted and resumed downloads, Stop | `tests/test_offline_bootstrap.py`, `tests/test_natural_earth_provision.py` |
| The same on a real site with a database | `siraj_research/tests/test_offline_use.py` |
