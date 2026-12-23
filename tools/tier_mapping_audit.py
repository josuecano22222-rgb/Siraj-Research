"""Read-only audit: which bundled first-level records ISO 3166-2 marks as second-tier.

ISO 3166-2 gives a ``parent`` for second-level subdivisions only. A bundled
governorate whose ISO entry has a ``parent`` is a second-tier unit and does not
belong at level 1 under the sequential-tier policy. Nothing is written.

Usage: python tools/tier_mapping_audit.py --iso-dir <pycountry databases>
"""

import argparse
import collections
import json
import pathlib
import sys

REF = pathlib.Path(__file__).resolve().parents[1] / "siraj_research/setup/reference_data"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--iso-dir", required=True)
    args = ap.parse_args()

    iso = {r["code"]: r for r in json.loads((pathlib.Path(args.iso_dir) / "iso3166-2.json").read_text())["3166-2"]}
    governorates = json.loads((REF / "governorates.json").read_text())
    districts = json.loads((REF / "districts.json").read_text())

    bundled = {g["code"] for g in governorates}
    second_tier = {g["code"] for g in governorates if "parent" in iso.get(g["code"], {})}
    top_tier_missing = sorted(k for k, v in iso.items() if "parent" not in v and k not in bundled)
    by_country = collections.Counter(c[:2] for c in second_tier)
    dependent = [d["code"] for d in districts if d["governorate"] in second_tier]

    report = {
        "bundled_governorates": len(bundled),
        "second_tier_by_iso_parent": len(second_tier),
        "second_tier_by_country": dict(sorted(by_country.items(), key=lambda x: -x[1])),
        "iso_top_tier_missing_from_bundle": top_tier_missing,
        "districts_under_second_tier": len(dependent),
        "districts_by_country": dict(collections.Counter(d[:2] for d in dependent)),
    }
    json.dump(report, sys.stdout, indent=2, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
