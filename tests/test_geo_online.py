"""The optional geocoder: parsing, stored answers and what happens during an outage.

The service is a real HTTP server on this machine (see ``_network``).
"""

import json
import os
import threading
import time

import pytest

from siraj_research import geo_online as go
from tests._network import Server, load

ANSWER = {"address": {"country": "Iraq", "country_code": "iq", "state": "Baghdad", "city": "Baghdad"}}
LOCAL = {"admin_chain": {"country": {"name_en": "Iraq", "pcode": "IQ"}}}
SETTINGS = {"online_geocoder_enabled": 1, "online_provider": go.PROVIDERS[0], "online_cache_days": 30,
            "online_rate_limit_per_min": 6000, "online_fallback_when": "Missing any level"}


@pytest.fixture
def server():
    server = Server()
    server.answer = lambda request: request.reply(200, json.dumps(ANSWER).encode())
    yield server
    server.close()


@pytest.fixture
def geocoder(monkeypatch, tmp_path, server):
    """``start(**settings)`` is the geocoder after a restart: the folder of the site stays."""
    pytest.importorskip("requests")
    pytest.importorskip("redis")

    def start(**settings):
        module = load(monkeypatch, "geo_online", site=tmp_path, **SETTINGS, **settings)
        module.frappe.conf["siraj_geocoder_url"] = server.url + "/reverse"
        # No waiting for a turn between the lookups of a test, except where a test is about it.
        monkeypatch.setattr(module, "_settings", lambda read=module._settings: {**read(), "min_interval_s": 0})
        return module

    return start


def age(module, days):
    for path in module._answers().glob("*/*.json"):
        moment = time.time() - days * 86400
        os.utime(path, (moment, moment))


def test_nominatim_parsing_does_not_overwrite_country_code():
    payload = {"address": {
        "country": "Iraq", "country_code": "iq", "state": "Baghdad",
        "county": "Baghdad", "city": "Baghdad", "suburb": "Karrada",
    }}
    parsed = go.parse_nominatim(payload)
    assert parsed["admin_chain"]["country"]["pcode"] == "IQ"
    assert parsed["admin_chain"]["governorate"]["name_en"] == "Baghdad"
    assert parsed["admin_chain"]["community"]["name_en"] == "Karrada"


def test_esri_and_photon_parsers():
    esri = go.parse_esri({"address": {
        "CountryCode": "SY", "Region": "Damascus", "Subregion": "Damascus",
        "City": "Damascus", "Neighborhood": "Al-Midan",
    }})
    assert esri["admin_chain"]["country"]["name_en"] == "SY"
    assert esri["admin_chain"]["district"]["name_en"] == "Damascus"
    photon = go.parse_photon({"features": [{"properties": {
        "country": "Lebanon", "countrycode": "lb", "state": "Beirut",
        "city": "Beirut", "name": "Mar Mikhael",
    }}]})
    assert photon["admin_chain"]["country"]["pcode"] == "LB"
    assert photon["nearest_place"]["name_en"] == "Mar Mikhael"


def test_google_address_components_mapping():
    payload = {"results": [{"name": "Damascus", "address_components": [
        {"long_name": "Syria", "short_name": "SY", "types": ["country"]},
        {"long_name": "Damascus Governorate", "short_name": "DI",
         "types": ["administrative_area_level_1"]},
        {"long_name": "Damascus", "short_name": "DM", "types": ["locality"]},
        {"long_name": "Al-Midan", "short_name": "MD",
         "types": ["neighborhood"]},
    ]}]}
    parsed = go.parse_google(payload)
    assert parsed["admin_chain"]["country"]["pcode"] == "SY"
    assert parsed["admin_chain"]["municipality"]["name_en"] == "Damascus"
    assert parsed["admin_chain"]["community"]["name_en"] == "Al-Midan"


def test_an_answer_is_kept_on_disk_and_needs_no_network_again(geocoder, server):
    assert geocoder().lookup(33.512345, 36.2)["cached"] is False
    after_restart = geocoder()
    server.close()
    answer = after_restart.lookup(33.512301, 36.2)
    assert answer["cached"] is True
    assert answer["admin_chain"]["governorate"] == {
        "name_en": "Baghdad", "name_ar": None, "pcode": None, "source": "nominatim", "confidence": "medium"}
    assert len(server.paths) == 1


def test_only_rounded_coordinates_leave_the_server(geocoder, server):
    module = geocoder()
    module.lookup(33.512345678, 36.298765432)
    assert server.paths == ["/reverse?format=jsonv2&lat=33.5123&lon=36.2988&zoom=14&addressdetails=1"]
    stored = [str(path) for path in module._answers().rglob("*.json")]
    assert len(stored) == 1 and "33.5" not in stored[0], "file names do not show where somebody looked"


def test_an_expired_answer_is_renewed_or_kept_during_an_outage(geocoder, server):
    module = geocoder()
    module.lookup(33.5, 36.2)
    age(module, 31)
    server.answer = lambda request: request.reply(500)
    during = module.lookup(33.5, 36.2)
    assert during["expired"] and during["admin_chain"]["country"]["name_en"] == "Iraq"
    module = geocoder()  # a restart forgets the pause
    server.answer = lambda request: request.reply(200, json.dumps({"address": {"country": "Syria"}}).encode())
    assert module.lookup(33.5, 36.2)["admin_chain"]["country"]["name_en"] == "Syria"


