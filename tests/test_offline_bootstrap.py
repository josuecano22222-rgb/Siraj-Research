"""Preparing a site for the time without internet: who may, what runs, and what is kept.

The tile provider is a real HTTP server on this machine (see ``_network``).
"""

import json
import sys
import time
import types

import pytest

from tests._network import Server, load

pytest.importorskip("requests")
pytest.importorskip("redis")
pytest.importorskip("PIL.Image")

PNG = b"\x89PNG tile"
IRAQ = (29.0, 38.5, 37.5, 48.8)


@pytest.fixture
def server():
    server = Server()
    server.answer = lambda request: request.reply(200, PNG)
    yield server
    server.close()


@pytest.fixture
def setup(monkeypatch, tmp_path, server):
    """The module, with one provider that permits downloads and one that does not."""
    module = load(monkeypatch, "tile_cache", "offline_bootstrap", site=tmp_path, online_setup_enabled=1,
                  allow_tile_fetch=1, enable_standard_layer=1, enable_aerial_layer=0, enable_usgs_topo_layer=1,
                  active_boundary_dataset="OSM-IQ")
    module.frappe.conf["siraj_tile_servers"] = {
        name: {"url": server.url + "/" + name + "/{z}/{x}/{y}"} for name in ("standard", "usgs_topo")}
    module.dataset_bbox = lambda dataset: IRAQ if dataset else None
    module.done = []

    def step(name, error=None):
        def run(**arguments):
            module.done.append((name, arguments))
            if error:
                raise error
            return {"ok": True}
        return run

    module.step = step
    for path, function in (("world_pack", "import_world_pack"), ("offline_admin", "import_pack"),
                           ("geo_bulk", "sync_boundary_hierarchy"), ("api.geo_package", "export_offline_package")):
        fake = types.ModuleType(f"siraj_research.{path}")
        setattr(fake, function, step(function))
        monkeypatch.setitem(sys.modules, fake.__name__, fake)
    monkeypatch.setattr(module, "_pip", lambda *_arguments: (True, ""))
    return module


def stored(tmp_path):
    root = tmp_path / "private" / "siraj_tile_cache"
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


# ---------------------------------------------------------------------------
# The whole run
# ---------------------------------------------------------------------------
def test_local_steps_run_without_any_permission_to_download(setup, server):
    setup.frappe.settings["work_offline"] = 1
    before = dict(setup.frappe.settings)
    result = setup.prepare_offline_site()
    assert [name for name, _arguments in setup.done] == [
        "import_world_pack", "sync_boundary_hierarchy", "export_offline_package"]
    assert result["wheels"]["skipped"] == result["tiles"]["skipped"] == "downloads_not_allowed"
    assert server.paths == []
    after = {key: value for key, value in setup.frappe.settings.items() if not key.startswith("bootstrap_")}
    assert after == before, "the choices of the administrator stay as they are"
    assert setup.frappe.settings["bootstrap_last_status"] == "complete"


def test_a_site_without_a_dataset_gets_the_detailed_one_of_the_app(setup):
    def import_pack(**_arguments):
        setup.frappe.settings["active_boundary_dataset"] = "SIRAJ-OFFLINE-ADMIN"
        return {}

    setup.frappe.settings["active_boundary_dataset"] = None
    sys.modules["siraj_research.offline_admin"].import_pack = import_pack
    result = setup.prepare_offline_site(tiles=False, wheels=False)
    assert result["dataset"] == "SIRAJ-OFFLINE-ADMIN"
    assert setup.done[1] == ("sync_boundary_hierarchy", {"dataset_code": "SIRAJ-OFFLINE-ADMIN", "create_missing": True})
    assert setup.done[2][0] == "export_offline_package", "browsers need the package to resolve points themselves"


def test_a_failing_step_does_not_stop_the_others(setup):
    sys.modules["siraj_research.geo_bulk"].sync_boundary_hierarchy = setup.step("broken", RuntimeError("damaged row"))
    result = setup.prepare_offline_site(tiles=False)
    assert "damaged row" in result["hierarchy"]["error"]
    assert setup.done[-1][0] == "export_offline_package"
    assert setup.frappe.settings["bootstrap_last_status"] == "complete_with_failures"
    assert setup.frappe.settings["bootstrap_running"] == 0


