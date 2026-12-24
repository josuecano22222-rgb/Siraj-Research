#!/usr/bin/env python3
"""Read-only audit of the national and first-level hierarchy against ISO 3166.

It compares the bundled reference data (``siraj_research/setup/reference_data``)
with the ISO 3166-1 and ISO 3166-2 tables and prints what it finds. It writes
nothing to the repository and needs no third-party package.

The ISO tables are not stored in this repository (licence and size). Obtain
them from the ``pycountry`` distribution on PyPI, which redistributes the Debian
``iso-codes`` data, and point ``--iso-dir`` at its ``databases`` directory::

    pip download pycountry --no-deps -d /tmp/iso/pc
    unzip -o /tmp/iso/pc/pycountry-*.whl 'pycountry/databases/*' -d /tmp/iso/x

    python tools/hierarchy_gate_audit.py --iso-dir /tmp/iso/x/pycountry/databases

Exit status is 0 when the audit ran, whatever it found; the findings are the
output. The gate decision itself is recorded in docs/hierarchy/.
"""

from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_REFERENCE = REPO / "siraj_research" / "setup" / "reference_data"


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def national(reference: Path, iso_dir: Path) -> dict:
    iso1 = {x["alpha_2"]: x for x in _load(iso_dir / "iso3166-1.json")["3166-1"]}
    countries = _load(reference / "countries.json")
    bundled = {c["code"]: c for c in countries}
    name_variants = []
    alpha3_mismatch = []
    for code, row in bundled.items():
        iso = iso1.get(code)
        if iso is None:
            continue
        if row["iso3"] != iso["alpha_3"]:
            alpha3_mismatch.append((code, row["iso3"], iso["alpha_3"]))
        if row["label_en"].strip().lower() != iso["name"].strip().lower():
            name_variants.append((code, row["label_en"], iso["name"]))
    return {
        "iso_count": len(iso1),
        "bundled_count": len(bundled),
        "missing_from_bundled": sorted(set(iso1) - set(bundled)),
        "extra_in_bundled": sorted(set(bundled) - set(iso1)),
        "alpha3_mismatch": alpha3_mismatch,
        "label_differs_from_iso_name": len(name_variants),
        "label_examples": name_variants[:10],
    }


def first_level(reference: Path, iso_dir: Path) -> dict:
    iso2 = {x["code"]: x for x in _load(iso_dir / "iso3166-2.json")["3166-2"]}
    governorates = _load(reference / "governorates.json")
    bundled = {g["code"]: g for g in governorates}

    iso_by_country: dict[str, dict[str, dict]] = collections.defaultdict(dict)
    for code, row in iso2.items():
        iso_by_country[code.split("-")[0]][code] = row
    bundled_by_country: dict[str, dict[str, dict]] = collections.defaultdict(dict)
    for g in governorates:
        bundled_by_country[g["country"]][g["code"]] = g

    type_disagree = [
        (c, bundled[c]["type"], iso2[c]["type"])
        for c in bundled
        if c in iso2 and bundled[c]["type"] != iso2[c]["type"]
    ]
    name_differs = sum(
        1
        for c in bundled
        if c in iso2 and bundled[c]["label_en"].strip().lower() != iso2[c]["name"].strip().lower()
    )
    dup_labels = [
        (country, label, codes)
        for (country, label), codes in _group_labels(governorates).items()
        if len(codes) > 1
    ]
    # Countries whose first-level table holds more than one kind of unit. Many
    # are legitimate (a US state, an outlying area and DC are all first level).
    # This is a review list only: a reviewer must decide per country, from the
    # authoritative structure, whether two kinds are two tiers.
    mixed = {
        c: dict(collections.Counter(g["type"] for g in rows.values()))
        for c, rows in bundled_by_country.items()
        if len({g["type"] for g in rows.values()}) > 1
    }
    missing_by_country = {
        c: len(set(iso_by_country[c]) - set(bundled_by_country.get(c, {})))
        for c in iso_by_country
        if set(iso_by_country[c]) - set(bundled_by_country.get(c, {}))
    }
    return {
        "iso_subdivisions": len(iso2),
        "iso_countries": len(iso_by_country),
        "bundled_governorates": len(bundled),
        "bundled_countries": len(bundled_by_country),
        "bundled_codes_not_in_iso": sorted(set(bundled) - set(iso2)),
        "iso_codes_missing_from_bundled": sum(missing_by_country.values()),
        "countries_with_missing_codes": len(missing_by_country),
        "countries_without_bundled_level": sorted(set(iso_by_country) - set(bundled_by_country)),
        "type_disagreements": type_disagree,
        "label_differs_from_iso_name": name_differs,
        "duplicate_labels_within_country": dup_labels,
        "multi_type_countries_for_review": mixed,
    }


def _group_labels(rows):
    groups: dict[tuple[str, str], list[str]] = collections.defaultdict(list)
    for g in rows:
        groups[(g["country"], g["label_en"].strip().lower())].append(g["code"])
    return groups


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--reference", type=Path, default=DEFAULT_REFERENCE)
    parser.add_argument("--iso-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    result = {
        "national": national(args.reference, args.iso_dir),
        "first_level": first_level(args.reference, args.iso_dir),
    }
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2, default=list)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
