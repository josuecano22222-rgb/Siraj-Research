# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The civil catalogue: every administrative division, stored in the hierarchy.

The reference data that ships with the app names 5 497 subdivisions. The
catalogue in ``offline_data/civil_catalogue_v1`` carries **421 822** — every
level openadmindata.org publishes for 194 countries, with the source's own
identifiers, parents, centroids and local-script names (CC BY 4.0).

This module stores them in the six hierarchy DocTypes without inventing
anything and without duplicating what already exists:

* **Identity first.** A catalogue record is matched against an existing SIRAJ
  record by the source identifier it was imported with, then by parent +
  normalised name, then by a token-prefix rule ("Tokyo Metropolis" ↔ "Tokyo").
  A match is never re-created.
* **Codes stay SIRAJ's.** The source identifier (``JP35``) is stored in
  ``source_feature_id``; it is never used as a P-code, because SIRAJ's scheme
  (``JP-13``) is the one boundaries, extents and links already use. A record
  with no match gets a deterministic code derived from its parent's P-code —
  the same convention ``geo_hierarchy.make_code`` uses.
* **Levels are mapped, not assumed.** A configured country maps the source's
  level *names* onto its own declared labels (Palestine's source level 2
  "Governorate" → SIRAJ level 1). A country with no configuration maps
  positionally into the generic containers, and the source's own name for the
  level travels in ``admin_level_type``. A source level with no mapping is
  reported, never forced into the wrong DocType.
* **Fields keep their meaning.** ``label_ar`` is filled only when the local
  name is actually Arabic; every other script stays in the bundle, so nothing
  from the source is lost and no field is lied to.

Volume is real: the whole world is ~420 000 rows. The importer writes in small
committed chunks with per-row fallback (the pattern ``geo_bulk`` already uses),
is resumable (existing rows are matched, not inserted), and reports every
country: created, matched, skipped and why.
"""

from __future__ import annotations

import bisect
import gzip
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Any

try:  # pragma: no cover - exercised inside a bench
    import frappe
except Exception:  # pragma: no cover - pure tests
    frappe = None  # type: ignore[assignment]

from siraj_research.countries import country_by_code, new_country
from siraj_research.country_admin_config import (
    get_country_config,
    is_country_configured,
)
from siraj_research.database import all_or_nothing, insert_rows
from siraj_research.geo_hierarchy import slug

PACK_DIR = Path(__file__).with_name("offline_data") / "civil_catalogue_v1"
MANIFEST_FILE = PACK_DIR / "manifest.json"
PACK_NAME = "siraj-civil-catalogue-1"

#: Source level → the container DocType that stores it.
LEVEL_DOCTYPE = {1: "Governorate", 2: "District", 3: "Municipality",
                 4: "Village", 5: "Community"}

#: Source level → the Link that points at its parent.
PARENT_FIELD = {1: "country", 2: "governorate", 3: "district",
                4: "municipality", 5: "village"}

#: A record's ancestors, so a Village carries its whole chain as Links.
ANCESTOR_FIELDS = {1: ("country",), 2: ("country", "governorate"),
                   3: ("country", "governorate", "district"),
                   4: ("country", "governorate", "district", "municipality"),
                   5: ("country", "governorate", "district", "municipality",
                       "village")}

ARABIC = re.compile(r"[\u0600-\u06FF]")
NOT_WORD = re.compile(r"[^0-9a-z\u0600-\u06FF]+")
MAX_CODE_LENGTH = 64


# ---------------------------------------------------------------------------
# The bundle
# ---------------------------------------------------------------------------


def manifest() -> dict:
    try:
        return json.loads(MANIFEST_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"pack": PACK_NAME, "countries": {}, "totals": {"records": 0},
                "gaps": ["manifest missing"]}


def countries() -> dict[str, dict]:
    return manifest().get("countries", {})


def attribution() -> str:
    return manifest().get("attribution") or ""


def verify(deep: bool = False) -> dict:
    """Check the bundle is the one the manifest describes.

    ``deep`` re-hashes all 195 files (7.5 MB). ``bench execute`` evaluates its
    ``--kwargs`` as Python, so it wants ``{"deep": True}``; a string "true" is
    accepted too, because that mistake cost a round-trip once already.
    """
    if isinstance(deep, str):
        deep = deep.strip().lower() in {"1", "true", "yes", "y", "on"}
    data = manifest()
    problems = []
    if data.get("pack") != PACK_NAME:
        problems.append(f"unexpected pack {data.get('pack')!r}")
    if data.get("licence") != "CC BY 4.0":
        problems.append("licence is not CC BY 4.0")
    for code, meta in data.get("countries", {}).items():
        path = PACK_DIR / meta["file"]
        if not path.is_file():
            problems.append(f"{code}: missing {meta['file']}")
            continue
        if deep:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != meta.get("sha256"):
                problems.append(f"{code}: sha256 mismatch")
    return {"ok": not problems, "problems": problems, "pack": data.get("pack"),
            "countries": len(data.get("countries", {})),
            "records": data.get("totals", {}).get("records", 0)}


def records(code: str) -> list[list]:
    """``[[id, level, parent_id, name_en, name_local, lat, lon, level_name], …]``"""
    meta = countries().get(str(code).upper())
    if not meta:
        return []
    path = PACK_DIR / meta["file"]
    if not path.is_file():
        return []
    payload = json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
    return payload.get("records") or []


def vocabulary(code: str) -> dict[int, str]:
    """The source's own name for each level: ``{1: 'Prefecture', 2: …}``."""
    meta = countries().get(str(code).upper()) or {}
    return {int(k): v for k, v in (meta.get("levels") or {}).items()}


# ---------------------------------------------------------------------------
# Mapping and matching (pure)
# ---------------------------------------------------------------------------


