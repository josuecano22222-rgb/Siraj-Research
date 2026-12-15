"""One-shot, online-to-offline bootstrap for a SIRAJ bench.

Run ``prepare_offline_site`` once while the bench still has internet. It
downloads wheels, pre-caches map tiles for the active boundary dataset,
materialises hierarchy records, exports the browser package, then locks the
site into permanent offline mode. No later operation needs an external host.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import subprocess
import sys
import time
from pathlib import Path

try:  # pragma: no cover - exercised inside a bench
    import frappe
except Exception:  # pragma: no cover - pure tests
    frappe = None

try:  # pragma: no cover - pure tests use only the math helpers
    from siraj_research import tile_cache
except Exception:  # pragma: no cover
    tile_cache = None


DEFAULT_BBOX = (29.4, 34.2, 33.4, 35.9)  # Israel + Palestine (lat_min, lon_min, lat_max, lon_max)
# Web Mercator's full vertical extent: a "world" pack is this rectangle.
WORLD_BBOX = (-85.05112878, -180.0, 85.05112878, 180.0)
# Tiles one run may be asked to fetch per layer. The world at zoom 9 is
# 349 525 tiles per layer (1.4 M for four layers) — days of downloading and
# tens of GB. Refusing by default turns a typo into a message instead of a
# multi-day surprise; allow_huge=True is the explicit override.
MAX_TILE_BUDGET = 250_000
OFFLINE_LAYERS = ("standard", "aerial", "hybrid", "hybrid_labels")
BOOTSTRAP_ADMIN_ROLES = ("System Manager", "SIRAJ Administrator")
BOOTSTRAP_JOB_ID = "siraj_offline_bootstrap"
MIN_BOOTSTRAP_ZOOM = 0
MAX_BOOTSTRAP_ZOOM = 14


def _clamp_max_zoom(max_zoom: int | str | None) -> int:
    try:
        z = int(11 if max_zoom is None else max_zoom)
    except (TypeError, ValueError):
        z = 11
    return max(MIN_BOOTSTRAP_ZOOM, min(MAX_BOOTSTRAP_ZOOM, z))


def _require_admin() -> None:
    if frappe is None:
        return
    user = getattr(getattr(frappe, "session", None), "user", None) or "Guest"
    if user == "Administrator":
        return
    roles = set(frappe.get_roles(user))
    if user == "Guest" or roles.isdisjoint(BOOTSTRAP_ADMIN_ROLES):
        frappe.throw(
            frappe._("Administrator role required for offline bootstrap."),
            frappe.PermissionError,
        )


def progress_path() -> Path | None:
    if frappe is None:
        return None
    return Path(frappe.get_site_path("private", "offline-cache", "bootstrap-progress.json"))


def emit(stage: str, message: str, **extra) -> None:
    """Report progress immediately to the terminal and a tail-able file."""
    record = {"at": dt.datetime.now().isoformat(timespec="seconds"),
              "stage": stage, "message": message, **extra}
    line = json.dumps(record, ensure_ascii=False, default=str)
    try:
        print(f"[SIRAJ offline] {stage}: {message}", flush=True)
    except Exception:
        pass
    try:
        path = progress_path()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
    except Exception:
        pass



class BootstrapStopped(RuntimeError):
    """Raised when an administrator requests a cooperative stop."""


def _ensure_db() -> bool:
    """Make sure the Geo Settings connection is alive before touching it.

    A tile pass runs for many minutes without a single query. MariaDB drops the
    idle connection, and the *next* write raises
    ``OperationalError: (2006, 'Server has gone away')`` — which used to happen
    at the very end of a successful download, when the run records its status.
    That failure then masked the real result and left ``bootstrap_running``
    stuck at 1, blocking the next run (seen on 2026-12-04 at zoom 11 of
    OSM-IL-PS). Reconnect instead of giving up.
    """
    if frappe is None:
        return False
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


def _settings_value(field: str):
    if frappe is None:
        return None
    try:
        return frappe.db.get_value("Geo Settings", "Geo Settings", field)
    except Exception:
        if not _ensure_db():
            return None
        try:
            return frappe.db.get_value("Geo Settings", "Geo Settings", field)
        except Exception:
            return None


def stop_requested() -> bool:
    """True when Geo Settings → Stop requested has been checked."""
    if frappe is None:
        return False
    from frappe.utils import cint
    return bool(cint(_settings_value("bootstrap_stop_requested")))


def check_stop(stage: str) -> None:
    """Abort at a safe point if the administrator pressed Stop."""
    if stop_requested():
        emit(stage, "STOP requested from Geo Settings", level="warning")
        raise BootstrapStopped("Stopped by administrator from Geo Settings")


def _set_status(*, commit: bool = True, **values) -> None:
    """Record bootstrap status without ever failing the run that reports it.

    Status is bookkeeping. If the connection died during a long download, a
    raise here would replace the real outcome with a connection error (and skip
    the ``finally`` that clears ``bootstrap_running``), so retry once on a fresh
    connection and otherwise only warn.

    ``commit=False`` is for request-path callers (Invariant #3: no
    ``frappe.db.commit()`` in request paths) — Frappe commits the request
    transaction itself. Long-running workers keep the default so status
    written mid-job becomes visible to the polling Desk UI.
    """
    if frappe is None:
        return
    _ensure_db()
    for field, value in values.items():
        try:
            frappe.db.set_value("Geo Settings", "Geo Settings", field, value,
                                update_modified=False)
            continue
        except Exception as exc:
            if not _ensure_db():
                print(f"[SIRAJ offline] warning: could not record {field}: {exc}",
                      file=sys.stderr)
                continue
        try:
            frappe.db.set_value("Geo Settings", "Geo Settings", field, value,
                                update_modified=False)
        except Exception as exc:
            print(f"[SIRAJ offline] warning: could not record {field}: {exc}",
                  file=sys.stderr)
    if not commit:
        return
    try:
        frappe.db.commit()
    except Exception as exc:
        print(f"[SIRAJ offline] warning: could not commit status: {exc}",
              file=sys.stderr)


if frappe is not None:  # pragma: no cover - bench only
    @frappe.whitelist(methods=["POST"])
    def request_stop():
        """Set the cooperative stop flag from the Geo Settings button."""
        _require_admin()
        _set_status(bootstrap_stop_requested=1,
                    bootstrap_last_status="stop requested", commit=False)
        emit("stop", "Stop requested from Geo Settings")
        return {"stop_requested": True}

    @frappe.whitelist(methods=["POST"])
    def clear_stop():
        """Clear the stop flag before a new bootstrap run."""
        _require_admin()
        _set_status(bootstrap_stop_requested=0, commit=False)
        return {"stop_requested": False}


def _step(stage: str, fn, **kwargs) -> dict:
	"""Run one bootstrap stage without aborting the remaining stages."""
	emit(stage, "starting")
	try:
		check_stop(stage)
		result = fn(**kwargs)
	except BootstrapStopped:
		raise
	except Exception as exc:
		emit(stage, f"FAILED: {exc}")
		return {"error": f"{type(exc).__name__}: {exc}"}
	emit(stage, "finished")
	return result


def dataset_bbox(dataset: str | None) -> tuple[float, float, float, float]:
    """Return (lat_min, lon_min, lat_max, lon_max) for a boundary dataset."""
    if frappe is None:
        return DEFAULT_BBOX
    try:
        row = frappe.db.sql(
            """SELECT MIN(centroid_lat) AS lat_min, MIN(centroid_lon) AS lon_min,
                      MAX(centroid_lat) AS lat_max, MAX(centroid_lon) AS lon_max
               FROM `tabAdmin Boundary`
               WHERE dataset=%s AND centroid_lat IS NOT NULL AND centroid_lon IS NOT NULL""",
            (dataset,) if dataset else (),
            as_dict=True,
        )
    except Exception:
        # A failed lookup must not decide the pack: fall back to the documented
        # default rather than aborting the bootstrap (and never silently for a
        # world run, which passes an explicit bbox and never reaches this).
        return DEFAULT_BBOX
    if not row or not row[0]:
        return DEFAULT_BBOX
    r = row[0]
    try:
        values = (float(r.lat_min), float(r.lon_min), float(r.lat_max), float(r.lon_max))
        if all(math.isfinite(v) for v in values) and values[0] <= values[2] and values[1] <= values[3]:
            return values
    except (TypeError, ValueError):
        pass
    return DEFAULT_BBOX


def pack_manifest_path() -> Path:
    """Where the offline pack's real coverage is recorded."""
    base = Path(frappe.get_site_path("private")) if frappe else Path("/tmp")
    return base / "offline-cache" / "pack-manifest.json"


