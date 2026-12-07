#!/usr/bin/env python3
"""Build the civil catalogue: every administrative division openadmindata.org publishes.

The site publishes one GitHub repository per country (``open-admin-data/*``, CC BY
4.0). Each repository contains:

* ``data/all-flat.ndjson`` — one JSON object per line, the levels the country
  keeps in one file;
* ``data/all-<level>.json`` — one file per level, for the levels the flat file
  leaves out (``all-village.json``, ``all-shiyakha.json`` …);
* ``data/<level>-by-province/*.json`` — the same, split per province, for the
  three countries whose deepest level is enormous (Indonesia, Thailand, the
  Philippines).

This tool downloads what is needed, merges it per country, and writes a compact
bundle plus a manifest: ``offline_data/civil_catalogue_v1/``. It is a
development tool — it needs ``gh`` and the network. The app itself only ever
reads the bundle.

Usage
-----
    python3 tools/build_civil_catalogue.py --cache /tmp/civil --deep all
    python3 tools/build_civil_catalogue.py --deep none     # flat files only
"""

from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timezone
from pathlib import Path

ORG = "open-admin-data"
SITE = "https://openadmindata.org"
SUFFIX = "-administrative-divisions"
CODE = re.compile(r"openadmindata\.org/([a-z]{2})/?\)")
ARABIC = re.compile(r"[\u0600-\u06FF]")
CACHE: Path


# ---------------------------------------------------------------------------
# GitHub access
# ---------------------------------------------------------------------------


def _api(path: str, jq: str | None = None) -> str:
    cmd = ["gh", "api", path]
    if jq:
        cmd += ["--jq", jq]
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip().splitlines()[-1] if out.stderr else "gh failed")
    return out.stdout


def repos() -> list[str]:
    names: list[str] = []
    for page in (1, 2):
        names += [n for n in _api(f"orgs/{ORG}/repos?per_page=100&page={page}",
                                  ".[].name").split("\n") if n]
    return sorted(n for n in names if n.endswith(SUFFIX))


def tree(repo: str) -> dict[str, int]:
    """``{path: size}`` for everything under ``data/``."""
    raw = _api(f"repos/{ORG}/{repo}/git/trees/HEAD?recursive=1",
               r'.tree[] | select(.path|startswith("data/")) | "\(.size // 0) \(.path)"')
    files: dict[str, int] = {}
    for line in raw.split("\n"):
        line = line.strip()
        if not line or " " not in line:
            continue
        size, path = line.split(" ", 1)
        files[path] = int(size)
    return files


def blob(repo: str, path: str, sha_by_path: dict[str, str]) -> bytes:
    sha = sha_by_path[path]
    cached = CACHE / repo / f"{sha}.bin"
    if cached.is_file():
        return cached.read_bytes()
    payload = _api(f"repos/{ORG}/{repo}/git/blobs/{sha}", ".content")
    data = base64.b64decode(payload.replace("\n", ""))
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(data)
    return data


def shas(repo: str) -> dict[str, str]:
    raw = _api(f"repos/{ORG}/{repo}/git/trees/HEAD?recursive=1",
               r'.tree[] | select(.path|startswith("data/")) | "\(.sha) \(.path)"')
    out: dict[str, str] = {}
    for line in raw.split("\n"):
        if " " in line:
            sha, path = line.split(" ", 1)
            out[path.strip()] = sha
    return out


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _text(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, dict):
        for key in ("en", "local"):
            if value.get(key):
                return str(value[key]).strip()
        return None
    text = str(value).strip()
    return text or None


def _floats(rec: dict) -> tuple[float | None, float | None]:
    geo = rec.get("geo") or {}
    try:
        lat = float(geo.get("lat"))
        lon = float(geo.get("lon"))
    except (TypeError, ValueError):
        return None, None
    if lat == 0 and lon == 0:  # (0,0) is the Gulf of Guinea, not a place
        return None, None
    return round(lat, 6), round(lon, 6)


