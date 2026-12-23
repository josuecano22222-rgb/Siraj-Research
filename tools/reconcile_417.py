"""Record-level reconciliation of the 417 ISO-second-tier records (level-1 gate, section 3.1).

Population: bundled governorates at main 8e345272 (4,006 rows) whose ISO 3166-2 entry has a
``parent`` (pycountry snapshot pinned in docs/hierarchy/reconcile-417.json). Each record is compared
with the current ``setup/reference_data/governorates.json``.

usage: /tmp/fenv/bin/python tools/reconcile_417.py <baseline_governorates.json> <out.json>
"""

import json
import sys
from collections import Counter

import pycountry

CURRENT = "siraj_research/setup/reference_data/governorates.json"
UNRESOLVED = {"IQ-AR", "IQ-DA", "IQ-SU"}
# Country-level instrument recorded per country in docs/hierarchy/tier-verification-level1.md.
SOURCE_BASIS = {
	"ID": "UU 23/2014 Art. 2(1) (excerpt via search; primary PDF not fetched)",
	"MA": "Decree 2-15-40 (2015); Decree 2-21-509 (2021); portal not fetched",
	"PH": "RA 12000 (2024); PSA PSGC 3Q-2026",
	"BF": "Decree 2025-1012 (7 Aug 2025), gouvernement.gov.bf",
	"IT": "Constitution Art. 114; Law 56/2014 (secondary)",
	"ES": "Constitution Arts. 137, 141",
	"BE": "Constitution Arts. 3, 5; Council of Regions",
	"DO": "Constitution 2024 Art. 12 (official text); enabling law not retrieved",
	"GQ": "INEGE Guinea Ecuatorial en Cifras 2022",
	"FJ": "Wikipedia (secondary only)",
	"IQ": "Constitution 2005 Arts. 116, 117, 124; KRG membership list not retrieved",
}


def main(baseline_path, out_path):
	base = json.load(open(baseline_path, encoding="utf-8"))
	cur = {r["code"]: r for r in json.load(open(CURRENT, encoding="utf-8"))}
	iso = {s.code: s for s in pycountry.subdivisions}
	population = [r for r in base if r["code"] in iso and getattr(iso[r["code"]], "parent_code", None)]
	records = []
	for r in population:
		code = r["code"]
		c = cur.get(code)
		iso_parent = iso[code].parent_code
		if c is None:
			disp = "removed"
		else:
			lvl = c.get("admin_level")
			if lvl == 2:
				disp = "assigned-level-2"
			elif lvl == 1:
				disp = "assigned-level-1"
			elif lvl is None:
				disp = "unresolved" if code in UNRESOLVED else "nonadministrative-or-constituent"
			else:
				disp = "other"
		records.append(
			{
				"code": code,
				"label_en": r["label_en"],
				"country": r["country"],
				"original_type": r.get("type"),
				"original_level": None,
				"original_derivation": f"ISO parent {iso_parent} (bundled, second tier)",
				"iso_parent": iso_parent,
				"current_level": cur[code].get("admin_level") if c else None,
				"current_parent": cur[code].get("parent_pcode") if c else None,
				"current_type": cur[code].get("type") if c else None,
				"disposition": disp,
				"source_basis": SOURCE_BASIS.get(r["country"], "unknown"),
				"verification_status": "country-level instrument only; record not individually verified",
			}
		)
	# Records added by the corrections (not in the 417 population)
	added = sorted(set(cur) - {r["code"] for r in base})
	summary = {
		"population_iso_second_tier": len(population),
		"by_disposition": dict(Counter(x["disposition"] for x in records)),
		"by_country": dict(Counter(x["country"] for x in records)),
		"added_after_baseline": len(added),
		"final_level_counts": dict(Counter(str(x.get("admin_level")) for x in cur.values())),
		"baseline_rows": len(base),
		"current_rows": len(cur),
		"pycountry": pycountry.__version__ if hasattr(pycountry, "__version__") else "unknown",
	}
	json.dump(
		{"summary": summary, "records": records, "added": added},
		open(out_path, "w", encoding="utf-8"),
		indent=2,
		ensure_ascii=False,
	)
	print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
	sys.exit(main(sys.argv[1], sys.argv[2]))