def _write_pack_manifest(dataset: str | None, bbox, completed: dict[str, list[int]]) -> dict:
    """Record the deepest zoom that downloaded completely, per layer.

    ``active_layer()`` reads this to set ``maxNativeZoom`` on a locked site. A
    directory name cannot stand in for it: browsing the map online leaves single
    tiles at zoom 16, and a sparse directory is not a pack. Only zooms that
    finished with zero failures are recorded, and staged runs merge by maximum
    so re-running a lower zoom never lowers the recorded depth.
    """
    path = pack_manifest_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except (OSError, ValueError):
        data = {}
    layers = dict(data.get("layers") or {})
    for layer, zooms in completed.items():
        if not zooms:
            continue
        previous = layers.get(layer)
        if isinstance(previous, dict):
            previous_depth = previous.get("max_zoom")
        elif isinstance(previous, int):
            previous_depth = previous
        else:
            previous_depth = None
        depth = max(zooms)
        if isinstance(previous_depth, int):
            depth = max(depth, previous_depth)
        layers[layer] = {"max_zoom": int(depth), "zooms": sorted(set(zooms))}
    manifest = {
        "dataset": dataset,
        "bbox": list(bbox) if bbox else None,
        "updated_at": dt.datetime.utcnow().isoformat(timespec="seconds"),
        "layers": layers,
    }
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    emit("tiles", "Pack manifest updated", path=str(path),
         depths={k: v["max_zoom"] for k, v in layers.items()})
    return manifest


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