@pytest.mark.parametrize(("problem", "reason"), [
    (lambda request: request.reply(500), "error"),
    (lambda request: request.reply(403), "refused"),
    (lambda request: request.reply(429, Retry_After="30"), "busy"),
    (lambda request: request.reply(200, b"<html>Please sign in</html>"), "invalid"),
])
def test_a_failure_has_a_reason_and_is_not_kept_as_an_answer(geocoder, server, problem, reason):
    module = geocoder()
    server.answer = problem
    assert module.lookup(33.5, 36.2)["error"] == reason
    assert module.lookup(10.0, 20.0)["error"] == reason
    assert len(server.paths) == 1, "a failing service is left alone for a while"
    assert not list(module._answers().rglob("*.json"))


def test_a_silent_service_costs_seconds_once(geocoder, server, monkeypatch):
    module = geocoder()
    monkeypatch.setattr(module, "_TIMEOUT", 0.3)
    server.answer = lambda request: time.sleep(3)
    started = time.time()
    assert module.lookup(33.5, 36.2)["error"] == "timeout"
    for step in range(20):
        module.lookup(33.5 + step, 36.2)
    assert time.time() - started < 2


def test_the_offer_tells_what_is_possible(geocoder, server):
    module = geocoder()
    assert module.offer(LOCAL, 33.5, 36.2) == {"state": "possible", "provider": go.PROVIDERS[0]}
    assert server.paths == [], "to offer is not to ask"
    module.lookup(33.5, 36.2)
    server.answer = lambda request: request.reply(500)
    module.lookup(10, 20)
    assert module.offer(LOCAL, 33.5, 36.2)["state"] == "stored", "a kept answer does not need the service"
    offer = module.offer(LOCAL, 10, 20)
    assert offer["state"] == "unavailable" and offer["text"]
    module.frappe.settings["work_offline"] = 1
    assert "works offline" in module.offer(LOCAL, 10, 20)["text"]
    module.frappe.settings["online_geocoder_enabled"] = 0
    assert module.offer(LOCAL, 33.5, 36.2) is None


def test_a_disabled_geocoder_is_never_asked(geocoder, server):
    module = geocoder()
    module.frappe.settings["online_geocoder_enabled"] = 0
    assert module.lookup(1, 2)["skipped"] == "disabled"
    module.frappe.settings.update(online_geocoder_enabled=1, work_offline=1)
    assert module.lookup(1, 2)["error"] == "disabled"
    assert server.paths == []


def test_all_workers_share_one_queue(geocoder, server, monkeypatch):
    """Nominatim allows one request per second for all users of a site together."""
    module = geocoder()
    cfg = {**module._settings(), "rate_limit_per_min": 300, "min_interval_s": 0}  # one per 0.2 s
    monkeypatch.setattr(module, "_settings", lambda: cfg)
    moments = []
    server.answer = lambda request: moments.append(time.time()) or request.reply(200, json.dumps(ANSWER).encode())
    threads = [threading.Thread(target=module.lookup, args=(step, 2)) for step in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    gaps = [later - earlier for earlier, later in zip(sorted(moments), sorted(moments)[1:], strict=False)]
    assert len(moments) == 4 and min(gaps) > 0.15
    monkeypatch.setattr(module, "MAX_WAIT", 0.1)
    module.lookup(50, 2)
    assert module.lookup(51, 2)["error"] == "busy", "nobody waits longer than MAX_WAIT for a turn"


def test_old_answers_are_deleted(geocoder):
    module = geocoder()
    module.lookup(33.5, 36.2)
    age(module, 100)
    assert module.prune_answers() == 0, "an expired answer is still of use without a connection"
    age(module, 400)
    assert module.prune_answers() == 1


@pytest.mark.parametrize(("chain", "missing_any", "missing_country"), [
    ({}, True, True),
    ({"country": {"name_en": "Iraq", "pcode": "IQ"}}, True, False),
    ({"country": {"name_en": "Netherlands", "pcode": "NL"}, "governorate": {"name_en": "Flevoland"},
      "municipality": {"name_en": "Dronten"}}, False, False),
    # Jordan declares districts and villages from its reference data, so a
    # governorate alone leaves levels that the app can expect to fill.
    ({"country": {"name_en": "Jordan", "pcode": "JO"}}, True, False),
    ({"country": {"name_en": "Jordan", "pcode": "JO"}, "governorate": {"name_en": "Amman"}}, True, False),
])
def test_when_the_geocoder_can_add_something(chain, missing_any, missing_country):
    answer = {"admin_chain": chain}
    for mode, expected in (("Missing any level", missing_any), ("Missing country", missing_country), ("Always", True)):
        assert go.should_fallback(answer, {"enabled": True, "fallback_when": mode}) is expected, mode
        assert go.should_fallback(answer, {"enabled": False, "fallback_when": mode}) is False
