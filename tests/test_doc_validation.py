"""Period rules must hold for text and date values, on every scoped DocType."""

import datetime
import importlib.util
import json
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest

APP = Path(__file__).resolve().parents[1] / "siraj_research"
DOCTYPES = APP / "siraj_research/doctype"


@pytest.fixture
def rules(monkeypatch):
    fake = types.ModuleType("frappe")
    fake.qb = MagicMock()
    monkeypatch.setitem(sys.modules, "frappe", fake)
    spec = importlib.util.spec_from_file_location("doc_validation_under_test", APP / "doc_validation.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Doc:
    """Frappe's own helper, reduced to the comparison it performs."""

    def __init__(self, **values):
        self.values = values

    def validate_from_to_dates(self, earlier, later):
        start, end = self.values.get(earlier), self.values.get(later)
        if start and end:
            as_date = lambda value: datetime.date.fromisoformat(str(value))  # noqa: E731
            if as_date(end) < as_date(start):
                raise ValueError(f"{later} before {earlier}")


@pytest.mark.parametrize("earlier, later", [
    ("start_date", "end_date"), ("assigned_date", "relieved_date"),
    ("founded_date", "closed_date"), ("birth_date", "death_date"),
])
def test_reversed_period_is_rejected_whatever_the_value_types(rules, earlier, later):
    day = datetime.date(2026, 3, 1)
    rules.validate_period_order(_Doc(**{earlier: day, later: "2026-03-01"}))
    rules.validate_period_order(_Doc(**{earlier: "2026-03-01"}))
    with pytest.raises(ValueError, match=later):
        rules.validate_period_order(_Doc(**{earlier: day, later: "2026-02-28"}))


def test_every_period_field_pair_in_the_schema_is_covered(rules):
    covered = {field for pair in rules.PERIOD_FIELDS for field in pair}
    unchecked = {}
    for path in DOCTYPES.glob("*/*.json"):
        payload = json.loads(path.read_text("utf-8"))
        fields = {f["fieldname"] for f in payload.get("fields") or [] if f.get("fieldtype") == "Date"}
        ends = {f for f in fields if f.startswith(("end_", "closed_", "relieved_", "death_"))}
        if missing := ends - covered:
            unchecked[payload["name"]] = missing
    assert not unchecked


def test_rule_lock_skips_blank_parents(rules):
    """That it holds is proved on both engines: ``siraj_research/tests/test_database.py``."""
    rules.lock_for_rule_check("Military Unit", None)
    rules.frappe.qb.update.assert_not_called()
    rules.lock_for_rule_check("Military Unit", "MIL-UNIT-0001")
    rules.frappe.qb.DocType.assert_called_once_with("Military Unit")
    rules.frappe.qb.update.assert_called_once()
