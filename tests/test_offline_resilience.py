"""Offline-pack resilience: a long download must not lose its own status.

Two failures from the 2026-12-04 OSM-IL-PS run on `site1.local` are pinned here.

1. **The connection.** ``prepare_offline_site`` downloads tiles for minutes
   without a query. MariaDB drops the idle connection, and the next write
   raises ``OperationalError (2006, 'Server has gone away')``. That write was
   the status update at the end of a *successful* download, so the run reported
   failure, the ``finally`` that clears ``bootstrap_running`` raised too, and
   the flag stayed at 1 — which is what blocks the next run. ``_ensure_db()``
   reconnects and ``_set_status()`` never raises.

2. **The coverage.** The pack is bounded to zoom 14 while the layer catalog
   advertises 19. ``active_layer()`` now reports the depth that is actually on
   disk (``maxNativeZoom``) so the client can overzoom it instead of requesting
   tiles that were never downloaded.
"""

from __future__ import annotations

import importlib
import json
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest


class _OperationalError(Exception):
    pass


class _FakeDB:
    """A connection that dies and can be re-established."""

    def __init__(self) -> None:
        self.dead = True
        self.recovers = True
        self.values: dict[str, object] = {}

    def _check(self):
        if self.dead:
            raise _OperationalError("(2006, 'Server has gone away')")

    def sql(self, *args, **kwargs):
        self._check()
        return [[1]]

    def get_value(self, doctype, name, field):
        self._check()
        return self.values.get(field)

    def set_value(self, doctype, name, field=None, value=None, **kwargs):
        self._check()
        self.values[field] = value

    def commit(self):
        self._check()


def _install_frappe_stub(db: _FakeDB, site: Path, allow_fetch: int = 1):
    global _SITE, _SETTINGS
    _SITE = site
    _SETTINGS = _Geo(allow_tile_fetch=allow_fetch)
    frappe = types.ModuleType("frappe")
    frappe.session = SimpleNamespace(user="admin@example.com")
    frappe.local = SimpleNamespace(site="test.site")
    frappe.get_site_path = lambda *parts: str(_SITE.joinpath(*parts))
    frappe.get_roles = lambda user=None: ["System Manager"]
    frappe.has_permission = lambda *a, **k: True
    frappe.get_single = lambda dt: _SETTINGS

    frappe.db = db
    frappe._ = lambda msg: msg

    def _connect(*args, **kwargs):
        if not db.recovers:
            raise _OperationalError("cannot reconnect")
        db.dead = False

    frappe.connect = _connect

    def _throw(msg, exc=None, **kwargs):
        raise (exc or Exception)(msg)

    frappe.throw = _throw
    frappe.PermissionError = type("PermissionError", (Exception,), {})
    frappe.ValidationError = type("ValidationError", (Exception,), {})
    frappe.DoesNotExistError = type("DoesNotExistError", (Exception,), {})

    def _whitelist(*a, **kw):
        def wrap(fn):
            fn._whitelisted = True
            return fn

        if a and callable(a[0]):
            return wrap(a[0])
        return wrap

    frappe.whitelist = _whitelist

    class _Settings(dict):
        def __getattr__(self, name):
            try:
                return self[name]
            except KeyError as exc:  # pragma: no cover - defensive
                raise AttributeError(name) from exc

    frappe._dict = _Settings

    utils_mod = types.ModuleType("frappe.utils")
    utils_mod.cint = lambda v: int(v or 0)

    rate_mod = types.ModuleType("frappe.rate_limiter")

    def rate_limit(limit=None, seconds=60):  # no-op in a bench-less test
        def wrap(fn):
            return fn

        return wrap

    rate_mod.rate_limit = rate_limit

    frappe.__path__ = []  # lets `from frappe.rate_limiter import ...` resolve
    sys.modules["frappe"] = frappe
    sys.modules["frappe.utils"] = utils_mod
    sys.modules["frappe.rate_limiter"] = rate_mod

    if "werkzeug.wrappers" not in sys.modules:
        try:  # pragma: no cover - present in a bench env
            import werkzeug.wrappers
        except ImportError:
            werkzeug = types.ModuleType("werkzeug")
            wrappers = types.ModuleType("werkzeug.wrappers")

            class Response:
                def __init__(self, data=b"", content_type="image/png", **kwargs):
                    self.data = data
                    self.content_type = content_type
                    self.headers = {}

            wrappers.Response = Response
            sys.modules["werkzeug"] = werkzeug
            sys.modules["werkzeug.wrappers"] = wrappers

    return frappe


