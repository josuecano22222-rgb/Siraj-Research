"""Names of the first-level units in the registry."""

import json
from pathlib import Path

import pytest

UNITS = json.loads((Path(__file__).resolve().parents[1] / "siraj_research" / "setup" / "reference_data"
                    / "governorates.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("code", "name_en", "name_ar"), [
    ("US-SC", "South Carolina", "كارولاينا الجنوبية"),  # was "The Palmetto State"
    ("IN-JH", "Jharkhand", "جهارخاند"),                  # was "Land of Forests"
    ("PH-PAM", "Pampanga", "بامبانغا"),                  # was "Culinary and Christmas Capital of the Philippines"
    ("MX-CHP", "Chiapas", "تشياباس"),
    ("BR-RN", "Rio Grande do Norte", "ريو غراندي دو نورتي"),
])
def test_a_unit_has_its_name_and_not_a_nickname(code, name_en, name_ar):
    unit = next(unit for unit in UNITS if unit["code"] == code)
    assert (unit["label_en"], unit["label_ar"]) == (name_en, name_ar)


def test_an_update_replaces_only_names_that_were_wrong():
    """The patch overwrites a label that still equals ``replaces``."""
    for unit in UNITS:
        if unit.get("replaces"):
            assert unit["replaces"] != [unit["label_en"], unit["label_ar"]], unit["code"]
