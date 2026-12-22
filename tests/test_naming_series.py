"""Every shipped naming series must expand the way its author intended."""

import json
import re
from pathlib import Path

import pytest

DOCTYPES = Path(__file__).resolve().parents[1] / "siraj_research/siraj_research/doctype"
#: Parts Frappe replaces only when they stand alone between two dots
#: (``frappe.model.naming.parse_naming_series``).
DATE_TOKENS = re.compile(r"(?<![A-Za-z])(?:YYYY|YY|MM|DD|FY|JJJ|WW|timestamp)(?![A-Za-z])")


def _series():
    for path in sorted(DOCTYPES.glob("*/*.json")):
        payload = json.loads(path.read_text("utf-8"))
        for field in payload.get("fields") or []:
            if field.get("fieldname") == "naming_series":
                yield payload["name"], field


@pytest.mark.parametrize("doctype, field", list(_series()), ids=lambda value: value if isinstance(value, str) else "")
def test_date_tokens_are_complete_series_parts(doctype, field):
    options = field["options"].split("\n")
    assert field.get("default", options[0]) in options
    for series in options:
        for part in series.split("."):
            token = DATE_TOKENS.search(part)
            assert token is None or token.group() == part, (
                f"{doctype}: {series!r} would name records with a literal {token.group()!r}")