def test_stop_ends_the_run_at_the_next_step(setup):
    def stop(**_arguments):
        setup.frappe.settings["bootstrap_stop_requested"] = 1
        return {"ok": True}

    sys.modules["siraj_research.world_pack"].import_world_pack = stop
    result = setup.prepare_offline_site()
    assert result["stopped"] and setup.done == []
    assert setup.frappe.settings["bootstrap_last_status"] == "stopped by user"
    assert setup.frappe.settings["bootstrap_running"] == 0


def test_a_dropped_database_connection_does_not_spoil_a_finished_download(setup):
    """MariaDB closes an idle connection while tiles are fetched for a long time."""
    setup.frappe.db.dead = True
    setup._set_status(bootstrap_running=0)
    assert setup.frappe.settings["bootstrap_running"] == 0
    setup.frappe.db.dead, setup.frappe.db.recovers = True, False
    setup._set_status(bootstrap_last_status="complete")  # only bookkeeping: no error
    assert setup.stop_requested() is False


def test_the_job_reads_stop_from_the_database_and_not_from_its_own_memory(setup):
    asked = []
    setup.frappe.db.get_single_value = lambda _doctype, field, cache=True: asked.append((field, cache)) or 0
    setup.stop_requested()
    assert asked == [("bootstrap_stop_requested", False)]
    assert setup.frappe.db.commits == 1, "a transaction does not see what others changed since it began"


# ---------------------------------------------------------------------------
# Tiles
# ---------------------------------------------------------------------------
def test_only_providers_that_permit_it_are_downloaded_from(setup, server, tmp_path):
    result = setup.prewarm_tiles(max_zoom=3, bbox=IRAQ)
    assert result["layers"] == ["usgs_topo"], "OpenStreetMap forbids downloads in advance"
    assert result["written"] == len(server.paths) == setup.plan_tiles(IRAQ, 3)["per_layer"]
    assert {path.split("/")[1] for path in server.paths} == {"usgs_topo"}
    assert setup.tile_cache._manifest_depth("usgs_topo") == 3
    setup.frappe.settings["enable_usgs_topo_layer"] = 0
    assert "permits" in setup.prewarm_tiles(max_zoom=3, bbox=IRAQ)["skipped"]


def test_an_interrupted_download_continues_where_it_stopped(setup, server, monkeypatch):
    monkeypatch.setattr(setup, "_ATTEMPTS", 0)
    answers = iter([200] * 3)

    def three_then_none(request):
        request.reply(next(answers, 500), PNG)

    server.answer = three_then_none
    first = setup.prewarm_tiles(max_zoom=3, bbox=IRAQ)
    assert first["ok"] is False and first["written"] == 3 and first["error"]
    known = setup.tile_cache._manifest_depth("usgs_topo")
    assert known == 2, "only complete zooms are announced"

    setup.connectivity.forget("127.0.0.1")
    server.answer = lambda request: request.reply(200, PNG)
    server.paths.clear()
    second = setup.prewarm_tiles(max_zoom=3, bbox=IRAQ)
    assert (second["ok"], second["cached"]) == (True, 3)
    assert len(server.paths) == second["written"], "nothing is fetched twice"


def test_a_short_outage_is_waited_out(setup, server, monkeypatch):
    monkeypatch.setattr(setup.connectivity, "PAUSES", (0.2,) * 6)
    failures = iter([503, 503])
    server.answer = lambda request: request.reply(next(failures, 200), PNG)
    started = time.time()
    result = setup.prewarm_tiles(max_zoom=2, bbox=IRAQ)
    assert result["ok"] and result["written"] == 3
    assert time.time() - started < 3


def test_stop_ends_the_wait_for_a_provider(setup, server):
    server.answer = lambda request: request.reply(500)
    setup.frappe.settings["bootstrap_stop_requested"] = 0
    monkey = setup.check_stop
    calls = []

    def stop_soon(stage):
        calls.append(stage)
        if len(calls) > 2:
            setup.frappe.settings["bootstrap_stop_requested"] = 1
        monkey(stage)

    setup.check_stop = stop_soon
    with pytest.raises(setup.BootstrapStopped):
        setup.prewarm_tiles(max_zoom=2, bbox=IRAQ)


def test_the_size_of_a_download_is_known_before_it_starts(setup):
    assert setup.plan_tiles(setup.WORLD_BBOX, 6)["per_layer"] == 5_461
    assert setup.largest_zoom(setup.WORLD_BBOX) == 8
    assert setup.largest_zoom(IRAQ) == 13
    with pytest.raises(setup.frappe.ValidationError, match="largest zoom for this area is 8"):
        setup._assert_tile_budget(setup.WORLD_BBOX, 9)
    assert setup._assert_tile_budget(setup.WORLD_BBOX, 9, allow_huge=True)["per_layer"] == 349_525


