"""Map tiles: stored on the bench, fetched once, and never missing.

The browser asks only this endpoint. A tile comes from the first of these that
has it:

1. a map pack that an administrator installed (``local_maps``);
2. the tiles that were fetched before, on the disk of the site;
3. the provider of the layer, unless Geo Settings or the connection forbids it.
   The request waits only a moment: an answer that comes later is stored for the
   next time;
4. a larger tile of the same area from the pack or the disk, enlarged;
5. a map that the bench draws from its own boundaries (``local_map``).

The last two are substitutes. The map in the browser recognises them by a width
that no provider uses and asks again when the provider is back
(``public/js/siraj-basemap.js``).
``prune_cache`` keeps the disk use within the limit of Geo Settings.
"""

from __future__ import annotations

import datetime as _dt
import io
import json
import os
import re
import tempfile
import time
from functools import partial
from pathlib import Path
from urllib.parse import quote, urlsplit

import frappe
from frappe.rate_limiter import rate_limit
from PIL import Image, UnidentifiedImageError
from werkzeug.wrappers import Response

from siraj_research import connectivity, local_map, local_maps

# ---- Layer catalog ---------------------------------------------------------
# Each layer declares its URL template, attribution, format, max zoom, and
# whether it needs an API key or date parameter. URL templates use {z}/{x}/{y}
# (XYZ / Google scheme — top-origin y — which Leaflet uses by default).
# {k} is substituted with the configured API key; {t} is substituted with
# the configured date (YYYY-MM-DD, or "default" when not set).
# NASA GIBS uses the WMTS webmercator endpoint (GoogleMapsCompatible_Level9
# for MODIS True Color = z 0..9, ~500 m/pixel) and requires a date.
# Stadia layers require an API key from https://client.stadiamaps.com/.
# USGS is US-only; no key required.
# "download" is set where the provider allows to fetch an area in advance.
# OpenStreetMap, Esri and Stadia forbid it: their tiles are stored only when
# somebody looks at them. ``siraj_tile_servers`` in site_config.json replaces
# parts of an entry, for example by a tile server in the own network:
# {"standard": {"url": "https://tiles.example.org/{z}/{x}/{y}.png", "download": true}}
LAYERS = {
    "standard": {
        "label": "Standard (OpenStreetMap)",
        "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attribution": "&copy; <a href='https://www.openstreetmap.org/copyright'>OpenStreetMap</a> contributors",
        "content_type": "image/png",
        "ext": "png",
        "min_zoom": 0, "max_zoom": 19,
        "needs_key": False,
    },
    "aerial": {
        "label": "Aerial — Esri World Imagery",
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "attribution": "Tiles &copy; Esri &mdash; Source: Esri, i-cubed, USDA, USGS, AEX, GeoEye, Getmapping, Aerogrid, IGN, IGP, UPR-EGP, and the GIS User Community",
        "content_type": "image/jpeg",
        "ext": "jpg",
        "min_zoom": 0, "max_zoom": 19,
        "needs_key": False,
    },
    "hybrid": {
        "label": "Hybrid — Esri Imagery + Labels",
        "url": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "overlay_url": "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
        "attribution": "Tiles &copy; Esri &mdash; Source: Esri, i-cubed, USDA, USGS, AEX, GeoEye, Getmapping, Aerogrid, IGN, IGP, UPR-EGP, and the GIS User Community",
        "content_type": "image/jpeg",
        "ext": "jpg",
        "min_zoom": 0, "max_zoom": 19,
        "needs_key": False,
    },
    "toner": {
        "label": "Stamen Toner (high-contrast B&W)",
        "url": "https://tiles.stadiamaps.com/tiles/stamen_toner/{z}/{x}/{y}{r}.png?api_key={k}",
        "attribution": "&copy; <a href='https://stadiamaps.com/'>Stadia Maps</a> &copy; <a href='https://stamen.com'>Stamen Design</a> &copy; <a href='https://openmaptiles.org'>OpenMapTiles</a>",
        "content_type": "image/png",
        "ext": "png",
        "min_zoom": 0, "max_zoom": 20,
        "needs_key": True, "key_field": "stadia_api_key",
        "retina_support": True,
    },
    "terrain": {
        "label": "Stamen Terrain (hillshade)",
        "url": "https://tiles.stadiamaps.com/tiles/stamen_terrain/{z}/{x}/{y}{r}.png?api_key={k}",
        "attribution": "&copy; <a href='https://stadiamaps.com/'>Stadia Maps</a> &copy; <a href='https://stamen.com'>Stamen Design</a> &copy; <a href='https://openmaptiles.org'>OpenMapTiles</a>",
        "content_type": "image/png",
        "ext": "png",
        "min_zoom": 0, "max_zoom": 18,
        "needs_key": True, "key_field": "stadia_api_key",
        "retina_support": True,
    },
    "watercolor": {
        "label": "Stamen Watercolor (artistic)",
        "url": "https://tiles.stadiamaps.com/tiles/stamen_watercolor/{z}/{x}/{y}.jpg?api_key={k}",
        "attribution": "&copy; <a href='https://stadiamaps.com/'>Stadia Maps</a> &copy; <a href='https://stamen.com'>Stamen Design</a>",
        "content_type": "image/jpeg",
        "ext": "jpg",
        "min_zoom": 1, "max_zoom": 16,
        "needs_key": True, "key_field": "stadia_api_key",
    },
    "usgs_topo": {
        "label": "USGS Topographic (North America)",
        "url": "https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}",
        "attribution": "Tiles courtesy of the <a href='https://usgs.gov/'>U.S. Geological Survey</a>",
        "content_type": "image/png",
        "ext": "png",
        "min_zoom": 0, "max_zoom": 16,
        "needs_key": False,
        "download": True,
    },
    "nasa_modis": {
        "label": "NASA MODIS True-Color (satellite, daily)",
        "url": "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/MODIS_Terra_CorrectedReflectance_TrueColor/default/{t}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg",
        "attribution": "Imagery by NASA EOSDIS <a href='https://earthdata.nasa.gov/eosdis/science-system-description/eosdis-components/gibs'>GIBS</a> / MODIS Terra Corrected Reflectance True Color",
        "content_type": "image/jpeg",
        "ext": "jpg",
        "min_zoom": 0, "max_zoom": 9,
        "needs_key": False,
        "needs_date": True, "date_field": "nasa_gibs_date",
        "download": True,
    },
}
#: The map that the bench draws itself. It needs no provider and is always there.
LOCAL = "local"
#: The map pack that can hold the tiles of a layer.
PACKS = {"standard": "standard", "aerial": "aerial", "hybrid": "aerial"}

