"""Read-only reconciliation of districts whose governorate is second-tier.

For each district in ``districts.json`` whose governorate the ISO-derived
reference data marks as admin_level 2 (or unresolved), records the current
parent, the parent's ISO status, the structural check (the district code
extends the parent code) and the decision with its evidence status.

Writes JSON to stdout. Nothing is changed.
Usage: python tools/district_parent_audit.py --iso-dir <pycountry databases>
"""

import argparse
import json
import pathlib
import sys

REF = pathlib.Path(__file__).resolve().parents[1] / "siraj_research/setup/reference_data"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--iso-dir", required=True)
    args = ap.parse_args()
    iso = {r["code"]: r for r in json.loads((pathlib.Path(args.iso_dir) / "iso3166-2.json").read_text())["3166-2"]}
    govs = {g["code"]: g for g in json.loads((REF / "governorates.json").read_text(encoding="utf-8"))}
    districts = json.loads((REF / "districts.json").read_text(encoding="utf-8"))

    rows = []
    for d in districts:
        parent = govs.get(d["governorate"])
        if parent is None or parent.get("admin_level") == 1:
            continue
        iso_parent = iso.get(d["governorate"], {}).get("parent")
        structural = d["code"].startswith(d["governorate"] + "-")
        if parent.get("admin_level") == 2:
            status = "retained: level-2 governorate is an ISO second-tier unit under " + str(iso_parent)
        else:
            status = "retained: parent governorate unresolved (" + str(parent.get("level_note")) + ")"
        rows.append(
            {
                "district": d["code"],
                "label_en": d["label_en"],
                "old_parent": d["governorate"],
                "new_parent": d["governorate"],
                "parent_admin_level": parent.get("admin_level"),
                "parent_iso_parent": iso_parent,
                "structural_check": "pass" if structural else "FAIL",
                "decision": status,
                "authoritative_source": None,
                "verification": "NOT VERIFIED: no per-record authoritative source attached",
            }
        )
    by_parent = {}
    for r in rows:
        by_parent[r["old_parent"]] = by_parent.get(r["old_parent"], 0) + 1
    report = {
        "districts_reviewed": len(rows),
        "reparented": sum(1 for r in rows if r["old_parent"] != r["new_parent"]),
        "structural_failures": [r["district"] for r in rows if r["structural_check"] != "pass"],
        "per_parent_counts": dict(sorted(by_parent.items())),
        "authoritatively_verified": 0,
        "rows": rows,
    }
    json.dump(report, sys.stdout, indent=2, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
