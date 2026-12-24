"""The Philippine reference agrees with the PSA PSGC extract, record by record.

The evidence is ``docs/hierarchy/evidence/psa-psgc-3q2026-regions-provinces.csv`` (transcribed
from the PSA National and Provincial Summary, as of 30 Sep 2026). The comparison is re-run here
from the shipped reference data, so a changed province or parent fails the suite.
"""

import csv
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PSA = ROOT / "docs/hierarchy/evidence/psa-psgc-3q2026-regions-provinces.csv"
REF = ROOT / "siraj_research/setup/reference_data/governorates.json"
REPORT = ROOT / "docs/hierarchy/evidence/psa-compare-3q2026.json"


def _rows():
	return list(csv.DictReader(PSA.open(encoding="utf-8")))


def test_psa_extract_has_the_official_totals():
	rows = _rows()
	regions = {r["region_psgc"] for r in rows}
	provinces = [r for r in rows if r["province_psgc"]]
	assert len(regions) == 18  # PSA: Region 18
	assert len(provinces) == 82  # PSA: Province 82
	assert len({r["province_psgc"] for r in provinces}) == 82


def test_negros_island_region_has_its_three_provinces():
	nir = {r["province_name"] for r in _rows() if r["region_psgc"] == "1800000000" and r["province_name"]}
	assert nir == {"Negros Occidental", "Negros Oriental", "Siquijor"}


def test_bangsamoro_has_five_provinces_and_sulu_is_not_among_them():
	barmm = {r["province_name"] for r in _rows() if r["region_psgc"] == "1900000000" and r["province_name"]}
	assert barmm == {"Basilan", "Lanao del Sur", "Maguindanao del Norte", "Maguindanao del Sur", "Tawi-Tawi"}
	sulu = [r for r in _rows() if r["province_name"] == "Sulu"]
	assert sulu[0]["region_psgc"] == "0900000000"  # Region IX (EO 91)


def test_every_reference_province_matches_the_psa_parent():
	"""The three corrected parents (Lanao del Norte, Sarangani, South Cotabato) are pinned here."""
	ref = [r for r in json.loads(REF.read_text(encoding="utf-8")) if r["country"] == "PH"]
	by_code = {r["code"]: r for r in ref}
	report = json.loads(REPORT.read_text(encoding="utf-8"))
	bad = [p for p in report["provinces"] if p["status"] != "correct"]
	assert bad == [], bad
	for entry in report["provinces"]:
		row = by_code[entry["reference"]]
		assert row["admin_level"] == 2
		assert row["parent_pcode"] == entry["expected_parent"], entry["psa_name"]
	assert report["summary"]["provinces_matched"] == 82
	assert report["summary"]["regions_matched"] == 18


def test_the_comparison_is_reproducible_from_the_committed_inputs():
	result = subprocess.run(
		[sys.executable, str(ROOT / "tools/psa_compare.py")], capture_output=True, text=True, cwd=ROOT
	)
	assert result.returncode == 0, result.stderr
	summary = json.loads(REPORT.read_text(encoding="utf-8"))["summary"]
	assert summary["parent_wrong"] == 0 and summary["level_wrong"] == 0
