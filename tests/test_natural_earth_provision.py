"""The Natural Earth download against a real git repository on this machine."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import types
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAYERS = ["ne_110m_coastline.geojson", "ne_110m_lakes.geojson", "ne_110m_land.geojson"]


def _git(folder, *arguments):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=test", "-c", "user.email=test@example.org",
                    *arguments], check=True, capture_output=True)


@pytest.fixture
def pack(tmp_path, monkeypatch):
    source = tmp_path / "source"
    (source / "geojson").mkdir(parents=True)
    _git(source, "init", "--quiet")
    _git(source, "config", "uploadpack.allowFilter", "true")
    _git(source, "config", "uploadpack.allowAnySHA1InWant", "true")
    for name in LAYERS:
        (source / "geojson" / name).write_text(json.dumps({"type": "FeatureCollection", "name": name}))
    _git(source, "add", ".")
    _git(source, "commit", "--quiet", "-m", "data")

    frappe = types.ModuleType("frappe")
    site = tmp_path / "site"
    site.mkdir()
    frappe.get_site_path = lambda *parts: str(site.joinpath(*parts))
    frappe.get_app_path = lambda _app, *parts: str(ROOT / "siraj_research" / Path(*parts))
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    spec = importlib.util.spec_from_file_location("_natural_earth_provision_test",
                                                  ROOT / "siraj_research/natural_earth_vector.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "SOURCE_URL", source.as_uri())
    monkeypatch.setattr(module, "_RETRY_AFTER", ())
    module.source, module.site, module.fetched = source, site, []
    real = module._git

    def counted(*arguments, **options):
        if "cat-file" in arguments:
            module.fetched.append(arguments[-1])
        return real(*arguments, **options)

    monkeypatch.setattr(module, "_git", counted)
    return module


def _break_at(module, monkeypatch, number):
    """The connection is lost while file ``number`` is on its way."""
    real = module._git

    def broken(*arguments, **options):
        if "cat-file" in arguments and len(module.fetched) >= number:
            options["stdout"].write(b'{"type": "Feat')
            raise module.NaturalEarthPackError("Could not resolve host: github.com")
        return real(*arguments, **options)

    monkeypatch.setattr(module, "_git", broken)


def test_an_interrupted_download_keeps_its_layers_and_continues(pack, monkeypatch):
    with monkeypatch.context() as patch:
        _break_at(pack, patch, 2)
        with pytest.raises(pack.NaturalEarthPackError, match="Stopped after 2 of 3 layers: Could not resolve"):
            pack.provision_pack(["110m"], layers=LAYERS)
    assert sorted(pack.read_manifest()["layers"]) == LAYERS[:2]
    assert pack.read_manifest()["scales"] == [], "maps must not choose a scale that is not complete"
    assert not (pack.pack_root() / LAYERS[2]).exists(), "half a file is never put in place"
    assert not list(pack.pack_root().glob("*.tmp")), "nothing is left behind"

    pack.fetched.clear()
    manifest = pack.provision_pack(["110m"], layers=LAYERS)
    assert len(pack.fetched) == 1, "only the missing file is fetched"
    assert manifest["scales"] == ["110m"] and manifest["stats"]["file_count"] == 3
    with zipfile.ZipFile(pack.zip_path()) as archive:
        assert sorted(archive.namelist()) == ["manifest.json", *LAYERS]


def test_a_damaged_or_outdated_layer_is_replaced(pack):
    pack.provision_pack(["110m"], layers=LAYERS)
    path = pack.pack_root() / LAYERS[0]
    complete = path.read_bytes()
    path.write_bytes(complete[:-1] + b" ")  # the same length
    newer = pack.source / "geojson" / LAYERS[1]
    newer.write_text('{"type": "FeatureCollection", "name": "corrected"}')
    _git(pack.source, "commit", "--quiet", "-a", "-m", "correction")

    pack.fetched.clear()
    pack.provision_pack(["110m"], layers=LAYERS)
    assert len(pack.fetched) == 2
    assert path.read_bytes() == complete
    assert "corrected" in (pack.pack_root() / LAYERS[1]).read_text()


def test_a_second_run_does_not_drop_what_the_first_one_stored(pack):
    pack.provision_pack(["110m"], layers=LAYERS[:1])
    mirror = pack.site / "mirror"
    mirror.mkdir()
    (mirror / "ne_50m_land.geojson").write_text('{"type": "FeatureCollection"}\n')
    manifest = pack.provision_pack(["50m"], layers=["ne_50m_land.geojson"], source="local_mirror",
                                   mirror_path=str(mirror))
    assert manifest["scales"] == ["110m", "50m"]
    assert sorted(manifest["layers"]) == [LAYERS[0], "ne_50m_land.geojson"]


def test_an_incomplete_file_in_the_mirror_does_not_replace_a_good_one(pack):
    pack.provision_pack(["110m"], layers=LAYERS[:1])
    good = (pack.pack_root() / LAYERS[0]).read_bytes()
    mirror = pack.site / "mirror"
    mirror.mkdir()
    (mirror / LAYERS[0]).write_bytes(good[:-5])
    with pytest.raises(pack.NaturalEarthPackError, match="incomplete"):
        pack.provision_pack(["110m"], layers=LAYERS[:1], source="local_mirror", mirror_path=str(mirror))
    assert (pack.pack_root() / LAYERS[0]).read_bytes() == good


def test_a_download_that_the_disk_cannot_hold_does_not_begin(pack, monkeypatch):
    monkeypatch.setattr(shutil, "disk_usage", lambda _path: types.SimpleNamespace(free=1_000_000))
    with pytest.raises(pack.NaturalEarthPackError, match="Not enough free disk space"):
        pack.provision_pack(["50m"])
    assert pack.fetched == []


def test_a_dead_source_is_tried_again_and_then_reported(pack, monkeypatch):
    waits = []
    monkeypatch.setattr(pack, "_RETRY_AFTER", (1, 2))
    monkeypatch.setattr(pack.time, "sleep", waits.append)
    monkeypatch.setattr(pack, "SOURCE_URL", (pack.source.parent / "gone").as_uri())
    with pytest.raises(pack.NaturalEarthPackError):
        pack.provision_pack(["110m"], layers=LAYERS)
    assert waits == [1, 2]
