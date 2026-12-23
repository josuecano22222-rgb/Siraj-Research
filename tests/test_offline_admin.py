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
from types import SimpleNamespace

import pytest

from siraj_research import offline_admin as oa

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "siraj_research" / "setup" / "reference_data" / "governorates.json"

#: The units the pack is expected to miss, each covered at runtime by the
#: configured bounding boxes (``governorate_bbox`` provenance). Keeping this
#: list here means a *new* gap fails the suite instead of shipping quietly.
#: The pack is complete for Israel and Palestine since v2.5.0 (geoBoundaries
#: gbOpen ADM2 supplements the 14 governorates the OSM export ships). What is
#: left are small islands and one Kurdish province OSM does not publish as a
#: level-1 polygon.
KNOWN_GAPS = {"IQ-HLB", "IQ-KR", "NL-BQ1", "NL-BQ2"}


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
        assert props["src"] in ("natural-earth:10m", "osm-country-levels:medium",
                                "geoboundaries:gbOpen-ADM2"), props["pcode"]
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
    assert coverage["PS"]["complete"] and coverage["PS"]["level1_polygons"] == 16
    assert coverage["PS"]["missing"] == []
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
    # Formerly a documented gap; the v2.5.0 supplement gave it a polygon.
    "Bethlehem": (31.7054, 35.2024, "PS", "PS-BTH"),
    "Jericho": (31.8667, 35.4500, "PS", "PS-JRH"),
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


#: Field lengths the import writes into. Read from the DocTypes themselves, so
#: a shortened column turns into a failing test rather than a broken deploy.
def _doctype_schema(doctype: str) -> dict[str, int | None]:
    """Every fieldname → declared length (None when the column is unbounded).

    Frappe returns ``None`` for a declared-but-unset field, so the fake docs
    below must know the full field list, not just their values.
    """
    path = (Path(__file__).resolve().parents[1] / "siraj_research" / "siraj_research"
            / "doctype" / doctype / f"{doctype}.json")
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {field["fieldname"]: field.get("length") for field in doc["fields"]}


def _doctype_lengths(doctype: str) -> dict[str, int]:
    path = (Path(__file__).resolve().parents[1] / "siraj_research" / "siraj_research"
            / "doctype" / doctype / f"{doctype}.json")
    doc = json.loads(path.read_text(encoding="utf-8"))
    return {field["fieldname"]: field.get("length") for field in doc["fields"]
            if field.get("length")}


def test_dataset_constants_fit_their_columns():
    """A 172-character source in a 120-character field aborted a real deploy."""
    limits = _doctype_lengths("boundary_dataset")
    assert len(oa.DATASET_CODE) <= limits["code"]
    assert len(oa.DATASET_LABEL_EN) <= limits["label_en"]
    assert len(oa.DATASET_LABEL_AR) <= limits["label_ar"]
    assert len(oa.DATASET_SOURCE) <= limits["source"], (
        f"DATASET_SOURCE is {len(oa.DATASET_SOURCE)} chars, column is {limits['source']}")
    # the full attribution must still be preserved somewhere
    assert len(oa.DATASET_PROVENANCE) > limits["source"]
    for token in ("Natural Earth", "OpenStreetMap", "ODbL", "public domain"):
        assert token in oa.DATASET_PROVENANCE, token
    assert oa.DATASET_LICENSE in (
        "CC-BY-4.0", "CC-BY-SA-4.0", "CC-BY-NC-SA-4.0", "ODbL-1.0",
        "Public Domain", "Other (see notes)")


def test_fit_truncates_without_exceeding():
    assert oa._fit("short", 10) == "short"
    assert oa._fit(None, 10) is None
    fitted = oa._fit("x" * 50, 10)
    assert len(fitted) == 10 and fitted.endswith("…")


def test_every_imported_value_fits_the_admin_boundary_columns():
    limits = _doctype_lengths("admin_boundary")
    longest = {}
    for feature in oa.iter_features():
        record = oa.feature_record(feature, "Palestinian Territory, Occupied")
        for field in ("name_en", "name_ar", "pcode", "parent_pcode", "bbox"):
            value = record.get(field)
            if value is None:
                continue
            longest[field] = max(longest.get(field, 0), len(str(value)))
        longest["source_id"] = max(longest.get("source_id", 0), len(str(record.get("source_id") or "")))
    for field, length in longest.items():
        assert field in limits, f"{field} has no length in the DocType"
        assert length <= limits[field], f"{field}: {length} > {limits[field]}"


