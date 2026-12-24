"""Import real files in the formats that docs/global-admin-hierarchy.md names.

The files are written here and read back through the same libraries as on a
site. Only the database is replaced.
"""

import json
import sys
import types
import zipfile

import pytest

pytest.importorskip("shapely")
pytest.importorskip("pyogrio")
pyproj = pytest.importorskip("pyproj")

SQUARE = [[43, 33], [44, 33], [44, 34], [43, 34], [43, 33]]
OCHA = {"ADM1_EN": "Al-Anbar", "ADM1_AR": "الأنبار", "ADM1_PCODE": "IQG01", "ADM0_EN": "Iraq", "ADM0_PCODE": "IQ"}
OCHA_2 = {**OCHA, "ADM2_EN": "Al-Rutba", "ADM2_AR": "الرطبة", "ADM2_PCODE": "IQG01Q01"}
OCHA_2025 = {"adm1_name": "Al-Anbar", "adm1_name1": "الأنبار", "adm1_pcode": "IQG01", "adm0_pcode": "IQ", "iso2": "IQ"}
GEOBOUNDARIES = {"shapeName": "Al-Anbar", "shapeISO": "IQ-AN", "shapeID": "123B", "shapeGroup": "IRQ", "shapeType": "ADM1"}
GADM = {"GID_1": "IRQ.1_1", "GID_0": "IRQ", "COUNTRY": "Iraq", "NAME_1": "Al-Anbar", "NL_NAME_1": "الأنبار",
        "ENGTYPE_1": "Province"}
GADM_2 = {**GADM, "GID_2": "IRQ.1.7_1", "NAME_2": "Ar-Rutba", "NL_NAME_2": "NA", "ENGTYPE_2": "District"}
OSM = {"@id": "relation/1", "name": "الأنبار", "name:en": "Al-Anbar", "admin_level": "4", "ISO3166-2": "IQ-AN"}


class Dataset:
    encoding, simplification_tolerance_m, import_batch_size, store_geojson, index_version = "utf-8", 0, 500, 1, 0

    def __init__(self, level):
        self.level = level

    def db_set(self, values, value=None, **kwargs):
        self.__dict__.update(values if isinstance(values, dict) else {values: value})

    def db_update(self):
        pass

    def reload(self):
        pass


@pytest.fixture()
def run(monkeypatch, tmp_path):
    fake = types.ModuleType("frappe")
    fake.db = types.SimpleNamespace(commit=lambda: None, rollback=lambda: None)
    fake.utils = types.SimpleNamespace(now=lambda: "now")
    fake.get_all = lambda *a, **k: [{"name": "Iraq", "code": "iq"}]
    monkeypatch.setitem(sys.modules, "frappe", fake)
    from siraj_research import geo_import

    monkeypatch.setattr(geo_import, "frappe", fake)

    def run(features, level, *, geometry=SQUARE, file="layer.geojson", gazetteer=False, crs=None):
        """Write one file, import it, and return the dataset and the stored rows."""
        path = features if hasattr(features, "suffix") else tmp_path / file
        if path is not features:
            properties = features if isinstance(features, list) else [features]
            kind = "Point" if gazetteer else "Polygon"
            shape = {"type": kind, "coordinates": geometry if gazetteer else [geometry]}
            collection = {"type": "FeatureCollection", "features": [
                {"type": "Feature", "properties": row, "geometry": shape} for row in properties]}
            if crs:
                collection["crs"] = {"type": "name", "properties": {"name": crs}}
            path.write_text(json.dumps(collection))
        dataset, rows = Dataset(level), []
        fake.get_doc = lambda *a, **k: dataset
        monkeypatch.setattr(geo_import, "_upsert_admin_boundary",
                            lambda name, level, record, geojson: rows.append({**record, "level": level}) or True)
        monkeypatch.setattr(geo_import, "_upsert_gazetteer", lambda name, record: rows.append(record) or True)
        try:
            geo_import.import_boundary_job("TEST", str(path), is_gazetteer=gazetteer)
        except Exception:
            assert dataset.import_status == "Failed"
        assert list(tmp_path.glob("extract-*")) == [], "the working folder is removed"
        return dataset, rows

    return run


