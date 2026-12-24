"""Compare each offline pack's feature levels and parents with the approved reference data.

Standard library only. A pack feature is *compatible* when its ``lvl`` equals the reference
``admin_level`` and, for a level-2 unit, its ``parent`` equals the reference ``parent_pcode``.
Level-1 units sit directly under the country, so their parent is the country code.

Writes ``docs/hierarchy/pack-reference-compat.json`` with ``--write``; ``--check`` exits 1 if
the committed file differs from a fresh computation.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
REF = ROOT / "siraj_research" / "setup" / "reference_data" / "governorates.json"
PACKS = {
    "admin_pack_v1": ROOT / "siraj_research" / "offline_data" / "admin_pack_v1" / "pack.geojson.gz",
    "world_pack_v1": ROOT / "siraj_research" / "offline_data" / "world_pack_v1" / "pack.geojson.gz",
}
OUT = ROOT / "docs" / "hierarchy" / "pack-reference-compat.json"


def compute() -> dict:
    ref = {r["code"]: r for r in json.loads(REF.read_text(encoding="utf-8"))}
    report: dict = {"reference": REF.relative_to(ROOT).as_posix(), "packs": {}}
    for name, path in PACKS.items():
        features = json.loads(gzip.decompress(path.read_bytes()))["features"]
        counts: collections.Counter = collections.Counter()
        conflicts = []
        for feature in features:
            props = feature["properties"]
            if props.get("lvl") == 0:
                continue
            code, level, parent = props.get("pcode"), props.get("lvl"), props.get("parent")
            row = ref.get(code)
            if row is None:
                counts["not_in_reference"] += 1
                continue
            if row.get("admin_level") is None:
                counts["reference_level_null"] += 1
                continue
            problems = []
            if row["admin_level"] != level:
                problems.append("level")
            if row["admin_level"] == 2 and row.get("parent_pcode") != parent:
                problems.append("parent")
            if problems:
                counts["conflict"] += 1
                conflicts.append({
                    "pcode": code,
                    "country": row["country"],
                    "pack_level": level,
                    "pack_parent": parent,
                    "reference_level": row["admin_level"],
                    "reference_parent": row.get("parent_pcode"),
                    "problems": problems,
                })
            else:
                counts["compatible"] += 1
        by_country = collections.Counter(c["country"] for c in conflicts)
        report["packs"][name] = {
            "features": len([f for f in features if f["properties"].get("lvl") != 0]),
            "counts": dict(sorted(counts.items())),
            "conflicts_by_country": dict(sorted(by_country.items())),
            "conflicts": sorted(conflicts, key=lambda c: c["pcode"]),
        }
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    text = json.dumps(compute(), indent=2, ensure_ascii=False) + "\n"
    if args.write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(text, encoding="utf-8")
        print(f"wrote {OUT.relative_to(ROOT)}")
        return 0
    current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
    if current != text:
        print("pack-reference-compat.json is stale; run with --write")
        return 1
    print("pack-reference-compat.json is current")
    return 0


if __name__ == "__main__":
    sys.exit(main())