def norm_name(value: Any) -> str:
    text = unicodedata.normalize("NFKD", "" if value is None else str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return NOT_WORD.sub(" ", text.casefold()).strip()


def _tokens(value: Any) -> list[str]:
    return [t for t in norm_name(value).split() if t]


def names_match(left: Any, right: Any) -> str | None:
    """``"exact"``, ``"prefix"`` or ``None`` — no fuzzy scoring, no guessing."""
    a, b = _tokens(left), _tokens(right)
    if not a or not b:
        return None
    if a == b:
        return "exact"
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    if long[:len(short)] == short and len(long) - len(short) == 1:
        # "Tokyo" ↔ "Tokyo Metropolis", "New York" ↔ "New York City".
        return "prefix"
    return None


def level_map(code: str, levels_present: Iterable[int]) -> tuple[dict[int, int], list[int]]:
    """Source level → SIRAJ level, plus the levels that have no home.

    Configured countries map by the *name* of the level (their declared labels
    are the authority). Unconfigured countries map positionally into the
    generic containers — 1 → Governorate, 2 → District, … — because there is
    nothing to contradict, and the source's own level name is stored in
    ``admin_level_type`` so the container never pretends to be the truth.
    """
    present = sorted({int(level) for level in levels_present if level})
    if not is_country_configured(code):
        mapping = {level: level for level in present if level in LEVEL_DOCTYPE}
        return mapping, [level for level in present if level not in mapping]

    labels: dict[str, int] = {}
    for level in get_country_config(code).get("levels") or []:
        boundary = level.get("boundary_level")
        if boundary is None or not level.get("label_en"):
            continue
        labels.setdefault(norm_name(level["label_en"]), int(boundary))
    names = vocabulary(code)
    mapping: dict[int, int] = {}
    unmapped: list[int] = []
    for level in present:
        target = labels.get(norm_name(names.get(level)))
        if target is None or target not in LEVEL_DOCTYPE:
            unmapped.append(level)
        else:
            mapping[level] = target
    return mapping, unmapped


def derive_code(parent_pcode: str | None, label: Any, source_id: Any,
                used: set[str] | None = None) -> str:
    """A deterministic SIRAJ P-code for a record that has none of its own."""
    fragment = (slug(label, fallback="") or slug(source_id, fallback="X"))[:28]
    base = f"{parent_pcode}-{fragment}" if parent_pcode else fragment
    base = base.strip("-")[:MAX_CODE_LENGTH]
    used = used or set()
    candidate, n = base, 2
    while candidate in used:
        suffix = f"-{n}"
        candidate = base[: MAX_CODE_LENGTH - len(suffix)] + suffix
        n += 1
    return candidate


def arabic_label(name_local: Any) -> str | None:
    if not name_local:
        return None
    text = str(name_local).strip()
    return text if ARABIC.search(text) else None


# ---------------------------------------------------------------------------
# Site helpers
# ---------------------------------------------------------------------------


def _country_docname(code: str, create: bool = False) -> str | None:
    """The ``Country`` document for an ISO code (never invented silently)."""
    if frappe is None:  # pragma: no cover - pure tests
        return None
    code = str(code).upper()
    name = country_by_code(code)
    if name:
        return name
    if not create:
        return None
    meta = countries().get(code) or {}
    label = meta.get("name_en") or code
    return new_country(label, code).insert(ignore_permissions=True).name


REFERENCE_FILES = ("governorates.json", "districts.json", "admin_units.json")


@lru_cache(maxsize=1)
def reference_current_labels() -> dict[str, tuple[str, ...]]:
    """``{code: (label_en, label_ar)}`` from the reference data: the current official names.

    These are ordinary names. A current label is not restricted to a parent, so the index
    files it without the ``via_alias`` marking.
    """
    labels: dict[str, tuple[str, ...]] = {}
    for code, names in _reference_names().items():
        labels[code] = names[0]
    return labels


@lru_cache(maxsize=1)
def reference_alias_only() -> dict[str, tuple[str, ...]]:
    """``{code: aliases…}``: only the alternate or historical names in the reference data.

    Current labels are deliberately absent. A historical name is a weaker claim than a
    current one, so it is filed as ``via_alias`` and only answers for its own parent
    (``_admissible``). Without that, a name that the reorganisation moved to another unit
    (Burkina Faso "Soum") could resolve silently to the wrong unit.
    """
    return {code: names[1] for code, names in _reference_names().items() if names[1]}


@lru_cache(maxsize=1)
def _reference_names() -> dict[str, tuple[tuple[str, ...], tuple[str, ...]]]:
    """``{code: ((label_en, label_ar), (aliases…))}`` read once from the shipped reference data."""
    data_dir = Path(__file__).with_name("setup") / "reference_data"
    found: dict[str, tuple[list[str], list[str]]] = {}
    for name in REFERENCE_FILES:
        try:
            rows = json.loads((data_dir / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rows, list):
            continue
        for row in rows:
            code = str(row.get("code") or "").strip()
            if not code:
                continue
            labels, aliases = found.setdefault(code, ([], []))
            labels.extend(str(v) for v in (row.get("label_en"), row.get("label_ar")) if v)
            aliases.extend(str(a) for a in row.get("aliases") or [] if a)
    return {
        code: (tuple(dict.fromkeys(labels)), tuple(dict.fromkeys(aliases)))
        for code, (labels, aliases) in found.items()
    }


def index_names(by_name: dict[str, list[dict]], record: dict, labels: Iterable[Any],
                aliases: Iterable[Any]) -> None:
    """File ``record`` under its current labels and, marked, under its historical aliases."""
    for label in labels:
        key = norm_name(label)
        if key:
            by_name[key].append(record)
    for alias in aliases:
        key = norm_name(alias)
        if key:
            by_name[key].append({**record, "via_alias": True})


def _admissible(candidate: dict, parent_pcode: str | None) -> bool:
    """A historical alias answers only under the parent it was recorded for.

    Level-1 aliases are already scoped to their country by the index, and a level-1
    row carries no stored parent, so they are not compared here.
    """
    if not candidate.get("via_alias") or candidate.get("level") == 1:
        return True
    return (candidate.get("parent_pcode") or "") == (parent_pcode or "")


def _exact_match(keys: Iterable[str], by_name: dict[str, list[dict]], target: int,
                 parent_pcode: str | None) -> dict | None:
    """Exact-name step: the same parent outranks a stranger; ambiguity is never a match."""
    pool: list[dict] = []
    for key in keys:
        pool.extend(by_name.get(key, []))
    pool = [c for c in pool if _admissible(c, parent_pcode)]
    same_parent = [c for c in pool if (c.get("parent_pcode") or "") == (parent_pcode or "")]
    return _unique_at(same_parent, target) or _unique_at(pool, target)


@lru_cache(maxsize=1)
def reference_aliases() -> dict[str, tuple[str, ...]]:
    """``{code: (label, aliases…)}`` from the app's own reference data.

    ``governorates.json`` already records that ``PS-RBH`` is "Ramallah and
    al-Bireh", known as "Ramallah". The catalogue says "Ramallah". Without this
    the importer created a second Ramallah — the one thing identity must prevent.
    """
    data_dir = Path(__file__).with_name("setup") / "reference_data"
    aliases: dict[str, list[str]] = {}
    for name in REFERENCE_FILES:
        path = data_dir / name
        try:
            rows = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rows, list):
            continue
        for row in rows:
            code = str(row.get("code") or "").strip()
            if not code:
                continue
            names = [row.get("label_en"), row.get("label_ar")]
            names.extend(row.get("aliases") or [])
            aliases.setdefault(code, []).extend(n for n in names if n)
    return {code: tuple(dict.fromkeys(names)) for code, names in aliases.items()}


def _existing(doctype: str, country_docname: str,
              extra: Iterable[str] = ()) -> list[dict]:
    """Rows already stored for this country.

    A failure here must stop the import rather than return nothing: "no existing
    rows" means "write 421 822 new ones", so a silent read error would duplicate
    the whole catalogue.
    """
    # District, Municipality, Village and Community have no source_feature_id:
    # asking MySQL for it is error 1054, which killed the first full run.
    fields = _columns(doctype, ["name", "code", "pcode", "parent_pcode", "label_en",
                                "label_ar", "source_feature_id", "latitude",
                                "longitude", "source_kind", "creation",
                                "source_dataset", *extra])
    reader = getattr(frappe, "get_all", None) or getattr(frappe.db, "get_all", None)
    if reader is None:  # pragma: no cover - defensive
        raise RuntimeError("frappe.get_all is unavailable; refusing to import blind")
    return list(reader(doctype, filters={"country": country_docname},
                       fields=fields, limit_page_length=0))


#: Table columns every DocType has, whether or not the meta lists them.
STANDARD_COLUMNS = ("name", "owner", "creation", "modified", "modified_by",
                    "docstatus", "idx")


def _pack_label_counts(code: str, level: int) -> dict[str, int]:
    """How many published records carry each name at a level.

    Egypt publishes "Zemam Out" more than once, so a group of same-named rows is
    not a duplicate until it holds *more* rows than the pack publishes.
    """
    counts: dict[str, int] = defaultdict(int)
    for record in records(code):
        if record[1] != level:
            continue
        for label in (record[3], record[4]):
            key = norm_name(label)
            if key:
                counts[key] += 1
    return counts


def _pack_names(code: str, level: int) -> set[str]:
    """Every name the catalogue publishes at a level, normalised."""
    return set(_pack_label_counts(code, level))


def _columns(doctype: str, wanted: list[str]) -> list[str]:
    """Keep only columns the DocType actually has (Community has no source_feature_id)."""
    always = set(STANDARD_COLUMNS)
    try:
        meta = frappe.get_meta(doctype)
        available = set(meta.get_valid_columns())
    except Exception:  # pragma: no cover - defensive
        available = None
    if not available:
        return wanted
    available |= always
    return [column for column in wanted if column in available]


BASE_COLUMNS = ["name", "owner", "creation", "modified", "modified_by",
                "docstatus", "idx", "code", "label_en", "label_ar", "sort_order",
                "disabled", "is_system", "pcode", "parent_pcode",
                "admin_level_type", "latitude", "longitude", "country",
                "governorate", "district", "municipality", "village",
                "source_kind", "source_feature_id", "description_en"]


def _unique_at(rows: list[dict], target: int) -> dict | None:
    """One row at this level, or nothing — an ambiguous name is never a match."""
    picked = {(r.get("doctype"), r.get("name")): r for r in rows if r.get("level") == target}
    return next(iter(picked.values())) if len(picked) == 1 else None


def _starts_with(by_name: dict[str, list[dict]], names_sorted: list[str], key: str,
                 target: int) -> list[dict]:
    """Rows whose name begins with ``key`` at a word boundary (bisect, not a scan)."""
    found: list[dict] = []
    if not key:
        return found
    index = bisect.bisect_left(names_sorted, key + " ")
    while index < len(names_sorted) and names_sorted[index].startswith(key + " "):
        found.extend(c for c in by_name[names_sorted[index]] if c.get("level") == target)
        index += 1
    return found


def _contained_in(by_name: dict[str, list[dict]], key: str, target: int) -> list[dict]:
    """Rows whose whole name is a word-prefix of ``key`` ("Ramallah" ⊂ "Ramallah and …")."""
    found: list[dict] = []
    for split in range(len(key) - 1, 1, -1):
        if key[split] != " ":
            continue
        found.extend(c for c in by_name.get(key[:split], []) if c.get("level") == target)
    return found


def _twin(row: dict, target: int, by_name: dict[str, list[dict]],
          names_sorted: list[str]) -> dict | None:
    """A name-twin of ``row`` that the app did not import itself.

    An import that created "Ramallah" because it could not see the alias leaves a
    row that shadows the reference one. The twin is what the record really is; an
    imported twin would be another artefact, and merging two artefacts would be
    guesswork.
    """
    near: list[dict] = []
    for label in (row.get("label_en"), row.get("label_ar")):
        key = norm_name(label)
        if not key:
            continue
        near.extend(_starts_with(by_name, names_sorted, key, target))
        near.extend(_contained_in(by_name, key, target))
    near = [r for r in near
            if r.get("name") != row.get("name") and r.get("source_kind") != "Imported"]
    return _unique_at(near, target)


def _write(
    doctype: str,
    rows: list[dict],
    *,
    commit_chunks: bool = True,
) -> tuple[int, list[str]]:
    """Insert rows in small chunks; CLI imports may commit each chunk."""
    if not rows or frappe is None:
        return 0, []
    now = frappe.utils.now()
    user = getattr(frappe.session, "user", None) or "Administrator"
    stamp = {"owner": user, "modified_by": user, "creation": now, "modified": now}
    columns = _columns(doctype, BASE_COLUMNS)
    values = []
    for row in rows:
        merged = {**stamp, **row}
        values.append([merged.get(column) for column in columns])
    return insert_rows(doctype, columns, values, commit=commit_chunks)


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------


def _plan_country(code: str, *, levels: set[int] | None = None,
                  limit: int = 0) -> dict:
    """Turn one country's catalogue into per-level insert plans. No writes."""
    code = str(code).upper()
    source_records = records(code)
    if not source_records:
        return {"country": code, "error": "not_in_catalogue"}
    names = vocabulary(code)
    mapping, unmapped = level_map(code, names)
    if levels:
        mapping = {k: v for k, v in mapping.items() if v in levels}
    ordered = sorted((r for r in source_records if r[1] in mapping),
                     key=lambda r: (r[1], r[0]))
    if limit:
        ordered = ordered[:limit]
    return {"country": code, "records": ordered, "mapping": mapping,
            "unmapped": unmapped, "vocabulary": names}


def _nearest_mapped_parent(source_id: Any, parents: dict[str, Any],
                           resolved: dict[str, dict], levels_by_id: dict[str, int],
                           mapped_levels: set[int]) -> tuple[str, dict | None]:
    """The closest ancestor that exists in SIRAJ — an unmapped level is skipped.

    Palestine's source has Region → Governorate. "Region" has no SIRAJ level, so
    a governorate's immediate parent is unmapped; its real parent is the country.
    Walking up to the country is the truth; dropping the governorate would not be.

    Mali publishes 149 arrondissements with no parent link at all. Those return
    ``unknown``: the caller decides, because where they belong is a policy, not a
    fact.
    """
    cursor, depth = str(source_id or ""), 0
    while cursor and depth < 6:
        if cursor in resolved:
            return "resolved", resolved[cursor]
        if levels_by_id.get(cursor) in mapped_levels:
            # This ancestor has a SIRAJ level but was not stored (filtered out or
            # failed). Its child belongs under it, not under the country.
            return "unknown", None
        parent = parents.get(cursor)
        if parent is None:
            return "country", None
        cursor, depth = str(parent), depth + 1
    return "unknown", None


def _ancestor_links(parent_pcode: str | None, by_pcode: dict[str, dict],
                    country_docname: str) -> dict[str, str]:
    """The Link values a row needs, read from its own P-code hierarchy.

    A District needs its Governorate, a Municipality its District *and* its
    Governorate, a Village the whole chain. The field that holds an ancestor is
    the field of the level *below* it — ``PARENT_FIELD[2]`` is ``governorate``, so
    a District's parent goes there — and each ancestor above it is reached through
    its own stored ``parent_pcode``, never by splitting a code: a P-code is
    length-capped, so a deep Village's code no longer ends in its parent's code.

    Version 2.9.0 labelled each ancestor a level too high, so an imported District
    carried no Governorate at all and an imported Municipality carried a District's
    name in its Governorate field. Bulk insert does not validate Links, so nothing
    complained.
    """
    links: dict[str, str] = {"country": country_docname}
    cursor = str(parent_pcode or "")
    seen = 0
    while cursor and cursor in by_pcode and seen < 5:
        ancestor = by_pcode[cursor]
        field = PARENT_FIELD.get(int(ancestor.get("level") or 0) + 1)
        if field and field != "country" and ancestor.get("name"):
            links[field] = str(ancestor["name"])
        cursor = str(ancestor.get("parent_pcode") or "")
        seen += 1
    return links


def import_country(code: str, *, country_docname: str | None = None,
                   levels: set[int] | None = None, limit: int = 0,
                   dry_run: bool = False, create_countries: bool = False,
                   place_orphans: bool = False,
                   commit_chunks: bool = True) -> dict:
    """Store one country's catalogue rows in the hierarchy DocTypes.

    ``place_orphans`` decides what happens to a record whose ancestors the source
    never published: skip it and count it (the default), or keep the record under
    the country so no published name is lost. Either way it is reported.
    """
    plan = _plan_country(code, levels=levels, limit=limit)
    report: dict[str, Any] = {
        "country": str(code).upper(), "created": 0, "matched": 0, "updated": 0,
        "skipped": 0, "conflicts": [], "by_level": {}, "unmapped": {},
        "dry_run": bool(dry_run), "failures": [], "orphans": [],
        "place_orphans": bool(place_orphans), "duplicates": [],
    }
    if "error" in plan:
        report["error"] = plan["error"]
        return report

    docname = country_docname or (_country_docname(code, create=create_countries))
    if not docname:
        report["error"] = "country_document_missing"
        report["hint"] = "pass --create-countries, or create the Country row first"
        return report
    report["country_document"] = docname

    for level in plan["unmapped"]:
        count = sum(1 for r in records(code) if r[1] == level)
        report["unmapped"][str(level)] = {
            "source_level": level,
            "label": plan["vocabulary"].get(level),
            "records": count,
            "reason": "level_not_declared",
        }

    # Existing rows: identity by source id, then by name within a parent.
    by_source: dict[str, dict] = {}
    by_name: dict[str, list[dict]] = defaultdict(list)
    by_pcode: dict[str, dict] = {}
    used: set[str] = set()
    claimed: set[str] = set()   # rows already answered for, so siblings do not collide
    indexed: set[str] = set()
    for target in sorted(set(plan["mapping"].values())):
        doctype = LEVEL_DOCTYPE[target]
        if doctype in indexed:
            continue
        indexed.add(doctype)
        historic = reference_alias_only()
        current = reference_current_labels()
        for row in _existing(doctype, docname):
            used.add(row.get("name"))
            if row.get("pcode"):
                by_pcode[str(row["pcode"])] = {
                    "level": target, "name": row["name"],
                    "parent_pcode": row.get("parent_pcode")}
            record = {**row, "doctype": doctype, "level": target}
            if row.get("source_feature_id"):
                by_source[str(row["source_feature_id"])] = record
            code_key = str(row.get("pcode") or row.get("name") or "")
            index_names(by_name, record,
                        [row.get("label_en"), row.get("label_ar"),
                         *current.get(code_key, ())],
                        historic.get(code_key, ()))

    pending: dict[str, list[dict]] = defaultdict(list)
    resolved: dict[str, dict] = {}
    sequence: dict[str, int] = defaultdict(int)
    names_sorted = sorted(by_name)
    all_rows = records(code)
    parents = {str(r[0]): r[2] for r in all_rows}
    levels_by_id = {str(r[0]): int(r[1]) for r in all_rows}
    # Every level the catalogue *could* place, not just the ones selected now:
    # a --levels filter must not make a missing parent look like a country parent.
    mapped_levels = set(level_map(code, plan["vocabulary"])[0])

    for row in plan["records"]:
        kind_unknown = False
        source_id, level, parent_id = str(row[0]), int(row[1]), row[2]
        name_en, name_local = row[3], row[4]
        lat, lon = (row[5], row[6]) if len(row) > 6 else (None, None)
        level_name = row[7] if len(row) > 7 else None
        target = plan["mapping"][level]
        doctype = LEVEL_DOCTYPE[target]
        bucket = report["by_level"].setdefault(str(target), {
            "source_level": level, "doctype": doctype, "created": 0,
            "matched": 0, "skipped": 0})

        match, how = None, None
        if source_id in by_source:
            holder = by_source[source_id]
            twin = (_twin(holder, target, by_name, names_sorted)
                    if holder.get("source_kind") == "Imported" else None)
            if twin is None:
                resolved[source_id] = holder
                report["matched"] += 1
                bucket["matched"] += 1
                continue
            # The source id sits on a row an earlier run created next to the real
            # one. Follow the row that means something, and say so.
            if len(report["duplicates"]) < 20:
                report["duplicates"].append({
                    "doctype": doctype, "remove": holder.get("name"),
                    "keep": twin.get("name"), "reason": "alias_of",
                    "source_id": source_id,
                })
            match, how = twin, "twin"

        parent = None
        if level > 1:
            kind, parent = _nearest_mapped_parent(parent_id, parents, resolved,
                                                  levels_by_id, mapped_levels)
            if kind == "unknown":
                if len(report["orphans"]) < 20:
                    report["orphans"].append({"id": source_id, "name": name_en,
                                              "level": level,
                                              "level_name": level_name})
                if not place_orphans:
                    report["skipped"] += 1
                    bucket["skipped"] += 1
                    if len(report["conflicts"]) < 20:
                        report["conflicts"].append({"id": source_id, "name": name_en,
                                                    "reason": "parent_not_imported"})
                    continue
                kind_unknown = True
        parent_pcode = (parent.get("pcode") if parent else str(code).upper())
        keys = [key for key in (norm_name(name_en), norm_name(name_local)) if key]

        # A twin found above is the answer already; do not look for a second one.
        # 1. the same name, at the same level; the same parent outranks a stranger.
        if match is None:
            match = _exact_match(keys, by_name, target, parent_pcode)
            if match is not None:
                how = "exact"

        # 2. the code this record would be given already exists. Siblings that
        #    share a name ("Markaz …" twice in one governorate) get base, base-2 …
        #    so each record claims a different row.
        if match is None:
            wanted = derive_code(parent_pcode, name_en or name_local, source_id)
            for attempt in range(1, 51):
                suffix = "" if attempt == 1 else f"-{attempt}"
                candidate = wanted if not suffix else \
                    wanted[: MAX_CODE_LENGTH - len(suffix)] + suffix
                known = by_pcode.get(candidate)
                if known and known["level"] == target and known["name"] not in claimed:
                    match, how = {"doctype": doctype, "name": known["name"],
                                  "pcode": candidate,
                                  "level": target, "parent_pcode": parent_pcode}, "pcode"
                    break

        # 3. "Ramallah" ↔ "Ramallah and al-Bireh" — one name is a word-prefix of the
        #    other and exactly one row at this level fits. Aliases (step 1) already
        #    cover the cases the reference data knows; this covers the rest.
        if match is None:
            near: list[dict] = []
            for key in keys:
                near.extend(_starts_with(by_name, names_sorted, key, target))
                near.extend(_contained_in(by_name, key, target))
            near = [c for c in near if _admissible(c, parent_pcode)]
            match = _unique_at(near, target)
            if match is not None:
                how = "contained"

        if match:
            claimed.add(str(match.get("name")))
            resolved[source_id] = match
            report["matched"] += 1
            bucket["matched"] += 1
            report.setdefault("matched_by", {}).setdefault(how or "exact", 0)
            report["matched_by"][how or "exact"] += 1
            fill: dict[str, Any] = {}
            if not match.get("source_feature_id"):
                fill["source_feature_id"] = source_id
            if not match.get("label_ar") and arabic_label(name_local):
                fill["label_ar"] = arabic_label(name_local)
            fill = {field: value for field, value in fill.items()
                    if field in _columns(match["doctype"], list(fill))}
            if fill:
                report["updated"] += 1
                if not dry_run and frappe is not None:
                    try:
                        with all_or_nothing():
                            frappe.db.set_value(match["doctype"], match["name"], fill,
                                                update_modified=False)
                        by_source[source_id] = {**match, **fill}
                    except Exception as exc:  # pragma: no cover - defensive
                        report["failures"].append(str(exc)[:160])
            continue

        pcode = derive_code(parent_pcode, name_en or name_local, source_id, used)
        used.add(pcode)
        # A row created in this run must never be re-used as another record's
        # identity: two districts with one name are two rows, not one.
        claimed.add(pcode)
        sequence[parent_pcode] += 1
        new_row = {
            "name": pcode, "code": pcode, "pcode": pcode,
            "parent_pcode": parent_pcode,
            "label_en": name_en or name_local or source_id,
            "label_ar": arabic_label(name_local),
            "admin_level_type": level_name,
            "latitude": lat, "longitude": lon,
            # Written by bulk insert, which skips validation: set the depth here.
            **({"admin_level": target} if doctype == "Governorate" else {}),
            "sort_order": 10 * sequence[parent_pcode],
            "disabled": 0, "is_system": 0, "docstatus": 0,
            "source_kind": "Imported",
            "source_feature_id": source_id,
        }
        if kind_unknown:
            new_row["description_en"] = (
                f"Stored under {docname}: the source publishes no parent for this "
                f"{level_name or 'record'}.")
        new_row.update(_ancestor_links(parent_pcode, by_pcode, docname))
        new_row["country"] = docname
        record = {**new_row, "doctype": doctype, "level": target}
        by_pcode[pcode] = {"level": target, "name": pcode,
                           "parent_pcode": parent_pcode}
        resolved[source_id] = record
        report["created"] += 1
        bucket["created"] += 1
        if not dry_run and frappe is not None:
            pending[doctype].append(new_row)

    for doctype, rows in pending.items():
        inserted, failures = _write(doctype, rows, commit_chunks=commit_chunks)
        report["failures"].extend(failures)
        if missing := len(rows) - inserted:
            report["failures"].append(f"{doctype}: {missing} rows were not stored")
            report["created"] -= missing
            next(b for b in report["by_level"].values() if b["doctype"] == doctype)["created"] -= missing
    return report


# ---------------------------------------------------------------------------
# Rows an earlier run created beside the real one
# ---------------------------------------------------------------------------


def _deeper_references(level: int, name: str, pcode: str) -> int:
    """How many rows below this one point at it — a row with children is never removed."""
    count = 0
    for other_level, other_doctype in LEVEL_DOCTYPE.items():
        if other_level <= level:
            continue
        fields = [field for field in ANCESTOR_FIELDS.get(other_level, ())
                  if field != "country"]
        for field in _columns(other_doctype, [*fields, "parent_pcode"]):
            count += frappe.db.count(other_doctype, {field: name if field != "parent_pcode"
                                                     else pcode})
    return count


def _has_geometry(doctype: str, name: str) -> bool:
    """A row someone drew on a map outranks a catalogue duplicate."""
    for field in ("boundary", "geojson"):
        if _columns(doctype, [field]) and frappe.db.get_value(doctype, name, field):
            return True
    return False


def _name_index(rows: list[dict], doctype: str, level: int) -> tuple[dict, list[str]]:
    historic = reference_alias_only()
    current = reference_current_labels()
    by_name: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        record = {**row, "doctype": doctype, "level": level}
        code_key = str(row.get("pcode") or row.get("name") or "")
        index_names(by_name, record,
                    [row.get("label_en"), row.get("label_ar"), *current.get(code_key, ())],
                    historic.get(code_key, ()))
    return by_name, sorted(by_name)


def find_duplicates(country_codes: Iterable[str] | None = None) -> dict:
    """Rows an import created beside the reference row they were a copy of.

    Version 2.9.0 shipped without reading the reference aliases and created a
    second Ramallah. Finding it is not enough: the row is only safe to remove if
    nothing points at it and nobody drew on it, and that is what this says.

    It also answers the opposite question. A site can hold *more* rows than the
    pack publishes — the first bench reported 512 Egyptian districts against 365
    — and the first version of this command said "no duplicates" to that, which
    is the worst possible answer. So a level that holds more rows than the pack
    publishes now reports its ``surplus``, the same-name groups this command will
    not merge on its own (``review``), and the rows whose names the pack does not
    publish at all (``unexplained``). None of those three is ever written to.
    """
    wanted = [str(c).upper() for c in (country_codes or [])] or sorted(countries())
    found: list[dict] = []
    review: list[dict] = []
    unexplained: list[dict] = []
    unexplained_counts: dict[str, dict[str, int]] = {}
    surplus: dict[str, int] = {}
    for code in wanted:
        meta = countries().get(code)
        if not meta:
            continue
        docname = _country_docname(code) if frappe is not None else None
        if not docname:
            continue
        mapping, _ = level_map(code, meta.get("levels") or {})
        published = {int(k): int(v) for k, v in (meta.get("counts") or {}).items()}
        source_level_of = {target: source for source, target in mapping.items()}
        everything: dict[int, list[dict]] = {}
        for level, doctype in LEVEL_DOCTYPE.items():
            rows = _existing(doctype, docname)
            everything[level] = rows
            expected = published.get(source_level_of.get(level, -1), 0)
            if expected and len(rows) > expected:
                surplus[str(level)] = len(rows) - expected

        for level, doctype in LEVEL_DOCTYPE.items():
            rows = everything[level]
            imported = [row for row in rows if row.get("source_kind") == "Imported"]
            removable: list[str] = []
            if imported:
                by_name, names_sorted = _name_index(rows, doctype, level)
                for row in imported:
                    twin = _twin(row, level, by_name, names_sorted)
                    if twin is None:
                        continue
                    children = _deeper_references(level, str(row.get("name")),
                                                  str(row.get("pcode") or row.get("name")))
                    geometry = _has_geometry(doctype, str(row.get("name")))
                    removable.append(str(row.get("name")))
                    found.append({
                        "country": code, "doctype": doctype, "level": level,
                        "remove": row.get("name"), "remove_label": row.get("label_en"),
                        "keep": twin.get("name"), "keep_label": twin.get("label_en"),
                        "children": children, "has_geometry": geometry,
                        "safe": children == 0 and not geometry,
                    })

            # Everything below is reported, never merged: rows that share a label
            # and a parent, where "which one is the record" is a judgement, not a
            # fact this command can prove on its own.
            # Grouped by P-code parent, not by the Link: every imported row has
            # a P-code, while a District's Governorate Link is missing on sites
            # imported before 2.9.3 (see _ancestor_links).
            groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
            for row in rows:
                key = norm_name(row.get("label_en"))
                if key:
                    groups[(key, str(row.get("parent_pcode") or ""))].append(row)
            pack_counts = _pack_label_counts(code, source_level_of.get(level, -1)) \
                if level in source_level_of else {}
            for (key, parent), members in groups.items():
                if len(members) < 2:
                    continue
                if any(str(member.get("name")) in removable for member in members):
                    continue
                # The pack may publish the same name twice (Egypt does, a lot);
                # only *more* rows than published is a surplus.
                if len(members) <= pack_counts.get(key, 0):
                    continue
                plain = [m for m in members if m.get("source_kind") != "Imported"]
                review.append({
                    "country": code, "doctype": doctype, "level": level,
                    "label": members[0].get("label_en"), "parent": parent or None,
                    "reason": ("both_rows_were_imported" if not plain
                               else "shares_a_label_with_another_row"),
                    "members": [{"name": m.get("name"), "pcode": m.get("pcode"),
                                 "source_kind": m.get("source_kind"),
                                 "creation": str(m.get("creation") or "")}
                                for m in members],
                })

        # Only the levels that actually hold more rows than the pack publishes.
        # The first version of this scanned every level of a country with any
        # surplus, so Egypt's nine Governorates whose spelling differs from the
        # pack's ("Asyut" vs "Assiut") were listed as if they were extra rows.
        for level in sorted({int(value) for value in surplus}):
            rows = everything[level]
            source_level = source_level_of.get(level)
            if source_level is None or not published.get(source_level):
                continue
            names = _pack_names(code, source_level)
            samples: list[dict] = []
            for row in sorted(rows, key=lambda item: str(item.get("name"))):
                key = norm_name(row.get("label_en"))
                if key and key in names:
                    continue
                # A row this importer created always carries a parent_pcode;
                # one without it came from somewhere else.
                provenance = ("not_from_the_catalogue" if not row.get("parent_pcode")
                              else "unmatched_name")
                counts = unexplained_counts.setdefault(str(level), {})
                counts[provenance] = counts.get(provenance, 0) + 1
                if len(samples) < 25:
                    samples.append({
                        "country": code, "level": level,
                        "doctype": LEVEL_DOCTYPE[level],
                        "name": row.get("name"), "label": row.get("label_en"),
                        "pcode": row.get("pcode"),
                        "parent_pcode": row.get("parent_pcode"),
                        "source_kind": row.get("source_kind"),
                        "source_dataset": row.get("source_dataset"),
                        "provenance": provenance,
                        "creation": str(row.get("creation") or ""),
                    })
            unexplained.extend(samples)
    return {
        "pack": PACK_NAME,
        "safe_to_merge": sum(1 for row in found if row["safe"]),
        "blocked": sum(1 for row in found if not row["safe"]),
        "rows": found,
        "surplus": surplus,
        "surplus_total": sum(surplus.values()),
        "needs_review": len(review),
        "review": review,
        "unexplained": unexplained,
        "unexplained_counts": unexplained_counts,
    }


def merge_duplicates(country_codes: Iterable[str] | None = None,
                     apply: bool = False) -> dict:
    """Remove the safe duplicates ``find_duplicates`` identified.

    ``apply=False`` is a rehearsal: it says what would go and why. Nothing with
    children or geometry is ever removed.
    """
    report = find_duplicates(country_codes)
    deleted = []
    for row in report["rows"]:
        if not row["safe"]:
            continue
        if apply and frappe is not None:
            try:
                with all_or_nothing():
                    frappe.delete_doc(row["doctype"], row["remove"],
                                      ignore_permissions=True, force=True)
            except Exception as exc:  # pragma: no cover - defensive
                row["error"] = str(exc)[:160]
                continue
        deleted.append({"doctype": row["doctype"], "name": row["remove"],
                        "kept": row["keep"]})
    report["apply"] = bool(apply)
    report["removed"] = deleted if apply else []
    report["would_remove"] = deleted
    return report


def repair_links(country_codes: Iterable[str] | None = None, *,
                 apply: bool = False) -> dict:
    """Fill in the parent Links an import created but never wrote.

    Imported rows carry their whole chain in the P-code (``EG-CAIRO-ZEMAM-OUT``
    is a District of ``EG-CAIRO``), so the Links a row should hold are a fact, not
    a guess. Rows made by hand are never touched: their parent is somebody's
    decision. A rehearsal is the default; ``apply`` writes and commits per
    country.
    """
    wanted = [str(c).upper() for c in (country_codes or [])] or sorted(countries())
    report: dict[str, Any] = {
        "pack": PACK_NAME, "apply": apply, "countries": {},
        "would_fix": 0, "fixed": 0, "rows": [],
        "skipped_manual": 0, "no_parent_code": 0,
    }
    for code in wanted:
        if code not in countries():
            continue
        docname = _country_docname(code) if frappe is not None else None
        if not docname:
            continue
        before = report["would_fix"]
        stored: dict[int, list[dict]] = {}
        by_pcode: dict[str, dict] = {}
        for level, doctype in LEVEL_DOCTYPE.items():
            rows = _existing(doctype, docname, extra=ANCESTOR_FIELDS.get(level, ()))
            stored[level] = rows
            for row in rows:
                if row.get("pcode"):
                    by_pcode[str(row["pcode"])] = {
                        "level": level, "name": str(row["name"]),
                        "parent_pcode": row.get("parent_pcode")}
        fixed = 0
        for level, rows in stored.items():
            if level == 1:
                continue
            doctype = LEVEL_DOCTYPE[level]
            for row in rows:
                if row.get("source_kind") != "Imported":
                    report["skipped_manual"] += 1
                    continue
                parent_pcode = str(row.get("parent_pcode") or "")
                if not parent_pcode:
                    # This importer always writes parent_pcode, so a row without
                    # one is not its row. Reported, never guessed at.
                    report["no_parent_code"] += 1
                    continue
                links = _ancestor_links(parent_pcode, by_pcode, docname)
                need = {field: value for field, value in links.items()
                        if field != "country" and str(row.get(field) or "") != value}
                if not need:
                    continue
                report["would_fix"] += 1
                if len(report["rows"]) < 40:
                    report["rows"].append({"doctype": doctype, "name": row.get("name"),
                                           "level": level, "set": need})
                if apply and frappe is not None:
                    frappe.db.set_value(doctype, row["name"], need, update_modified=False)
                    fixed += 1
        if apply and frappe is not None:
            try:
                frappe.db.commit()
            except Exception:  # pragma: no cover - defensive
                pass
        report["fixed"] += fixed
        report["countries"][code] = {"would_fix": report["would_fix"] - before,
                                     "fixed": fixed}
    return report


def import_catalogue(countries_list: Iterable[str] | None = None, *,
                     levels: set[int] | None = None, limit: int = 0,
                     dry_run: bool = False, create_countries: bool = False,
                     per_country_limit: int = 0, place_orphans: bool = False) -> dict:
    """Import many countries, one committed unit at a time."""
    wanted = [c.upper() for c in (countries_list or [])] or \
        sorted(countries())
    known = set(countries())
    reports, missing = [], []
    for code in wanted:
        if code not in known:
            missing.append(code)
            continue
        reports.append(import_country(code, levels=levels, limit=per_country_limit,
                                      dry_run=dry_run,
                                      create_countries=create_countries,
                                      place_orphans=place_orphans))
    totals = {
        "countries": len(reports),
        "created": sum(r["created"] for r in reports),
        "matched": sum(r["matched"] for r in reports),
        "updated": sum(r["updated"] for r in reports),
        "skipped": sum(r["skipped"] for r in reports),
        "failed_countries": [r["country"] for r in reports if r.get("error")],
    }
    # Every record in the bundle must be accounted for exactly once: stored,
    # skipped as an orphan, or left out because its level has no SIRAJ home.
    bundle_records = unmapped_records = 0
    for report in reports:
        meta = countries().get(report["country"]) or {}
        if not levels and not per_country_limit:
            bundle_records += int(meta.get("records") or 0)
        unmapped_records += sum(item["records"] for item in report["unmapped"].values())
    placed = totals["created"] + totals["matched"]
    accounted = placed + totals["skipped"] + unmapped_records
    totals["bundle_records"] = bundle_records
    totals["unmapped_records"] = unmapped_records
    totals["orphan_records"] = totals["skipped"]
    totals["accounted_for"] = accounted
    totals["balanced"] = (not levels and not per_country_limit
                          and accounted == bundle_records)
    return {
        "pack": PACK_NAME,
        "attribution": attribution(),
        "dry_run": bool(dry_run),
        "levels": sorted(levels) if levels else None,
        "place_orphans": bool(place_orphans),
        "totals": totals,
        "unknown_countries": missing,
        "countries": reports,
    }


def _grouped_counts() -> dict[str, dict[str, int]] | None:
    """One ``GROUP BY`` per DocType: 5 queries instead of 970 for 194 countries."""
    if frappe is None:  # pragma: no cover - pure tests
        return None
    grouped: dict[str, dict[str, int]] = {}
    for doctype in dict.fromkeys(LEVEL_DOCTYPE.values()):
        rows = frappe.db.sql(
            f"select country, count(*) from `tab{doctype}` "
            "where country is not null group by country", as_list=True)
        grouped[doctype] = {str(row[0]): int(row[1]) for row in rows}
    return grouped


def summarise(table: dict) -> dict:
    """The same report, minus countries that are done: totals plus what is left.

    A full status table is a thousand lines on a 194-country site, so the operator
    gets the four numbers for the whole site and one line per country that still
    owes rows — biggest shortfall first.
    """
    incomplete = sorted(
        ({"country": row["country"], "placeable": row["placeable"],
          "stored_placeable": row["stored_placeable"], "missing": row["missing"]}
         for row in table["countries"] if row["missing"]),
        key=lambda row: row["missing"], reverse=True)
    surplus = sorted(
        ({"country": row["country"], "by_level": row["surplus"],
          "surplus": row["surplus_total"]}
         for row in table["countries"] if row["surplus_total"]),
        key=lambda row: row["surplus"], reverse=True)
    return {"pack": table["pack"], "verify": table["verify"],
            "totals": table["totals"], "incomplete": incomplete, "surplus": surplus}


def status(countries_list: Iterable[str] | None = None) -> dict:
    """What the bundle holds versus what this site stores, per country and level."""
    wanted = [c.upper() for c in (countries_list or [])] or sorted(countries())
    grouped = _grouped_counts()
    rows = []
    for code in wanted:
        meta = countries().get(code)
        if not meta:
            continue
        docname = _country_docname(code) if frappe is not None else None
        stored: dict[str, int] = {}
        for level, doctype in LEVEL_DOCTYPE.items():
            stored[str(level)] = grouped[doctype].get(str(docname), 0) if docname else 0
        mapping, unmapped = level_map(code, meta.get("levels") or {})
        bundle: dict[str, int] = defaultdict(int)
        for level, count in (meta.get("counts") or {}).items():
            bundle[str(level)] = count
        published = sum(bundle.values())
        stored_total = sum(stored.values())
        # A level with no SIRAJ home can never be stored, so it is not "missing":
        # Egypt's 5 716 Shiyakhas were making 5 569 records look unimported forever.
        placeable = sum(int(bundle.get(str(source_level), 0)) for source_level in mapping)
        stored_placeable = sum(int(stored.get(str(target), 0)) for target in mapping.values())
        # The other direction: rows this site holds that the pack does not publish at
        # that level. Egypt stores 512 districts against 365 published; before this
        # field, a clamped "missing" made a 147-row over-count indistinguishable from
        # a perfect import.
        surplus = {str(source_level): int(stored.get(str(target), 0))
                   - int(bundle.get(str(source_level), 0))
                   for source_level, target in mapping.items()}
        surplus = {level: extra for level, extra in surplus.items() if extra > 0}
        rows.append({
            "country": code,
            "country_document": docname,
            "catalogue": {"records": meta.get("records"), "counts": dict(bundle),
                          "levels": meta.get("levels")},
            "mapping": {str(k): v for k, v in mapping.items()},
            "unmapped": unmapped,
            "stored": stored,
            # The numbers an operator acts on: what could be stored, what is, and the
            # difference. Never negative — a site may hold hand-made rows the pack
            # does not publish.
            "published": published,
            "placeable": placeable,
            "stored_total": stored_total,
            "stored_placeable": stored_placeable,
            "missing": max(placeable - stored_placeable, 0),
            "surplus": surplus,
            "surplus_total": sum(surplus.values()),
            # A surplus is almost always duplicated rows from an earlier run, so point
            # at the tool that finds them instead of leaving the operator guessing.
            "advice": (f"{sum(surplus.values())} stored rows at level "
                       f"{', '.join(sorted(surplus))} are beyond what the pack "
                       f"publishes. They are not necessarily duplicates: run "
                       f"`civil-catalogue-duplicates --country {code}` to see "
                       f"which are, and where the rest came from."
                       if surplus else None),
        })
    totals = {
        "countries": len(rows),
        "published": sum(row["published"] for row in rows),
        "placeable": sum(row["placeable"] for row in rows),
        "stored": sum(row["stored_total"] for row in rows),
        "stored_placeable": sum(row["stored_placeable"] for row in rows),
        "surplus": sum(row["surplus_total"] for row in rows),
        "complete_countries": sum(1 for row in rows
                                  if row["missing"] == 0 and row["placeable"]),
        "surplus_countries": sum(1 for row in rows if row["surplus_total"]),
    }
    totals["unplaceable"] = totals["published"] - totals["placeable"]
    totals["missing"] = max(totals["placeable"] - totals["stored_placeable"], 0)
    return {"pack": PACK_NAME, "verify": verify(), "attribution": attribution(),
            "totals": totals, "countries": rows}