@pytest.mark.parametrize("properties, level, expected", [
    pytest.param(OCHA, 1, (1, "IQG01", "Al-Anbar", "الأنبار", "IQ"), id="OCHA ADM1"),
    pytest.param(OCHA_2, 2, (2, "IQG01Q01", "Al-Rutba", "الرطبة", "IQG01"), id="OCHA ADM2"),
    pytest.param(OCHA_2, 3, (3, "IQG01Q01", "Al-Rutba", "الرطبة", "IQG01"), id="ADM2 stored as level 3"),
    pytest.param(OCHA_2025, 1, (1, "IQG01", "Al-Anbar", "الأنبار", "IQ"), id="OCHA 2025"),
    pytest.param(GEOBOUNDARIES, 1, (1, "IQ-AN", "Al-Anbar", None, None), id="geoBoundaries"),
    pytest.param({**GEOBOUNDARIES, "shapeISO": ""}, 1, (1, "123B", "Al-Anbar", None, None), id="no ISO code"),
    pytest.param(GADM, 1, (1, "IRQ.1_1", "Al-Anbar", "الأنبار", "IRQ"), id="GADM 1"),
    pytest.param(GADM_2, 2, (2, "IRQ.1.7_1", "Ar-Rutba", None, "IRQ.1_1"), id="GADM 2"),
    pytest.param({"GID_0": "IRQ", "COUNTRY": "Iraq"}, 0, (0, "IRQ", "Iraq", None, None), id="GADM 0"),
    pytest.param(OSM, 0, (1, "relation/1", "Al-Anbar", "الأنبار", None), id="OSM"),
    pytest.param({**OSM, "admin_level": None}, 2, (0, "relation/1", "Al-Anbar", "الأنبار", None), id="OSM unknown"),
])
def test_every_documented_source_keeps_its_codes_names_and_level(run, properties, level, expected):
    dataset, [row] = run(properties, level)
    assert dataset.import_status == "Complete", dataset.import_log
    assert tuple(row.get(key) for key in ("level", "pcode", "name_en", "name_ar", "parent_pcode")) == expected
    assert row["country"] == "Iraq"


def test_a_file_without_a_known_name_column_fails_and_says_why(run):
    dataset, _rows = run({"BEZEICHNUNG": "Anbar", "NUMMER": 7}, 1)
    assert dataset.import_status == "Failed"
    assert "bezeichnung" in dataset.import_log
    assert "name_en" in dataset.import_log


def test_the_log_tells_what_was_not_kept(run):
    dataset, rows = run([OCHA, OCHA, {**OCHA, "ADM1_PCODE": "IQG02", "ADM1_EN": None, "ADM1_AR": None}], 1)
    assert len(rows) == 3
    assert "1 have no name" in dataset.import_log
    assert "1 repeated the code" in dataset.import_log


@pytest.mark.parametrize("crs", ["EPSG:32638", "ESRI:102025", "+proj=aea +lat_1=20 +lat_2=40 +lat_0=30 +lon_0=44 +datum=WGS84"])
def test_projected_files_are_converted_to_degrees(run, tmp_path, crs):
    import numpy as np
    import pyogrio
    import shapely

    project = pyproj.Transformer.from_crs(4326, crs, always_xy=True).transform
    polygon = shapely.Polygon([project(*point) for point in SQUARE])
    path = tmp_path / "projected.gpkg"
    pyogrio.raw.write(str(path), geometry=np.array([shapely.to_wkb(polygon)], dtype=object),
                      field_data=[np.array(["Al-Anbar"], dtype=object)], fields=["name"], geometry_type="Polygon",
                      crs=pyproj.CRS.from_user_input(crs).to_wkt(), driver="GPKG")
    dataset, [row] = run(path, 1)
    assert dataset.import_status == "Complete"
    assert row["geom_full"].bounds == pytest.approx((43, 33, 44, 34), abs=0.05)


def test_metres_without_a_coordinate_system_are_refused(run):
    metres = [[x * 100_000, y * 100_000] for x, y in SQUARE]
    dataset, rows = run(OCHA, 1, geometry=metres)
    assert (dataset.import_status, rows) == ("Failed", [])
    assert ".prj" in dataset.import_log


def test_an_archive_with_one_file_per_level_uses_the_right_one(run, tmp_path):
    path = tmp_path / "irq.zip"
    layer = {"type": "Polygon", "coordinates": [SQUARE]}
    with zipfile.ZipFile(path, "w") as archive:
        for level, row in ((0, {"ADM0_EN": "Iraq", "ADM0_PCODE": "IQ"}), (1, OCHA), (2, OCHA_2)):
            features = [{"type": "Feature", "properties": row, "geometry": layer}]
            archive.writestr(f"irq_admbnda_adm{level}_20190603.geojson",
                             json.dumps({"type": "FeatureCollection", "features": features}))
    _dataset, [row] = run(path, 2)
    assert row["pcode"] == "IQG01Q01"


def test_a_gazetteer_takes_its_position_from_columns_or_from_the_point(run):
    place = {"geonameid": 98182, "name": "Baghdad", "adm0_pcode": "IQ", "country_code": "IQ"}
    for properties, expected in ((place, (33.3, 44.4)), ({**place, "lat": "33.34", "lng": "44.40"}, (33.34, 44.4))):
        _dataset, [row] = run(properties, 0, geometry=[44.4, 33.3], gazetteer=True)
        assert (row["latitude"], row["longitude"]) == expected
        assert (row["pcode"], row["source_id"], row["name_en"], row["country"]) == ("98182", "98182", "Baghdad", "Iraq")
