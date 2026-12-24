# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Tests for the country identity index.

``country_admin_config.country_index()`` is what stops the form layer from
misreading a country.  Before it existed, the client mapped a country name
to an ISO code by truncating the name to two letters and a handful of
hard-coded strings, so:

* ``"United States"`` → ``"UN"`` (no such country),
* ``"Germany"`` → ``"GE"`` (Georgia),
* ``"Switzerland"`` → ``"SW"`` (no such country),
* every Palestine label → ``"IL"``.

A wrong code has exactly one meaning downstream — "this country has no
administrative levels" — and the form responded by hiding the entire
administrative block.  These tests pin the replacement contract: every
country in the bundled dataset resolves to *itself*, aliases resolve, and
anything unknown stays unknown.

Run with::

    PYTHONPATH=. python -m pytest tests/test_country_index.py -q
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from siraj_research.country_admin_config import (
    COUNTRY_ADMIN_CONFIG,
    COUNTRY_ALIASES,
    clear_country_index_cache,
    country_index,
    get_country_config,
    is_country_configured,
    normalize_country_code,
)

REFERENCE = Path(__file__).resolve().parents[1] / "siraj_research" / "setup" / "reference_data" / "countries.json"


@pytest.fixture(autouse=True)
def _fresh_index():
    clear_country_index_cache()
    yield
    clear_country_index_cache()


def _reference_rows():
    return json.loads(REFERENCE.read_text(encoding="utf-8"))


def test_index_has_names_and_codes():
    index = country_index()
    assert set(index) == {"names", "by_code"}
    assert len(index["by_code"]) >= 249
    assert len(index["names"]) >= 249
    # Keys are folded: lowercase, no punctuation, single spaces.
    for key in list(index["names"])[:50]:
        assert key == key.lower()
        assert "  " not in key
    # Every code maps to a display label.
    for code, labels in index["by_code"].items():
        assert len(code) == 2, code
        assert labels.get("en"), code


def test_every_reference_country_resolves_to_itself():
    """No country may resolve to a *different* country."""
    wrong = []
    for row in _reference_rows():
        code = row["code"]
        for label in (row.get("label_en"), row.get("iso3"), code, code.lower()):
            if not label:
                continue
            resolved = normalize_country_code(label)
            if resolved != code:
                wrong.append((label, resolved, code))
    assert not wrong, f"{len(wrong)} reference labels resolved to the wrong country: {wrong[:10]}"


def test_arabic_labels_resolve():
    rows = [r for r in _reference_rows() if r.get("label_ar")]
    assert len(rows) > 200
    wrong = [(r["label_ar"], normalize_country_code(r["label_ar"]), r["code"]) for r in rows
             if normalize_country_code(r["label_ar"]) != r["code"]]
    assert not wrong, wrong[:10]


@pytest.mark.parametrize("value,expected", [
    # Frappe's Country records are named with labels, not codes.
    ("Israel", "IL"),
    ("Palestinian Territory, Occupied", "PS"),
    ("Occupied Palestinian Territory", "PS"),
    ("State of Palestine", "PS"),
    ("Palestine", "PS"),
    ("West Bank", "PS"),
    ("Israel/Palestine", "IL"),
    ("United States", "US"),
    ("United States of America", "US"),
    ("USA", "US"),
    ("United Kingdom", "GB"),
    ("UK", "GB"),
    ("Netherlands", "NL"),
    ("Holland", "NL"),
    ("The Netherlands", "NL"),
    ("Germany", "DE"),
    ("Switzerland", "CH"),
    ("Spain", "ES"),
    ("Turkey", "TR"),
    ("Türkiye", "TR"),
    ("Czech Republic", "CZ"),
    ("Ivory Coast", "CI"),
    ("Côte d'Ivoire", "CI"),
    ("Burma", "MM"),
    ("Kosovo", "XK"),
    ("Egypt", "EG"),
    ("Iraq", "IQ"),
    ("Lebanon", "LB"),
    # Raw codes, any case.
    ("IL", "IL"), ("il", "IL"), ("ISR", "IL"),
    ("PS", "PS"), ("ps", "PS"), ("PSE", "PS"),
])
def test_known_countries(value, expected):
    assert normalize_country_code(value) == expected


@pytest.mark.parametrize("value", [
    "", "   ", None, "Atlantis", "Narnia", "Zzyzx", "ZZ", "middle earth",
])
def test_unknown_countries_are_not_guessed(value):
    """An unknown country must never be turned into *some* country."""
    assert normalize_country_code(value) == ""


def test_two_letter_inputs_are_validated():
    """A 2-letter string is only accepted when it is a real ISO code."""
    assert normalize_country_code("ZZ") == ""
    assert normalize_country_code("UN") == ""
    # ...but real codes survive even when they are also a name prefix.
    assert normalize_country_code("IN") == "IN"     # India
    assert normalize_country_code("NO") == "NO"     # Norway


