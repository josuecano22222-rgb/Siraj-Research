"""A small server on this machine that behaves like the internet on a bad day."""

from __future__ import annotations

import copy
import html
import importlib
import logging
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeCache:
    """The part of ``frappe.cache`` that the app uses, shared by all threads."""

    def __init__(self):
        self.values, self.ends, self.guard = {}, {}, threading.RLock()

    def make_key(self, key):
        return key

    def get(self, key):
        with self.guard:
            if self.ends.get(key, 0) < time.time():
                self.values.pop(key, None)
            return copy.deepcopy(self.values.get(key))

    def set(self, key, value, nx=False, ex=None):
        with self.guard:
            if nx and self.get(key) is not None:
                return None
            self.values[key], self.ends[key] = copy.deepcopy(value), time.time() + (ex or 1e9)
            return True

    def delete(self, *keys):
        for key in keys:
            self.values.pop(key, None)

    def get_value(self, key, **_kwargs):
        return self.get(key)

    def set_value(self, key, value, expires_in_sec=None, **_kwargs):
        self.set(key, value, ex=expires_in_sec)

    def lock(self, key, **_kwargs):
        return self.guard


class Settings(dict):
    """Geo Settings: the fields as attributes, passwords only through ``get_password``."""

    def __getattr__(self, name):
        return self.get(name)

    def get_password(self, field, raise_exception=True):
        return self.get(field)


class Database:
    """Geo Settings in the database. ``dead`` is a connection that MariaDB dropped."""

    def __init__(self, settings):
        self.settings, self.dead, self.recovers, self.commits = settings, False, True, 0

    def _check(self):
        if self.dead:
            raise ConnectionError("(2006, 'Server has gone away')")

    def sql(self, *_args):
        self._check()

    def commit(self):
        self._check()
        self.commits += 1

    def get_value(self, _doctype, _name, _fields):
        return None

    def get_single_value(self, _doctype, field, cache=True):
        self._check()
        return self.settings.get(field)

    def set_single_value(self, _doctype, values, value=None, **_kwargs):
        self._check()
        self.settings.update(values if isinstance(values, dict) else {values: value})

    def connect(self):
        if not self.recovers:
            raise ConnectionError("cannot reconnect")
        self.dead = False


def _frappe(site, settings):
    """A stand-in for the parts of Frappe that the offline modules use."""
    frappe = types.ModuleType("frappe")
    frappe.__path__ = []
    frappe.cache = FakeCache()
    frappe.conf = {}
    frappe.settings = Settings(settings)
    frappe.db = Database(frappe.settings)
    frappe.connect = frappe.db.connect
    frappe.session = types.SimpleNamespace(user="viewer@example.com")
    frappe.readable = True
    frappe.has_permission = lambda *_args, **_kwargs: frappe.readable
    frappe.get_roles = lambda _user=None: ["SIRAJ Administrator"]
    frappe.get_cached_doc = frappe.get_doc = lambda *_args: frappe.settings
    frappe.get_site_path = lambda *parts: str(site.joinpath(*parts))
    frappe.logger = logging.getLogger
    frappe.log_error = lambda **_kwargs: None
    frappe.get_traceback = lambda: ""
    frappe.get_all = lambda *_args, **_kwargs: []
    frappe.get_list = lambda *_args, **_kwargs: []
    frappe._ = lambda text: text
    frappe._dict = Settings
    for name in ("PermissionError", "ValidationError", "DoesNotExistError"):
        setattr(frappe, name, type(name, (Exception,), {}))

    def throw(message, exception=frappe.ValidationError, **_kwargs):
        raise exception(message)

    def whitelist(*_args, **_kwargs):
        return lambda function: function

    frappe.throw, frappe.whitelist = throw, whitelist
    limiter = types.ModuleType("frappe.rate_limiter")
    limiter.rate_limit = whitelist
    utils = types.ModuleType("frappe.utils")
    utils.flt, utils.cint = lambda value: float(value or 0), lambda value: int(value or 0)
    utils.escape_html = html.escape
    utils.sanitize_html = lambda text, **_kwargs: text.replace("<script>", "")
    jobs = types.ModuleType("frappe.utils.background_jobs")
    jobs.get_job_status = lambda _job_id: None
    frappe.utils, frappe.rate_limiter, utils.background_jobs, utils.__path__ = utils, limiter, jobs, []
    return {"frappe": frappe, "frappe.utils": utils, "frappe.rate_limiter": limiter, "frappe.utils.background_jobs": jobs}


def load(monkeypatch, *names, site=None, **settings):
    """Fresh modules of the app on the stand-in for Frappe. Returns the last of ``names``.

    The test leaves nothing behind: neither the stand-in nor modules that are bound to it.
    """
    for name in [name for name in sys.modules if name.split(".")[0] in ("frappe", "siraj_research")]:
        monkeypatch.delitem(sys.modules, name)
    for name, module in _frappe(site, settings).items():
        monkeypatch.setitem(sys.modules, name, module)
    modules = [importlib.import_module(f"siraj_research.{name}") for name in ("connectivity", *names)]
    for name in [name for name in sys.modules if name.split(".")[0] == "siraj_research"]:
        monkeypatch.setitem(sys.modules, name, sys.modules.pop(name))
    return modules[-1]


def load_connectivity(monkeypatch, **settings):
    return load(monkeypatch, **settings)


class Server:
    """Answers every path with ``answer(request)``; the tests change ``answer``."""

    def __init__(self):
        self.paths, self.agents = [], []
        self.answer = lambda request: request.reply(200, b"ok")
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                outer.paths.append(self.path)
                outer.agents.append(self.headers.get("User-Agent"))
                outer.answer(self)

            def reply(self, status, body=b"", **headers):
                self.send_response(status)
                for name, value in {"Content-Length": str(len(body)), **headers}.items():
                    self.send_header(name.replace("_", "-"), value)
                self.end_headers()
                self.wfile.write(body)

            def hang_up(self):
                self.close_connection = True
                self.connection.close()

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.httpd.handle_error = lambda *_args: None  # clients hang up on purpose
        threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_port}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
