"""Derive ``admin_level`` and ``parent_pcode`` for governorates.json from ISO 3166-2.

Rules (no guessing):
* ISO entry without ``parent`` and a bundled country      -> admin_level 1.
* ISO entry with ``parent`` whose parent is a bundled
  level-1 record                                           -> admin_level 2,
  parent_pcode = ISO parent.
* Anything else (exception list, unresolved parent,
  ISO country-type entries)                                -> admin_level null,
  with a ``level_note`` naming the reason.

Modes: ``--check`` (default) reports differences; ``--write`` rewrites
governorates.json in the repository's existing format.
"""

import argparse
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
GOV = ROOT / "siraj_research/setup/reference_data/governorates.json"

# Iraq: the Kurdistan Region governorates are resolved (see PARENT_OVERRIDES). No exceptions remain.
EXCEPTIONS = {}
# Constituent countries of the Kingdom (Statute Art. 1), not subdivisions of NL.
NOT_A_SUBDIVISION = {
	"NL-AW": "Constituent country of the Kingdom of the Netherlands (Statute Art. 1); ISO 3166-1 AW. Not an administrative tier of NL.",
	"NL-CW": "Constituent country of the Kingdom of the Netherlands (Statute Art. 1); ISO 3166-1 CW. Not an administrative tier of NL.",
	"NL-SX": "Constituent country of the Kingdom of the Netherlands (Statute Art. 1); ISO 3166-1 SX. Not an administrative tier of NL.",
}
NOT_A_SUBDIVISION_TYPE = "Constituent country of the Kingdom"
# ISO 'Geographical unit' entries: non-administrative groupings. Kept, not parents.
GEOGRAPHICAL_GROUPINGS = {
	"ID-JW",
	"ID-KA",
	"ID-NU",
	"ID-ML",
	"ID-SL",
	"ID-SM",
	"ID-PP",
}
GROUPING_NOTE = "Non-administrative geographic grouping (ISO 3166-2 type 'Geographical unit'). Not an administrative parent; Indonesian provinces are first-tier (UU 23/2014 Art. 2(1))."
# Explicit level overrides, each with its source. These replace the ISO-parent rule.
LEVEL_OVERRIDES = {
	# Philippines: Negros Island Region, a region (RA 12000 Sec. 3); PSA PSGC 1800000000, region code 18. Not in ISO 3166-2.
	"PH-NIR": (1, "Region. RA 12000 Sec. 3; PSA PSGC 1800000000 (region code 18). Not in ISO 3166-2."),
	# Indonesia: provinces are first-tier (UU 23/2014 Art. 2(1)); no parent.
	**{
		code: (1, "Indonesian province, first-tier (UU 23/2014 Art. 2(1)).")
		for code in [
			"ID-AC",
			"ID-BA",
			"ID-BB",
			"ID-BE",
			"ID-BT",
			"ID-GO",
			"ID-JA",
			"ID-JB",
			"ID-JI",
			"ID-JT",
			"ID-KB",
			"ID-KI",
			"ID-KR",
			"ID-KS",
			"ID-KT",
			"ID-KU",
			"ID-LA",
			"ID-MA",
			"ID-MU",
			"ID-NB",
			"ID-NT",
			"ID-PA",
			"ID-PB",
			"ID-PD",
			"ID-PE",
			"ID-PS",
			"ID-PT",
			"ID-RI",
			"ID-SA",
			"ID-SB",
			"ID-SG",
			"ID-SN",
			"ID-SR",
			"ID-SS",
			"ID-ST",
			"ID-SU",
		]
	},
	"ID-JK": (1, "Special capital district, first-tier (UU 23/2014 Art. 2(1))."),
	"ID-YO": (1, "Special region, first-tier (UU 23/2014 Art. 2(1))."),
	# Dominican Republic: National District is a first-tier unit (Constitution Art. 12-13).
	"DO-01": (1, "National District, first-tier (Constitution 2024 Art. 12-13). ISO parent DO-40 not used."),
}
TYPE_CORRECTIONS = {"ES-RI": "Autonomous community"}  # ISO type; bundled said Province

