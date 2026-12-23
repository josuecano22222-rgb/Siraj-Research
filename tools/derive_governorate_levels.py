"""Derive ``admin_level`` and ``parent_pcode`` for governorates.json from ISO 3166-2.

Rules (no guessing):
* ISO entry without ``parent`` and a bundled country      -> admin_level 1.
* ISO entry with ``parent`` whose parent is a bundled
  level-1 record                                           -> admin_level 2,
  parent_pcode = ISO parent.
* Anything else (exception list, unresolved parent,
  ISO country-type entries)                                -> admin_level null,
  with a ``level_note`` naming the reason.

Modes: ``--check`` (default) reports differences; ``--write`` rewrites
governorates.json in the repository's existing format.
"""

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
GOV = ROOT / "siraj_research/setup/reference_data/governorates.json"

# Units whose ISO parent conflicts with the statutory Iraqi structure.
# Left unresolved: the sources read so far disagree (see docs/hierarchy).
EXCEPTIONS = {
    "IQ-AR": "ISO parent IQ-KR (Kurdistan Region); Iraqi statutory first level is the governorate. Unresolved.",
    "IQ-DA": "ISO parent IQ-KR (Kurdistan Region); Iraqi statutory first level is the governorate. Unresolved.",
    "IQ-SU": "ISO parent IQ-KR (Kurdistan Region); Iraqi statutory first level is the governorate. Unresolved.",
}
NOT_A_SUBDIVISION = {
    "NL-AW": "ISO 3166-1 constituent country, not a subdivision of NL. Disposition pending.",
    "NL-CW": "ISO 3166-1 constituent country, not a subdivision of NL. Disposition pending.",
    "NL-SX": "ISO 3166-1 constituent country, not a subdivision of NL. Disposition pending.",
}
TYPE_CORRECTIONS = {"ES-RI": "Autonomous community"}  # ISO type; bundled said Province
ADDITIONS = [
    {"code": "ES-NC", "country": "ES", "label_en": "Navarra", "label_ar": "نافارا",
     "sort": 410, "type": "Autonomous community", "aliases": [],
     "_note": "ISO 3166-2 name 'Navarra, Comunidad Foral de'. Arabic is a transliteration pending translator review."},
]


def derive(governorates, iso):
    bundled = {g["code"] for g in governorates}
    for add in ADDITIONS:
        if add["code"] not in bundled:
            governorates.append(dict(add))
            bundled.add(add["code"])
    levels = {}
    for g in governorates:
        code = g["code"]
        g.pop("admin_level", None)
        g.pop("parent_pcode", None)
        g.pop("level_note", None)
        if code in TYPE_CORRECTIONS:
            g["type"] = TYPE_CORRECTIONS[code]
        iso_entry = iso.get(code, {})
        if code in EXCEPTIONS:
            g["admin_level"] = None
            g["level_note"] = EXCEPTIONS[code]
        elif code in NOT_A_SUBDIVISION:
            g["admin_level"] = None
            g["level_note"] = NOT_A_SUBDIVISION[code]
        elif "parent" not in iso_entry:
            g["admin_level"] = 1 if iso_entry else None
            if not iso_entry:
                g["level_note"] = "Not present in ISO 3166-2."
        else:
            g["admin_level"] = 2
            g["parent_pcode"] = iso_entry["parent"]
        levels[code] = g.get("admin_level")
    # Level-2 parents must be bundled level-1 records; otherwise unresolved.
    for g in governorates:
        if g.get("admin_level") == 2 and levels.get(g["parent_pcode"]) != 1:
            g["admin_level"] = None
            g.pop("parent_pcode", None)
            g["level_note"] = "ISO parent is not a bundled level-1 record. Unresolved."
    return governorates


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--iso-dir", required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = ap.parse_args()

    iso = {r["code"]: r for r in json.loads((pathlib.Path(args.iso_dir) / "iso3166-2.json").read_text())["3166-2"]}
    original_text = GOV.read_text(encoding="utf-8")
    updated = derive(json.loads(original_text), iso)
    new_text = json.dumps(updated, indent=2, ensure_ascii=False)
    summary = {
        "level_1": sum(1 for g in updated if g.get("admin_level") == 1),
        "level_2": sum(1 for g in updated if g.get("admin_level") == 2),
        "unresolved": sorted(g["code"] for g in updated if g.get("admin_level") is None),
        "rows": len(updated),
        "changed_vs_file": new_text != original_text,
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if args.write:
        GOV.write_text(new_text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
