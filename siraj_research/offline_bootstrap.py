"""Prepare a site for the time without internet (*Geo Settings → Prepare offline use*).

SIRAJ works without a connection in any case. This makes it work better:

1. Local steps, which need no connection: import the boundaries that the app
   contains, create the hierarchy records of the active dataset, and build the
   package with which browsers resolve coordinates themselves.
2. Downloads, if *Allow downloads* is on: the geospatial libraries, and the map
   tiles of the area for providers that permit to fetch an area in advance.

Everything is kept on the site. A run that was interrupted continues where it
stopped, and what is there already is not fetched again. The settings stay as they
are, except that a site without an active boundary dataset gets the detailed one of
the app. Use ``lock=True`` to switch on *Work offline* at the end.
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import math
import subprocess
import sys
import tempfile
import time
from pathlib import Path

try:  # pragma: no cover - exercised inside a bench
    import frappe
except Exception:  # pragma: no cover - pure tests
    frappe = None

try:  # pragma: no cover - pure tests use only the math helpers
    from siraj_research import connectivity, tile_cache
except Exception:  # pragma: no cover
    connectivity = tile_cache = None


# Web Mercator's full vertical extent: a "world" pack is this rectangle.
WORLD_BBOX = (-85.05112878, -180.0, 85.05112878, 180.0)
# Tiles that one run may fetch per layer. The world at zoom 9 is 349 525 tiles
# per layer: days of downloading and tens of GB. Refusing by default turns a typo
# into a message; allow_huge=True is the explicit override.
MAX_TILE_BUDGET = 250_000
BOOTSTRAP_ADMIN_ROLES = ("System Manager", "SIRAJ Administrator")
BOOTSTRAP_JOB_ID = "siraj_offline_bootstrap"
MIN_BOOTSTRAP_ZOOM = 0
MAX_BOOTSTRAP_ZOOM = 14
#: How often a download waits for a lost connection before the run gives up. The
#: waits are those of ``connectivity.PAUSES``: about nine minutes together.
_ATTEMPTS = 5


def _clamp_max_zoom(max_zoom: int | str | None) -> int:
    try:
        z = int(11 if max_zoom is None else max_zoom)
    except (TypeError, ValueError):
        z = 11
    return max(MIN_BOOTSTRAP_ZOOM, min(MAX_BOOTSTRAP_ZOOM, z))


def _require_admin() -> None:
    user = getattr(getattr(frappe, "session", None), "user", None) or "Guest"
    if user == "Administrator":
        return
    if user == "Guest" or set(frappe.get_roles(user)).isdisjoint(BOOTSTRAP_ADMIN_ROLES):
        frappe.throw(
            frappe._("Administrator role required for offline bootstrap."),
            frappe.PermissionError,
        )


def _folder() -> Path:
    return Path(frappe.get_site_path("private", "offline-cache"))


def progress_path() -> Path:
    return _folder() / "bootstrap-progress.json"


def emit(stage: str, message: str, **extra) -> None:
    """Report progress immediately to the terminal and a tail-able file."""
    record = {"at": dt.datetime.now().isoformat(timespec="seconds"),
              "stage": stage, "message": message, **extra}
    print(f"[SIRAJ offline] {stage}: {message}", flush=True)
    try:
        path = progress_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
    except OSError:
        pass  # a full disk is reported by the step that needs it


class BootstrapStopped(RuntimeError):
    """An administrator asked to stop."""


def _ensure_db() -> bool:
    """Reconnect if the database dropped the connection during a long download."""
    try:
        frappe.db.sql("select 1")
        return True
    except Exception:
        pass
    try:
        frappe.connect()
        frappe.db.sql("select 1")
        return True
    except Exception:
        return False


def stop_requested() -> bool:
    """Whether somebody pressed Stop since the job began."""
    for attempt in (1, 2):
        try:
            # Without the commit, the job reads the snapshot of its transaction and
            # never sees what an administrator changes meanwhile.
            frappe.db.commit()
            return bool(frappe.db.get_single_value("Geo Settings", "bootstrap_stop_requested", cache=False))
        except Exception:
            if attempt == 2 or not _ensure_db():
                return False


def check_stop(stage: str) -> None:
    """Leave at a safe point if an administrator pressed Stop."""
    if stop_requested():
        emit(stage, "STOP requested from Geo Settings", level="warning")
        raise BootstrapStopped("Stopped by administrator from Geo Settings")


def _set_status(*, commit: bool = True, **values) -> None:
    """Record the state of the run. This never fails the run that reports it.

    ``commit=False`` is for requests, which Frappe commits itself. The job
    commits, so that the form can show the state while it runs.
    """
    for attempt in (1, 2):
        try:
            frappe.db.set_single_value("Geo Settings", values, update_modified=False)
            if commit:
                frappe.db.commit()
            return
        except Exception as exc:
            if attempt == 2 or not _ensure_db():
                print(f"[SIRAJ offline] warning: could not record {values}: {exc}", file=sys.stderr)
                return


def _step(stage: str, fn, **kwargs) -> dict:
    """Run one step. If it fails, the others still run."""
    emit(stage, "starting")
    try:
        check_stop(stage)
        result = fn(**kwargs)
    except BootstrapStopped:
        raise
    except Exception as exc:
        emit(stage, f"FAILED: {exc}", level="error")
        frappe.log_error(title=f"Offline preparation: {stage}", message=frappe.get_traceback())
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    emit(stage, "finished", ok=result.get("ok", True))
    return result


# ---------------------------------------------------------------------------
# Area and size of a download
# ---------------------------------------------------------------------------
def dataset_bbox(dataset: str | None) -> tuple[float, float, float, float] | None:
    """South, west, north and east of all units of a dataset, or None."""
    if not dataset:
        return None
    from frappe.query_builder.functions import Max, Min

    unit = frappe.qb.DocType("Admin Boundary")
    area = (
        frappe.qb.from_(unit)
        .select(Min(unit.bbox_min_lat), Min(unit.bbox_min_lon), Max(unit.bbox_max_lat), Max(unit.bbox_max_lon))
        .where((unit.dataset == dataset) & (unit.bbox_min_lon < unit.bbox_max_lon))
    ).run()[0]
    return None if None in area else tuple(float(value) for value in area)


def _lon_to_x(lon: float, z: int) -> int:
    n = 2 ** z
    return max(0, min(n - 1, int((lon + 180.0) / 360.0 * n)))


def _lat_to_y(lat: float, z: int) -> int:
    n = 2 ** z
    lat = max(-85.05112878, min(85.05112878, lat))
    value = (1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n
    return max(0, min(n - 1, int(value)))


def tile_range(bbox: tuple[float, float, float, float], z: int):
    lat_min, lon_min, lat_max, lon_max = bbox
    x0, x1 = _lon_to_x(lon_min, z), _lon_to_x(lon_max, z)
    y0, y1 = _lat_to_y(lat_max, z), _lat_to_y(lat_min, z)
    return range(x0, x1 + 1), range(y0, y1 + 1)


def plan_tiles(bbox, max_zoom: int, layers: int = 1) -> dict:
    """Count what a run would download, before downloading any of it."""
    per_zoom = {}
    for z in range(MIN_BOOTSTRAP_ZOOM, int(max_zoom) + 1):
        xs, ys = tile_range(tuple(bbox), z)
        per_zoom[z] = len(xs) * len(ys)
    total = sum(per_zoom.values())
    return {"bbox": tuple(bbox), "max_zoom": int(max_zoom), "per_zoom": per_zoom,
            "per_layer": total, "layers": layers, "total": total * layers}


def largest_zoom(bbox) -> int:
    """The deepest zoom of an area that one run may fetch."""
    return max((zoom for zoom in range(MIN_BOOTSTRAP_ZOOM, MAX_BOOTSTRAP_ZOOM + 1)
                if plan_tiles(bbox, zoom)["per_layer"] <= MAX_TILE_BUDGET), default=MIN_BOOTSTRAP_ZOOM)


def _assert_tile_budget(bbox, max_zoom: int, allow_huge: bool = False) -> dict:
    """Refuse a run whose tile count is past what one pass can realistically do."""
    plan = plan_tiles(bbox, max_zoom)
    if plan["per_layer"] > MAX_TILE_BUDGET and not allow_huge:
        frappe.throw(
            frappe._("Zoom {0} of this area needs {1} map tiles per layer, and one run may fetch {2}.").format(
                plan["max_zoom"], f"{plan['per_layer']:,}", f"{MAX_TILE_BUDGET:,}")
            + " " + frappe._("The largest zoom for this area is {0}.").format(largest_zoom(bbox)),
            frappe.ValidationError)
    return plan


def download_layers() -> list[str]:
    """The enabled layers whose provider permits to fetch an area in advance."""
    s, catalog = tile_cache._settings(), tile_cache.layers()
    names = [name for name, spec in tile_cache._enabled_layers(s).items() if spec.get("download")]
    return names + [f"{name}_labels" for name in names if "overlay_url" in catalog[name]]


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------
def _pip(*arguments) -> tuple[bool, str]:
    """Run pip until it ends or an administrator stops the run."""
    command = [sys.executable, "-m", "pip", "--disable-pip-version-check", *map(str, arguments)]
    with tempfile.TemporaryFile("w+", encoding="utf-8") as output:
        process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT)
        try:
            while True:
                try:
                    process.wait(timeout=1)
                    break
                except subprocess.TimeoutExpired:
                    check_stop("wheels")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        output.seek(0)
        return process.returncode == 0, output.read()[-1000:]


def wheels_path() -> Path:
    return _folder() / "wheels"


def download_python_wheels(target_dir: str | Path | None = None) -> dict:
    """Keep the geospatial libraries, so that they can be installed without a connection.

    pip decides whether the folder is complete: it plans an installation from the
    folder alone. A folder with only some of the packages is not complete.
    """
    requirements = Path(__file__).resolve().parent / "requirements-offline.txt"
    target = Path(target_dir) if target_dir else wheels_path()
    target.mkdir(parents=True, exist_ok=True)
    plan = ("install", "--dry-run", "--ignore-installed", "--no-index", "--find-links", target,
            "-r", requirements)
    complete, message = _pip(*plan)
    if not complete:
        emit("wheels", f"Downloading to {target}")
        _pip("download", "--timeout", "15", "--retries", "2", "--dest", target, "-r", requirements)
        complete, message = _pip(*plan)
    return {"ok": complete, "target": str(target), "wheels": len(list(target.glob("*.whl"))),
            **({} if complete else {"error": message.strip().splitlines()[-1:] or ["pip failed"]})}


def _fetch_patiently(url: str) -> bytes | None:
    """Like ``connectivity.fetch``, but outlast a connection that comes and goes."""
    for attempt in range(_ATTEMPTS + 1):
        try:
            return connectivity.fetch(url, **tile_cache.fetch_options())
        except connectivity.Unavailable as problem:
            if attempt == _ATTEMPTS or problem.reason in ("disabled", "refused"):
                raise
            emit("tiles", f"Waiting for {problem.host}: {problem.reason}", level="warning")
            while time.time() < problem.retry_at:
                time.sleep(min(2.0, max(0.1, problem.retry_at - time.time())))
                check_stop("tiles")


def prewarm_tiles(dataset: str | None = None, max_zoom: int = 11, layers: tuple[str, ...] | None = None,
                  bbox=None, allow_huge: bool = False) -> dict:
    """Store the map tiles of an area, for the providers that permit it."""
    permitted = download_layers()
    names = [name for name in permitted if layers is None or name in layers]
    area = tuple(bbox) if bbox else dataset_bbox(dataset)
    result = {"ok": True, "bbox": area, "layers": names, "max_zoom": int(max_zoom), "written": 0, "cached": 0}
    if not names or not area:
        reason = "no enabled layer permits downloads in advance" if not names else "no area"
        emit("tiles", f"Skipped: {reason}")
        return {**result, "skipped": reason}
    _assert_tile_budget(area, max_zoom, allow_huge)
    s = tile_cache._settings()
    catalog = tile_cache.layers()
    for name in names:
        base, variant = tile_cache._resolve_layer(name, s)
        spec = catalog[base]
        folder = tile_cache.cache_variant(spec, s, variant)
        for z in range(int(spec["min_zoom"]), min(int(max_zoom), int(spec["max_zoom"])) + 1):
            xs, ys = tile_range(area, z)
            emit("tiles", f"Layer {name} zoom {z}: {len(xs) * len(ys)} tiles")
            for number, (x, y) in enumerate(itertools.product(xs, ys)):
                if number % 32 == 0:
                    check_stop("tiles")
                path = tile_cache._cache_path(base, z, x, y, spec["ext"], folder)
                if path.is_file():
                    result["cached"] += 1
                    continue
                try:
                    data = _fetch_patiently(tile_cache.tile_url(spec, s, variant, z, x, y))
                except connectivity.Unavailable as problem:
                    emit("tiles", f"Layer {name} stopped at zoom {z}: {problem.reason}. "
                                  "Run again to continue.", level="warning")
                    return {**result, "ok": False, "error": connectivity.reason_text(problem.reason)}
                tile_cache.store_tile(path, data or b"")
                result["written"] += 1
            if variant == "base":
                _write_pack_manifest(dataset, area, base, z)
    return result


def _write_pack_manifest(dataset: str | None, bbox, layer: str, zoom: int) -> None:
    """Record a zoom that is complete, so that ``tile_cache.prune_cache`` keeps its tiles."""
    manifest = tile_cache.pack_manifest()
    known = tile_cache._manifest_depth(layer)
    manifest.setdefault("layers", {})[layer] = {"max_zoom": max(zoom, -1 if known is None else known)}
    manifest.update(dataset=dataset, bbox=list(bbox),
                    updated_at=dt.datetime.now(dt.UTC).isoformat(timespec="seconds"))
    tile_cache.store_tile(tile_cache._manifest_path(), json.dumps(manifest, indent=2, sort_keys=True).encode())


def _active_dataset() -> str | None:
    return frappe.db.get_single_value("Geo Settings", "active_boundary_dataset") or None


def _import_boundaries() -> dict:
    """The world, and the six countries of the app in detail if no dataset is active."""
    from siraj_research.offline_admin import import_pack
    from siraj_research.world_pack import import_world_pack

    result = {"ok": True, "world": import_world_pack()}
    if not _active_dataset():
        result["detail"] = import_pack(activate=1, export=0)
    return result


def lock_offline_mode() -> dict:
    """Switch on *Work offline*: the site contacts no other server any more."""
    settings = frappe.get_doc("Geo Settings")
    settings.work_offline = 1
    settings.save(ignore_permissions=True)
    frappe.db.commit()
    return {"ok": True, "work_offline": 1}


def online_setup_allowed() -> bool:
    """Whether Geo Settings allow downloads, and the site may contact other servers."""
    return connectivity.enabled() and bool(frappe.db.get_single_value("Geo Settings", "online_setup_enabled"))


def prepare_offline_site(dataset: str | None = None, max_zoom: int = 11,
                         wheels: bool = True, tiles: bool = True,
                         hierarchy: bool = True, package: bool = True,
                         lock: bool = False,
                         bbox=None, world: bool = False,
                         allow_huge: bool = False) -> dict:
    """Run the local steps, then the downloads. Each can be switched off."""
    max_zoom = _clamp_max_zoom(max_zoom)
    downloads = online_setup_allowed()
    result: dict = {"dataset": dataset or _active_dataset(), "stopped": False, "online_setup_enabled": downloads}
    _set_status(bootstrap_stop_requested=0, bootstrap_running=1, bootstrap_last_status="running")
    progress_path().unlink(missing_ok=True)
    emit("start", f"Preparing {result['dataset'] or 'the site'}", max_zoom=max_zoom, downloads=downloads)
    try:
        if world:
            bbox = WORLD_BBOX
        elif bbox is not None:
            bbox = tuple(float(v) for v in bbox)
            if len(bbox) != 4 or not (bbox[0] < bbox[2] and bbox[1] < bbox[3]):
                frappe.throw("bbox must be lat_min, lon_min, lat_max, lon_max")
        area = bbox or dataset_bbox(result["dataset"])
        if tiles and downloads and area and download_layers():
            _assert_tile_budget(area, max_zoom, allow_huge)

        result["boundaries"] = _step("boundaries", _import_boundaries)
        active = _active_dataset()
        dataset = result["dataset"] = dataset or active
        if hierarchy and dataset:
            from siraj_research.geo_bulk import sync_boundary_hierarchy
            result["hierarchy"] = _step("hierarchy", sync_boundary_hierarchy,
                                        dataset_code=dataset, create_missing=True)
        if package and active:
            from siraj_research.api.geo_package import export_offline_package
            result["package"] = _step("package", export_offline_package)
        for wanted, stage, fn, arguments in (
                (wheels, "wheels", download_python_wheels, {}),
                (tiles, "tiles", prewarm_tiles, {"dataset": dataset, "max_zoom": max_zoom, "bbox": bbox,
                                                 "allow_huge": allow_huge})):
            if wanted and downloads:
                result[stage] = _step(stage, fn, **arguments)
            elif wanted:
                emit(stage, "skipped: downloads are not allowed")
                result[stage] = {"ok": True, "skipped": "downloads_not_allowed"}
        if lock:
            result["locked"] = _step("lock", lock_offline_mode)
        failed = [stage for stage, answer in result.items()
                  if isinstance(answer, dict) and (answer.get("error") or answer.get("ok") is False)]
        emit("done", "Offline preparation complete", failed=failed)
        _set_status(bootstrap_last_status="complete_with_failures" if failed else "complete")
    except BootstrapStopped as exc:
        result["stopped"] = True
        emit("stopped", str(exc), level="warning")
        _set_status(bootstrap_last_status="stopped by user")
    except Exception as exc:
        emit("error", f"Offline preparation failed: {type(exc).__name__}: {exc}", level="error")
        _set_status(bootstrap_last_status="failed")
        raise
    finally:
        _set_status(bootstrap_running=0)
    return result


def _is_bootstrap_job_active() -> bool:
    from frappe.utils.background_jobs import get_job_status

    status = get_job_status(BOOTSTRAP_JOB_ID)
    return str(getattr(status, "value", status)).lower() in ("queued", "started")


if frappe is not None:  # pragma: no cover - bench only
    @frappe.whitelist(methods=["POST"])
    def request_stop():
        """Ask the running preparation to stop at the next safe point."""
        _require_admin()
        _set_status(bootstrap_stop_requested=1, bootstrap_last_status="stop requested", commit=False)
        emit("stop", "Stop requested from Geo Settings")
        return {"stop_requested": True}

    @frappe.whitelist(methods=["POST"])
    def clear_stop():
        """Clear the stop flag before a new run."""
        _require_admin()
        _set_status(bootstrap_stop_requested=0, commit=False)
        return {"stop_requested": False}

    @frappe.whitelist(methods=["POST"])
    def run_online_setup(dataset: str | None = None, max_zoom: int = 11) -> dict:
        """Queue ``prepare_offline_site``. A second run is refused while one is active."""
        _require_admin()
        max_zoom = _clamp_max_zoom(max_zoom)
        if _is_bootstrap_job_active():
            frappe.throw(frappe._("Offline bootstrap is already running."), frappe.ValidationError)
        if online_setup_allowed() and download_layers():
            area = dataset_bbox(dataset or _active_dataset())
            if area:
                _assert_tile_budget(area, max_zoom)
        _set_status(bootstrap_stop_requested=0, bootstrap_running=1, bootstrap_last_status="queued",
                    commit=False)
        progress_path().unlink(missing_ok=True)
        emit("queued", "Waiting for a background worker")
        try:
            frappe.enqueue(
                "siraj_research.offline_bootstrap.prepare_offline_site",
                queue="long",
                timeout=7200,
                job_id=BOOTSTRAP_JOB_ID,
                deduplicate=True,
                dataset=dataset,
                max_zoom=max_zoom,
                enqueue_after_commit=True,
            )
        except Exception:
            _set_status(bootstrap_running=0, bootstrap_last_status="enqueue failed", commit=False)
            raise
        return {
            "queued": True,
            "job_id": BOOTSTRAP_JOB_ID,
            "max_zoom": max_zoom,
            "online_setup_enabled": online_setup_allowed(),
        }
