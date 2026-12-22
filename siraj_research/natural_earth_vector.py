"""Natural Earth Vector pack management — provision, manifest, serve.

Natural Earth publishes the world's cultural + physical geography as vector
GeoJSON at three scales (1:10m / 1:50m / 1:110m; see
``siraj_research.natural_earth_catalog``). This module turns that public-domain
dataset into a *site-local pack*:

Pack layout (site private storage)
---------------------------------
``<site>/private/natural_earth_vector/<scale>/<layer>.geojson``
``<site>/private/natural_earth_vector/manifest.json``
``<site>/private/natural_earth_vector/natural_earth_vector.zip``

The 1:110m tier is additionally *bundled* in the app under
``public/natural_earth/110m`` so a fresh install renders a full offline vector
basemap with zero provisioning. The 50m and 10m tiers are provisioned by the
``Natural Earth Vector Pack`` admin DocType, either by fetching the dataset
from the canonical GitHub mirror (git protocol, no API rate limits) or by
copying from an admin-supplied local mirror directory (air-gapped sites).

A download goes file by file. Each file is checked against the content id that
the source names for it and then replaces the old one at once, so an interrupted
run leaves a usable pack and the next run fetches only what is still missing.

Everything is public-domain map data; serving is unauthenticated like the
existing tile cache, and no privacy-sensitive data is involved.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from collections.abc import Callable
from pathlib import Path

import frappe

from siraj_research.natural_earth_catalog import (
    DATA_VERSION,
    SOURCE_REF,
    SOURCE_REPO,
    get_layer,
    layers_for_scale,
    scale_for_zoom,
)

PACK_DIRNAME = "natural_earth_vector"
BUNDLED_SCALE = "110m"
MANIFEST_NAME = "manifest.json"
ZIP_NAME = "natural_earth_vector.zip"

PROVISION_SOURCES = ("git_clone", "local_mirror")
SOURCE_URL = f"https://github.com/{SOURCE_REPO}.git"

#: git waits for ever by default, for a password as well as for a dead connection.
_GIT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_HTTP_LOW_SPEED_LIMIT": "2000", "GIT_HTTP_LOW_SPEED_TIME": "30"}
#: Seconds until the next try after a file did not arrive.
_RETRY_AFTER = (5, 20, 60, 180)


class NaturalEarthPackError(Exception):
    """Raised for invalid pack operations (bad manifest, unsafe paths, …)."""


# ---------------------------------------------------------------------------
# Path helpers
# ---------------------------------------------------------------------------

def _site_root() -> Path:
    return Path(frappe.get_site_path()).resolve()


def pack_root() -> Path:
    return _site_root() / "private" / PACK_DIRNAME


def bundled_root() -> Path:
    # Bundled assets ship in the app public/ (sibling of the package dir).
    # frappe.local.app_path equals frappe.get_app_path(app) — the package
    # root — but is unset outside a request context. get_app_path() resolves
    # the same directory and works during run-tests / CLI too, so the bundled
    # 110m tier is found without a request.
    return Path(frappe.get_app_path(
        "siraj_research", "public", "natural_earth", BUNDLED_SCALE)).resolve()


def manifest_path() -> Path:
    return pack_root() / MANIFEST_NAME


def zip_path() -> Path:
    return pack_root() / ZIP_NAME


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _require_catalog_file(name: str) -> str:
    """Validate a layer file name against the catalog (path-traversal guard)."""
    layer = get_layer(name)
    if not layer:
        raise NaturalEarthPackError(f"Unknown Natural Earth layer: {name}")
    return name


# ---------------------------------------------------------------------------
# Bundled tier (ships in the app)
# ---------------------------------------------------------------------------

def bundled_manifest() -> dict:
    """Manifest for the bundled 1:110m tier (no pack required)."""
    root = bundled_root()
    layers = {}
    total = 0
    if root.is_dir():
        for path in sorted(root.glob("*.geojson")):
            data = path.read_bytes()
            meta = get_layer(path.name) or {}
            layers[path.name] = {
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "scale": meta.get("scale", BUNDLED_SCALE),
                "category": meta.get("category", "cultural"),
                "kind": meta.get("kind", "general"),
                "description": meta.get("description", ""),
                "source": "bundle",
            }
            total += len(data)
    return {
        "name": "natural_earth_vector",
        "kind": "bundle",
        "scale": BUNDLED_SCALE,
        "source": {"repo": SOURCE_REPO, "ref": SOURCE_REF, "data_version": DATA_VERSION,
                   "license": "public domain"},
        "layers": layers,
        "stats": {"file_count": len(layers), "total_bytes": total},
    }


# ---------------------------------------------------------------------------
# Pack manifest
# ---------------------------------------------------------------------------

def empty_manifest(scales) -> dict:
    return {
        "name": "natural_earth_vector",
        "kind": "pack",
        "created": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "scales": sorted(scales),
        "source": {"repo": SOURCE_REPO, "ref": SOURCE_REF, "data_version": DATA_VERSION,
                   "license": "public domain"},
        "layers": {},
        "stats": {"file_count": 0, "total_bytes": 0},
    }


def validate_manifest(manifest: dict) -> dict:
    """Structural validation of a pack manifest; raises on problems."""
    if not isinstance(manifest, dict):
        raise NaturalEarthPackError("Manifest must be a JSON object")
    for key in ("name", "scales", "layers", "stats", "source"):
        if key not in manifest:
            raise NaturalEarthPackError(f"Manifest missing key: {key}")
    scales = manifest.get("scales") or []
    if not set(scales).issubset({"10m", "50m", "110m"}):
        raise NaturalEarthPackError("Manifest declares unknown scales")
    layers = manifest.get("layers") or {}
    if not isinstance(layers, dict):
        raise NaturalEarthPackError("Manifest layers must be an object")
    for name, meta in layers.items():
        _require_catalog_file(name)
        if not isinstance(meta, dict) or "sha256" not in meta:
            raise NaturalEarthPackError(f"Manifest layer {name} lacks sha256")
    stats = manifest.get("stats") or {}
    if stats.get("file_count") != len(layers):
        raise NaturalEarthPackError("Manifest stats.file_count does not match layers")
    return manifest


def read_manifest() -> dict | None:
    path = manifest_path()
    if not path.is_file():
        return None
    try:
        manifest = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        raise NaturalEarthPackError(f"Unreadable pack manifest: {exc}") from exc
    return validate_manifest(manifest)


def write_manifest(manifest: dict) -> None:
    manifest = validate_manifest(manifest)
    pack_root().mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, indent=2, sort_keys=True).encode()
    _replace(manifest_path(), lambda handle: handle.write(text))


# ---------------------------------------------------------------------------
# Provisioning
# ---------------------------------------------------------------------------

def _replace(path: Path, write: Callable) -> None:
    """Write a file beside ``path`` and move it there: readers never see half of it."""
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as handle:
        try:
            write(handle)
            handle.close()
            os.replace(handle.name, path)
        except BaseException:
            handle.close()
            Path(handle.name).unlink(missing_ok=True)
            raise


def _hash_file(path: Path, digest) -> str:
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _content_id(path: Path) -> str | None:
    """The id that git gives the content of a file."""
    if path.is_symlink() or not path.is_file():
        return None
    return _hash_file(path, hashlib.sha1(b"blob %d\0" % path.stat().st_size, usedforsecurity=False))


def _git(*arguments, timeout: int, stdout=subprocess.PIPE) -> str:
    try:
        done = subprocess.run(["git", *map(str, arguments)], stdin=subprocess.DEVNULL, stdout=stdout,
                              stderr=subprocess.PIPE, timeout=timeout, env={**os.environ, **_GIT_ENV})
    except FileNotFoundError:
        raise NaturalEarthPackError("git is not installed on this server") from None
    except subprocess.TimeoutExpired:
        raise NaturalEarthPackError("The download server does not answer") from None
    if done.returncode:
        lines = done.stderr.decode(errors="replace").strip().splitlines()
        raise NaturalEarthPackError(lines[-1] if lines else "git failed")
    return (done.stdout or b"").decode()


class _Download:
    """The files at the source. The clone holds only their names until one is asked for."""

    def __init__(self, folder: Path):
        self.folder = folder
        _patiently(self._clone)
        listing = _git("-C", folder, "ls-tree", "HEAD", "geojson/", timeout=60)
        self.ids = {}
        for line in listing.splitlines():
            details, path = line.split("\t")
            self.ids[Path(path).name] = details.split()[2]

    def _clone(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)
        _git("clone", "--quiet", "--depth", "1", "--filter=blob:none", "--no-checkout", SOURCE_URL,
             self.folder, timeout=300)

    def store(self, name: str, target: Path) -> bool:
        """Bring ``target`` up to date. False if the source has no such file."""
        wanted = self.ids.get(name)
        if not wanted:
            return False
        if _content_id(target) != wanted:
            _patiently(lambda: _replace(target, lambda handle: self._write(wanted, handle)))
        return True

    def _write(self, wanted: str, handle) -> None:
        _git("-C", self.folder, "cat-file", "blob", wanted, timeout=1800, stdout=handle)
        if _content_id(Path(handle.name)) != wanted:
            raise NaturalEarthPackError("A file arrived damaged")


def _patiently(step: Callable) -> None:
    """Repeat a step over a connection that comes and goes."""
    for pause in (*_RETRY_AFTER, None):
        try:
            return step()
        except NaturalEarthPackError:
            if pause is None:
                raise
            time.sleep(pause)


class _Mirror:
    """The files of a directory that an administrator copied to the site."""

    def __init__(self, folder: Path):
        self.folder = folder

    def store(self, name: str, target: Path) -> bool:
        source = _fetch_file(self.folder, name)
        if source is None:
            return False
        with open(source, "rb") as handle:
            start = handle.read(1)
            handle.seek(-min(16, source.stat().st_size), os.SEEK_END)
            if start != b"{" or not handle.read().rstrip().endswith(b"}"):
                raise NaturalEarthPackError(f"{name} in the mirror directory is incomplete")
            handle.seek(0)
            _replace(target, lambda out: shutil.copyfileobj(handle, out))
        return True


def _fetch_file(mirror: Path, name: str) -> Path | None:
    """Locate a catalog layer inside the mirror, rejecting symlink escapes."""
    root = mirror.resolve()
    rel = Path("geojson") / name
    candidate = mirror / rel
    candidates = [candidate] if candidate.is_file() else list(mirror.rglob(name))
    for source in candidates:
        try:
            resolved = source.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if not _is_within(resolved, root):
            raise NaturalEarthPackError("Mirror layer resolves outside the mirror directory")
        if not resolved.is_file():
            continue
        return resolved
    return None


def provision_pack(scales, layers=None, source="git_clone", mirror_path=None,
                   progress: Callable[[int, int], None] | None = None) -> dict:
    """Add Natural Earth layers to the pack, or bring them up to date.

    Parameters
    ----------
    scales: iterable of scale codes to provision ("10m", "50m", "110m").
    layers: optional explicit layer names; defaults to the full catalog for
        the requested scales.
    source: "git_clone" (default, fetch from the canonical GitHub mirror) or
        "local_mirror" (copy from an admin-supplied directory).
    mirror_path: directory used when ``source == "local_mirror"``.
    progress: called with the number of finished and of requested layers.

    Returns the written manifest. Raises ``NaturalEarthPackError`` on failure;
    the layers that were finished before stay in the pack.
    """
    scales = [s for s in scales if s in ("10m", "50m", "110m")]
    if not scales:
        raise NaturalEarthPackError("No valid scales requested")
    if layers:
        wanted = [_require_catalog_file(n) for n in layers]
    else:
        wanted = [layer["file"] for scale in scales for layer in layers_for_scale(scale)]

    root = pack_root()
    root.mkdir(parents=True, exist_ok=True)
    needed = sum((get_layer(name) or {}).get("bytes", 0) for name in wanted if not (root / name).is_file())
    if shutil.disk_usage(root).free < needed * 1.5:  # the ZIP archive needs room as well
        raise NaturalEarthPackError(
            f"Not enough free disk space: {needed * 1.5 / 1e6:,.0f} MB are needed")

    if source == "local_mirror":
        if not mirror_path:
            raise NaturalEarthPackError("local_mirror provisioning needs mirror_path")
        path = Path(mirror_path).resolve()
        if not _is_within(path, _site_root()):
            raise NaturalEarthPackError("Mirror directory must live inside the site")
        if not path.is_dir():
            raise NaturalEarthPackError(f"Mirror directory not found: {mirror_path}")
        return _provision(_Mirror(path), root, wanted, scales, progress)
    if source == "git_clone":
        with tempfile.TemporaryDirectory(prefix="_clone-", dir=root) as folder:
            return _provision(_Download(Path(folder) / "source"), root, wanted, scales, progress)
    raise NaturalEarthPackError(f"Unknown provision source: {source}")


def _provision(source: _Download | _Mirror, root: Path, wanted: list[str], scales: list[str],
               progress: Callable[[int, int], None] | None) -> dict:
    """Store the layers one by one, then announce the scales and build the archive."""
    try:
        manifest = read_manifest() or empty_manifest([])
    except NaturalEarthPackError:  # damaged: the files themselves are checked below
        manifest = empty_manifest([])
    missing = []
    for number, name in enumerate(wanted):
        try:
            found = source.store(name, root / name)
        except NaturalEarthPackError as problem:
            write_manifest(manifest)
            raise NaturalEarthPackError(
                f"Stopped after {number} of {len(wanted)} layers: {problem}. "
                "The finished layers are kept; run it again to continue.") from problem
        if not found:
            missing.append(name)
            continue
        meta = get_layer(name) or {}
        manifest["layers"][name] = {
            "sha256": _hash_file(root / name, hashlib.sha256()),
            "bytes": (root / name).stat().st_size,
            "scale": meta.get("scale", ""),
            "category": meta.get("category", "cultural"),
            "kind": meta.get("kind", "general"),
            "description": meta.get("description", ""),
            "source": "pack",
        }
        manifest["stats"] = {
            "file_count": len(manifest["layers"]),
            "total_bytes": sum(m["bytes"] for m in manifest["layers"].values()),
        }
        if progress:
            progress(number + 1, len(wanted))
    if len(missing) == len(wanted):
        raise NaturalEarthPackError("No layers could be provisioned from the mirror")

    # Maps choose a scale from this list, so it names only scales that are complete.
    manifest["scales"] = sorted({*manifest["scales"], *scales})
    manifest["missing"] = missing
    manifest["created"] = dt.datetime.now(dt.UTC).isoformat(timespec="seconds")
    write_manifest(manifest)
    build_zip(manifest)
    return manifest


def build_zip(manifest: dict | None = None) -> Path | None:
    """Compile the provisioned pack into the offline ZIP archive."""
    manifest = manifest or read_manifest()
    if not manifest:
        return None
    root = pack_root()

    def write(handle):
        with zipfile.ZipFile(handle, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, indent=2, sort_keys=True))
            for name in sorted(manifest["layers"]):
                if (root / name).is_file():
                    archive.write(root / name, arcname=name)

    _replace(zip_path(), write)
    return zip_path()


# ---------------------------------------------------------------------------
# Availability + serving
# ---------------------------------------------------------------------------

def available_scales() -> list:
    """Scales with data available (bundled 110m always; pack tiers if ready)."""
    scales = {BUNDLED_SCALE}
    manifest = read_manifest()
    if manifest:
        scales.update(manifest.get("scales") or [])
    return sorted(scales)


def available_layers(scale: str | None = None) -> list:
    """Catalog layers available on the server, merged pack + bundle.

    Returns entries with ``name``, ``scale``, ``source`` ("bundle"/"pack")
    and catalog metadata.
    """
    bundle = bundled_manifest().get("layers", {})
    manifest = read_manifest()
    pack = manifest.get("layers", {}) if manifest else {}
    result = []
    for name, meta in sorted({**bundle, **pack}.items()):
        if scale and meta.get("scale") != scale:
            continue
        catalog = get_layer(name) or {}
        result.append({
            "name": name,
            "scale": meta.get("scale"),
            "source": meta.get("source", "pack"),
            "category": catalog.get("category", meta.get("category")),
            "kind": catalog.get("kind", meta.get("kind")),
            "description": catalog.get("description", meta.get("description")),
            "bytes": meta.get("bytes"),
            "sha256": meta.get("sha256"),
        })
    return result


def layer_file_path(name: str) -> Path | None:
    """Resolve a layer file on disk (pack first, then bundle)."""
    name = _require_catalog_file(name)
    pack = pack_root() / name
    if pack.is_file() and _is_within(pack, pack_root()):
        return pack
    bundled = bundled_root() / name
    if bundled.is_file() and _is_within(bundled, bundled_root()):
        return bundled
    return None


def read_layer(name: str) -> str | None:
    """Return the GeoJSON text for a layer, or None when unavailable."""
    path = layer_file_path(name)
    if path is None:
        return None
    return path.read_text()


def layer_etag(name: str) -> str | None:
    path = layer_file_path(name)
    if path is None:
        return None
    return f"ne-{name}:{path.stat().st_size}:{int(path.stat().st_mtime_ns)}"


def scale_for_zoom_with_fallback(zoom: float) -> str:
    """Scale tier for a zoom, falling back to the finest *available* tier."""
    wanted = scale_for_zoom(zoom)
    available = set(available_scales())
    if wanted in available:
        return wanted
    for candidate in ("10m", "50m", "110m"):
        if candidate in available:
            return candidate
    return wanted


def pack_stats() -> dict:
    manifest = read_manifest()
    bundle = bundled_manifest()
    return {
        "pack_ready": manifest is not None,
        "pack_scales": (manifest or {}).get("scales", []),
        "pack_layers": (manifest or {}).get("stats", {}).get("file_count", 0),
        "pack_bytes": (manifest or {}).get("stats", {}).get("total_bytes", 0),
        "zip_ready": zip_path().is_file() if manifest else False,
        "bundle_scale": BUNDLED_SCALE,
        "bundle_layers": bundle.get("stats", {}).get("file_count", 0),
        "bundle_bytes": bundle.get("stats", {}).get("total_bytes", 0),
        "available_scales": available_scales(),
    }
