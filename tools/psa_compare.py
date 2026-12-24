"""Record-level comparison of the Philippine reference with the PSA PSGC extract.

Standard library only. Reads ``docs/hierarchy/evidence/psa-psgc-3q2026-regions-provinces.csv``
(PSA, 3Q 2026, as of 30 Sep 2026) and ``governorates.json``. For every PSA region and province
it reports the reference record it matched (by normalised English name), whether the reference
level is right, and whether the parent is the PSA parent. Writes a JSON report with ``--write``.
"""

from __future__ import annotations

import csv
import json
import pathlib
import re
import sys
import unicodedata

ROOT = pathlib.Path(__file__).resolve().parents[1]
PSA = ROOT / "docs/hierarchy/evidence/psa-psgc-3q2026-regions-provinces.csv"
REF = ROOT / "siraj_research/setup/reference_data/governorates.json"
OUT = ROOT / "docs/hierarchy/evidence/psa-compare-3q2026.json"

#: PSA region PSGC code -> reference region code. Each pair is justified by the reference label
#: (the region name and number it carries), so no PSA region is matched by fuzzy name alone.
REGION_MAP = {
	"1300000000": "PH-00",  # Metro Manila (NCR)
	"0100000000": "PH-01",  # Region I, Ilocos
	"0200000000": "PH-02",  # Region II, Cagayan Valley
	"0300000000": "PH-03",  # Region III, Central Luzon
	"0500000000": "PH-05",  # Region V, Bicol
	"0600000000": "PH-06",  # Region VI, Western Visayas
	"0700000000": "PH-07",  # Region VII, Central Visayas
	"0800000000": "PH-08",  # Region VIII, Eastern Visayas
	"0900000000": "PH-09",  # Region IX, Zamboanga Peninsula
	"1000000000": "PH-10",  # Region X, Northern Mindanao
	"1100000000": "PH-11",  # Region XI, Davao
	"1200000000": "PH-12",  # Region XII, Soccsksargen
	"1600000000": "PH-13",  # Caraga (Region XIII)
	"1900000000": "PH-14",  # BARMM
	"1400000000": "PH-15",  # Cordillera (CAR)
	"0400000000": "PH-40",  # Calabarzon (Region IV-A)
	"1700000000": "PH-41",  # Mimaropa (MIMAROPA)
	"1800000000": "PH-NIR",  # Negros Island Region
}


def norm(text: str) -> str:
	text = unicodedata.normalize("NFKD", text or "")
	text = "".join(c for c in text if not unicodedata.combining(c)).casefold()
	text = re.sub(r"\(.*?\)", " ", text)  # "(NCR)" style qualifiers
	text = re.sub(r"[^a-z0-9]+", " ", text)
	return " ".join(text.split())


def main(argv: list[str] | None = None) -> int:
	write = "--write" in (argv or sys.argv[1:])
	psa_rows = list(csv.DictReader(PSA.open(encoding="utf-8")))
	ref = [r for r in json.loads(REF.read_text(encoding="utf-8")) if r["country"] == "PH"]
	by_name = {}
	for r in ref:
		for label in (r["label_en"], *(r.get("aliases") or [])):
			by_name.setdefault(norm(label), []).append(r)
	ref_region_by_code = {r["code"]: r for r in ref if r.get("admin_level") == 1}

	regions, provinces = {}, []
	for row in psa_rows:
		regions.setdefault(row["region_psgc"], row["region_name"])
		if row["province_psgc"]:
			provinces.append(row)

	report = {
		"source": "PSA PSGC 3Q 2026 National and Provincial Summary, as of 30 Sep 2026",
		"source_url": "https://psa.gov.ph/system/files/scd/PSGC-3Q-2026-National-and-Provincial-Summary.xlsx",
		"publication_date": "2026-10-12",
		"regions": [],
		"provinces": [],
		"summary": {},
	}

	# Regions: PSA region -> reference level-1 unit through REGION_MAP (explicit, not fuzzy).
	region_match = {}
	by_code = {r["code"]: r for r in ref}
	for psgc, name in regions.items():
		code = REGION_MAP.get(psgc)
		hit = by_code.get(code) if code else None
		ok = hit is not None and hit.get("admin_level") == 1
		entry = {
			"psa_psgc": psgc,
			"psa_name": name,
			"reference": code if ok else None,
			"reference_name": hit["label_en"] if ok else None,
			"status": "matched" if ok else "not_found",
		}
		region_match[psgc] = entry["reference"]
		report["regions"].append(entry)

	counts = {"provinces_matched": 0, "level_wrong": 0, "parent_wrong": 0, "not_found": 0, "ambiguous": 0}
	for row in provinces:
		name = row["province_name"]
		hits = by_name.get(norm(name), [])
		entry = {
			"psa_psgc": row["province_psgc"],
			"psa_name": name,
			"psa_region_psgc": row["region_psgc"],
			"psa_region_name": row["region_name"],
		}
		if not hits:
			entry["status"] = "not_found"
			counts["not_found"] += 1
		elif len(hits) > 1:
			entry["status"] = "ambiguous"
			entry["candidates"] = [h["code"] for h in hits]
			counts["ambiguous"] += 1
		else:
			r = hits[0]
			expected_parent = region_match.get(row["region_psgc"])
			entry.update(
				{
					"reference": r["code"],
					"reference_name": r["label_en"],
					"reference_level": r.get("admin_level"),
					"reference_parent": r.get("parent_pcode"),
					"expected_parent": expected_parent,
				}
			)
			problems = []
			if r.get("admin_level") != 2:
				problems.append("level")
				counts["level_wrong"] += 1
			if expected_parent is None or r.get("parent_pcode") != expected_parent:
				problems.append("parent")
				counts["parent_wrong"] += 1
			entry["status"] = "correct" if not problems else "wrong:" + "+".join(problems)
			if not problems:
				counts["provinces_matched"] += 1
		report["provinces"].append(entry)

	report["summary"] = {
		"psa_regions": len(regions),
		"psa_provinces": len(provinces),
		"regions_matched": sum(1 for r in report["regions"] if r["status"] == "matched"),
		"reference_regions_level1": len(ref_region_by_code),
		"reference_provinces_level2": sum(1 for r in ref if r.get("admin_level") == 2),
		**counts,
	}
	text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
	if write:
		OUT.write_text(text, encoding="utf-8")
		print(f"wrote {OUT.relative_to(ROOT)}")
	print(json.dumps(report["summary"], indent=2))
	for entry in report["regions"]:
		if entry["status"] != "matched":
			print("REGION", entry)
	for entry in report["provinces"]:
		if entry["status"] != "correct":
			print("PROVINCE", entry)
	return 0


if __name__ == "__main__":
	sys.exit(main())