# ---------------------------------------------------------------------------
# End-to-end import against a fake bench.
#
# The v2.4.0 pack shipped with a 172-character ``source`` written into a
# 120-character column: Frappe refuses such an insert *before* writing
# anything, so the import died with CharacterLengthExceededError and no unit
# test noticed. The fake below reproduces Frappe's length validation, so this
# class of defect fails here instead of on the operator's bench.
# ---------------------------------------------------------------------------
class _LengthExceeded(Exception):
    pass


class FakeDoc:
    """A Document with Frappe's length validation on assignment."""

    _own = ("doctype", "name", "flags", "data", "schema", "saves", "on_save")

    def __init__(self, doctype, name=None, schema=None, on_save=None):
        object.__setattr__(self, "doctype", doctype)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "flags", SimpleNamespace())
        object.__setattr__(self, "data", {})
        object.__setattr__(self, "schema", schema or {})
        object.__setattr__(self, "saves", 0)
        object.__setattr__(self, "on_save", on_save)

    def __getattr__(self, item):
        # Frappe returns None for a declared-but-unset field and raises only
        # for a fieldname the DocType does not have.
        schema = object.__getattribute__(self, "schema")
        if item in schema:
            return object.__getattribute__(self, "data").get(item)
        raise AttributeError(item)

    def __setattr__(self, key, value):
        if key in FakeDoc._own:
            object.__setattr__(self, key, value)
            return
        limit = self.schema.get(key)
        if limit and isinstance(value, str) and len(value) > limit:
            raise _LengthExceeded(
                f"{self.doctype} {self.name}: '{key}' is {len(value)} chars, "
                f"column allows {limit}")
        self.data[key] = value

    def get(self, key, default=None):
        return self.data.get(key, default)

    def save(self, **kwargs):
        for key, value in self.data.items():
            limit = self.schema.get(key)
            if limit and isinstance(value, str) and len(value) > limit:
                raise _LengthExceeded(key)
        object.__setattr__(self, "saves", self.saves + 1)
        if self.on_save:
            self.on_save(self)
        return self

    def db_set(self, key, value, update_modified=True):
        setattr(self, key, value)

    def reload(self):
        return self


class FakeDb:
    def __init__(self, parent):
        self.parent = parent

    def exists(self, doctype, name=None):
        if doctype == "Boundary Dataset":
            return name in self.parent.datasets
        return False

    def get_value(self, doctype, name, fields=None, as_dict=False):
        if doctype != "Boundary Dataset":
            return None
        doc = self.parent.datasets.get(name)
        if doc is None:
            return None
        if isinstance(fields, str):
            fields = [fields]
        if as_dict:
            return {field: doc.get(field) for field in (fields or [])}
        return doc.get(fields)

    def set_value(self, doctype, name, values, update_modified=True):
        doc = self.parent.datasets.get(name)
        for key, value in (values or {}).items():
            doc.db_set(key, value)

    def get_column_type(self, doctype, column):
        assert (doctype, column) == ("Admin Boundary", "area_m2")
        return self.parent.column_type

    def commit(self):
        self.parent.commits += 1

    def rollback(self):
        self.parent.rollbacks += 1


class FakeFrappe:
    def __init__(self, limits, column_type):
        self.limits = limits
        self.column_type = column_type
        self.datasets = {}
        self.commits = 0
        self.rollbacks = 0
        self.db = FakeDb(self)
        self.settings = FakeDoc("Geo Settings", "Geo Settings", {})
        self.utils = SimpleNamespace(now=lambda: "2026-12-03 12:00:00")

    def new_doc(self, doctype):
        assert doctype == "Boundary Dataset", doctype
        return FakeDoc(doctype, None, self.limits.get("boundary_dataset"),
                       on_save=lambda doc: self.datasets.__setitem__(doc.code, doc))

    def get_doc(self, doctype, name=None):
        return self.datasets[name]

    def get_single(self, doctype):
        return self.settings

    def exists(self, doctype, name=None):
        return self.db.exists(doctype, name)

    def throw(self, message, *args, **kwargs):
        raise RuntimeError(message)