_COORD = re.compile(r"^[0-9]{1,10}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DEFAULT_CACHE_DAYS = 90
_DEFAULT_CACHE_MB = 5120
_TIMEOUT = 5.0
#: How long a web worker waits for the provider. The answer is stored either way.
_PATIENCE = 0.8
#: Width of an enlarged tile. A tile that the bench draws is ``local_map.SIZE`` wide.
ENLARGED = 508
#: Largest enlargement of a stored tile, in zoom levels.
_ENLARGE = 4
_MAX_TILE_BYTES = 2 * 1024 * 1024  # 2 MiB (some Esri tiles are slightly larger than 256KB)
_IMAGE_TYPES = ((b"\x89PNG", "image/png"), (b"\xff\xd8", "image/jpeg"), (b"GIF8", "image/gif"), (b"RIFF", "image/webp"))
# 1x1 transparent PNG where labels are not available.
_EMPTY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000b49444154789c6360000200000500017a5eab3f0000"
    "000049454e44ae426082"
)


def layers() -> dict[str, dict]:
    """The catalog, with the tile servers that this site names itself."""
    own = frappe.conf.get("siraj_tile_servers") or {}
    return {name: {**spec, **own.get(name, {})} for name, spec in LAYERS.items()}


def _settings():
    s = frappe.get_cached_doc("Geo Settings")
    return frappe._dict({
        "default_layer":   (getattr(s, "default_tile_layer", None) or "standard").strip(),
        "enable_standard": bool(getattr(s, "enable_standard_layer", 1)),
        "enable_aerial":   bool(getattr(s, "enable_aerial_layer", 1)),
        "enable_hybrid":   bool(getattr(s, "enable_hybrid_layer", 0)),
        "enable_toner":    bool(getattr(s, "enable_toner_layer", 0)),
        "enable_terrain":  bool(getattr(s, "enable_terrain_layer", 0)),
        "enable_watercolor": bool(getattr(s, "enable_watercolor_layer", 0)),
        "enable_usgs_topo": bool(getattr(s, "enable_usgs_topo_layer", 0)),
        "enable_nasa_modis": bool(getattr(s, "enable_nasa_modis_layer", 0)),
        "allow_fetch":     bool(getattr(s, "allow_tile_fetch", 1)),
        "cache_days":      int(getattr(s, "tile_cache_days", _DEFAULT_CACHE_DAYS) or _DEFAULT_CACHE_DAYS),
        "cache_mb":        int(getattr(s, "tile_cache_max_mb", _DEFAULT_CACHE_MB) or _DEFAULT_CACHE_MB),
        # Masked by Frappe: tells that a key is set. _provider_key reads it.
        "stadia_api_key":  getattr(s, "stadia_api_key", "") or "",
        "nasa_gibs_date":  (getattr(s, "nasa_gibs_date", "") or "").strip(),
    })


