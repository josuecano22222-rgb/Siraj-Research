"""Requests to other servers under every condition a network can be in.

The server is real and runs on this machine, so the time limits, the reasons and
the recovery are those of the HTTP library that production uses.
"""

import socket
import threading
import time

import pytest

from tests._network import Server, load_connectivity

pytest.importorskip("requests")
pytest.importorskip("redis")


@pytest.fixture
def server():
    server = Server()
    yield server
    server.close()


@pytest.fixture
def net(monkeypatch):
    return load_connectivity(monkeypatch)


def failure(net, url, **kwargs):
    with pytest.raises(net.Unavailable) as caught:
        net.fetch(url, **kwargs)
    return caught.value


def let_the_pause_end(net, host="127.0.0.1"):
    server = net._Server(host)
    server.save({**server.load(), "retry_at": time.time() - 1})


def test_normal_connection(net, server):
    assert net.state("127.0.0.1")["state"] == "unknown"
    assert net.fetch(server.url + "/tile") == b"ok"
    assert net.state("127.0.0.1")["state"] == "ready"
    assert server.agents[0].startswith("SIRAJ-Research/"), "public services block anonymous requests"


def test_a_document_that_does_not_exist_is_not_an_outage(net, server):
    server.answer = lambda request: request.reply(404, b"no such tile")
    assert net.fetch(server.url) is None
    assert net.state("127.0.0.1")["state"] == "ready"


def test_working_offline_makes_no_request(monkeypatch, server):
    net = load_connectivity(monkeypatch, work_offline=1)
    assert failure(net, server.url).reason == "disabled"
    assert not net.available("127.0.0.1")
    net.frappe.settings["work_offline"] = 0
    net.frappe.conf["siraj_work_offline"] = 1
    assert failure(net, server.url).reason == "disabled"
    assert server.paths == []


def test_a_server_that_never_answers_costs_one_wait(net, server):
    server.answer = lambda request: time.sleep(5)
    started = time.time()
    assert failure(net, server.url, timeout=0.3).reason == "timeout"
    assert time.time() - started < 1.5
    started = time.time()
    for _click in range(50):
        failure(net, server.url, timeout=0.3)
    assert time.time() - started < 0.2, "a known outage must not cost time again"
    assert len(server.paths) == 1


def test_an_answer_that_trickles_in_ends_at_the_time_limit(net, server):
    """Every byte resets the read timeout of the HTTP library."""

    def trickle(request):
        request.send_response(200)
        request.send_header("Content-Length", "1000")
        request.end_headers()
        for _byte in range(40):
            request.wfile.write(b"x")
            time.sleep(0.1)

    server.answer = trickle
    started = time.time()
    assert failure(net, server.url, timeout=0.4).reason == "timeout"
    assert time.time() - started < 2


def test_a_name_server_that_does_not_answer_ends_at_the_time_limit(net, monkeypatch):
    """Without a connection, looking up a name takes up to half a minute."""
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: time.sleep(20))
    started = time.time()
    assert failure(net, "https://tiles.example.org/1", timeout=0.2).reason == "timeout"
    assert time.time() - started < 2


def test_no_connection_is_told_apart_from_a_failing_service(net, server, monkeypatch):
    server.answer = lambda request: request.reply(502)
    assert failure(net, server.url).reason == "error"

    def no_route(*args, **kwargs):
        raise socket.gaierror(-3, "Temporary failure in name resolution")

    monkeypatch.setattr(socket, "getaddrinfo", no_route)
    assert failure(net, "https://tiles.example.org/1").reason == "offline"
    assert net.reason_text("offline") != net.reason_text("error")


def test_a_closed_port_and_a_dropped_connection(net, server):
    port = server.httpd.server_port
    server.answer = lambda request: request.hang_up()
    assert failure(net, server.url).reason == "timeout"
    net.forget("127.0.0.1")
    server.close()
    assert failure(net, f"http://127.0.0.1:{port}").reason == "timeout"


def test_an_answer_that_breaks_off_is_not_used(net, server):
    def half(request):
        request.send_response(200)
        request.send_header("Content-Length", "1000")
        request.end_headers()
        request.wfile.write(b"half")
        request.hang_up()

    server.answer = half
    assert failure(net, server.url).reason == "timeout"


def test_the_login_page_of_a_network_is_not_an_answer(net, server):
    server.answer = lambda request: request.reply(200, b"<html>Please sign in</html>")
    assert failure(net, server.url, usable=lambda body: body.startswith(b"\x89PNG")).reason == "invalid"
    net.forget("127.0.0.1")
    server.answer = lambda request: request.reply(302, Location="http://login.hotel.example/")
    assert failure(net, server.url).reason == "invalid"
    net.forget("127.0.0.1")
    server.answer = lambda request: (request.reply(200, b"moved") if request.path == "/new"
                                     else request.reply(301, Location="/new"))
    assert net.fetch(server.url + "/old") == b"moved"


def test_a_too_large_answer_is_cut_off(net, server):
    server.answer = lambda request: request.reply(200, b"x" * 300_000)
    assert failure(net, server.url, max_bytes=100_000).reason == "invalid"


def test_a_busy_service_says_how_long_to_wait(net, server):
    server.answer = lambda request: request.reply(429, Retry_After="600")
    error = failure(net, server.url)
    assert error.reason == "busy" and 590 < error.retry_at - time.time() <= 600


def test_a_refused_key_is_not_repeated_every_few_seconds(net, server):
    server.answer = lambda request: request.reply(403)
    error = failure(net, server.url + "/?key=secret")
    assert error.reason == "refused" and error.retry_at - time.time() > 250
    assert "secret" not in str(error)