def test_containment_respects_word_boundaries():
    assert normalize_country_code("Niger") == "NE"
    assert normalize_country_code("Nigeria") == "NG"
    assert normalize_country_code("Guinea") == "GN"
    assert normalize_country_code("Papua New Guinea") == "PG"
    assert normalize_country_code("Ramallah, State of Palestine (PS)") == "PS"


def test_site_country_table_wins(monkeypatch):
    """The site's Country table is authoritative over bundled labels."""
    from siraj_research import country_admin_config as cfg

    monkeypatch.setattr(cfg, "_site_country_rows", lambda: [("Ruritania", "NL")])
    clear_country_index_cache()
    index = cfg.country_index(use_cache=False)
    assert index["names"]["ruritania"] == "NL"
    assert cfg.normalize_country_code("Ruritania") == "NL"
    # The bundled names survive alongside the site rows.
    assert cfg.normalize_country_code("Netherlands") == "NL"


def test_configured_countries_are_marked_configured():
    for code in COUNTRY_ADMIN_CONFIG:
        assert is_country_configured(code)
        config = get_country_config(code)
        assert config["levels"][0]["id"] == "country"
        assert len(config["levels"]) >= 2


def test_a_country_without_reference_data_gets_real_identity_but_no_levels():
    # Antarctica has no governorate, district or unit records in the bundle,
    # so no hierarchy can be declared for it.
    config = get_country_config("Antarctica")
    assert config["configured"] is False
    assert config["code"] == "AQ"
    assert config["name_en"] == "Antarctica"
    assert [level["id"] for level in config["levels"]] == ["country"]
    assert is_country_configured("Antarctica") is False


def test_a_country_with_only_governorate_records_declares_that_level():
    # Bulgaria's records (both bundled sources) stop at the governorate: that
    # level is declared and nothing below it is invented.
    config = get_country_config("Bulgaria")
    assert config["configured"] is True
    assert config["source"] == "reference-data"
    assert config["code"] == "BG"
    assert [level["id"] for level in config["levels"]] == ["country", "governorate"]
    assert is_country_configured("Bulgaria") is True


def test_aliases_only_reference_real_codes():
    """Every alias must hang off a code the index actually knows.

    ``XK`` (Kosovo) is the one user-assigned code: it is not in ISO 3166-1
    but Frappe sites do carry a Kosovo row, so the index accepts it.
    """
    known = {row["code"] for row in _reference_rows()} | set(COUNTRY_ADMIN_CONFIG) | {"XK"}
    for code in COUNTRY_ALIASES:
        assert code in known, code


def test_boot_payload_carries_the_index():
    """The browser must normalise with the same table the server uses."""
    from siraj_research.record_icons import boot_session

    bootinfo = SimpleNamespace()
    boot_session(bootinfo)
    payload = bootinfo.siraj_record_meta
    index = payload["country_admin_config"]["index"]
    assert index["names"] == country_index()["names"]
    assert "palestine" in index["names"]
    assert index["names"]["palestine"] == "PS"
    assert index["by_code"]["PS"]["en"]


def test_country_table_is_probed_once_per_site(monkeypatch):
    """The Country table is read once per process/site, not per lookup.

    ``normalize_country_code`` runs for every record the resolver touches, so
    a query per call would be an N+1 on the hottest path in the app.
    """
    from siraj_research import country_admin_config as cfg

    calls = {"n": 0}

    def fake_rows():
        calls["n"] += 1
        return [("Ruritania", "NL")]

    monkeypatch.setattr(cfg, "_site_country_rows", fake_rows)
    clear_country_index_cache()
    for _ in range(5):
        cfg.country_index()
        cfg.normalize_country_code("Netherlands")
    assert calls["n"] == 1, f"probed {calls['n']} times; expected one read per site"
    clear_country_index_cache()
    cfg.country_index()
    assert calls["n"] == 2, "clearing the cache must re-probe the Country table"


def test_index_is_rebuilt_when_the_served_site_changes(monkeypatch):
    """A worker that moved to another site must not serve the old rows."""
    from siraj_research import country_admin_config as cfg

    current = {"site": None}
    monkeypatch.setattr(cfg, "_current_site", lambda: current["site"])
    monkeypatch.setattr(
        cfg, "_site_country_rows",
        lambda: [("Ruritania", "NL")] if current["site"] == "site1.local" else [],
    )
    clear_country_index_cache()
    assert cfg.normalize_country_code("Ruritania") == ""
    current["site"] = "site1.local"
    assert cfg.normalize_country_code("Ruritania") == "NL"