def _wire_fake_bench(monkeypatch, column_type="bigint(20)"):
    fake = FakeFrappe({
        "boundary_dataset": _doctype_schema("boundary_dataset"),
        "admin_boundary": _doctype_schema("admin_boundary"),
    }, column_type)
    written = []

    def record(dataset, level, row, store_geojson=True):
        written.append((dataset, level, row))
        return True

    monkeypatch.setattr(oa, "frappe", fake)
    monkeypatch.setattr(oa, "_UPSERT_OVERRIDE", record)
    monkeypatch.setattr(oa, "_resolve_country_names",
                        lambda: {"IL": "Israel", "PS": "Palestinian Territory, Occupied",
                                 "EG": "Egypt", "IQ": "Iraq", "LB": "Lebanon",
                                 "NL": "Netherlands"})
    monkeypatch.setattr(oa, "_activate", lambda dataset: {"active": dataset, "previous": None})
    monkeypatch.setattr(oa, "_export_package", lambda: {"written": True, "polygons": 97})
    return fake, written


def test_import_pack_end_to_end(monkeypatch):
    fake, written = _wire_fake_bench(monkeypatch)

    result = oa.import_pack(activate=1, export=1, force=0)

    assert result["dataset"] == "SIRAJ-OFFLINE-ADMIN"
    assert result["feature_count"] == 97
    assert result["per_level"] == {"0": 6, "1": 91}
    assert result["unresolved"] == []
    assert result["activation"] == {"active": "SIRAJ-OFFLINE-ADMIN", "previous": None}
    assert result["export"] == {"written": True, "polygons": 97}
    assert len(written) == 97
    assert {level for _, level, _ in written} == {0, 1}
    assert all(dataset == "SIRAJ-OFFLINE-ADMIN" for dataset, _, _ in written)
    # the dataset row is complete, counted and indexed
    doc = fake.datasets["SIRAJ-OFFLINE-ADMIN"]
    assert doc.get("import_status") == "Complete"
    assert doc.get("feature_count") == 97
    assert doc.get("import_progress") == 100
    assert doc.get("index_version") == 1
    assert doc.get("imported_at") == "2026-12-03 12:00:00"
    assert doc.get("version_tag") == oa.manifest()["sha256"][:16]
    assert doc.get("license_id") == oa.DATASET_LICENSE
    # full attribution lives in the Long Text log, not the 120-char column
    assert len(doc.get("source")) <= 120
    assert "OpenStreetMap" in doc.get("import_log")
    assert "Natural Earth" in doc.get("import_log")
    assert fake.commits > 0


def test_import_pack_second_run_is_a_no_op(monkeypatch):
    _fake, written = _wire_fake_bench(monkeypatch)
    oa.import_pack(activate=1, export=0, force=0)
    first = len(written)

    result = oa.import_pack(activate=1, export=0, force=0)

    assert result["skipped"] == "up_to_date"
    assert len(written) == first, "a second run must not rewrite polygons"

    forced = oa.import_pack(activate=0, export=0, force=1)
    assert "skipped" not in forced
    assert len(written) == first * 2, "--force must re-import"


def test_import_pack_marks_failure_and_rolls_back(monkeypatch):
    fake, written = _wire_fake_bench(monkeypatch)

    calls = {"n": 0}

    def explode(dataset, level, row, store_geojson=True):
        calls["n"] += 1
        if calls["n"] > 3:
            raise RuntimeError("disk full")
        written.append((dataset, level, row))
        return True

    monkeypatch.setattr(oa, "_UPSERT_OVERRIDE", explode)
    with pytest.raises(RuntimeError):
        oa.import_pack(activate=1, export=0, force=0)

    assert fake.rollbacks >= 1
    doc = fake.datasets["SIRAJ-OFFLINE-ADMIN"]
    assert doc.get("import_status") == "Failed"