_SITE = Path("/tmp") / "siraj-offline-resilience-site"

@dataclass
class _Geo:
    default_tile_layer: str = "standard"
    enable_standard_layer: int = 1
    enable_aerial_layer: int = 0
    enable_hybrid_layer: int = 0
    allow_tile_fetch: int = 1
    active_boundary_dataset: str | None = None


_SETTINGS = _Geo()


def _reset_modules():
    for name in ("siraj_research.offline_bootstrap", "siraj_research.tile_cache"):
        sys.modules.pop(name, None)


def test_bootstrap_reconnects_before_writing_status(tmp_path):
    db = _FakeDB()
    frappe = _install_frappe_stub(db, tmp_path)
    _reset_modules()
    import siraj_research.offline_bootstrap as ob

    importlib.reload(ob)
    assert frappe.db is db

    # Dead from the start: the ping fails, and only connect() revives it.
    assert ob._ensure_db() is True, "a dropped connection must be re-established"
    assert db.dead is False

    db.dead = True
    ob._set_status(bootstrap_running=0)  # must not raise
    assert db.values["bootstrap_running"] == 0, "status must land on the fresh connection"


def test_status_write_never_masks_the_real_outcome(tmp_path):
    db = _FakeDB()
    db.recovers = False
    _install_frappe_stub(db, tmp_path)
    _reset_modules()
    import siraj_research.offline_bootstrap as ob

    importlib.reload(ob)

    assert ob._ensure_db() is False
    # No exception: a dead connection is bookkeeping trouble, not a reason to
    # replace the download's result with a connection error.
    ob._set_status(bootstrap_last_status="complete", bootstrap_running=0)
    assert db.values == {}
    # And the stop flag fails open (None -> 0) rather than crashing the loop.
    assert ob._settings_value("bootstrap_stop_requested") is None
    assert ob.stop_requested() is False


def _make_tiles(root: Path, layer: str, zoom: int, count: int = 1) -> None:
    for i in range(count):
        tile = root / "private" / "siraj_tile_cache" / layer / "base" / str(zoom) / str(i)
        tile.mkdir(parents=True, exist_ok=True)
        (tile / "0.png").write_bytes(b"png")


def _write_manifest(root: Path, layers: dict) -> None:
    path = root / "private" / "offline-cache" / "pack-manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"dataset": "OSM-IL-PS", "layers": layers}), encoding="utf-8")


def test_online_site_keeps_the_catalog_depth(tmp_path):
    """While tiles can be fetched, a sparse cache must not limit the map.

    The server fills any missing tile on request, so advertising the pack depth
    here would only blur a map that works fine.
    """
    db = _FakeDB()
    db.dead = False
    _install_frappe_stub(db, tmp_path, allow_fetch=1)
    _make_tiles(tmp_path, "standard", 12)

    _reset_modules()
    import siraj_research.tile_cache as tc

    importlib.reload(tc)

    payload = tc.active_layer()
    assert payload["offline"] is False
    assert payload["cachedMaxZoom"] == 12
    assert payload["maxNativeZoom"] == payload["maxZoom"] == 19


def test_locked_site_uses_the_pack_manifest(tmp_path):
    """Locked: the manifest decides, not the deepest directory on disk."""
    db = _FakeDB()
    db.dead = False
    _install_frappe_stub(db, tmp_path, allow_fetch=0)
    # Browsing litter at 16, a real pack to 13.
    _make_tiles(tmp_path, "standard", 16)
    _make_tiles(tmp_path, "standard", 13)
    _write_manifest(tmp_path, {"standard": {"max_zoom": 13, "zooms": [0, 13]}})

    _reset_modules()
    import siraj_research.tile_cache as tc

    importlib.reload(tc)

    payload = tc.active_layer()
    assert payload["offline"] is True
    assert payload["cachedMaxZoom"] == 16, "the raw directory is still reported"
    assert payload["packedMaxZoom"] == 13
    assert payload["maxNativeZoom"] == 13, "the packed depth wins over the litter"
    assert payload["caps"]["standard"]["maxNativeZoom"] == 13


def test_disabled_standard_layer_rejects_direct_tile_access(tmp_path):
    db = _FakeDB()
    db.dead = False
    frappe = _install_frappe_stub(db, tmp_path)
    _SETTINGS.enable_standard_layer = 0
    _reset_modules()
    import siraj_research.tile_cache as tc

    importlib.reload(tc)

    with pytest.raises(frappe.PermissionError, match="Layer disabled"):
        tc._resolve_layer("standard", tc._settings())

    _SETTINGS.enable_standard_layer = 1
    assert tc._resolve_layer("standard", tc._settings()) == ("standard", "base")