def _provider_key(field: str) -> str:
    settings = frappe.get_cached_doc("Geo Settings")
    return (settings.get_password(field, raise_exception=False) or "").strip()


_ENABLE_FLAG = {
    "standard":    "enable_standard",
    "aerial":      "enable_aerial",
    "hybrid":      "enable_hybrid",
    "toner":       "enable_toner",
    "terrain":     "enable_terrain",
    "watercolor":  "enable_watercolor",
    "usgs_topo":   "enable_usgs_topo",
    "nasa_modis":  "enable_nasa_modis",
}


def _authz():
    if frappe.session.user == "Guest" or not frappe.has_permission("Place", "read"):
        frappe.throw(frappe._("No permission to access map tiles"), frappe.PermissionError)


def _cache_root():
    root = Path(frappe.get_site_path("private")).resolve() / "siraj_tile_cache"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _cache_path(layer: str, z: int, x: int, y: int, ext: str, variant: str = "") -> Path:
    # Shard by layer/variant/z/x/y so retina tiles, dated NASA tiles, etc. don't
    # collide on disk.
    safe_variant = re.sub(r"[^A-Za-z0-9_.-]", "_", variant) if variant else "_"
    return _cache_root() / layer / safe_variant / str(z) / str(x) / f"{y}.{ext}"


def _manifest_path() -> Path:
    return Path(frappe.get_site_path("private")).resolve() / "offline-cache" / "pack-manifest.json"


