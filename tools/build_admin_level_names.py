#!/usr/bin/env python3
"""Build the administrative-level vocabulary from openadmindata.org.

The site publishes one GitHub repository per country under ``open-admin-data``
(CC BY 4.0). Each repository's README opens with a table listing the country's
administrative levels in order with their record counts:

    | County      | 47    |
    | Sub-county  | 290   |
    | Ward        | 1,450 |

That table is the vocabulary SIRAJ needs: what to *call* level 1 in Japan
(Prefecture), in Algeria (Wilaya), in Ukraine (Oblast). Without it the app has
one global taxonomy — Governorate/District/... — which is right for Palestine
and wrong almost everywhere else.

This script is a development tool: it needs the network and the ``gh`` CLI. The
site is never contacted at runtime; the JSON it writes ships with the app and is
read offline.

Usage:  python3 tools/build_admin_level_names.py [--out PATH]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ORG = "open-admin-data"
SITE = "https://openadmindata.org"
# Rows of the Overview table that are metadata, not administrative levels.
NOT_A_LEVEL = {
    "Coordinates", "Formats", "License", "Last Updated", "Website", "API",
    "Flag", "National Anthem", "Statistics", "Postal Codes", "Population",
    "Area", "Currency", "Capital", "Languages", "Timezone",
}
ROW = re.compile(r"^\|\s*([^|]+?)\s*\|\s*([\d,]+)\s*\|\s*$")
CODE = re.compile(r"openadmindata\.org/([a-z]{2})/?\)")
TITLE = re.compile(r"^#\s*(.+?)\s*$", re.M)


def _readme(repo: str) -> str | None:
    try:
        out = subprocess.run(
            ["gh", "api", f"repos/{ORG}/{repo}/contents/README.md", "--jq", ".content"],
            capture_output=True, text=True, check=True, timeout=90,
        ).stdout
    except subprocess.CalledProcessError:
        return None
    import base64
    return base64.b64decode(out).decode("utf-8", "replace")


def _parse(text: str) -> dict | None:
    m = CODE.search(text)
    if not m:
        return None
    code = m.group(1).upper()
    # "# Japan Administrative Divisions / 日本" → "Japan"
    title = TITLE.search(text)
    name_en, name_local = code, None
    if title:
        head = title.group(1)
        if " / " in head:
            head, local = head.split(" / ", 1)
            local = local.strip()
            name_local = local if local and local != head.strip() else None
        head = head.removesuffix(" Administrative Divisions").strip()
        name_en = head or code

    overview = text.split("## Overview", 1)
    if len(overview) < 2:
        return None
    block = overview[1].split("\n## ", 1)[0]
    levels = []
    for line in block.splitlines():
        row = ROW.match(line.strip())
        if not row:
            continue
        label, count = row.group(1).strip(), row.group(2)
        if label in NOT_A_LEVEL or not label or label.lower() in {"item", "details"}:
            continue
        if label.startswith("---"):
            continue
        levels.append({"label_en": label, "count": int(count.replace(",", ""))})
    if not levels:
        return None
    return {"code": code, "name_en": name_en, "name_local": name_local, "levels": levels}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="siraj_research/offline_data/admin_level_names_v1.json")
    args = ap.parse_args()

    names: list[str] = []
    for page in (1, 2, 3):
        out = subprocess.run(
            ["gh", "api", f"orgs/{ORG}/repos?per_page=100&page={page}", "--jq", ".[].name"],
            capture_output=True, text=True, check=True).stdout
        names += [n for n in out.split("\n") if n]
    repos = sorted(n for n in names if n.endswith("-administrative-divisions"))
    print(f"{len(repos)} country repositories")

    countries: dict[str, dict] = {}
    failed: list[str] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for repo, entry in zip(repos, pool.map(_readme, repos), strict=True):
            parsed = _parse(entry) if entry else None
            if not parsed:
                failed.append(repo)
                continue
            countries[parsed["code"]] = {
                "name_en": parsed["name_en"],
                "name_local": parsed["name_local"],
                "levels": [lv["label_en"] for lv in parsed["levels"]],
                "counts": [lv["count"] for lv in parsed["levels"]],
            }

    payload = {
        "meta": {
            "source": SITE,
            "source_repositories": f"github.com/{ORG}/*-administrative-divisions",
            "licence": "CC BY 4.0",
            "attribution": "Administrative level names derived from Open Admin Data "
                           f"({SITE}), CC BY 4.0.",
            "generated": date.today().isoformat(),
            "countries": len(countries),
            "note": "Level names only. Codes, geometry and the record set are NOT "
                    "included, and these labels never become a Link value: "
                    "SIRAJ's P-codes stay the identifiers.",
        },
        "countries": dict(sorted(countries.items())),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out} — {len(countries)} countries, {len(failed)} unparsed")
    if failed:
        print("unparsed:", ", ".join(failed[:20]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
