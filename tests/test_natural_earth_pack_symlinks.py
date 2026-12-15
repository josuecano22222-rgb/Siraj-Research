"""Pure filesystem regression for Natural Earth local-mirror symlink escapes."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "siraj_research/natural_earth_vector.py"


def _load_pack_module(monkeypatch):
    monkeypatch.setitem(sys.modules, "frappe", types.ModuleType("frappe"))
    name = f"_siraj_natural_earth_pack_symlink_test_{id(monkeypatch)}"
    spec = importlib.util.spec_from_file_location(name, MODULE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


def test_local_mirror_layer_symlink_cannot_read_outside_mirror(tmp_path, monkeypatch):
    pack = _load_pack_module(monkeypatch)
    mirror = tmp_path / "site" / "mirror"
    layer_dir = mirror / "geojson"
    layer_dir.mkdir(parents=True)
    outside = tmp_path / "outside.geojson"
    outside.write_text('{"private":"must not be copied"}', encoding="utf-8")
    (layer_dir / "ne_110m_land.geojson").symlink_to(outside)

    with pytest.raises(pack.NaturalEarthPackError, match="outside the mirror"):
        pack._fetch_file(mirror, "ne_110m_land.geojson")