def _parent_id(rec: dict) -> str | None:
    parent = rec.get("parent")
    if isinstance(parent, dict):
        return str(parent.get("id") or "") or None
    if parent:
        return str(parent)
    level = int(rec.get("level") or 0)
    best = None
    for ancestor in rec.get("ancestors") or []:
        if not isinstance(ancestor, dict):
            continue
        alevel = int(ancestor.get("level") or 0)
        if alevel < level and (best is None or alevel > best[0]):
            best = (alevel, str(ancestor.get("id")))
    return best[1] if best else None


def normalise(rec: dict) -> list | None:
    rid = rec.get("id")
    level = rec.get("level")
    if not rid or level is None:
        return None
    name = rec.get("name") or {}
    en = _text(name) if not isinstance(name, dict) else (name.get("en") or name.get("local"))
    local = name.get("local") if isinstance(name, dict) else None
    lat, lon = _floats(rec)
    level_name = _text((rec.get("level_name") or {}).get("en")) \
        if isinstance(rec.get("level_name"), dict) else _text(rec.get("level_name"))
    return [str(rid), int(level), _parent_id(rec),
            (str(en).strip() if en else None), (str(local).strip() if local else None),
            lat, lon, level_name]


def parse_ndjson(data: bytes) -> list[dict]:
    out = []
    for line in data.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def parse_json(data: bytes) -> list[dict]:
    try:
        payload = json.loads(data.decode("utf-8", "replace"))
    except ValueError:
        return []
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    for key in ("data", "records", "divisions", "items", "results"):
        if isinstance(payload.get(key), list):
            return [r for r in payload[key] if isinstance(r, dict)]
    return []


def country_code(repo: str) -> str | None:
    readme = CACHE / repo / "readme.txt"
    if not readme.is_file():
        try:
            text = _api(f"repos/{ORG}/{repo}/contents/README.md", ".content")
            readme.parent.mkdir(parents=True, exist_ok=True)
            readme.write_text(base64.b64decode(text).decode("utf-8", "replace"))
        except Exception:
            return None
    match = CODE.search(readme.read_text(encoding="utf-8", errors="replace"))
    return match.group(1).upper() if match else None


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def build_country(repo: str, deep: str) -> dict:
    code = country_code(repo)
    if not code:
        return {"repo": repo, "error": "no country code in README"}
    files = tree(repo)
    sha_by_path = shas(repo)
    if "data/all-flat.ndjson" not in files:
        return {"repo": repo, "code": code, "error": "no all-flat.ndjson"}

    records: dict[str, list] = {}
    levels: dict[int, str] = {}
    sources: list[str] = []

    def add(entries: list[dict], source: str) -> None:
        added = 0
        for rec in entries:
            norm = normalise(rec)
            if not norm:
                continue
            if norm[0] in records:
                continue
            records[norm[0]] = norm
            levels.setdefault(norm[1], norm[7] or "")
            added += 1
        if added:
            sources.append(f"{source} ({added})")

    add(parse_ndjson(blob(repo, "data/all-flat.ndjson", sha_by_path)), "all-flat.ndjson")

    if deep != "none":
        # The flat file carries every level *but the deepest one*; the per-level
        # files fill that in. Countries whose deepest level is enormous split it
        # per province instead of an all-<level>.json.
        wanted: list[str] = []
        for path in sorted(files):
            if not path.startswith("data/"):
                continue
            rest = path[len("data/"):]
            if "/" in rest or not rest.endswith(".json"):
                continue
            if not rest.startswith("all-") or rest.startswith("all-flat"):
                continue
            wanted.append(path)
        if deep == "all":
            for path in sorted(files):
                rest = path[len("data/"):]
                if "/" in rest and rest.endswith(".json"):
                    wanted.append(path)
        for path in wanted:
            try:
                add(parse_json(blob(repo, path, sha_by_path)), path.replace("data/", ""))
            except Exception as exc:  # pragma: no cover - network
                sources.append(f"{path} FAILED ({exc})")

    ordered = [records[key] for key in sorted(records, key=lambda k: (records[k][1], k))]
    payload = {
        "country": code,
        "repo": repo,
        "levels": {str(k): v for k, v in sorted(levels.items())},
        "records": ordered,
    }
    return {"payload": payload, "sources": sources,
            "bytes": sum(1 for _ in ordered)}


