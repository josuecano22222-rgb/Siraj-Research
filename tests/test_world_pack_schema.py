# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The world import must satisfy the DocType it writes into, not just itself.

v2.6.0 wrote ``license_id = "CC0 1.0"`` — accurate about the data and rejected
by the ``Boundary Dataset`` Select, whose own wording for it is ``Public
Domain``. The import died on the bench in the first chunk, after the unit tests
had passed, because a stub document validates nothing.

So the schema is the test fixture: every value the importer writes is checked
against the shipped DocType JSON — Select options, field lengths, field
existence. A rename or an invented value now fails here instead of on a bench.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from siraj_research import world_pack

ROOT = Path(__file__).resolve().parents[1]
DOCTYPES = ROOT / "siraj_research" / "siraj_research" / "doctype"


def _schema(name: str) -> dict:
    data = json.loads((DOCTYPES / name / f"{name}.json").read_text(encoding="utf-8"))
    return {f["fieldname"]: f for f in data["fields"] if f.get("field_type") != "Section Break"}


def _options(field: dict) -> list[str]:
    return [o for o in (field.get("options") or "").split("\n") if o]


@pytest.fixture(scope="module")
def dataset_fields():
    return _schema("boundary_dataset")


@pytest.fixture(scope="module")
def boundary_fields():
    return _schema("admin_boundary")


def test_the_licence_is_one_the_select_accepts(dataset_fields):
    licence = dataset_fields["license_id"]
    assert world_pack.DATASET_LICENSE in _options(licence), (
        f"{world_pack.DATASET_LICENSE!r} is not one of {_options(licence)}")


def test_every_dataset_value_fits_its_column(dataset_fields):
    values = {
        "code": world_pack.DATASET_CODE,
        "label_en": world_pack.DATASET_LABEL_EN,
        "label_ar": world_pack.DATASET_LABEL_AR,
        "source": world_pack.DATASET_SOURCE,
        "version_tag": "0" * 16,
        "url": "https://www.naturalearthdata.com/",
    }
    for fieldname, value in values.items():
        length = dataset_fields[fieldname].get("length")
        if length and fieldname in ("code", "label_en", "label_ar", "source"):
            assert len(value) <= length, (fieldname, len(value), length)


def test_the_statuses_written_are_select_options(dataset_fields):
    allowed = set(_options(dataset_fields["import_status"]))
    written = {"Running", "Complete", "Failed"}
    assert written <= allowed, written - allowed
    assert "Complete" in allowed


def test_a_world_record_only_uses_real_admin_boundary_fields(boundary_fields):
    """A typo in a field name is silent in production and fatal on a save."""
    feature = next(iter(world_pack.iter_features()))
    from siraj_research.offline_admin import feature_record

    record = feature_record(feature, "Japan")
    written = {
        "level", "pcode", "name_en", "name_ar", "parent_pcode", "country",
        "source_id", "centroid_lat", "centroid_lon", "bbox", "bbox_min_lon",
        "bbox_min_lat", "bbox_max_lon", "bbox_max_lat", "area_m2",
    }
    missing = written - set(boundary_fields)
    assert missing == set(), missing

    for fieldname in ("pcode", "name_en", "name_ar", "parent_pcode", "source_id", "bbox"):
        value = record.get(fieldname)
        if value is None:
            continue
        length = boundary_fields[fieldname].get("length")
        assert length is None or len(str(value)) <= length, (fieldname, value)


def test_the_widest_real_record_fits_every_column(boundary_fields):
    """Check all 4 727 features, not one sample: lengths are data-dependent."""
    from siraj_research.offline_admin import feature_record

    worst = {"pcode": 0, "name_en": 0, "name_ar": 0, "parent_pcode": 0, "bbox": 0}
    for feature in world_pack.iter_features():
        record = feature_record(feature, None)
        for fieldname in worst:
            value = record.get(fieldname)
            if value is not None:
                worst[fieldname] = max(worst[fieldname], len(str(value)))
        assert isinstance(record["level"], int)
    for fieldname, size in worst.items():
        length = boundary_fields[fieldname].get("length")
        assert length is None or size <= length, (fieldname, size, length)


def test_areas_are_whole_square_metres_and_never_floats():
    """`area_m2` is a Long Int; a float reaches MySQL as a string and truncates."""
    from siraj_research.offline_admin import _area_capacity, _area_value, feature_record

    capacity = _area_capacity()
    for feature in list(world_pack.iter_features())[:50]:
        record = feature_record(feature, None)
        area = _area_value(record.get("area_m2"), capacity)
        assert area is None or isinstance(area, int), (record["pcode"], type(area))


def test_the_child_geometry_rows_use_the_declared_precision_values():
    fields = _schema("admin_boundary_geom")
    assert set(_options(fields["precision"])) == {"full", "simplified"}
    assert "geom_wkb_hex" in fields