def pack_manifest() -> dict:
    """What was downloaded in advance, written by ``offline_bootstrap``."""
    try:
        data = json.loads(_manifest_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _manifest_depth(layer: str) -> int | None:
    entry = (pack_manifest().get("layers") or {}).get(layer)
    depth = entry.get("max_zoom") if isinstance(entry, dict) else entry
    return depth if isinstance(depth, int) else None


def _valid_coord(z, x, y):
    if not (_COORD.match(str(z)) and _COORD.match(str(x)) and _COORD.match(str(y))):
        return False
    z, x, y = int(z), int(x), int(y)
    if z > 22:
        return False
    max_xy = 2 ** z
    return 0 <= x < max_xy and 0 <= y < max_xy


def _imagery_date(spec: dict, s: frappe._dict) -> str:
    """The configured date of a dated layer (NASA GIBS), or today's in UTC."""
    configured = s.get(spec.get("date_field", ""), "") or ""
    return configured if _DATE.match(configured) else _dt.datetime.now(_dt.UTC).strftime("%Y-%m-%d")


def cache_variant(spec: dict, s: frappe._dict, variant: str) -> str:
    """Directory of a layer variant: ``base``, ``overlay`` or the imagery date."""
    return _imagery_date(spec, s) if spec.get("needs_date") and variant == "base" else variant


def tile_url(spec: dict, s: frappe._dict, variant: str, z: int, x: int, y: int) -> str:
    """The address of a tile at its provider. It can contain a key: never log it."""
    url = spec["overlay_url"] if variant == "overlay" else spec["url"]
    # Tiles for high-density screens ({r}) would quadruple the disk use.
    values = {"z": z, "x": x, "y": y, "r": "",
              "k": quote(_provider_key(spec["key_field"]), safe="") if spec.get("needs_key") else "",
              "t": _imagery_date(spec, s) if spec.get("needs_date") else ""}
    for name, value in values.items():
        url = url.replace("{" + name + "}", str(value))
    return url


def fetch_options() -> dict:
    """How to ask a provider for a tile."""
    return {"headers": {"Accept": "image/*"}, "timeout": _TIMEOUT, "max_bytes": _MAX_TILE_BYTES,
            "usable": _image_type}


def _image_type(data: bytes) -> str | None:
    return next((mime for magic, mime in _IMAGE_TYPES if data.startswith(magic)), None)


def store_tile(path: Path, data: bytes) -> None:
    """Write a tile so that no reader or concurrent writer sees half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as handle:
        handle.write(data)
    os.replace(handle.name, path)


def _keep(path: Path, logger, data: bytes | None) -> None:
    """Store an answer. An empty file records that the provider has no such tile."""
    try:
        store_tile(path, data or b"")
    except OSError as problem:  # a full disk must not hide a tile that is here
        logger.warning("Tile not stored: %s", problem)


def _stored(path: Path) -> tuple[bytes | None, float]:
    """A stored tile and its age in days."""
    try:
        return path.read_bytes(), (time.time() - path.stat().st_mtime) / 86400
    except OSError:
        return None, 0.0


def _serve(data: bytes, source: str, max_age: int) -> Response:
    # ``private``: a shared proxy must not hand tiles to users without access.
    return Response(
        data, content_type=_image_type(data),
        headers={
            "Cache-Control": f"private, max-age={max_age}",
            "X-Siraj-Cache": source,
            "X-Content-Type-Options": "nosniff",
        },
        direct_passthrough=True,
    )


def _enlarge(data: bytes, levels: int, x: int, y: int) -> bytes | None:
    """The part of a larger tile that covers tile ``x``, ``y`` this many levels deeper."""
    parts = 1 << levels
    buffer = io.BytesIO()
    try:
        with Image.open(io.BytesIO(data)) as image:
            side = image.width / parts
            left, top = x % parts * side, y % parts * side
            photo = image.format == "JPEG"
            image.convert("RGB" if photo else "RGBA").resize(
                (ENLARGED, ENLARGED), Image.Resampling.BICUBIC, box=(left, top, left + side, top + side),
            ).save(buffer, "JPEG" if photo else "PNG")
    except (OSError, ValueError, UnidentifiedImageError):
        return None  # a damaged file on disk
    return buffer.getvalue()


def _packed(layer: str, variant: str, z: int, x: int, y: int) -> bytes | None:
    if variant != "base" or layer not in PACKS:
        return None
    return local_maps.packed_tile(PACKS[layer], z, x, y)


def _substitute(layer: str, variant: str, folder: Path, z: int, x: int, y: int) -> bytes:
    """The best that the bench can show without the provider."""
    spec, folders = layers()[layer], [folder]
    if spec.get("needs_date"):  # an older picture of the same place
        folders += sorted((other for other in folder.parent.glob("*")
                           if _DATE.match(other.name) and other != folder), reverse=True)
    for levels in range(min(_ENLARGE, z) + 1):
        tile = (z - levels, x >> levels, y >> levels)
        found = [_packed(layer, variant, *tile)]
        found += [_stored(place / str(tile[0]) / str(tile[1]) / f"{tile[2]}.{spec['ext']}")[0] for place in folders]
        for data in filter(None, found):
            larger = _enlarge(data, levels, x, y)
            if larger:
                return larger
    return _EMPTY_PNG if variant == "overlay" else local_map.draw(z, x, y)


def _resolve_layer(name: str, s: frappe._dict):
    """Return (base_layer_name, variant) for a request like 'hybrid_labels'."""
    variant = "base"
    base = name
    if name.endswith("_labels"):
        base = name[: -len("_labels")]
        variant = "overlay"
    if base not in LAYERS:
        frappe.throw("Unknown layer", frappe.DoesNotExistError)
    if not s[_ENABLE_FLAG[base]]:
        frappe.throw("Layer disabled", frappe.PermissionError)
    if variant == "overlay" and "overlay_url" not in LAYERS[base]:
        frappe.throw("Layer has no overlay", frappe.DoesNotExistError)
    return base, variant


def _provider(name: str, s: frappe._dict) -> dict:
    """Whether new tiles of a layer can come in; if not, why and for how long."""
    if name == LOCAL:
        return {"state": "ready"}
    spec = layers()[name]
    if not s.allow_fetch:
        return {"state": "disabled", "text": frappe._("Geo Settings do not allow new map tiles.")}
    if spec.get("needs_key") and not s.get(spec["key_field"]):
        return {"state": "disabled", "text": frappe._("This map needs a key in Geo Settings.")}
    known = connectivity.state(urlsplit(spec["url"]).hostname)
    if known["state"] in ("ready", "unknown"):
        return {"state": "ready"}
    text = connectivity.reason_text(known["reason"])
    if known["state"] == "disabled":
        return {"state": "disabled", "text": text}
    wait = known["retry_at"] - time.time()  # after that, one request finds out whether the provider is back
    return {"state": "paused" if wait > 0 else "trying", "text": text, "retry_in": max(1, round(wait))}


def _attribution(name: str, spec: dict) -> str:
    """The provider, and the source of the map pack if there is one."""
    pack = local_maps.pack(PACKS[name]) if name in PACKS else None
    source = frappe.utils.sanitize_html(pack["attribution"], always_sanitize=True) if pack else ""
    return " · ".join(filter(None, (spec["attribution"], source)))


def _choice(s: frappe._dict) -> list[dict]:
    """The layers that the maps of this site offer, the default one first."""
    offered = [{
        "key": name, "label": spec["label"], "attribution": _attribution(name, spec),
        "minZoom": spec["min_zoom"], "maxZoom": spec["max_zoom"], "overlay": "overlay_url" in spec,
    } for name, spec in _enabled_layers(s).items()]
    offered.append({"key": LOCAL, "label": frappe._("Local map"), "attribution": local_map.attribution(),
                    "minZoom": 0, "maxZoom": 19, "overlay": False})
    first = next((name for name in (s.default_layer, "standard") if name in {row["key"] for row in offered}), LOCAL)
    return sorted(offered, key=lambda row: row["key"] != first)


def boot() -> list[str]:
    """The names of the layers, for the address of Frappe's own map controls."""
    return [row["key"] for row in _choice(_settings())]


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=600, seconds=60, ip_based=False, user_based=True)
def active_layer():
    """The layers that a map offers. The first one is the choice of Geo Settings."""
    _authz()
    return {"layers": _choice(_settings())}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=600, seconds=60, ip_based=False, user_based=True)