def test_pauses_grow_until_the_service_returns(net, server):
    server.answer = lambda request: request.reply(500)
    pauses = []
    for _round in range(8):
        pauses.append(round(failure(net, server.url).retry_at - time.time()))
        let_the_pause_end(net)
    assert pauses == [15, 30, 60, 120, 300, 900, 900, 900]

    server.answer = lambda request: request.reply(200, b"back")
    assert net.fetch(server.url) == b"back"
    assert net.state("127.0.0.1")["state"] == "ready"
    server.answer = lambda request: request.reply(500)
    time.sleep(0.01)
    assert round(failure(net, server.url).retry_at - time.time()) == 15, "a new outage starts small"


def test_after_a_pause_one_request_tries_for_all(net, server):
    server.answer = lambda request: request.reply(500)
    failure(net, server.url)
    let_the_pause_end(net)
    server.answer = lambda request: time.sleep(5)
    results = []

    def click():
        started = time.time()
        failure(net, server.url, timeout=0.5)
        results.append(time.time() - started)

    clicks = [threading.Thread(target=click) for _ in range(6)]
    [click.start() for click in clicks]
    [click.join() for click in clicks]
    assert len(server.paths) == 2
    assert sorted(results)[4] < 0.3, "only the request that tries may wait"


def test_requests_that_fail_side_by_side_count_as_one_failure(net, server):
    server.answer = lambda request: time.sleep(5)
    tiles = [threading.Thread(target=failure, args=(net, server.url), kwargs={"timeout": 0.4}) for _ in range(6)]
    [tile.start() for tile in tiles]
    [tile.join() for tile in tiles]
    known = net._Server("127.0.0.1").load()
    assert known["rounds"] == 1 and known["retry_at"] - known["failed_at"] <= 15.1


def test_an_intermittent_connection_does_not_pause_a_working_service(net, server):
    """One lost request among answered ones is bad luck, not an outage."""
    slow = threading.Event()

    def answer(request):
        if request.path == "/lost":
            slow.wait(5)
        request.reply(200, b"ok")

    server.answer = answer
    lost = threading.Thread(target=failure, args=(net, server.url + "/lost"), kwargs={"timeout": 0.5})
    lost.start()
    time.sleep(0.1)
    assert net.fetch(server.url + "/found") == b"ok"
    lost.join()
    slow.set()
    assert net.state("127.0.0.1")["state"] == "ready"
    assert net.fetch(server.url + "/found") == b"ok"


def test_a_slow_answer_is_kept_for_later_without_a_wait(net, server):
    """A map asks for twenty tiles at once. Each may hold a web worker only briefly."""

    def answer(request):
        time.sleep(0.4)
        request.reply(200, b"tile")

    server.answer = answer
    kept = []
    started = time.time()
    with pytest.raises(net.Pending):
        net.fetch_and_keep(server.url, kept.append, patience=0.05)
    assert time.time() - started < 0.3 and kept == []
    time.sleep(0.7)
    assert kept == [b"tile"]
    assert net.state("127.0.0.1")["state"] == "ready"


def test_an_answer_on_its_way_is_not_requested_again(net, server):
    server.answer = lambda request: time.sleep(0.4) or request.reply(200, b"tile")
    kept = []
    for _look in range(5):
        with pytest.raises(net.Pending):
            net.fetch_and_keep(server.url, kept.append, patience=0.02)
    time.sleep(0.7)
    assert (len(server.paths), kept) == (1, [b"tile"])
    server.answer = lambda request: request.reply(200, b"newer")
    assert net.fetch_and_keep(server.url, kept.append, patience=2) == b"newer"


def test_requests_in_the_queue_are_dropped_when_the_server_fails(net, server):
    """A map asks for forty tiles, and six requests run at a time."""
    server.answer = lambda request: time.sleep(5)
    for number in range(40):
        with pytest.raises(net.Pending):
            net.fetch_and_keep(f"{server.url}/{number}", print, patience=0.001, timeout=0.5)
    time.sleep(1.5)
    assert len(server.paths) == net._PARALLEL
    assert net.state("127.0.0.1")["state"] == "paused"


def test_a_fast_answer_is_returned_at_once(net, server):
    kept = []
    assert net.fetch_and_keep(server.url, kept.append, patience=2) == b"ok"
    assert kept == [b"ok"]
    server.answer = lambda request: request.reply(500)
    time.sleep(0.01)
    with pytest.raises(net.Unavailable):
        net.fetch_and_keep(server.url, kept.append, patience=2)
    assert kept == [b"ok"]


def test_a_request_that_hangs_in_the_background_still_pauses_the_server(net, monkeypatch):
    """Nobody waits for it, so the next request has to notice."""
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: time.sleep(20))
    with pytest.raises(net.Pending):
        net.fetch_and_keep("https://tiles.example.org/1", print, patience=0.05, timeout=0.2)
    time.sleep(1.3)
    with pytest.raises(net.Unavailable) as caught:
        net.fetch_and_keep("https://tiles.example.org/2", print, patience=0.05, timeout=0.2)
    assert caught.value.reason == "timeout"
    assert net.state("tiles.example.org")["state"] == "paused"


def test_an_answer_that_cannot_be_stored_is_reported(net, server):
    def full_disk(body):
        raise OSError(28, "No space left on device")

    with pytest.raises(net.Unavailable) as caught:
        net.fetch_and_keep(server.url, full_disk, patience=2)
    assert caught.value.reason == "error"
    assert net.state("127.0.0.1")["state"] == "ready", "the server is not to blame"