def download_python_wheels(target_dir: str | Path | None = None) -> dict:
    """Download pinned optional dependencies into a local wheel directory."""
    app = Path(frappe.get_app_path("siraj_research")) if frappe else Path(__file__).resolve().parent
    requirements = app / "requirements-offline.txt"
    target = Path(target_dir) if target_dir else (Path(frappe.get_site_path("private")) if frappe else app) / "offline-cache" / "wheels"
    target.mkdir(parents=True, exist_ok=True)
    emit("wheels", f"Downloading requirements to {target}", requirements=str(requirements))
    check_stop("wheels")
    cmd = [sys.executable, "-m", "pip", "download", "--dest", str(target), "-r", str(requirements)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    while proc.poll() is None:
        if stop_requested():
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
            check_stop("wheels")  # raises BootstrapStopped
        time.sleep(0.25)
    _stdout, stderr = proc.communicate()
    count = len(list(target.glob("*.whl")))
    already_cached = proc.returncode != 0 and count > 0
    ok = proc.returncode == 0 or already_cached
    state = "complete" if proc.returncode == 0 else ("already available offline" if already_cached else "FAILED")
    emit("wheels", f"Wheel download {state}: {count} files", ok=ok, count=count)
    return {
        "ok": ok,
        "download_ok": proc.returncode == 0,
        "already_cached": already_cached,
        "target": str(target),
        "wheels": count,
        "stderr": (stderr or "")[-1000:],
    }


def plan_tiles(bbox, max_zoom: int, layers: tuple[str, ...] = OFFLINE_LAYERS) -> dict:
    """Count what a run would download, before downloading any of it."""
    per_zoom = {}
    total = 0
    for z in range(MIN_BOOTSTRAP_ZOOM, int(max_zoom) + 1):
        xs, ys = tile_range(tuple(bbox), z)
        count = len(xs) * len(ys)
        per_zoom[z] = count
        total += count
    return {"bbox": tuple(bbox), "max_zoom": int(max_zoom), "per_zoom": per_zoom,
            "per_layer": total, "layers": len(layers), "total": total * len(layers)}


def _assert_tile_budget(bbox, max_zoom: int, allow_huge: bool = False,
                        layers: tuple[str, ...] = OFFLINE_LAYERS) -> dict:
    """Refuse a run whose tile count is past what one pass can realistically do."""
    plan = plan_tiles(bbox, max_zoom, layers)
    if plan["per_layer"] > MAX_TILE_BUDGET and not allow_huge:
        message = (
            f"Plan refused: {plan['max_zoom']} needs {plan['per_layer']:,} tiles per layer "
            f"({plan['total']:,} for {plan['layers']} layers); the per-layer limit for one "
            f"run is {MAX_TILE_BUDGET:,}. Lower max_zoom, reduce layers (Geo Settings), or "
            "pass allow_huge=True if you accept a multi-day download."
        )
        emit("tiles", message, level="error", per_zoom=plan["per_zoom"])
        if frappe is not None:
            frappe.throw(message, frappe.ValidationError)
        raise ValueError(message)
    return plan


def prewarm_tiles(dataset: str | None = None, max_zoom: int = 11,
                  layers: tuple[str, ...] = OFFLINE_LAYERS,
                  bbox=None) -> dict:
    """Fetch and cache every tile covering ``dataset`` (or an explicit bbox)."""
    if frappe is None:
        return {"error": "bench required", "written": 0}
    s = tile_cache._settings()
    previous = bool(s.allow_fetch)
    frappe.db.set_value("Geo Settings", "Geo Settings", "allow_tile_fetch", 1,
                        update_modified=False)
    # Online setup prepares the offline pack: turn on the shared basemap
    # layers we intend to cache (same as enable_shared_basemaps) so a fresh
    # reinstall (hybrid default off) does not abort the whole tile pass.
    try:
        enabled = tile_cache.enable_shared_basemaps()
        emit("tiles", "Enabled shared basemap layers for offline pack", **enabled)
        s = tile_cache._settings()
        previous = True  # setup intentionally leaves fetch enabled until lock
    except Exception as exc:  # pragma: no cover - defensive
        emit("tiles", f"Could not enable shared basemaps: {exc}", level="warning")
    bbox = tuple(bbox) if bbox else dataset_bbox(dataset)
    written = 0
    cached = 0
    failed = 0
    skipped_layers: list[str] = []
    completed: dict[str, list[int]] = {}
    emit("tiles", f"Starting tile download for {dataset or 'active dataset'}", bbox=bbox, layers=list(layers))
    try:
        for layer in layers:
            base_name = layer[: -len("_labels")] if layer.endswith("_labels") else layer
            flag = tile_cache._ENABLE_FLAG.get(base_name)
            if flag and not getattr(s, flag, False) and base_name != "standard":
                skipped_layers.append(layer)
                emit("tiles", f"Layer {layer}: skipped (disabled in Geo Settings)")
                continue
            emit("tiles", f"Layer {layer}: starting")
            base, variant = tile_cache._resolve_layer(layer, s)
            spec = tile_cache.LAYERS[base]
            ext = spec["ext"]
            variant_key = "base" if variant == "base" else "overlay"
            if spec.get("needs_date") and variant == "base":
                import datetime as _dt
                variant_key = s.get(spec.get("date_field", ""), "") or _dt.datetime.utcnow().strftime("%Y-%m-%d")
            for z in range(int(spec.get("min_zoom", 0)), min(int(max_zoom), int(spec.get("max_zoom", 22))) + 1):
                check_stop("tiles")
                xs, ys = tile_range(bbox, z)
                total = len(xs) * len(ys)
                emit("tiles", f"Layer {layer} zoom {z}: {total} tiles")
                url_tpl = tile_cache._resolve_url(spec, s, variant, z)
                layer_written = 0
                layer_cached = 0
                layer_failed = 0
                checked = 0
                for x in xs:
                    for y in ys:
                        if checked % 32 == 0:
                            check_stop("tiles")
                        checked += 1
                        path = tile_cache._cache_path(base, z, x, y, ext, variant_key)
                        if path.is_file():
                            cached += 1
                            layer_cached += 1
                            continue
                        url = url_tpl.replace("{x}", str(x)).replace("{y}", str(y))
                        try:
                            data = tile_cache._fetch(url, spec["user_agent"])
                        except Exception:
                            failed += 1
                            layer_failed += 1
                            continue
                        path.parent.mkdir(parents=True, exist_ok=True)
                        tmp = path.with_suffix(path.suffix + ".tmp")
                        tmp.write_bytes(data)
                        tmp.replace(path)
                        written += 1
                        layer_written += 1
                emit("tiles",
                     f"Layer {layer} zoom {z}: done ({layer_written} written, "
                     f"{layer_cached} cached, {layer_failed} failed)",
                     written=layer_written, cached=layer_cached, failed=layer_failed)
                if layer_failed:
                    emit("tiles", f"Layer {layer} zoom {z}: {layer_failed} tiles failed - "
                                  "run while online to complete the cache", level="warning")
                elif not layer.endswith("_labels"):
                    # Only a zoom that came down whole counts as packed depth.
                    completed.setdefault(layer, []).append(z)
            emit("tiles", f"Layer {layer}: complete")
        if completed:
            _write_pack_manifest(dataset, bbox, completed)
    finally:
        _set_status(allow_tile_fetch=int(previous))
    emit("tiles", f"Tile pass finished ({written} written, {cached} cached, {failed} failed)",
         written=written, cached=cached, failed=failed, level="warning" if failed else "info")
    # Disabled layers are intentional, not failed downloads: only real
    # fetch failures block the offline lock.
    return {"bbox": bbox, "written": written, "cached": cached, "failed": failed,
            "ok": failed == 0, "layers": list(layers),
            "skipped_layers": skipped_layers, "max_zoom": int(max_zoom)}


def lock_offline_mode() -> dict:
    """Permanently stop external network calls from the live site."""
    if frappe is None:
        return {"error": "bench required"}
    values = {
        "allow_tile_fetch": 0,
        "online_geocoder_enabled": 0,
    }
    for field, value in values.items():
        frappe.db.set_value("Geo Settings", "Geo Settings", field, value, update_modified=False)
    frappe.db.commit()
    emit("lock", "External network calls disabled", values=values)
    return values


def online_setup_allowed() -> bool:
    """True when Geo Settings → Allow online setup downloads is checked."""
    if frappe is None:
        return True
    from frappe.utils import cint
    # Missing field/row defaults to allowed so a fresh site can prepare online.
    value = _settings_value("online_setup_enabled")
    if value is None:
        return True
    return bool(cint(value))


def prepare_offline_site(dataset: str | None = None, max_zoom: int = 11,
                         wheels: bool = True, tiles: bool = True,
                         hierarchy: bool = True, package: bool = True,
                         lock: bool = True, force_lock: bool = False,
                         bbox=None, world: bool = False,
                         allow_huge: bool = False) -> dict:
    """Run every download while online, then lock the site offline.

    Geo Settings → **Allow online setup downloads** gates the network stages
    (wheels + tiles). Unchecking it forces a fully offline preparation that
    only materialises hierarchy and exports the package from local data.
    The Stop Offline Bootstrap button sets a cooperative stop flag checked
    between stages and every 32 tiles.
    """
    if frappe is None:
        return {"error": "bench required"}
    max_zoom = _clamp_max_zoom(max_zoom)
    cfg = frappe.get_single("Geo Settings")
    dataset = dataset or getattr(cfg, "active_boundary_dataset", None)
    if world:
        # A world pack is not boundary-driven: no dataset to derive a bbox from,
        # and no hierarchy to materialise.
        bbox = WORLD_BBOX
        dataset = dataset or "WORLD"
        hierarchy = False
        emit("start", "World pack requested: every tile from zoom 0 to the clamp",
             max_zoom=max_zoom)
    elif bbox is not None:
        try:
            bbox = tuple(float(v) for v in bbox)
        except (TypeError, ValueError):
            frappe.throw("bbox must be four numbers: lat_min, lon_min, lat_max, lon_max")
        if len(bbox) != 4 or not (bbox[0] < bbox[2] and bbox[1] < bbox[3]):
            frappe.throw("bbox must be lat_min < lat_max and lon_min < lon_max")
    if not dataset:
        _set_status(bootstrap_running=0)
        return {"error": "No active boundary dataset"}
    if tiles and online_setup_allowed():
        # Refuse before downloading anything, and before claiming bootstrap_running.
        _assert_tile_budget(bbox if bbox is not None else dataset_bbox(dataset),
                            max_zoom, allow_huge)
    allow_online = online_setup_allowed()
    _set_status(bootstrap_stop_requested=0, bootstrap_running=1,
                bootstrap_last_status="running")
    emit("start", f"Offline bootstrap started for {dataset}",
         max_zoom=max_zoom, online_setup=allow_online)
    result: dict = {"dataset": dataset, "stopped": False,
                    "online_setup_enabled": allow_online}
    try:
        if wheels and allow_online:
            result["wheels"] = _step("wheels", download_python_wheels)
        elif wheels:
            emit("wheels", "skipped: online setup disabled in Geo Settings")
            result["wheels"] = {"ok": True, "skipped": "online_setup_disabled"}
        if tiles and allow_online:
            result["tiles"] = _step("tiles", prewarm_tiles,
                                    dataset=dataset, max_zoom=max_zoom, bbox=bbox)
        elif tiles:
            emit("tiles", "skipped: online setup disabled in Geo Settings")
            result["tiles"] = {"ok": True, "skipped": "online_setup_disabled"}
        if hierarchy:
            from siraj_research.geo_bulk import sync_boundary_hierarchy
            result["hierarchy"] = _step(
                "hierarchy", sync_boundary_hierarchy,
                dataset_code=dataset, create_missing=True)
        if package:
            from siraj_research.api.geo_package import export_offline_package
            result["package"] = _step("package", export_offline_package)
        incomplete = (
            (wheels and allow_online and not result.get("wheels", {}).get("ok", False))
            or (tiles and allow_online and not result.get("tiles", {}).get("ok", False))
        )
        if lock and incomplete and not force_lock:
            emit("lock", "Skipping offline lock: downloads were incomplete; rerun while online "
                         "or pass force_lock=True", level="warning")
            result["locked"] = {"skipped": "incomplete_downloads"}
        elif lock:
            result["locked"] = _step("lock", lock_offline_mode)
        emit("done", "Offline bootstrap complete", dataset=dataset, complete=not incomplete)
        _set_status(bootstrap_last_status="complete" if not incomplete else "complete_with_failures")
    except BootstrapStopped as exc:
        result["stopped"] = True
        emit("stopped", str(exc), level="warning")
        _set_status(bootstrap_last_status="stopped by user")
    except Exception as exc:
        emit("error", f"Offline bootstrap failed: {type(exc).__name__}: {exc}", level="error")
        _set_status(bootstrap_last_status="failed")
        raise
    finally:
        _set_status(bootstrap_running=0)
    return result


def _is_bootstrap_job_active() -> bool:
    if frappe is None:
        return False
    from frappe.utils.background_jobs import get_job_status

    status = get_job_status(BOOTSTRAP_JOB_ID)
    if status is None:
        return False
    status_str = str(getattr(status, "value", status)).lower()
    return status_str in ("queued", "started")


if frappe is not None:  # pragma: no cover - bench only
    @frappe.whitelist(methods=["POST"])
    def run_online_setup(dataset: str | None = None, max_zoom: int = 11) -> dict:
        """Geo Settings → Run Online Setup (honours the online-setup toggle).

        Enqueues ``prepare_offline_site`` onto Frappe's ``long`` queue with a
        fixed ``job_id`` and clamped ``max_zoom`` (``0..14``), refusing a
        second concurrent run while one is already queued or running.
        """
        _require_admin()
        from frappe.utils import cint

        clamped_zoom = _clamp_max_zoom(max_zoom)
        cfg = frappe.get_single("Geo Settings")
        resolved_dataset = dataset or getattr(cfg, "active_boundary_dataset", None)
        if not resolved_dataset:
            return {"error": "No active boundary dataset"}

        if _is_bootstrap_job_active():
            frappe.throw(
                frappe._("Offline bootstrap is already running."),
                frappe.ValidationError,
            )
        if bool(cint(_settings_value("bootstrap_running"))):
            # Stale DB flag from an interrupted/crashed worker with no live RQ job: clear it.
            _set_status(bootstrap_running=0, commit=False)

        allow_online = online_setup_allowed()
        if not allow_online:
            emit("start", "Online setup disabled in Geo Settings — "
                          "running local-only preparation (no downloads).")
        _set_status(
            bootstrap_stop_requested=0,
            bootstrap_running=1,
            bootstrap_last_status="queued",
            commit=False,
        )
        try:
            frappe.enqueue(
                "siraj_research.offline_bootstrap.prepare_offline_site",
                queue="long",
                timeout=7200,
                job_id=BOOTSTRAP_JOB_ID,
                deduplicate=True,
                dataset=resolved_dataset,
                max_zoom=clamped_zoom,
                enqueue_after_commit=True,
            )
        except Exception:
            _set_status(bootstrap_running=0, bootstrap_last_status="enqueue failed",
                        commit=False)
            raise
        return {
            "queued": True,
            "job_id": BOOTSTRAP_JOB_ID,
            "dataset": resolved_dataset,
            "max_zoom": clamped_zoom,
            "online_setup_enabled": allow_online,
        }