_IT_AR = {
	"IT-BO": "بولونيا",
	"IT-RM": "روما",
	"IT-CA": "كالياري",
	"IT-ME": "ميسينا",
	"IT-MI": "ميلانو",
	"IT-NA": "نابولي",
	"IT-CT": "كاتانيا",
	"IT-PA": "بالرمو",
	"IT-TO": "تورينو",
	"IT-FI": "فلورنسا",
	"IT-GE": "جنوة",
	"IT-VE": "البندقية",
	"IT-BA": "باري",
	"IT-RC": "ريجو دي كالابريا",
}
_ADD = "Arabic is a transliteration pending translator review."
# Explicit parent overrides where an official source supersedes the ISO parent.
# Each row: (parent_pcode, note). ISO 3166-2 is corroboration only.
PARENT_OVERRIDES = {
	# Philippines: three provinces whose region the ISO-derived reference had wrong. Verified record by
	# record against PSA PSGC 3Q 2026 (as of 30 Sep 2026), National and Provincial Summary; see
	# docs/hierarchy/evidence/psa-compare-3q2026.json. Previously: PH-LAN under PH-12, PH-SAR and PH-SCO under PH-11.
	"PH-LAN": (
		"PH-10",
		"PSA PSGC 1003500000 Lanao del Norte under Region X (1000000000). Previously PH-12 (Region XII).",
	),
	"PH-SAR": (
		"PH-12",
		"PSA PSGC 1208000000 Sarangani under Region XII (1200000000). Previously PH-11 (Region XI).",
	),
	"PH-SCO": (
		"PH-12",
		"PSA PSGC 1206300000 South Cotabato under Region XII (1200000000). Previously PH-11 (Region XI).",
	),
	# Iraq: Kurdistan Region governorates, level 2 under IQ-KR (approved model). Membership: PUKmedia 5 May 2025
	# (Halabja "the fourth in the Kurdistan Region"); Wikipedia; Constitution 2005 Art. 117. Official KRG list not retrieved.
	"IQ-AR": (
		"IQ-KR",
		"Governorate of the Kurdistan Region (Constitution 2005 Art. 117). ISO parent IQ-KR retained; KRG official list not retrieved.",
	),
	"IQ-DA": (
		"IQ-KR",
		"Governorate of the Kurdistan Region (Constitution 2005 Art. 117). ISO parent IQ-KR retained; KRG official list not retrieved.",
	),
	"IQ-SU": (
		"IQ-KR",
		"Governorate of the Kurdistan Region (Constitution 2005 Art. 117). ISO parent IQ-KR retained; KRG official list not retrieved.",
	),
	"IQ-HLB": (
		"IQ-KR",
		"Halabja Governorate, created by Law No. 7 of 2025 (Iraqi Gazette 4824, 5 May 2025); Presidential Decree 21 of 2025 (Gazette 4825); fourth governorate of the Kurdistan Region. Not in ISO 3166-2: internal identifier, replace if an official code is assigned.",
	),
	"PH-NEC": (
		"PH-NIR",
		"Province of the Negros Island Region (RA 12000 Sec. 3(a); PSA PSGC 1804500000, region 18). ISO parent PH-06 superseded.",
	),
	"PH-NER": (
		"PH-NIR",
		"Province of the Negros Island Region (RA 12000 Sec. 3(b); PSA PSGC 1804600000, region 18). ISO parent PH-07 superseded.",
	),
	"PH-SIG": (
		"PH-NIR",
		"Province of the Negros Island Region (RA 12000 Sec. 3(c); PSA PSGC 1806100000, region 18). ISO parent PH-07 superseded.",
	),
	"PH-BAS": (
		"PH-14",
		"BARMM province (PSA, BARMM PSGC 1900000000, province 1900700000). ISO parent PH-09 superseded.",
	),
	"PH-SLU": (
		"PH-09",
		"Transferred to Region IX by EO 91 (30 Jul 2025) after the 2024 Supreme Court ruling; PSA PSGC 0906600000. Former BARMM parent PH-14 superseded.",
	),
}

