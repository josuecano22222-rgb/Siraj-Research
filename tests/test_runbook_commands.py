# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The runbook's commands must match the code they call.

Two shipped instructions were wrong in ways only a real bench reveals: a
``resolve_point`` invocation using ``lat``/``lon`` instead of the real
``latitude``/``longitude`` parameters (a ``TypeError`` on the operator's
terminal), and an asset check hitting gunicorn on ``:8000``, which never serves
``/assets`` in production. Both cost a round-trip on a machine we cannot log
in to, so they are pinned here.
"""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RUNBOOK = ROOT / "docs" / "deploy-runbook-v2.4.md"


@pytest.fixture(scope="module")
def runbook() -> str:
    return RUNBOOK.read_text(encoding="utf-8")


def _kwargs(text: str) -> list[dict]:
    """Every ``--kwargs '{…}'`` payload in the runbook, decoded."""
    import json

    payloads = []
    for match in re.finditer(r"--kwargs[\"']?\s*(\{.*?\}|'\{\".*?\}'|\"\{\\.*?\}\")", text):
        raw = match.group(1).strip()
        raw = raw.strip("\"'").replace('\\"', '"')
        try:
            payloads.append(json.loads(raw))
        except Exception:
            continue
    return payloads


def test_resolve_point_uses_the_real_parameter_names(runbook):
    calls = [p for p in _kwargs(runbook) if "latitude" in p or "lat" in p]
    assert calls, "the runbook must verify point resolution"
    for payload in calls:
        assert "latitude" in payload and "longitude" in payload, payload


def test_no_whitelisted_call_uses_a_short_lat_lon(runbook):
    source = (ROOT / "siraj_research/api/geo_resolve.py").read_text(encoding="utf-8")
    signature = re.search(r"def resolve_point\(([^)]*)\)", source).group(1)
    assert "latitude" in signature and "longitude" in signature
    assert "lat=" not in runbook and "lon=" not in runbook


def test_asset_check_covers_nginx_and_explains_gunicorn(runbook):
    assert 'for P in 80 8000' in runbook
    assert "gunicorn does NOT mount /assets" in runbook


def test_runbook_tag_matches_the_package_version(runbook):
    version = re.search(r'__version__ = "([^"]+)"',
                        (ROOT / "siraj_research/__init__.py").read_text()).group(1)
    tags = set(re.findall(r"TAG=(v[\d.]+)", runbook))
    assert tags == {f"v{version}"}, tags


def _build_stamp() -> str:
    """The build the server and desk compare, not a date copied into the test."""
    return re.search(r'SIRAJ_BUILD = "([^"]+)"',
                     (ROOT / "siraj_research/record_icons.py").read_text()).group(1)


def test_expected_build_stamp_matches_the_version(runbook):
    version = re.search(r'__version__ = "([^"]+)"',
                        (ROOT / "siraj_research/__init__.py").read_text()).group(1)
    stamp = _build_stamp()
    assert stamp.endswith(f".v{version}"), stamp
    assert stamp in runbook


def test_release_notes_for_the_current_version_exist():
    version = re.search(r'__version__ = "([^"]+)"',
                        (ROOT / "siraj_research/__init__.py").read_text()).group(1)
    notes = ROOT / f"RELEASE_NOTES_V{version}.md"
    assert notes.is_file(), notes.name
    assert f"v{version}" in notes.read_text(encoding="utf-8")


def test_every_version_probe_points_at_the_release(runbook):
    """A stale ``__version__`` line in the runbook hides a failed checkout."""
    version = re.search(r'__version__ = "([^"]+)"',
                        (ROOT / "siraj_research/__init__.py").read_text()).group(1)
    assert f'`__version__` must read `"{version}"`' in runbook
    assert _build_stamp() in runbook
    assert f"`version`: `{version}`" in runbook or f'`"version": "{version}"`' in runbook