def main() -> int:
    global CACHE
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", default="/tmp/civil-catalogue-cache")
    ap.add_argument("--out", default="siraj_research/offline_data/civil_catalogue_v1")
    ap.add_argument("--deep", choices=("none", "all"), default="all",
                    help="none = the flat files only; all = every level file too")
    ap.add_argument("--only", default="", help="comma-separated ISO codes")
    args = ap.parse_args()
    CACHE = Path(args.cache)
    CACHE.mkdir(parents=True, exist_ok=True)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    only = {c.strip().upper() for c in args.only.split(",") if c.strip()}
    todo = repos()
    if only:
        todo = [r for r in todo if (country_code(r) or "") in only]
    print(f"{len(todo)} countries", flush=True)

    manifest_countries: dict[str, dict] = {}
    totals: dict[str, int] = {}
    gaps: list[str] = []

    def work(repo: str) -> tuple[str, dict]:
        try:
            return repo, build_country(repo, args.deep)
        except Exception as exc:  # pragma: no cover - network
            return repo, {"repo": repo, "error": str(exc)}

    with ThreadPoolExecutor(max_workers=6) as pool:
        for repo, result in pool.map(work, todo):
            if "payload" not in result:
                gaps.append(f"{repo}: {result.get('error')}")
                print(f"  ! {repo}: {result.get('error')}", flush=True)
                continue
            payload = result["payload"]
            code = payload["country"]
            raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            target = out / f"{code.lower()}.json.gz"
            target.write_bytes(gzip.compress(raw, 9))
            counts: dict[str, int] = {}
            for rec in payload["records"]:
                counts[str(rec[1])] = counts.get(str(rec[1]), 0) + 1
            manifest_countries[code] = {
                "name_en": payload.get("name_en"),
                "records": len(payload["records"]),
                "levels": payload["levels"],
                "counts": counts,
                "file": target.name,
                "bytes": target.stat().st_size,
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "sources": result["sources"],
            }
            for level, count in counts.items():
                totals[level] = totals.get(level, 0) + count
            print(f"  {code} {len(payload['records']):>6} records "
                  f"{target.stat().st_size/1024:>7.1f} KB", flush=True)

    manifest = {
        "pack": "siraj-civil-catalogue-1",
        "version": "1.0.0",
        "source": SITE,
        "source_repositories": f"github.com/{ORG}/*{SUFFIX}",
        "licence": "CC BY 4.0",
        "attribution": ("Administrative divisions derived from Open Admin Data "
                        f"({SITE}), CC BY 4.0."),
        "generated": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "built_on": date.today().isoformat(),
        "deep": args.deep,
        "countries": manifest_countries,
        "totals": {
            "countries": len(manifest_countries),
            "records": sum(c["records"] for c in manifest_countries.values()),
            "by_level": dict(sorted(totals.items())),
        },
        "gaps": gaps,
        "notes": [
            "Names, identifiers, parents and centroids only — no geometry.",
            "Identifiers are the source's own and are never used as SIRAJ P-codes; "
            "they are stored as source_feature_id.",
            "Local-script names are kept in the bundle; label_ar is filled only "
            "when the local name is Arabic.",
        ],
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    size = sum(c["bytes"] for c in manifest_countries.values())
    print(f"wrote {out}: {manifest['totals']['records']} records across "
          f"{len(manifest_countries)} countries, {size/1e6:.1f} MB, {len(gaps)} gaps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
