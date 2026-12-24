"""Map tiles under every condition of the connection: there is always a picture.

The provider is a real HTTP server on this machine (see ``_network``).
"""

import io
import os
import sqlite3
import time

import pytest

from tests._network import Server, load

pytest.importorskip("requests")
pytest.importorskip("redis")
Image = pytest.importorskip("PIL.Image")

DRAWN, ENLARGED, PROVIDER = 510, 508, 256
RED, GREEN, BLUE, YELLOW = (200, 0, 0), (0, 200, 0), (0, 0, 200), (200, 200, 0)


def picture(*colours) -> bytes:
    """A tile with one colour, or with one in each quarter."""
    colours = colours * 4 if len(colours) == 1 else colours
    image = Image.new("RGB", (PROVIDER, PROVIDER))
    half = PROVIDER // 2
    for number, colour in enumerate(colours):
        image.paste(colour, (number % 2 * half, number // 2 * half, number % 2 * half + half, number // 2 * half + half))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


@pytest.fixture
def server():
    server = Server()
    server.answer = lambda request: request.reply(200, picture(RED))
    yield server
    server.close()


@pytest.fixture
def tiles(monkeypatch, tmp_path, server):
    module = load(monkeypatch, "tile_cache", site=tmp_path, enable_standard_layer=1, enable_aerial_layer=0,
                  allow_tile_fetch=1)
    module.frappe.conf["siraj_tile_servers"] = {
        name: {"url": server.url + "/" + name + "/{z}/{x}/{y}.png"} for name in ("standard", "nasa_modis")}
    return module


def look(module, z=3, x=1, y=2, layer="standard"):
    """Ask for a tile as a browser does. Returns the width that tells its origin."""
    response = module.tile(layer, str(z), str(x), str(y))
    assert response.status_code == 200
    response.width = Image.open(io.BytesIO(response.data)).width
    return response


def files(tmp_path):
    root = tmp_path / "private" / "siraj_tile_cache"
    return sorted(str(path.relative_to(root)) for path in root.rglob("*") if path.is_file())


def let_the_pause_end(module):
    known = module.connectivity._Server("127.0.0.1")
    known.save({**known.load(), "retry_at": time.time() - 1})


def test_a_tile_is_fetched_once_and_then_works_without_the_provider(tiles, server, tmp_path):
    first = look(tiles)
    assert (first.width, first.headers["X-Siraj-Cache"]) == (PROVIDER, "MISS")
    server.close()
    again = look(tiles)
    assert (again.width, again.headers["X-Siraj-Cache"]) == (PROVIDER, "HIT")
    assert again.headers["Cache-Control"] == "private, max-age=604800"
    assert server.paths == ["/standard/3/1/2.png"]
    assert files(tmp_path) == ["standard/base/3/1/2.png"], "no temporary file is left behind"


def test_a_slow_provider_does_not_hold_up_the_map(tiles, server, monkeypatch):
    monkeypatch.setattr(tiles, "_PATIENCE", 0.1)
    server.answer = lambda request: time.sleep(0.6) or request.reply(200, picture(RED))
    started = time.time()
    first = look(tiles)
    assert time.time() - started < 0.5
    assert first.width == DRAWN and first.headers["Cache-Control"] == "private, max-age=1"
    time.sleep(0.8)
    assert look(tiles).width == PROVIDER, "the answer came later and was kept"
    assert len(server.paths) == 1


def test_an_outage_costs_one_wait_for_all_tiles_and_leaves_no_hole(tiles, server, monkeypatch):
    monkeypatch.setattr(tiles, "_TIMEOUT", 0.3)
    monkeypatch.setattr(tiles, "_PATIENCE", 1)
    server.answer = lambda request: time.sleep(5)
    started = time.time()
    widths = {look(tiles, 4, x, y).width for x in range(5) for y in range(5)}
    assert widths == {DRAWN}
    assert time.time() - started < 6, "drawing takes a moment, but nobody waits for the provider again"
    assert len(server.paths) == 1
    state = tiles.provider("standard")
    assert state["state"] == "paused" and state["text"] and state["retry_in"] >= 1


def test_after_an_outage_one_tile_tries_and_then_all_follow(tiles, server):
    server.answer = lambda request: request.reply(500)
    look(tiles)
    server.answer = lambda request: request.reply(200, picture(RED))
    assert look(tiles, x=5).width == DRAWN, "still paused"
    let_the_pause_end(tiles)
    assert tiles.provider("standard")["state"] == "trying"
    assert len(server.paths) == 1
    assert [look(tiles, x=x).width for x in (5, 6)] == [PROVIDER] * 2
    assert tiles.provider("standard") == {"state": "ready"}


def test_a_missing_tile_is_drawn_and_not_asked_for_again(tiles, server, tmp_path):
    server.answer = lambda request: request.reply(404)
    assert [look(tiles).width for _ in range(3)] == [DRAWN] * 3
    assert len(server.paths) == 1
    assert files(tmp_path) == ["standard/base/3/1/2.png"]
    assert tiles.provider("standard")["state"] == "ready", "a gap in the map is not an outage"


def test_a_login_page_is_not_a_tile(tiles, server, tmp_path):
    server.answer = lambda request: request.reply(200, b"<html>Please sign in</html>")
    assert look(tiles).width == DRAWN
    assert files(tmp_path) == []
    assert "login page" in tiles.provider("standard")["text"]


def test_a_larger_stored_tile_is_enlarged_where_the_exact_one_is_missing(tiles, server):
    server.answer = lambda request: request.reply(200, picture(RED, GREEN, BLUE, YELLOW))
    look(tiles, 3, 1, 2)
    tiles.frappe.settings["allow_tile_fetch"] = 0
    for x, y, colour in ((2, 4, RED), (3, 4, GREEN), (2, 5, BLUE), (3, 5, YELLOW)):
        answer = look(tiles, 4, x, y)
        assert answer.width == ENLARGED
        middle = Image.open(io.BytesIO(answer.data)).convert("RGB").getpixel((254, 254))
        assert all(abs(got - wanted) < 12 for got, wanted in zip(middle, colour, strict=True)), (x, y, middle)
    assert look(tiles, 8, 32, 64).width == DRAWN, "beyond four levels the picture would be useless"


def test_an_expired_tile_is_renewed_or_shown_during_an_outage(tiles, server, tmp_path):
    look(tiles)
    path = tmp_path / "private" / "siraj_tile_cache" / files(tmp_path)[0]
    os.utime(path, (0, 0))
    server.answer = lambda request: request.reply(503)
    old = look(tiles)
    assert (old.width, old.headers["Cache-Control"]) == (PROVIDER, "private, max-age=3600")
    tiles.connectivity.forget("127.0.0.1")
    server.answer = lambda request: request.reply(200, picture(GREEN))
    renewed = look(tiles)
    assert renewed.headers["X-Siraj-Cache"] == "MISS" and renewed.data != old.data


@pytest.mark.parametrize("setting", [{"work_offline": 1}, {"allow_tile_fetch": 0}])
def test_a_switched_off_provider_is_not_asked(tiles, server, setting):
    tiles.frappe.settings.update(setting)
    assert look(tiles).width == DRAWN
    assert tiles.provider("standard")["state"] == "disabled"
    assert server.paths == []


def test_labels_are_left_out_rather_than_drawn_over(tiles):
    tiles.frappe.settings.update(enable_hybrid_layer=1, allow_tile_fetch=0)
    assert look(tiles, layer="hybrid").width == DRAWN
    assert look(tiles, layer="hybrid_labels").width == 1


def test_an_older_satellite_picture_is_better_than_none(tiles):
    tiles.frappe.settings.update(enable_nasa_modis_layer=1, nasa_gibs_date="2026-05-01")
    assert look(tiles, layer="nasa_modis").width == PROVIDER
    tiles.frappe.settings.update(nasa_gibs_date="2026-06-01", allow_tile_fetch=0)
    assert look(tiles, layer="nasa_modis").width == ENLARGED


def map_pack(tmp_path, attribution="Survey <script>of Iraq"):
    folder = tmp_path / "private" / "siraj_maps"
    folder.mkdir(parents=True)
    db = sqlite3.connect(folder / "standard.mbtiles")
    db.execute("CREATE TABLE metadata (name TEXT, value TEXT)")
    db.executemany("INSERT INTO metadata VALUES (?, ?)", [("format", "png"), ("attribution", attribution)])
    db.execute("CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB)")
    db.execute("CREATE UNIQUE INDEX tile ON tiles (zoom_level, tile_column, tile_row)")
    db.execute("INSERT INTO tiles VALUES (3, 1, ?, ?)", (7 - 2, picture(BLUE)))  # rows count from the south
    db.commit()
    db.close()


def test_a_map_pack_comes_before_the_provider(tiles, server, tmp_path):
    map_pack(tmp_path)
    packed = look(tiles)
    assert (packed.width, packed.headers["X-Siraj-Cache"]) == (PROVIDER, "PACK")
    assert server.paths == []
    assert look(tiles, x=5).headers["X-Siraj-Cache"] == "MISS", "outside the pack the provider is asked"
    tiles.frappe.settings["work_offline"] = 1
    assert look(tiles, 4, 2, 4).width == ENLARGED, "the pack also serves deeper zooms"
    credit = tiles.active_layer()["layers"][0]["attribution"]
    assert "OpenStreetMap" in credit and credit.endswith("Survey of Iraq")


def test_a_damaged_map_pack_does_not_take_the_map_away(tiles, tmp_path):
    folder = tmp_path / "private" / "siraj_maps"
    folder.mkdir(parents=True)
    (folder / "standard.mbtiles").write_bytes(b"not a database")
    assert look(tiles).headers["X-Siraj-Cache"] == "MISS"


def test_the_choice_starts_with_the_layer_of_the_settings_and_always_has_the_local_map(tiles):
    def keys():
        return [layer["key"] for layer in tiles.active_layer()["layers"]]

    tiles.frappe.settings.update(enable_aerial_layer=1, default_tile_layer="aerial", enable_toner_layer=1)
    assert keys() == ["aerial", "standard", "local"], "a map without its key is not offered"
    tiles.frappe.settings.update(stadia_api_key="*****", default_tile_layer="toner")
    assert keys()[0] == "toner"
    tiles.frappe.settings.update(enable_standard_layer=0, enable_aerial_layer=0, enable_toner_layer=0)
    assert keys() == ["local"]
    assert look(tiles, layer="local").width == DRAWN


def test_only_readers_get_tiles_and_only_of_enabled_layers(tiles):
    with pytest.raises(tiles.frappe.PermissionError, match="Layer disabled"):
        tiles.tile("aerial", "3", "1", "2")
    with pytest.raises(tiles.frappe.DoesNotExistError):
        tiles.tile("../../etc", "3", "1", "2")
    for coordinate in (("a", "0", "0"), ("3", "-1", "0"), ("3", "8", "0"), ("23", "0", "0")):
        with pytest.raises(tiles.frappe.ValidationError, match="Invalid tile coordinate"):
            tiles.tile("standard", *coordinate)
    tiles.frappe.readable = False
    for endpoint in (lambda: tiles.tile("standard", "3", "1", "2"), tiles.active_layer, lambda: tiles.provider("local")):
        with pytest.raises(tiles.frappe.PermissionError):
            endpoint()


def test_a_key_is_sent_to_the_provider_but_never_logged(tiles, server, caplog):
    tiles.frappe.settings.update(enable_toner_layer=1, stadia_api_key="secret/key")
    tiles.frappe.conf["siraj_tile_servers"]["toner"] = {"url": server.url + "/{z}/{x}/{y}.png?api_key={k}"}
    server.answer = lambda request: request.reply(401)
    look(tiles, layer="toner")
    assert server.paths == ["/3/1/2.png?api_key=secret%2Fkey"]
    assert "refused" in caplog.text and "secret" not in caplog.text
    assert "key" in tiles.provider("toner")["text"]


def test_the_oldest_tiles_make_room_but_never_an_area_downloaded_in_advance(tiles, tmp_path):
    tiles.store_tile(tiles._manifest_path(), b'{"layers": {"standard": {"max_zoom": 13}}}')
    for age, (zoom, x) in enumerate([(16, 1), (16, 2), (13, 1), (16, 3)]):
        path = tiles._cache_path("standard", zoom, x, 0, "png", "base")
        tiles.store_tile(path, b"0" * 1024 * 1024)
        os.utime(path, (age, age))
    tiles.frappe.settings["tile_cache_max_mb"] = 2
    assert tiles.prune_cache() == 2
    assert files(tmp_path) == ["standard/base/13/1/0.png", "standard/base/16/3/0.png"]
    assert tiles.frappe.settings["tile_cache_count"] == 2
    tiles.frappe.settings.update(tile_cache_max_mb=1, work_offline=1)
    assert tiles.prune_cache() == 0, "a site without a connection cannot get a tile again"
