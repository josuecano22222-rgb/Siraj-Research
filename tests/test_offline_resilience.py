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
import sys
import types
from pathlib import Path
from types import SimpleNamespace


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


def _install_frappe_stub(db: _FakeDB, site: Path):
    global _SITE
    _SITE = site
    frappe = types.ModuleType("frappe")
    frappe.session = SimpleNamespace(user="admin@example.com")
    frappe.local = SimpleNamespace(site="test.site")
    frappe.get_site_path = lambda *parts: str(_SITE.joinpath(*parts))
    frappe.get_roles = lambda user=None: ["System Manager"]
    frappe.has_permission = lambda *a, **k: True
    frappe.get_single = lambda dt: SimpleNamespace(
        default_tile_layer="standard",
        enable_standard_layer=1,
        enable_aerial_layer=0,
        enable_hybrid_layer=0,
    )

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


def test_active_layer_reports_cached_depth_for_overzoom(tmp_path):
    db = _FakeDB()
    db.dead = False
    _install_frappe_stub(db, tmp_path)

    # A pack downloaded to zoom 12, as in the failing run.
    root = _SITE / "private" / "siraj_tile_cache" / "standard" / "base"
    for z in (8, 10, 12):
        tile_dir = root / str(z) / "1"
        tile_dir.mkdir(parents=True, exist_ok=True)
        (tile_dir / "1.png").write_bytes(b"png")

    _reset_modules()
    import siraj_research.tile_cache as tc

    importlib.reload(tc)

    assert tc.cached_max_zoom("standard", "base") == 12
    assert tc.cached_max_zoom("aerial", "base") is None

    payload = tc.active_layer()
    assert payload["maxZoom"] == 19, "the catalog depth is unchanged"
    assert payload["cachedMaxZoom"] == 12
    assert payload["maxNativeZoom"] == 12, (
        "clients must be told the depth the pack actually holds, or they "
        "request missing tiles past it and the map goes blank"
    )
    assert payload["caps"]["standard"]["maxNativeZoom"] == 12


def test_active_layer_without_a_pack_keeps_the_catalog_zoom(tmp_path):
    db = _FakeDB()
    db.dead = False
    _install_frappe_stub(db, tmp_path)
    _reset_modules()
    import siraj_research.tile_cache as tc

    importlib.reload(tc)

    payload = tc.active_layer()
    assert payload["cachedMaxZoom"] is None
    assert payload["maxNativeZoom"] == payload["maxZoom"] == 19
