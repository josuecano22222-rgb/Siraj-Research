"""Independent check of Governorate admin_level against ISO 3166-2.

Method (independent of tools/derive_governorate_levels.py): a subdivision with
no ISO ``parent_code`` is a first-tier unit (level 1); one with a parent is a
second-tier unit (level 2). Every stored Governorate code must be an ISO 3166-2
code, and its stored admin_level must match that depth. Rows whose level is
unresolved (null/0) are reported, not matched.

Requires the ``pycountry`` package (ISO 3166-2 data). Run with:
    python tools/verify_governorate_levels_iso.py [--write docs/hierarchy/level-1-iso-check.json]
"""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

import pycountry

REF = Path(__file__).resolve().parents[1] / "siraj_research" / "setup" / "reference_data" / "governorates.json"


def check() -> dict:
    rows = json.loads(REF.read_text(encoding="utf-8"))
    subs = {s.code: s for s in pycountry.subdivisions}
    summary: collections.Counter = collections.Counter()
    mismatches, not_iso, unresolved = [], [], []
    for row in rows:
        code, stored = row["code"], row.get("admin_level")
        if code not in subs:
            not_iso.append(code)
            continue
        depth = 1 if not getattr(subs[code], "parent_code", None) else 2
        if stored in (None, 0):
            unresolved.append(code)
            summary["unresolved"] += 1
        elif stored == depth:
            summary["match"] += 1
        else:
            mismatches.append({"code": code, "stored": stored, "iso_depth": depth})
            summary["mismatch"] += 1
    return {
        "rows": len(rows),
        "iso_subdivisions": len(subs),
        "summary": dict(summary),
        "not_iso": not_iso,
        "unresolved": unresolved,
        "mismatches": mismatches,
        "pycountry": getattr(pycountry, "__version__", "unknown"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", help="write the JSON report to this path")
    args = parser.parse_args()
    report = check()
    text = json.dumps(report, ensure_ascii=False, indent=1)
    if args.write:
        Path(args.write).write_text(text + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("rows", "summary")}, ensure_ascii=False))
    return 1 if report["not_iso"] or report["mismatches"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