def test_locked_site_without_a_manifest_never_trusts_a_sparse_directory(tmp_path):
    """No manifest, no bbox: fall back to the bootstrap's own ceiling, not 16."""
    db = _FakeDB()
    db.dead = False
    _install_frappe_stub(db, tmp_path, allow_fetch=0)
    _make_tiles(tmp_path, "standard", 16)

    _reset_modules()
    import siraj_research.tile_cache as tc

    importlib.reload(tc)

    payload = tc.active_layer()
    assert payload["cachedMaxZoom"] == 16
    assert payload["packedMaxZoom"] is None, "a guess is worse than saying nothing"
    assert payload["maxNativeZoom"] == tc._offline_ceiling() == 14


def test_manifest_writer_merges_staged_runs(tmp_path):
    """Stage 2 (z12) must not lower a depth recorded by stage 3 (z13)."""
    db = _FakeDB()
    db.dead = False
    _install_frappe_stub(db, tmp_path)
    _reset_modules()
    import siraj_research.offline_bootstrap as ob

    importlib.reload(ob)

    ob._write_pack_manifest("OSM-IL-PS", (29.4, 34.2, 33.4, 35.9), {"standard": [0, 13]})
    ob._write_pack_manifest("OSM-IL-PS", (29.4, 34.2, 33.4, 35.9), {"standard": [0, 12]})

    manifest = json.loads(ob.pack_manifest_path().read_text(encoding="utf-8"))
    assert manifest["layers"]["standard"]["max_zoom"] == 13
    assert manifest["layers"]["standard"]["zooms"] == [0, 12]
    assert manifest["dataset"] == "OSM-IL-PS"


def test_world_plan_matches_the_tile_pyramid():
    """The plan numbers the docs quote must be the numbers the code computes."""
    db = _FakeDB()
    db.dead = False
    _install_frappe_stub(db, Path("/tmp") / "siraj-world-plan")
    _reset_modules()
    import siraj_research.offline_bootstrap as ob

    importlib.reload(ob)

    assert ob.plan_tiles(ob.WORLD_BBOX, 6)["per_layer"] == 5_461
    assert ob.plan_tiles(ob.WORLD_BBOX, 8)["per_layer"] == 87_381
    assert ob.plan_tiles(ob.WORLD_BBOX, 9)["per_layer"] == 349_525
    assert ob.plan_tiles(ob.WORLD_BBOX, 8)["total"] == 87_381 * len(ob.OFFLINE_LAYERS)


def test_budget_refuses_a_multi_day_download_by_default(tmp_path):
    db = _FakeDB()
    db.dead = False
    _install_frappe_stub(db, tmp_path)
    _reset_modules()
    import siraj_research.offline_bootstrap as ob

    importlib.reload(ob)

    # World to 8 is a day's work and allowed; to 9 is past the per-run limit.
    assert ob._assert_tile_budget(ob.WORLD_BBOX, 8)["per_layer"] == 87_381
    with pytest.raises(Exception, match="Plan refused"):
        ob._assert_tile_budget(ob.WORLD_BBOX, 9)
    # The override is explicit, never accidental.
    assert ob._assert_tile_budget(ob.WORLD_BBOX, 9, allow_huge=True)["per_layer"] == 349_525
    # A region pack is nowhere near the limit.
    assert ob._assert_tile_budget(ob.DEFAULT_BBOX, 14)["per_layer"] == 22_497


def test_world_run_hands_its_bbox_to_the_tile_pass(tmp_path):
    db = _FakeDB()
    db.dead = False
    _install_frappe_stub(db, tmp_path)
    _reset_modules()
    import siraj_research.offline_bootstrap as ob

    importlib.reload(ob)

    seen = {}

    def fake_step(stage, fn, **kwargs):
        seen[stage] = (fn.__name__, kwargs)
        return {"ok": True, "written": 0, "cached": 0, "failed": 0}

    original = ob._step
    ob._step = fake_step
    try:
        out = ob.prepare_offline_site(world=True, max_zoom=6, wheels=False,
                                      hierarchy=False, package=False, lock=False)
    finally:
        ob._step = original

    name, kwargs = seen["tiles"]
    assert name == "prewarm_tiles"
    assert kwargs["bbox"] == ob.WORLD_BBOX, "a world run must not fall back to DEFAULT_BBOX"
    assert kwargs["max_zoom"] == 6
    assert out["dataset"] == "WORLD"
