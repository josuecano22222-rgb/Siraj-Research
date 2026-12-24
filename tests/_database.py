"""Let ``siraj_research.database`` work on a test's stand-in for Frappe."""

from __future__ import annotations

import sys
from types import SimpleNamespace

from siraj_research import database

TYPES = {"Data": "varchar", "Link": "varchar", "Select": "varchar", "Text": "text", "Int": "int", "Float": "decimal"}


def wire(monkeypatch, frappe) -> None:
    """Hand the stand-in to the module, with the few names of Frappe that only it needs."""
    db = frappe.db
    db.VARCHAR_LEN, db.type_map = 140, {name: (kind, None) for name, kind in TYPES.items()}
    for name in ("savepoint", "release_savepoint"):
        if not hasattr(db, name):
            setattr(db, name, lambda _name: None)
    schema = SimpleNamespace(NOT_NULL_TYPES=("Check", "Int", "Currency", "Float", "Percent"))
    monkeypatch.setitem(sys.modules, "frappe.database.schema", schema)
    monkeypatch.setattr(database, "frappe", frappe)
