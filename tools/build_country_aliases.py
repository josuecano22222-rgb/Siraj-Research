"""Build siraj_research/setup/reference_data/country_iso_aliases.json.

Aliases are ISO 3166-1 names (``name``, ``official_name``, ``common_name``) taken from
pycountry, for codes already in countries.json. An alias is kept only when it is
unambiguous: it names one code, and it matches no other country's English or Arabic
label. Anything else is written to ``rejected`` and is never indexed.

Run with a Python that has pycountry (e.g. 26.2.16): ``python tools/build_country_aliases.py``.
Country document names are not changed by this file.
"""

from __future__ import annotations

import collections
import json
import re
import unicodedata
from pathlib import Path

import pycountry

ROOT = Path(__file__).resolve().parents[1]
COUNTRIES = ROOT / "siraj_research" / "setup" / "reference_data" / "countries.json"
OUT = ROOT / "siraj_research" / "setup" / "reference_data" / "country_iso_aliases.json"
ATTRS = ("name", "official_name", "common_name")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^\w\s]", " ", text.casefold())
    return re.sub(r"\s+", " ", text).strip()


def build() -> dict:
    countries = json.loads(COUNTRIES.read_text(encoding="utf-8"))
    by_alpha2 = {c.alpha_2: c for c in pycountry.countries}
    labels = {c["code"]: c["label_en"] for c in countries}
    arabic = {c["code"]: c.get("label_ar") or "" for c in countries}
    label_index = {normalise(v): code for code, v in labels.items()}
    arabic_index = {normalise(v): code for code, v in arabic.items() if v}

    candidates: dict[str, set[str]] = collections.defaultdict(set)
    spelling: dict[tuple[str, str], str] = {}
    for code in labels:
        country = by_alpha2.get(code)
        if country is None:
            continue
        for attr in ATTRS:
            value = getattr(country, attr, None)
            if not value:
                continue
            key = normalise(value)
            if key and key != normalise(labels[code]):
                candidates[key].add(code)
                spelling.setdefault((key, code), value)

    aliases: dict[str, list[str]] = {}
    rejected = []
    for key, codes in sorted(candidates.items()):
        reason = None
        if len(codes) > 1:
            reason = "ambiguous: names more than one code"
        elif key in label_index and label_index[key] not in codes:
            reason = f"collides with the English label of {label_index[key]}"
        elif key in arabic_index:
            reason = f"collides with the Arabic label of {arabic_index[key]}"
        if reason:
            rejected.append({"alias": key, "codes": sorted(codes), "reason": reason})
            continue
        code = next(iter(codes))
        aliases.setdefault(code, []).append(spelling[(key, code)])

    return {
        "source": "pycountry 26.2.16 (ISO 3166-1 name, official_name, common_name)",
        "codes_in_countries_json": len(labels),
        "codes_with_aliases": len(aliases),
        "alias_count": sum(len(v) for v in aliases.values()),
        "rejected": rejected,
        "aliases": {code: sorted(values) for code, values in sorted(aliases.items())},
    }


if __name__ == "__main__":
    data = build()
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"aliases {data['alias_count']} for {data['codes_with_aliases']} codes; rejected {len(data['rejected'])}")