ADDITIONS = [
	{
		"code": "IQ-HLB",
		"country": "IQ",
		"label_en": "Halabja",
		"label_ar": "حلبجة",
		"sort": 185,
		"type": "Governorate",
		"aliases": ["Halabja Governorate"],
		"_note": "Law No. 7 of 2025 (Iraqi Gazette 4824). Not in ISO 3166-2; internal namespaced identifier pending an official code. Arabic is a transliteration pending translator review.",
	},
	{
		"code": "PH-NIR",
		"country": "PH",
		"label_en": "Negros Island Region",
		"label_ar": "جزيرة نيغروس",
		"sort": 75,
		"type": "Region",
		"aliases": [],
		"_note": "RA 12000 (11 Jun 2024), PSA PSGC 1800000000, region code 18. Arabic is a transliteration pending translator review.",
	},
	{
		# Descriptive correction of the existing record; the code PH-14 is kept (ISO 3166-2 still lists it).
		"code": "PH-14",
		"label_en": "Bangsamoro Autonomous Region in Muslim Mindanao (BARMM)",
		"label_ar": "منطقة بانغسامورو ذات الحكم الذاتي في مينداناو الإسلامية",
		"_note": "Code PH-14 kept (ISO 3166-2 entry); PSA BARMM PSGC 1900000000 (region code 19). Old label ARMM retired by RA 11054. Arabic is a translation pending translator review.",
	},
	{
		"code": "ES-NC",
		"country": "ES",
		"label_en": "Navarra",
		"label_ar": "نافارا",
		"sort": 410,
		"type": "Autonomous community",
		"aliases": [],
		"_note": "ISO 3166-2 name 'Navarra, Comunidad Foral de'. Arabic is a transliteration pending translator review.",
	},
	# Spain: four provinces missing; ISO 3166-2 type Province; parent = ISO community.
	{
		"code": "ES-LO",
		"country": "ES",
		"label_en": "La Rioja",
		"label_ar": "لا ريوخا",
		"sort": 695,
		"type": "Province",
		"aliases": [],
		"_note": "Province coextensive with ES-RI (Art. 141 CE). " + _ADD,
	},
	{
		"code": "ES-MU",
		"country": "ES",
		"label_en": "Murcia",
		"label_ar": "مورسيا",
		"sort": 696,
		"type": "Province",
		"aliases": [],
		"_note": "Province coextensive with ES-MC (Art. 141 CE). " + _ADD,
	},
	{
		"code": "ES-O",
		"country": "ES",
		"label_en": "Asturias",
		"label_ar": "أستورياس",
		"sort": 697,
		"type": "Province",
		"aliases": [],
		"_note": "Province coextensive with ES-AS (Art. 141 CE). " + _ADD,
	},
	{
		"code": "ES-S",
		"country": "ES",
		"label_en": "Cantabria",
		"label_ar": "قنطابريا",
		"sort": 698,
		"type": "Province",
		"aliases": [],
		"_note": "Province coextensive with ES-CB (Art. 141 CE). " + _ADD,
	},
	# Morocco: 13 prefectures (decree 2-15-40 / 2-21-509; ISO type Prefecture).
	{
		"code": "MA-AGD",
		"country": "MA",
		"label_en": "Agadir-Ida-Ou-Tanane",
		"label_ar": "أكادير إداوتنان",
		"sort": 741,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-CAS",
		"country": "MA",
		"label_en": "Casablanca",
		"label_ar": "الدار البيضاء",
		"sort": 742,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-FES",
		"country": "MA",
		"label_en": "Fès",
		"label_ar": "فاس",
		"sort": 743,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-INE",
		"country": "MA",
		"label_en": "Inezgane-Ait Melloul",
		"label_ar": "إنزكان آيت ملول",
		"sort": 744,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-MAR",
		"country": "MA",
		"label_en": "Marrakech",
		"label_ar": "مراكش",
		"sort": 745,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-MDF",
		"country": "MA",
		"label_en": "M’diq-Fnideq",
		"label_ar": "المضيق الفنيدق",
		"sort": 746,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-MEK",
		"country": "MA",
		"label_en": "Meknès",
		"label_ar": "مكناس",
		"sort": 747,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-MOH",
		"country": "MA",
		"label_en": "Mohammadia",
		"label_ar": "المحمدية",
		"sort": 748,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-OUJ",
		"country": "MA",
		"label_en": "Oujda-Angad",
		"label_ar": "وجدة أنكاد",
		"sort": 749,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-RAB",
		"country": "MA",
		"label_en": "Rabat",
		"label_ar": "الرباط",
		"sort": 750,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-SAL",
		"country": "MA",
		"label_en": "Salé",
		"label_ar": "سلا",
		"sort": 751,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-SKH",
		"country": "MA",
		"label_en": "Skhirate-Témara",
		"label_ar": "الصخيرات تمارة",
		"sort": 752,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	{
		"code": "MA-TNG",
		"country": "MA",
		"label_en": "Tanger-Assilah",
		"label_ar": "طنجة أصيلة",
		"sort": 753,
		"type": "Prefecture",
		"aliases": [],
		"_note": _ADD,
	},
	# Italy: 14 metropolitan cities (Constitution Art. 114; Law 56/2014; ISO type Metropolitan city).
	*[
		{
			"code": c,
			"country": "IT",
			"label_en": n,
			"label_ar": _IT_AR[c],
			"sort": 1000 + i,
			"type": "Metropolitan city",
			"aliases": [],
			"_note": "Metropolitan city (Constitution Art. 114; Law 56/2014). " + _ADD,
		}
		for i, (c, n) in enumerate(
			[
				("IT-BO", "Bologna"),
				("IT-RM", "Roma"),
				("IT-CA", "Cagliari"),
				("IT-ME", "Messina"),
				("IT-MI", "Milano"),
				("IT-NA", "Napoli"),
				("IT-CT", "Catania"),
				("IT-PA", "Palermo"),
				("IT-TO", "Torino"),
				("IT-FI", "Firenze"),
				("IT-GE", "Genova"),
				("IT-VE", "Venezia"),
				("IT-BA", "Bari"),
				("IT-RC", "Reggio Calabria"),
			],
			start=1,
		)
	],
	# Indonesia: two provinces missing from the data (ISO 3166-2 types Capital district and Special region).
	{
		"code": "ID-JK",
		"country": "ID",
		"label_en": "Jakarta Raya",
		"label_ar": "جاكرتا",
		"sort": 431,
		"type": "Capital district",
		"aliases": [],
		"_note": "Special capital district (UU 23/2014). " + _ADD,
	},
	{
		"code": "ID-YO",
		"country": "ID",
		"label_en": "Yogyakarta",
		"label_ar": "يوغياكرتا",
		"sort": 432,
		"type": "Special region",
		"aliases": [],
		"_note": "Special region (UU 23/2014). " + _ADD,
	},
	# Dominican Republic: National District, first-tier (Constitution Art. 12-13).
	{
		"code": "DO-01",
		"country": "DO",
		"label_en": "Distrito Nacional (Santo Domingo)",
		"label_ar": "ديستريتو ناسيونال",
		"sort": 401,
		"type": "District",
		"aliases": [],
		"_note": "National District (Constitution 2024 Art. 12-13). " + _ADD,
	},
]


# ---------------------------------------------------------------------------
# Burkina Faso: Décret N°2025-1012/PF/PRIM/MATM/MEF (7 Aug 2025), Annexe II (répertoire), with the
# renamings of Décret N°2025-1003/PF/PRIM/MATM/MEF (7 Aug 2025). 17 regions, 47 provinces.
# Existing ISO-coded units keep their code (stable identifier). New units use the decree sigles
# (Annexe I). Arabic labels are transliterations pending translator review.
BF_DECREE = "Décret 2025-1012 Annexe II"
BF_REGIONS = [
	# (code, label_en, label_ar, sigle, renamed_from or None)
	("BF-01", "Bankui", "بانكوي", "RBNK", "Bend of the Black Volta"),
	("BF-13", "Djôrô", "جورو", "RDJR", "Southwest"),
	("BF-08", "Goulmou", "غولمو", "RGLM", "East"),
	("BF-09", "Guiriko", "غيريكو", "RGRK", "Upper Basins"),
	("BF-03", "Kadiogo", "كاديوغو", "RKDG", "Centre"),
	("BF-05", "Koulsé", "كولسيه", "RKLS", "North Central"),
	("BF-12", "Liptako", "ليبتاكو", "RLTK", "Sahel"),
	("BF-04", "Nakambé", "ناكامبي", "RNKB", "East Central"),
	("BF-06", "Nando", "ناندو", "RNDO", "West Central"),
	("BF-07", "Nazinon", "نازينون", "RNZN", "South Central"),
	("BF-11", "Oubri", "أوبري", "ROBR", "Central Plateau"),
	("BF-02", "Tannounyan", "تانونيان", "RTNY", "Waterfalls"),
	("BF-10", "Yaadga", "ياادغا", "RYDG", "North"),
	("BF-RSRB", "Sirba", "سيربا", "RSRB", None),
	("BF-RSUM", "Soum", "سوم", "RSUM", None),
	("BF-RSRU", "Sourou", "سورو", "RSRU", None),
	("BF-RTPA", "Tapoa", "تابوا", "RTPA", None),
]
# (code, label_en, label_ar, parent_region_code, renamed_from or None, sigle or None)
BF_PROVINCES = [
	("BF-MOU", "Mouhoun", None, "BF-01", None, None),
	("BF-BAL", "Balé", None, "BF-01", None, None),
	("BF-BAN", "Banwa", None, "BF-01", None, None),
	("BF-BGR", "Bougouriba", None, "BF-13", None, None),
	("BF-IOB", "Ioba", None, "BF-13", None, None),
	("BF-NOU", "Noumbiel", None, "BF-13", None, None),
	("BF-PON", "Poni", None, "BF-13", None, None),
	("BF-GOU", "Gourma", None, "BF-08", None, None),
	("BF-KMP", "Kompienga", None, "BF-08", None, None),
	("BF-HOU", "Houet", None, "BF-09", None, None),
	("BF-KEN", "Kénédougou", None, "BF-09", None, None),
	("BF-TUI", "Tuy", None, "BF-09", None, None),
	("BF-KAD", "Kadiogo", None, "BF-03", None, None),
	("BF-BAM", "Bam", None, "BF-05", None, None),
	("BF-NAM", "Namentenga", None, "BF-05", None, None),
	("BF-SMT", "Sandbondtenga", "ساندبوندتينغا", "BF-05", "Sanmatenga", "PSBT"),
	("BF-OUD", "Oudalan", None, "BF-12", None, None),
	("BF-SEN", "Séno", None, "BF-12", None, None),
	("BF-YAG", "Yagha", None, "BF-12", None, None),
	("BF-BLG", "Boulgou", None, "BF-04", None, None),
	("BF-KOP", "Koulpelogo", None, "BF-04", None, None),
	("BF-KOT", "Kourittenga", "كوريتينغا", "BF-04", None, None),
	("BF-BLK", "Boulkiemdé", None, "BF-06", None, None),
	("BF-SNG", "Sanguié", None, "BF-06", None, None),
	("BF-SIS", "Sissili", None, "BF-06", None, None),
	("BF-ZIR", "Ziro", None, "BF-06", None, None),
	("BF-BAZ", "Bazèga", None, "BF-07", None, None),
	("BF-NAO", "Nahouri", None, "BF-07", None, None),
	("BF-ZOU", "Zoundwéogo", None, "BF-07", None, None),
	("BF-OUB", "Bassitenga", "باسيتينغا", "BF-11", "Oubritenga", "PBTG"),
	("BF-GAN", "Ganzourgou", None, "BF-11", None, None),
	("BF-KOW", "Kourwéogo", None, "BF-11", None, None),
	("BF-GNA", "Gnagna", "غناغنا", "BF-RSRB", None, None),
	("BF-KMD", "Komondjari", "كومونجاري", "BF-RSRB", None, None),
	("BF-SOM", "Djelgodji", "جيلغودجي", "BF-RSUM", "Soum", "PDGD"),
	("BF-PKPL", "Karo Peli", "كارو بيلي", "BF-RSUM", None, "PKPL"),
	("BF-KOS", "Koosin", "كوسين", "BF-RSRU", "Kossi", "PKSN"),
	("BF-NAY", "Nayala", None, "BF-RSRU", None, None),
	("BF-SOR", "Sourou", None, "BF-RSRU", None, None),
	("BF-COM", "Comoé", None, "BF-02", None, None),
	("BF-LER", "Léraba", None, "BF-02", None, None),
	("BF-PDMG", "Dyamongou", "جيامونغو", "BF-RTPA", None, "PDMG"),
	("BF-TAP", "Gobnangou", "غوبنانغو", "BF-RTPA", "Tapoa", "PGNG"),
	("BF-LOR", "Lorum", None, "BF-10", None, None),
	("BF-PAS", "Passoré", None, "BF-10", None, None),
	("BF-YAT", "Yatenga", None, "BF-10", None, None),
	("BF-ZON", "Zondoma", None, "BF-10", None, None),
]
MOVED_BF = {"BF-GNA", "BF-KMD", "BF-SOM", "BF-KOS", "BF-NAY", "BF-SOR", "BF-TAP"}
assert len(BF_REGIONS) == 17 and len(BF_PROVINCES) == 47
assert len({c for c, *_ in BF_PROVINCES}) == 47

ADDITIONS.extend(
	[
		{
			"code": code,
			"country": "BF",
			"label_en": label,
			"label_ar": label_ar,
			"sort": 200 + i,
			"type": "Region",
			"aliases": [],
			"_note": f"{BF_DECREE}; sigle {sigle}"
			+ (
				f"; renamed from '{old}' (Décret 2025-1003)"
				if old
				else "; created by Décret 2025-1012 Art. 3"
			)
			+ ". Arabic is a transliteration pending translator review.",
		}
		for i, (code, label, label_ar, sigle, old) in enumerate(BF_REGIONS)
		if old is not None or code in ("BF-RSRB", "BF-RSUM", "BF-RSRU", "BF-RTPA")
	]
)
ADDITIONS.extend(
	[
		{
			"code": code,
			"country": "BF",
			"label_en": label,
			"label_ar": label_ar or "",
			"sort": 300 + i,
			"type": "Province",
			"aliases": [],
			"_note": f"{BF_DECREE}; parent {parent}"
			+ (f"; sigle {sigle}" if sigle else "")
			+ (f"; renamed from '{old}' (Décret 2025-1003)" if old else "")
			+ (
				". Created by Décret 2025-1012 Art. 2."
				if sigle and sigle.startswith("P") and old is None and code in ("BF-PKPL", "BF-PDMG")
				else ""
			)
			+ (". Arabic is a transliteration pending translator review." if label_ar else ""),
		}
		for i, (code, label, label_ar, parent, old, sigle) in enumerate(BF_PROVINCES)
		if old is not None or code in ("BF-PKPL", "BF-PDMG", "BF-KOT")
	]
)
# Province-to-region parents, all 47 (Annexe II). Explicit, so each record carries its source.
PARENT_OVERRIDES.update(
	{
		code: (
			parent,
			f"{BF_DECREE} (region {parent}). Decree 2025-1012 Art. 2-3, 6-7."
			+ (" Moved from a previous region." if code in MOVED_BF else ""),
		)
		for code, _label, _ar, parent, _old, _sigle in BF_PROVINCES
	}
)
LEVEL_OVERRIDES.update(
	{
		code: (1, f"{BF_DECREE}: region (17 regions in total).")
		for code, _label, _ar, _sigle, _old in BF_REGIONS
	}
)


# Codes introduced earlier in this change and replaced before any release (descriptive codes
# later changed to the decree sigles). Removed so that no unlevelled duplicate remains.
RETIRED_CODES = {"BF-SIRBA", "BF-SOUM", "BF-SOUROU", "BF-TAPOA"}


# Names a unit carried before a decree renamed it. Kept as aliases so that any record or pack
# feature that still uses the old name resolves to the same code (no code names two places).
PRIOR_NAMES = {
	# Décret 2025-1003 province renamings (old names from the previous reference data)
	"BF-SMT": ["Sanmatenga"],
	"BF-OUB": ["Oubritenga"],
	"BF-SOM": ["Soum"],
	"BF-KOS": ["Kossi"],
	"BF-TAP": ["Tapoa"],
	# Region renamings (previous ISO-era region names)
	"BF-01": ["Boucle du Mouhoun", "Bend of the Black Volta"],
	"BF-02": ["Cascades", "Waterfalls"],
	"BF-03": ["Centre"],
	"BF-04": ["Centre-Est", "East Central"],
	"BF-05": ["Centre-Nord", "North Central"],
	"BF-06": ["Centre-Ouest", "West Central"],
	"BF-07": ["Centre-Sud", "South Central"],
	"BF-08": ["Est", "East"],
	"BF-09": ["Hauts-Bassins", "Upper Basins"],
	"BF-10": ["Nord", "North"],
	"BF-11": ["Plateau-Central", "Central Plateau"],
	"BF-12": ["Sahel"],
	"BF-13": ["Sud-Ouest", "Southwest"],
}


def derive(governorates, iso):
	governorates = [g for g in governorates if g["code"] not in RETIRED_CODES]
	bundled = {g["code"]: g for g in governorates}
	for add in ADDITIONS:
		if add["code"] not in bundled:
			governorates.append(dict(add))
			bundled[add["code"]] = governorates[-1]
		else:
			# ADDITIONS are authoritative for their own descriptive fields.
			for field in ("label_en", "label_ar", "type", "sort", "_note"):
				if field in add:
					bundled[add["code"]][field] = add[field]
	levels = {}
	for g in governorates:
		code = g["code"]
		g.pop("admin_level", None)
		g.pop("parent_pcode", None)
		g.pop("level_note", None)
		if code in TYPE_CORRECTIONS:
			g["type"] = TYPE_CORRECTIONS[code]
		iso_entry = iso.get(code, {})
		if code in LEVEL_OVERRIDES:
			g["admin_level"], g["level_note"] = LEVEL_OVERRIDES[code]
		elif code in EXCEPTIONS:
			g["admin_level"] = None
			g["level_note"] = EXCEPTIONS[code]
		elif code in NOT_A_SUBDIVISION:
			g["admin_level"] = None
			g["type"] = NOT_A_SUBDIVISION_TYPE
			g["level_note"] = NOT_A_SUBDIVISION[code]
		elif code in GEOGRAPHICAL_GROUPINGS:
			g["admin_level"] = None
			g["type"] = "Geographical unit"
			g["level_note"] = GROUPING_NOTE
		elif code in PARENT_OVERRIDES:
			g["admin_level"] = 2
			g["parent_pcode"], g["level_note"] = PARENT_OVERRIDES[code]
		elif "parent" not in iso_entry:
			g["admin_level"] = 1 if iso_entry else None
			if not iso_entry:
				g["level_note"] = "Not present in ISO 3166-2."
		else:
			g["admin_level"] = 2
			g["parent_pcode"] = iso_entry["parent"]
		levels[code] = g.get("admin_level")
	# Level-2 parents must be bundled level-1 records; otherwise unresolved.
	for g in governorates:
		if g.get("admin_level") == 2 and levels.get(g["parent_pcode"]) != 1:
			g["admin_level"] = None
			g.pop("parent_pcode", None)
			g["level_note"] = "ISO parent is not a bundled level-1 record. Unresolved."
	return governorates


def main() -> int:
	ap = argparse.ArgumentParser()
	ap.add_argument("--iso-dir", required=True)
	mode = ap.add_mutually_exclusive_group()
	mode.add_argument("--check", action="store_true")
	mode.add_argument("--write", action="store_true")
	args = ap.parse_args()

	iso = {
		r["code"]: r
		for r in json.loads((pathlib.Path(args.iso_dir) / "iso3166-2.json").read_text())["3166-2"]
	}
	original_text = GOV.read_text(encoding="utf-8")
	updated = derive(json.loads(original_text), iso)
	for row in updated:
		prior = PRIOR_NAMES.get(row["code"], [])
		if prior:
			row["aliases"] = sorted(set(row.get("aliases", [])) | set(prior))
	new_text = json.dumps(updated, indent=2, ensure_ascii=False)
	summary = {
		"level_1": sum(1 for g in updated if g.get("admin_level") == 1),
		"level_2": sum(1 for g in updated if g.get("admin_level") == 2),
		"unresolved": sorted(g["code"] for g in updated if g.get("admin_level") is None),
		"rows": len(updated),
		"changed_vs_file": new_text != original_text,
	}
	print(json.dumps(summary, indent=2, ensure_ascii=False))
	if args.write:
		GOV.write_text(new_text, encoding="utf-8")
	return 0


if __name__ == "__main__":
	raise SystemExit(main())
