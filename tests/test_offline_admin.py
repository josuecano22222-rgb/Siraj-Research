# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Tests for the bundled offline administrative pack.

The pack is the only geography a fresh site has before anyone imports
anything: country polygons plus every ISO 3166-2 subdivision that the site
seeds as a ``Governorate`` record. If it is wrong, every map click is wrong,
so these tests treat it as data with a contract:

* the file matches its manifest (hash, size, feature count);
* every feature is a valid, closed MultiPolygon with a real P-code;
* every level-1 P-code is one the site actually seeds, for its own country;
* the documented gaps are exactly the units that have no polygon;
* known cities resolve to the expected country *and* first-level unit.

Run with::

    PYTHONPATH=. python -m pytest tests/test_offline_admin.py -q
"""

import gzip
import json
from pathlib import Path

import pytest

from siraj_research import offline_admin as oa

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "siraj_research" / "setup" / "reference_data" / "governorates.json"

#: The units the pack is expected to miss, each covered at runtime by the
#: configured bounding boxes (``governorate_bbox`` provenance). Keeping this
#: list here means a *new* gap fails the suite instead of shipping quietly.
KNOWN_GAPS = {"PS-BTH", "PS-JEM", "IQ-KR", "NL-BQ1", "NL-BQ2"}


@pytest.fixture(scope="module")
def manifest():
    return oa.manifest()


@pytest.fixture(scope="module")
def features():
    return list(oa.iter_features())


@pytest.fixture(scope="module")
def reference_units():
    rows = json.loads(REFERENCE.read_text(encoding="utf-8"))
    units = {}
    for row in rows:
        if row.get("code"):
            units[row["code"]] = row.get("country")
    return units


def test_pack_exists_and_matches_manifest(manifest):
    assert oa.pack_path().is_file(), "the bundled pack must ship with the app"
    assert oa.pack_sha256() == manifest["sha256"], "pack bytes drifted from the manifest"
    assert oa.pack_path().stat().st_size == manifest["bytes"]


def test_gzip_is_reproducible():
    """A rebuilt pack must be byte-identical (mtime 0, sorted JSON)."""
    raw = oa.pack_path().read_bytes()
    assert raw[4:8] == b"\x00\x00\x00\x00", "gzip mtime must be zero"


def test_verify_pack_is_clean():
    report = oa.verify_pack()
    assert report["ok"], report["problems"]
    assert report["feature_count"] == len(list(oa.iter_features()))


def test_levels_and_parents(features):
    levels = {feature["properties"]["lvl"] for feature in features}
    assert levels == {0, 1}, levels
    countries = {f["properties"]["pcode"] for f in features if f["properties"]["lvl"] == 0}
    assert countries == {"IL", "PS", "EG", "IQ", "LB", "NL"}
    for feature in features:
        props = feature["properties"]
        if props["lvl"] == 0:
            assert props["parent"] is None, props["pcode"]
        else:
            assert props["parent"] in countries, props["pcode"]
            assert props["pcode"].startswith(props["parent"] + "-"), props["pcode"]


def test_every_feature_has_names_and_source(features):
    for feature in features:
        props = feature["properties"]
        assert props["name_en"], props["pcode"]
        assert props["src"] in ("natural-earth:10m", "osm-country-levels:medium")
        assert props["area_km2"] > 0, props["pcode"]
        min_lon, min_lat, max_lon, max_lat = props["bbox"]
        assert -180 <= min_lon < max_lon <= 180, props["pcode"]
        assert -90 <= min_lat < max_lat <= 90, props["pcode"]


def test_level1_codes_are_the_seeded_units(features, reference_units):
    """A polygon for a unit the site does not seed would never link."""
    mismatched = []
    unknown = []
    for feature in features:
        props = feature["properties"]
        if props["lvl"] != 1:
            continue
        country = reference_units.get(props["pcode"])
        if country is None:
            unknown.append(props["pcode"])
        elif country != props["parent"]:
            mismatched.append((props["pcode"], country, props["parent"]))
    assert not unknown, f"pack units that are not seeded: {unknown}"
    assert not mismatched, f"pack units filed under the wrong country: {mismatched}"


def test_gaps_are_exactly_the_documented_ones(features, reference_units):
    present = {f["properties"]["pcode"] for f in features}
    countries = {f["properties"]["pcode"] for f in features if f["properties"]["lvl"] == 0}
    expected = {code for code, country in reference_units.items() if country in countries}
    missing = expected - present
    assert missing == KNOWN_GAPS, f"undocumented gaps: {sorted(missing - KNOWN_GAPS)}"
    assert set(oa.gap_codes()) == KNOWN_GAPS, "the manifest must document the gaps"
    assert all(":" in entry for entry in oa.manifest()["gaps"]), "each gap needs a reason"


def test_coverage_report_matches_the_pack():
    coverage = oa.coverage_report()
    assert set(coverage) == {"IL", "PS", "EG", "IQ", "LB", "NL"}
    assert coverage["IL"]["complete"] and coverage["IL"]["level1_polygons"] == 6
    assert coverage["PS"]["level1_polygons"] == 14
    assert coverage["PS"]["missing"] == ["PS-BTH", "PS-JEM"]
    assert coverage["EG"]["complete"] and coverage["EG"]["level1_polygons"] == 27


#: (label, lat, lon) → (country, first-level unit or None when it is a gap)
KNOWN_POINTS = {
    "Tel Aviv": (32.0853, 34.7818, "IL", "IL-TA"),
    "Haifa": (32.7940, 34.9896, "IL", "IL-HA"),
    "Eilat": (29.5577, 34.9519, "IL", "IL-D"),
    "Ramallah": (31.9038, 35.2034, "PS", "PS-RBH"),
    "Nablus": (32.2211, 35.2544, "PS", "PS-NBS"),
    "Gaza City": (31.5017, 34.4667, "PS", "PS-GZA"),
    "Hebron": (31.5326, 35.0998, "PS", "PS-HBN"),
    "Jenin": (32.4597, 35.2956, "PS", "PS-JEN"),
    "Khan Yunis": (31.3400, 34.3060, "PS", "PS-KYS"),
    "Cairo": (30.0444, 31.2357, "EG", "EG-C"),
    "Amsterdam": (52.3676, 4.9041, "NL", "NL-NH"),
    "Beirut": (33.8938, 35.5018, "LB", "LB-BA"),
    "Baghdad": (33.3152, 44.3661, "IQ", "IQ-BG"),
    # A documented gap: the country must still resolve, the governorate is
    # supplied at runtime by the configured bounding box.
    "Bethlehem": (31.7054, 35.2024, "PS", None),
}


@pytest.fixture(scope="module")
def index():
    shapely = pytest.importorskip("shapely")
    from shapely.geometry import shape
    from shapely.strtree import STRtree

    geometry = []
    props = []
    for feature in oa.iter_features():
        geometry.append(shape(feature["geometry"]))
        props.append(feature["properties"])
    return shapely, geometry, props, STRtree(geometry)


@pytest.mark.parametrize("label", sorted(KNOWN_POINTS))
def test_known_points_resolve(index, label):
    _, geometry, props, tree = index
    from shapely.geometry import Point

    lat, lon, expected_country, expected_unit = KNOWN_POINTS[label]
    point = Point(lon, lat)
    hits = [props[i] for i in tree.query(point) if geometry[i].covers(point)]
    countries = {hit["pcode"] for hit in hits if hit["lvl"] == 0}
    units = {hit["pcode"] for hit in hits if hit["lvl"] == 1}
    assert countries == {expected_country}, f"{label}: {countries}"
    if expected_unit:
        assert expected_unit in units, f"{label}: {units}"
    else:
        assert not units, f"{label} is a documented gap but matched {units}"


def test_no_unit_overlaps_another_unit_in_the_same_country(index):
    """Two governorships covering one point would make resolution ambiguous."""
    _, geometry, props, tree = index
    overlaps = []
    for i, feature in enumerate(props):
        if feature["lvl"] != 1:
            continue
        for j in tree.query(geometry[i]):
            other = props[j]
            if j == i or other["lvl"] != 1 or other["parent"] != feature["parent"]:
                continue
            shared = geometry[i].intersection(geometry[j]).area
            if shared > 1e-6:  # ~0.01 km²: shared vertices, not shared land
                overlaps.append((feature["pcode"], other["pcode"], round(shared, 6)))
    assert not overlaps, f"overlapping units: {overlaps[:5]}"


def test_feature_record_maps_a_row():
    feature = next(f for f in oa.iter_features([1]) if f["properties"]["pcode"] == "PS-RBH")
    record = oa.feature_record(feature, "Palestinian Territory, Occupied")
    assert record["pcode"] == "PS-RBH"
    assert record["level"] == 1
    assert record["parent_pcode"] == "PS"
    assert record["country"] == "Palestinian Territory, Occupied"
    assert record["name_en"].startswith("Ramallah")
    assert record["geom_full"] is not None
    assert 200e6 < record["area_m2"] < 1_000e6  # ~340 km²
    west, south, east, north = record["bbox"].split(",")
    assert 34.8 < float(west) < float(east) < 35.5
    assert 31.7 < float(south) < float(north) < 32.2


def test_country_area_is_close_to_reality():
    """A projected-area bug would show up as a 30 %+ error.

    Tolerance is 15 %: the reference figures are total area (land + inland
    water) while Natural Earth maps the coastline, so the Netherlands in
    particular lands ~11 % low. A missing cos(latitude) correction would put
    Israel at roughly 14 000 km² instead of 22 000.
    """
    expected_km2 = {"EG": 1_010_408, "IL": 22_072, "PS": 6_020, "LB": 10_452, "NL": 41_850}
    for feature in oa.iter_features([0]):
        code = feature["properties"]["pcode"]
        if code not in expected_km2:
            continue
        geometry = oa.feature_geometry(feature)
        area = oa._area_m2(geometry) / 1e6
        truth = expected_km2[code]
        assert abs(area - truth) / truth < 0.15, f"{code}: {area:.0f} km² vs {truth} km²"


def test_iter_records_is_complete_and_keyed():
    rows = list(oa.iter_records({"IL": "Israel"}))
    assert len(rows) == len(list(oa.iter_features()))
    for level, record in rows:
        assert level in (0, 1)
        assert record["pcode"]
        assert record["geom_full"] is not None
        # Unresolved countries stay visible instead of being dropped.
    assert all(record["country"] == "Israel" for _, record in rows
               if record["pcode"] == "IL")


def test_import_pack_is_idempotent(monkeypatch):
    """A second run with the same hash must not touch a single row."""
    written = []

    class FakeDb:
        def __init__(self):
            self.values = {"version_tag": oa.manifest()["sha256"][:16],
                           "import_status": "Complete",
                           "feature_count": oa.manifest()["feature_count"]}

        def exists(self, *args, **kwargs):
            return True

        def get_value(self, *args, **kwargs):
            return dict(self.values)

        def commit(self):  # pragma: no cover - trivial
            pass

    class FakeFrappe:
        db = FakeDb()

        @staticmethod
        def throw(message, *args, **kwargs):
            raise AssertionError(message)

    monkeypatch.setattr(oa, "frappe", FakeFrappe)
    monkeypatch.setattr(oa, "_upsert_admin_boundary", lambda *a, **k: written.append(a), raising=False)
    monkeypatch.setattr(oa, "_activate", lambda dataset: {"active": dataset})
    monkeypatch.setattr(oa, "_export_package", lambda: {"written": False})

    result = oa.import_pack(activate=1, export=0, force=0)
    assert result["skipped"] == "up_to_date"
    assert written == []


def test_version_and_build_stamp_agree():
    """The build stamp a browser prints must name the released version."""
    from siraj_research import __version__
    from siraj_research.record_icons import SIRAJ_BUILD

    assert SIRAJ_BUILD.endswith("v" + __version__), (SIRAJ_BUILD, __version__)
    assert oa.manifest()["generated"] <= "2026-12-03"


def test_bench_commands_print_their_result():
    """Click drops return values; a silent command is useless to an operator."""
    source = (Path(__file__).resolve().parents[1] / "siraj_research" / "commands.py").read_text()
    assert "def _emit(result):" in source
    for command in ("install_offline_pack", "offline_pack_status"):
        body = source.split("def " + command, 1)[1]
        body = body.split("@siraj_research.command", 1)[0]
        assert "def run():" in body, command
        assert "_emit(_with_site(context, run))" in body, command
    assert 'siraj_research.command("install-offline-pack")' in source
    assert 'siraj_research.command("offline-pack-status")' in source
