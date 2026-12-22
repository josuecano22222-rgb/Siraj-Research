"""Keys of other services are encrypted in the database and hidden from every reader."""

import json
import re
from pathlib import Path

DOCTYPES = Path(__file__).resolve().parents[1] / "siraj_research" / "siraj_research" / "doctype"
SECRET = re.compile(r"(api_key|secret|password|token)$")


def test_every_field_with_a_key_is_a_password_field():
    fields = [(path.stem, field) for path in DOCTYPES.glob("*/*.json")
              for field in json.loads(path.read_text(encoding="utf-8")).get("fields", [])
              if SECRET.search(field.get("fieldname") or "")]
    assert {field["fieldname"] for _doctype, field in fields} >= {"stadia_api_key", "online_api_key"}
    for doctype, field in fields:
        assert field["fieldtype"] == "Password", f"{doctype}.{field['fieldname']} can be read by every role"
