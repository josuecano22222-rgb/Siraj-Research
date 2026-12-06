# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""A field called ``name_ar`` must hold Arabic, or nothing.

The pack's level-1 naming chain was ``name:ar → localname``, so every
subdivision OSM has no Arabic translation for got its local name in the Arabic
field: ``IL-TA`` shipped as ``מחוז תל אביב`` and ``NL-BQ3`` as
``Sint Eustatius``. On the reference bench a Tel Aviv click therefore returned
a Hebrew "Arabic name", which is what the operator sees in an Arabic UI.

``name_ar`` is optional on ``Admin Boundary`` and every consumer already reads
``name_ar || name_en``, so the honest value is empty. These tests hold that
line for the shipped artifact, the builder, and the repair pass.
"""

import gzip
import hashlib
import importlib.util
import json
import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACK_DIR = ROOT / "siraj_research" / "offline_data" / "admin_pack_v1"
ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")


def _load_builder():
    path = ROOT / "tools" / "build_offline_admin_pack.py"
    spec = importlib.util.spec_from_file_location("_pack_builder", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def collection() -> dict:
    return json.loads(gzip.decompress((PACK_DIR / "pack.geojson.gz").read_bytes()).decode("utf-8"))


@pytest.fixture(scope="module")
def manifest() -> dict:
    return json.loads((PACK_DIR / "manifest.json").read_text(encoding="utf-8"))


def test_every_arabic_name_is_arabic(collection):
    offenders = [
        (f["properties"]["pcode"], f["properties"]["name_ar"])
        for f in collection["features"]
        if (f["properties"].get("name_ar") or "").strip()
        and not ARABIC.search(f["properties"]["name_ar"])
    ]
    assert offenders == [], offenders


def test_the_two_known_gaps_are_empty_not_mislabelled(collection):
    by_code = {f["properties"]["pcode"]: f["properties"] for f in collection["features"]}
    assert by_code["IL-TA"]["name_ar"] == ""
    assert by_code["IL-TA"]["name_en"] == "Tel Aviv District"
    assert by_code["NL-BQ3"]["name_ar"] == ""
    # the ones that do have Arabic keep it
    assert ARABIC.search(by_code["PS-RBH"]["name_ar"])
    assert by_code["PS-RBH"]["name_ar"] == "محافظة رام الله والبيرة"


def test_manifest_describes_the_file_it_ships_with(manifest):
    raw = (PACK_DIR / "pack.geojson.gz").read_bytes()
    assert manifest["sha256"] == hashlib.sha256(raw).hexdigest()
    assert manifest["bytes"] == len(raw)
    assert manifest["feature_count"] == 95
    assert manifest["counts"] == {"level_0": 6, "level_1": 89}
    assert manifest["renormalized"]["arabic_only_names_cleared"] == ["IL-TA", "NL-BQ3"]


def test_builder_never_labels_a_local_name_as_arabic():
    source = (ROOT / "tools" / "build_offline_admin_pack.py").read_text(encoding="utf-8")
    assert 'name_ar = (tags.get("name:ar") or "").strip()' in source
    assert 'osm.get("localname")' not in source.split("def build_admin1_features")[1]
    assert "if name_ar and not ARABIC.search(name_ar)" in source


def test_renormalize_is_idempotent(tmp_path):
    """Running the repair twice must not keep rewriting the artifact."""
    shutil.copytree(PACK_DIR, tmp_path / "pack")
    builder = _load_builder()
    first = builder.renormalize(tmp_path / "pack")
    sha_after_first = first["manifest"]["sha256"]
    second = builder.renormalize(tmp_path / "pack")
    assert second["cleared"] == []
    assert second["manifest"]["sha256"] == sha_after_first


def test_renormalize_clears_only_the_name(tmp_path):
    """A doctored pack loses the bad name — and nothing else."""
    target = tmp_path / "pack"
    shutil.copytree(PACK_DIR, target)
    collection = json.loads(gzip.decompress((target / "pack.geojson.gz").read_bytes()).decode())
    before_geometry = {}
    for feature in collection["features"]:
        if feature["properties"]["pcode"] == "IL-HA":
            feature["properties"]["name_ar"] = "חיפה"
        before_geometry[feature["properties"]["pcode"]] = feature["geometry"]

    builder = _load_builder()
    # write the doctored collection back through the same writer
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    builder.write_pack(target, collection["features"], manifest["gaps"],
                       manifest["generated"], with_sources="sources" in manifest)

    result = builder.renormalize(target)
    assert "IL-HA" in result["cleared"]

    repaired = json.loads(gzip.decompress((target / "pack.geojson.gz").read_bytes()).decode())
    for feature in repaired["features"]:
        props = feature["properties"]
        assert feature["geometry"] == before_geometry[props["pcode"]]
        if props["pcode"] == "IL-HA":
            assert props["name_ar"] == ""
            assert props["name_en"]
            assert props["area_km2"] > 0