def provider(layer):
    """The state of a layer's provider, for a map that shows substitutes."""
    _authz()
    s = _settings()
    return _provider(layer if layer == LOCAL else _resolve_layer(layer, s)[0], s)


def _enabled_layers(s) -> dict[str, dict]:
    return {name: spec for name, spec in layers().items()
            if s[_ENABLE_FLAG[name]] and (not spec.get("needs_key") or s.get(spec["key_field"]))}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=300, seconds=60)
def cache_stats():
    """Return on-disk cache size + tile count (for Geo Settings UI)."""
    _authz()
    if not frappe.has_permission("Geo Settings", "write"):
        frappe.throw("Admin only", frappe.PermissionError)
    count = size = 0
    for _directory, tiles in _walk():
        count += len(tiles)
        size += sum(stat.st_size for _path, stat in tiles)
    return {"count": count, "size_mb": round(size / (1024 * 1024), 2)}


@frappe.whitelist(methods=["POST"])
def cache_purge():
    """Delete all cached tiles (admin only)."""
    _authz()
    if not frappe.has_permission("Geo Settings", "write"):
        frappe.throw("Admin only", frappe.PermissionError)
    import shutil
    root = _cache_root()
    for child in root.iterdir():
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            try:
                child.unlink()
            except OSError:
                pass
    return {"ok": True}


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=2400, seconds=60, ip_based=False, user_based=True)
def tile(layer, z, x, y):
    """One map tile. The module text tells where it comes from."""
    _authz()
    s = _settings()
    base, variant = (LOCAL, "base") if layer == LOCAL else _resolve_layer(layer, s)
    if not _valid_coord(z, x, y):
        frappe.throw("Invalid tile coordinate", frappe.ValidationError)
    z, x, y = int(z), int(x), int(y)
    if base == LOCAL:
        return _serve(local_map.draw(z, x, y), "LOCAL", 300)
    packed = _packed(base, variant, z, x, y)
    if packed:
        return _serve(packed, "PACK", 3600)
    spec = layers()[base]
    path = _cache_path(base, z, x, y, spec["ext"], cache_variant(spec, s, variant))
    stored, age = _stored(path)
    if stored and age < s.cache_days:
        return _serve(stored, "HIT", 7 * 86400)
    max_age = 60
    known_missing = stored == b"" and age < s.cache_days
    in_range = spec["min_zoom"] <= z <= spec["max_zoom"]
    if in_range and not known_missing and _provider(base, s)["state"] in ("ready", "trying"):
        try:
            data = connectivity.fetch_and_keep(
                tile_url(spec, s, variant, z, x, y), partial(_keep, path, frappe.logger("siraj.tile_cache")),
                patience=_PATIENCE, **fetch_options())
            if data:
                return _serve(data, "MISS", 7 * 86400)
        except connectivity.Pending:
            max_age = 1  # the tile is on its way: the map asks again in a moment
        except connectivity.Unavailable:
            pass
    if stored:
        return _serve(stored, "HIT", 3600)  # better an old tile than none
    return _serve(_substitute(base, variant, path.parents[2], z, x, y), "LOCAL", max_age)