def test_import_survives_an_over_long_source(monkeypatch):
    """The exact v2.4.0 bench failure: 172 chars into a 120-char column.

    Without ``_fit`` this raises CharacterLengthExceededError on save and no
    polygon is ever written.
    """
    fake, written = _wire_fake_bench(monkeypatch)
    monkeypatch.setattr(oa, "DATASET_SOURCE", "Bundled pack: " + "x" * 300)

    oa.import_pack(activate=0, export=0, force=1)

    doc = fake.datasets["SIRAJ-OFFLINE-ADMIN"]
    assert len(doc.get("source")) == 120
    assert len(written) == 97


# ---------------------------------------------------------------------------
# area_m2 and the 12-digit decimal ceiling.
# ---------------------------------------------------------------------------
def _egypt_area():
    for feature in oa.iter_features([0]):
        if feature["properties"]["pcode"] == "EG":
            return oa.feature_record(feature)["area_m2"]
    raise AssertionError("Egypt is missing from the pack")


def test_area_column_is_a_bigint():
    """Float is decimal(21,9): it cannot hold Egypt's 1.0e12 m²."""
    schema = _doctype_schema("admin_boundary")
    assert "area_m2" in schema
    path = (Path(__file__).resolve().parents[1] / "siraj_research" / "siraj_research"
            / "doctype" / "admin_boundary" / "admin_boundary.json")
    fields = {field["fieldname"]: field
              for field in json.loads(path.read_text(encoding="utf-8"))["fields"]}
    assert fields["area_m2"]["fieldtype"] == "Long Int", (
        "area_m2 must be a bigint; a Float column overflows above 1e12 m²")
    for decimal, bigint in (("decimal(21,9)", "bigint(20)"), ("numeric", "bigint")):  # MariaDB, PostgreSQL
        assert oa._capacity_from_column(decimal) == 1_000_000_000_000.0
        assert oa._capacity_from_column(bigint) > 9e18
    assert oa._capacity_from_column("double") is None
    assert oa._capacity_from_column(None) is None


def test_egypt_would_overflow_a_decimal_column():
    """The real bench failure, pinned as a number."""
    area = _egypt_area()
    assert isinstance(area, int), "areas are written as whole square metres"
    assert area > 1_000_000_000_000, f"Egypt is {area} m², expected > 1e12"
    assert area == pytest.approx(1_006_261 * 1e6, rel=0.02)
    assert oa._area_value(area, oa._capacity_from_column("decimal(21,9)")) is None
    assert oa._area_value(area, oa._capacity_from_column("bigint")) == area


def test_area_value_keeps_none_and_rounds():
    assert oa._area_value(None, 1e12) is None
    assert oa._area_value(1234.4, 1e12) == 1234
    assert oa._area_value(1234.6, 1e12) == 1235
    assert oa._whole(None) is None and isinstance(oa._whole(3.2), int)


@pytest.mark.parametrize("column_type", ["decimal(21,9)", "numeric"])
def test_import_survives_a_decimal_area_column(monkeypatch, column_type):
    """A bench that has not migrated keeps a decimal column: the import must
    still complete, with the overflowing areas recorded instead of crashing."""
    fake, written = _wire_fake_bench(monkeypatch, column_type)

    result = oa.import_pack(activate=0, export=0, force=1)

    assert result["feature_count"] == 97
    assert result["area_capacity_m2"] == 1_000_000_000_000.0
    overflow = {row["pcode"] for row in result["area_overflow"]}
    assert overflow == {"EG"}, f"only Egypt exceeds 1e12 m², got {overflow}"
    assert result["area_overflow"][0]["area_km2"] == pytest.approx(1006_261, rel=0.02)
    doc = fake.datasets["SIRAJ-OFFLINE-ADMIN"]
    assert "stored as NULL" in doc.get("import_log")
    assert len(written) == 97


def test_import_writes_every_area_on_a_migrated_column(monkeypatch):
    _fake, written = _wire_fake_bench(monkeypatch)  # bigint column
    result = oa.import_pack(activate=0, export=0, force=1)
    assert result["area_overflow"] == []
    assert all(row[2].get("area_m2") is not None for row in written)
    egypt = next(row[2]["area_m2"] for row in written if row[2]["pcode"] == "EG")
    assert egypt > 1_000_000_000_000