# ---------------------------------------------------------------------------
# Libraries
# ---------------------------------------------------------------------------
def test_libraries_are_downloaded_only_while_the_folder_is_incomplete(setup, monkeypatch, tmp_path):
    commands, complete = [], [False, True, True]

    def pip(*arguments):
        commands.append(arguments[0])
        return (complete.pop(0), "") if arguments[0] == "install" else (True, "")

    monkeypatch.setattr(setup, "_pip", pip)
    assert setup.download_python_wheels()["ok"]
    assert commands == ["install", "download", "install"]
    assert setup.download_python_wheels()["ok"]
    assert commands[3:] == ["install"], "a complete folder needs no connection"
    monkeypatch.setattr(setup, "_pip", lambda *_arguments: (False, "ERROR: No matching distribution"))
    assert setup.download_python_wheels()["error"] == ["ERROR: No matching distribution"]


# ---------------------------------------------------------------------------
# The endpoints
# ---------------------------------------------------------------------------
@pytest.fixture
def queue(setup, monkeypatch):
    setup.frappe.enqueued = []
    monkeypatch.setattr(setup.frappe, "enqueue", lambda method, **arguments: setup.frappe.enqueued.append(arguments),
                        raising=False)
    return setup.frappe.enqueued


def test_only_administrators_start_and_stop(setup, queue):
    setup.frappe.get_roles = lambda _user=None: ["SIRAJ Viewer"]
    for endpoint in (setup.run_online_setup, setup.request_stop, setup.clear_stop):
        with pytest.raises(setup.frappe.PermissionError):
            endpoint()
    assert queue == []


@pytest.mark.parametrize(("asked", "used"), [(20, 13), (-5, 0), ("x", 11), (None, 11), ("7", 7)])
def test_the_zoom_is_kept_within_limits(setup, queue, asked, used):
    setup.MAX_BOOTSTRAP_ZOOM = 13
    assert setup.run_online_setup(max_zoom=asked)["max_zoom"] == used
    assert (queue[0]["max_zoom"], queue[0]["queue"], queue[0]["job_id"]) == (used, "long", setup.BOOTSTRAP_JOB_ID)
    assert queue[0]["enqueue_after_commit"] is True
    assert setup.frappe.db.commits == 0, "Frappe commits a request itself"


def test_a_download_that_is_too_large_is_refused_before_it_is_queued(setup, queue):
    setup.dataset_bbox = lambda _dataset: setup.WORLD_BBOX
    with pytest.raises(setup.frappe.ValidationError, match="largest zoom"):
        setup.run_online_setup(max_zoom=11)
    setup.frappe.settings["enable_usgs_topo_layer"] = 0
    assert setup.run_online_setup(max_zoom=11)["queued"], "no provider permits downloads, so there is nothing to refuse"


def test_a_second_run_is_refused_but_a_dead_one_does_not_block(setup, queue):
    jobs = sys.modules["frappe.utils.background_jobs"]
    jobs.get_job_status = lambda _job_id: "started"
    with pytest.raises(setup.frappe.ValidationError, match="already running"):
        setup.run_online_setup()
    jobs.get_job_status = lambda _job_id: "failed"
    setup.frappe.settings["bootstrap_running"] = 1  # left by a worker that was killed
    assert setup.run_online_setup()["queued"]


def test_a_queue_that_is_down_leaves_no_running_flag(setup, monkeypatch):
    def broken(*_arguments, **_options):
        raise RuntimeError("Redis is down")

    monkeypatch.setattr(setup.frappe, "enqueue", broken, raising=False)
    with pytest.raises(RuntimeError):
        setup.run_online_setup()
    assert setup.frappe.settings["bootstrap_running"] == 0
    assert setup.frappe.settings["bootstrap_last_status"] == "enqueue failed"


def test_progress_can_be_followed_in_a_file(setup, queue):
    setup.prepare_offline_site(tiles=False)

    def lines():
        return [json.loads(line) for line in setup.progress_path().read_text(encoding="utf-8").splitlines()]

    assert [line["stage"] for line in lines()][:2] == ["start", "boundaries"]
    assert lines()[-1]["message"] == "Offline preparation complete"
    setup.run_online_setup()
    assert [line["stage"] for line in lines()] == ["queued"], "messages of the last run would look like those of this one"