def _walk():
    """The folders of the cache and the files in each."""
    root = _cache_root()
    for directory, _folders, names in os.walk(root):
        files = []
        for name in names:
            path = os.path.join(directory, name)
            try:
                files.append((path, os.stat(path)))
            except OSError:
                continue
        yield Path(directory).relative_to(root).parts, files


def prune_cache() -> int:
    """Daily job: delete the oldest tiles beyond the size limit of Geo Settings.

    Areas that were downloaded in advance are kept, and nothing is deleted while
    fetching is off, because such a site cannot download a tile again.
    """
    s = _settings()
    limit = s.cache_mb * 1024 * 1024
    packed = {layer: _manifest_depth(layer) for layer in LAYERS}
    count, total, tiles = 0, 0, []
    for parts, files in _walk():
        depth = packed.get(parts[0]) if len(parts) == 4 else None
        for path, stat in files:
            count += 1
            total += stat.st_size
            if depth is None or int(parts[2]) > depth:
                tiles.append((stat.st_mtime, stat.st_size, path))
    removed = 0
    for _mtime, size, path in sorted(tiles) if s.allow_fetch and connectivity.enabled() else []:
        if total <= limit:
            break
        try:
            os.unlink(path)
        except OSError:
            continue
        total -= size
        removed += 1
    frappe.db.set_single_value("Geo Settings", {
        "tile_cache_count": count - removed, "tile_cache_size_mb": round(total / (1024 * 1024), 2),
    }, update_modified=False)
    return removed
