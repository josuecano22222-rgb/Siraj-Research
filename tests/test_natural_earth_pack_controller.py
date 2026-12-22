"""Isolated contract tests for the Natural Earth Pack's long-job controller."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
CONTROLLER_PATH = (
    ROOT
    / "siraj_research/siraj_research/doctype/natural_earth_vector_pack/natural_earth_vector_pack.py"
)


class PermissionError(Exception):
    pass


class ValidationError(Exception):
    pass


class _Document:
    pass


class _Pack:
    doctype = "Natural Earth Vector Pack"
    name = "PACK-TEST"
    status = "Empty"
    scale_110m = 1
    scale_50m = 0
    scale_10m = 0
    layers_json = ""
    source = "git_clone"
    mirror_path = ""
    message = ""
    provision_log = ""

    def __init__(self):
        self.saves: list[dict] = []

    def save(self, **kwargs):
        self.saves.append(kwargs)

    def db_set(self, field, value=None, commit=False):
        assert commit, "the form reads the state while the job runs"
        for name, new in (field if isinstance(field, dict) else {field: value}).items():
            setattr(self, name, new)


@pytest.fixture
def controller_env(monkeypatch):
    frappe = types.ModuleType("frappe")
    frappe.PermissionError = PermissionError
    frappe.ValidationError = ValidationError
    frappe._ = lambda text: text
    frappe.whitelist = lambda *args, **kwargs: (lambda fn: fn)
    frappe.form_dict = SimpleNamespace(name=None)
    frappe.throw = lambda message, exc=ValidationError, **kwargs: (_ for _ in ()).throw(exc(message))
    frappe.has_permission = lambda doctype, ptype="read", doc=None, **kwargs: True
    frappe.get_doc = lambda doctype, name: pack
    enqueued = []
    frappe.enqueue = lambda method, **kwargs: enqueued.append((method, kwargs))

    model = types.ModuleType("frappe.model")
    model.__path__ = []
    document = types.ModuleType("frappe.model.document")
    document.Document = _Document
    model.document = document
    frappe.model = model

    utils = types.ModuleType("frappe.utils")
    utils.__path__ = []
    utils.now = lambda: "2026-12-14 00:00:00"
    frappe.utils = utils
    frappe.clear_cache = lambda: None
    frappe.log_error = lambda **kwargs: None
    frappe.get_traceback = lambda: "stub traceback"
    background_jobs = types.ModuleType("frappe.utils.background_jobs")
    background_jobs.get_job_status = lambda job_id: None

    monkeypatch.setitem(sys.modules, "frappe", frappe)
    monkeypatch.setitem(sys.modules, "frappe.model", model)
    monkeypatch.setitem(sys.modules, "frappe.model.document", document)
    monkeypatch.setitem(sys.modules, "frappe.utils", utils)
    monkeypatch.setitem(sys.modules, "frappe.utils.background_jobs", background_jobs)

    import siraj_research

    nev = types.ModuleType("siraj_research.natural_earth_vector")
    nev.PROVISION_SOURCES = ("git_clone", "local_mirror")
    nev.NaturalEarthPackError = type("NaturalEarthPackError", (Exception,), {})
    nev.provision_pack = lambda *args, **kwargs: pytest.fail("request path must not provision synchronously")
    monkeypatch.setattr(siraj_research, "natural_earth_vector", nev, raising=False)
    monkeypatch.setitem(sys.modules, "siraj_research.natural_earth_vector", nev)

    pack = _Pack()
    pack.saves = []
    frappe.get_doc = lambda doctype, name: pack
    module_name = f"_siraj_natural_earth_pack_controller_{id(pack)}"
    spec = importlib.util.spec_from_file_location(module_name, CONTROLLER_PATH)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, module_name, module)
    spec.loader.exec_module(module)
    module.online_setup_allowed = lambda: True
    return SimpleNamespace(
        frappe=frappe,
        background_jobs=background_jobs,
        controller=module,
        pack=pack,
        enqueued=enqueued,
        nev=nev,
    )


def test_provision_endpoint_only_queues_on_long_worker(controller_env):
    env = controller_env

    result = env.controller.run_provision("PACK-TEST")

    assert result == {
        "queued": True,
        "status": "Provisioning",
        "job_id": "siraj-natural-earth-vector-pack:PACK-TEST",
    }
    assert env.pack.status == "Provisioning"
    assert env.pack.saves == [{"ignore_permissions": True}]
    assert len(env.enqueued) == 1
    method, kwargs = env.enqueued[0]
    assert method is env.controller._run_provision_job
    assert kwargs["queue"] == "long"
    assert kwargs["timeout"] == 6 * 60 * 60
    assert kwargs["job_id"] == result["job_id"]
    assert kwargs["deduplicate"] is True
    assert kwargs["enqueue_after_commit"] is True
    assert kwargs["scales"] == ["110m"]
    assert kwargs["layers"] is None
    assert env.nev.provision_pack is not None


def test_active_pack_job_cannot_be_started_twice(controller_env, monkeypatch):
    env = controller_env
    env.pack.status = "Provisioning"
    monkeypatch.setattr(env.background_jobs, "get_job_status", lambda job_id: "started")

    with pytest.raises(ValidationError, match="already queued or running"):
        env.controller.run_provision("PACK-TEST")

    assert env.enqueued == []
    assert env.pack.saves == []


def test_invalid_layers_json_fails_closed(controller_env):
    env = controller_env
    env.pack.layers_json = '{"unexpected": "object"}'

    with pytest.raises(ValidationError, match="array of layer names"):
        env.controller.run_provision("PACK-TEST")

    assert env.enqueued == []
    assert env.pack.saves == []


def test_enqueue_failure_marks_pack_failed_without_raising(controller_env, monkeypatch):
    env = controller_env

    def fail_enqueue(method, **kwargs):
        raise RuntimeError("redis unavailable")

    monkeypatch.setattr(env.frappe, "enqueue", fail_enqueue)
    result = env.controller.run_provision("PACK-TEST")

    assert result == {"queued": False, "status": "Failed"}
    assert env.pack.status == "Failed"
    assert env.pack.message == "Could not queue provisioning. See the Error Log."
    assert len(env.pack.saves) == 2


def test_worker_persists_successful_provision_result(controller_env, monkeypatch, tmp_path):
    env = controller_env
    manifest = {
        "stats": {"file_count": 3, "total_bytes": 9876},
        "missing": ["ne_110m_lakes.geojson"],
    }
    zip_file = tmp_path / "pack.zip"
    zip_file.touch()
    monkeypatch.setattr(env.nev, "provision_pack", lambda *args, **kwargs: manifest)
    monkeypatch.setattr(env.nev, "zip_path", lambda: zip_file, raising=False)
    monkeypatch.setattr(env.nev, "pack_root", lambda: Path("/site/private/pack"), raising=False)
    cleared = []
    monkeypatch.setattr(env.frappe, "clear_cache", lambda: cleared.append(True))

    result = env.controller._run_provision_job(
        "PACK-TEST", ["110m"], None, "git_clone", None
    )

    assert result == {
        "ok": True,
        "status": "Ready",
        "file_count": 3,
        "total_bytes": 9876,
        "missing": ["ne_110m_lakes.geojson"],
    }
    assert env.pack.status == "Ready"
    assert env.pack.message == ""
    assert env.pack.file_count == 3
    assert env.pack.total_bytes == 9876
    assert env.pack.zip_ready == 1
    assert env.pack.pack_location == "/site/private/pack"
    assert env.pack.last_provisioned == "2026-12-14 00:00:00"
    assert "Done: 3 files, 9876 bytes" in env.pack.provision_log
    assert "Missing: 1 layers" in env.pack.provision_log
    assert env.pack.saves == [], "save() fails if somebody changed the record meanwhile"
    assert cleared == [], "nothing about the pack is cached: a flush only slows all users down"


def test_worker_persists_expected_failure(controller_env, monkeypatch):
    env = controller_env
    failure = env.nev.NaturalEarthPackError("mirror contains no requested layers")
    monkeypatch.setattr(env.nev, "provision_pack", lambda *args, **kwargs: (_ for _ in ()).throw(failure))

    result = env.controller._run_provision_job(
        "PACK-TEST", ["110m"], None, "local_mirror", "/site/mirror"
    )

    assert result == {"ok": False, "status": "Failed"}
    assert env.pack.status == "Failed"
    assert env.pack.message == "mirror contains no requested layers"
    assert "ERROR: NaturalEarthPackError: mirror contains no requested layers" in env.pack.provision_log
    assert env.pack.saves == [], "save() fails if somebody changed the record meanwhile"


def test_worker_hides_and_logs_unexpected_failure(controller_env, monkeypatch):
    env = controller_env
    errors = []
    monkeypatch.setattr(
        env.nev,
        "provision_pack",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("private filesystem detail")),
    )
    monkeypatch.setattr(env.frappe, "log_error", lambda **kwargs: errors.append(kwargs))

    result = env.controller._run_provision_job(
        "PACK-TEST", ["110m"], None, "git_clone", None
    )

    assert result == {"ok": False, "status": "Failed"}
    assert env.pack.status == "Failed"
    assert env.pack.message == "Provisioning failed due to an internal error. See the Error Log."
    assert "private filesystem detail" in env.pack.provision_log
    assert errors == [{
        "title": "Natural Earth Vector provisioning failed: PACK-TEST",
        "message": "stub traceback",
    }]
    assert env.pack.saves == [], "save() fails if somebody changed the record meanwhile"


def test_no_download_is_queued_while_the_site_works_offline(controller_env, monkeypatch):
    env = controller_env
    monkeypatch.setattr(env.controller, "online_setup_allowed", lambda: False)
    with pytest.raises(ValidationError, match="local_mirror"):
        env.controller.run_provision("PACK-TEST")
    assert env.enqueued == []

    env.pack.source = "local_mirror"  # needs no connection
    assert env.controller.run_provision("PACK-TEST")["queued"] is True


def test_the_form_shows_how_far_a_download_is(controller_env, monkeypatch):
    env = controller_env
    messages = []

    def provision(*_args, progress, **_kwargs):
        progress(1, 129)
        messages.append(env.pack.message)
        raise env.nev.NaturalEarthPackError("Stopped after 1 of 129 layers")

    monkeypatch.setattr(env.nev, "provision_pack", provision)
    env.controller._run_provision_job("PACK-TEST", ["10m"], None, "git_clone", None)
    assert messages == ["1 of 129 layers are ready."]
    assert env.pack.message == "Stopped after 1 of 129 layers"
