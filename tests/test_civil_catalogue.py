# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Storing 421 822 external records must not duplicate, invent or mislabel one.

The catalogue is the largest thing the app holds and the easiest to get wrong:
a second Tokyo, a Thai village stored as an "Arabic" label, a Shiyakha forced
into a Municipality it is not. These tests pin the four decisions that keep it
honest — identity first, codes are SIRAJ's, levels are mapped by name, fields
keep their meaning — against a fake site built from the real DocType JSON.
"""

from __future__ import annotations

import json
import re
import sys
import types
from collections import Counter
from pathlib import Path

import pytest
from _database import wire

from siraj_research import civil_catalogue as cc
from siraj_research import countries as countries_module


class _PermissionError(Exception):
    """Stands in for frappe.PermissionError (the pure test env has no frappe)."""


class _ValidationError(Exception):
    """Stands in for frappe.ValidationError."""


_STUBBED_FRAPPE = "frappe" not in sys.modules
if _STUBBED_FRAPPE:  # the endpoint module imports frappe at module level
    _stub = types.ModuleType("frappe")
    _stub.PermissionError = _PermissionError
    _stub.ValidationError = _ValidationError
    _stub.whitelist = lambda *a, **k: (lambda fn: fn)
    sys.modules["frappe"] = _stub

from siraj_research.api import civil_catalogue as api

if _STUBBED_FRAPPE:
    # Leave the interpreter as we found it: other pure tests check that a bare
    # `import frappe` fails, and a leftover stub would make them pass wrongly.
    del sys.modules["frappe"]

ROOT = Path(__file__).resolve().parents[1]
DOCTYPE_DIR = ROOT / "siraj_research" / "siraj_research" / "doctype"


# ---------------------------------------------------------------------------
# A fake site whose field lists are the real ones
# ---------------------------------------------------------------------------


def _fields(doctype: str) -> dict[str, types.SimpleNamespace]:
    path = DOCTYPE_DIR / f"{doctype.lower().replace(' ', '_')}" / \
        f"{doctype.lower().replace(' ', '_')}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {f["fieldname"]: types.SimpleNamespace(fieldtype=f["fieldtype"], length=f.get("length"))
            for f in data["fields"]}


STANDARD = ["name", "owner", "creation", "modified", "modified_by",
            "docstatus", "idx"]


class _Meta:
    """The real field list, plus the standard columns a real meta also lists."""

    def __init__(self, doctype: str):
        self.doctype = doctype
        self.fields = _fields(doctype)

    def get_valid_columns(self):
        return STANDARD + list(self.fields)

    def get_field(self, fieldname):
        return self.fields.get(fieldname)


class _Db:
    def __init__(self, countries: dict[str, str] | None = None):
        self.tables: dict[str, dict[str, dict]] = {}
        self.countries = countries if countries is not None else {"PS": "Palestine"}
        self.commits = 0
        self.insert_batches = 0

    # -- reads ------------------------------------------------------------
    def get_value(self, doctype, filters, fieldname=None, as_dict=False, **kwargs):
        if doctype == "Country" and isinstance(filters, dict) and "code" in filters:
            # Frappe stores the codes in lower case and PostgreSQL compares exactly.
            return {code.lower(): name for code, name in self.countries.items()}.get(filters["code"])
        if isinstance(filters, str) and filters in self.tables.get(doctype, {}):
            return self.tables[doctype][filters].get(fieldname)
        return None

    def _check_columns(self, doctype, columns):
        """MySQL answers an unknown column with error 1054, not silence."""
        valid = set(_Meta(doctype).get_valid_columns())
        unknown = [column for column in columns if column not in valid]
        if unknown:
            raise RuntimeError(f"1054 Unknown column {unknown[0]!r} in 'SELECT'")

    def get_all(self, doctype, filters=None, fields=None, limit_page_length=0, pluck=None, **kwargs):
        self._check_columns(doctype, fields or [])
        rows = list(self.tables.get(doctype, {}).values())
        if isinstance(filters, dict) and filters.get("country"):
            rows = [r for r in rows if r.get("country") == filters["country"]]
        if isinstance(filters, dict) and filters.get("name"):
            rows = [r for r in rows if r["name"] in filters["name"][1]]
        if pluck:
            return [r[pluck] for r in rows]
        return [{field: r.get(field) for field in (fields or [])} for r in rows]

    def count(self, doctype, filters=None):
        return len(self.get_all(doctype, filters=filters))

    def sql(self, query, as_list=False):
        """Rows per country, the only SQL of the module."""
        doctype = re.fullmatch(r"select country, count\(\*\) from `tab(.+?)` .* group by country", query)[1]
        return Counter(row["country"] for row in self.tables.get(doctype, {}).values() if row.get("country")).items()

    # -- writes -----------------------------------------------------------
    def bulk_insert(self, doctype, columns, values):
        self._check_columns(doctype, columns)
        self.insert_batches += 1
        table = self.tables.setdefault(doctype, {})
        for value in values:
            row = dict(zip(columns, value, strict=False))
            assert row["name"] not in table, "a duplicate key"
            table[row["name"]] = row

    def set_value(self, doctype, name, values, update_modified=True):
        self._check_columns(doctype, list(values))
        self.tables.setdefault(doctype, {}).setdefault(name, {}).update(values)

    def commit(self):
        self.commits += 1


def _install(monkeypatch, countries=None, user="Administrator", can_write=True):
    db = _Db(countries)
    frappe = types.ModuleType("frappe")
    frappe.PermissionError = _PermissionError
    frappe.ValidationError = _ValidationError
    frappe.session = types.SimpleNamespace(user=user)
    frappe.local = types.SimpleNamespace(site="bench.local")
    frappe.has_permission = lambda doctype, ptype="read", *a, **k: (
        ptype != "write" or can_write) and user != "Guest"

    def _throw(message, exception=_ValidationError):
        raise exception(message)

    frappe.throw = _throw
    frappe.db = db
    frappe.get_meta = lambda doctype: _Meta(doctype)
    frappe.get_all = db.get_all
    frappe.utils = types.SimpleNamespace(now=lambda: "2026-12-07 00:00:00")
    frappe.session = types.SimpleNamespace(user="Administrator")
    frappe.get_doc = lambda payload: types.SimpleNamespace(
        name=payload.get("name"), insert=lambda **k: None)

    def _delete_doc(doctype, name, **kwargs):
        return db.tables.get(doctype, {}).pop(name, None)

    frappe.delete_doc = _delete_doc
    monkeypatch.setitem(sys.modules, "frappe", frappe)
    monkeypatch.setattr(cc, "frappe", frappe, raising=False)
    monkeypatch.setattr(countries_module, "frappe", frappe)
    monkeypatch.setattr(api, "frappe", frappe, raising=False)
    wire(monkeypatch, frappe)
    return db


def _seed(db, doctype, **row):
    extra = row.pop("extra", {})
    db.tables.setdefault(doctype, {})[row["name"]] = {
        "name": row["name"], "code": row.get("code", row["name"]),
        "pcode": row.get("pcode", row["name"]), "parent_pcode": row.get("parent_pcode"),
        "label_en": row.get("label_en"), "label_ar": row.get("label_ar"),
        "source_feature_id": row.get("source_feature_id"),
        "latitude": row.get("latitude"), "longitude": row.get("longitude"),
        "country": row.get("country", "Palestine"),
        **extra,
    }


# ---------------------------------------------------------------------------
# The bundle
# ---------------------------------------------------------------------------


def test_the_bundle_is_what_it_claims():
    report = cc.verify(deep=True)
    assert report["ok"], report["problems"]
    assert report["countries"] >= 190
    assert report["records"] > 400_000
    data = cc.manifest()
    assert data["licence"] == "CC BY 4.0"
    assert "openadmindata.org" in data["attribution"]
    assert data["totals"]["by_level"]["1"] >= 3_000


def test_a_country_carries_its_own_level_names():
    assert cc.vocabulary("JP") == {1: "Prefecture", 2: "Municipality"}
    assert cc.vocabulary("KE")[3] == "Ward"
    assert cc.records("ZZ") == []


# ---------------------------------------------------------------------------
# Mapping
# ---------------------------------------------------------------------------


def test_a_dutch_municipality_is_stored_as_a_municipality():
    """Its form has no District, so rows stored there could never be chosen."""
    mapping, unmapped = cc.level_map("NL", cc.vocabulary("NL"))
    assert {source: cc.LEVEL_DOCTYPE[level] for source, level in mapping.items()} == {1: "Governorate", 2: "Municipality"}
    assert unmapped == []


def test_a_configured_country_maps_by_declared_name():
    mapping, unmapped = cc.level_map("PS", cc.vocabulary("PS"))
    # Palestine's source has Region (1) and Governorate (2); SIRAJ keeps
    # Governorate at level 1, so the source's level 2 is the one that lands.
    assert mapping == {2: 1}
    assert unmapped == [1]

    mapping, unmapped = cc.level_map("EG", cc.vocabulary("EG"))
    assert mapping == {1: 1, 2: 2}
    assert unmapped == [3]  # Shiyakha is declared nowhere: reported, not forced


def test_an_unconfigured_country_maps_positionally():
    assert cc.level_map("JP", cc.vocabulary("JP")) == ({1: 1, 2: 2}, [])
    assert cc.level_map("KE", cc.vocabulary("KE")) == ({1: 1, 2: 2, 3: 3}, [])


# ---------------------------------------------------------------------------
# Identity
# ---------------------------------------------------------------------------


def test_an_existing_record_is_matched_not_duplicated(monkeypatch):
    """A hand-made Jenin row keeps its name; the other 15 governorates are new."""
    db = _install(monkeypatch)
    _seed(db, "Governorate", name="PS-JEN", label_en="Jenin", country="Palestine")
    report = cc.import_country("PS")
    assert report["matched"] == 1
    assert report["created"] == 15
    assert len(db.tables["Governorate"]) == 16
    assert "PS-JEN" in db.tables["Governorate"], "the matched row must not be renamed"
    assert db.tables["Governorate"]["PS-JEN"]["source_feature_id"] == "PS0101"


def test_a_longer_official_name_still_matches(monkeypatch):
    """"Tokyo Metropolis" (JP-13) must not gain a second "JP-TOKYO" row."""
    db = _install(monkeypatch, countries={"JP": "Japan"})
    _seed(db, "Governorate", name="JP-13", label_en="Tokyo Metropolis",
          label_ar="طوكيو", country="Japan")
    report = cc.import_country("JP", limit=47)
    assert report["matched"] >= 1
    assert report["matched_by"].get("prefix") or report["matched_by"].get("exact")
    names = set(db.tables["Governorate"])
    assert "JP-13" in names
    assert not any(name.startswith("JP-TOKYO") for name in names), names


def test_a_matched_record_learns_its_source_id_and_arabic_name(monkeypatch):
    db = _install(monkeypatch)
    _seed(db, "Governorate", name="PS-JEN", label_en="Jenin", country="Palestine")
    cc.import_country("PS")
    stored = db.tables["Governorate"]["PS-JEN"]
    assert stored["source_feature_id"]
    assert stored["label_ar"] == "جنين"


def test_re_running_changes_nothing(monkeypatch):
    db = _install(monkeypatch)
    first = cc.import_country("PS")
    second = cc.import_country("PS")
    assert first["created"] == 16
    assert second["created"] == 0
    assert second["matched"] == 16
    assert len(db.tables["Governorate"]) == 16


def test_a_doctype_without_source_feature_id_is_never_queried_for_it(monkeypatch):
    """The first full run died on MySQL 1054: District has no source_feature_id.

    The fake site now answers an unknown column the way MySQL does, so this test
    fails if the importer ever asks a DocType for a column it does not have.
    """
    db = _install(monkeypatch, countries={"EG": "Egypt"})
    _seed(db, "District", name="EG-CAI", label_en="Cairo", country="Egypt")
    report = cc.import_country("EG")  # maps to Governorate *and* District
    assert report["error"] is None if "error" in report else True
    assert report["created"] + report["matched"] == 392
    assert not report["failures"], report["failures"]
    assert db.tables["District"]["EG-CAI"]["label_en"] == "Cairo"


def test_the_reference_alias_stops_a_second_ramallah(monkeypatch):
    """governorates.json says PS-RBH is "Ramallah and al-Bireh", alias "Ramallah".

    The live bench created a duplicate because the importer never read its own
    reference aliases.
    """
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    for code, label in (("PS-RBH", "Ramallah and al-Bireh"), ("PS-JEN", "Jenin")):
        _seed(db, "Governorate", name=code, label_en=label, country="Palestine")
    report = cc.import_country("PS")
    assert report["created"] == 14  # the other 14 governorates, not a 15th Ramallah
    assert report["matched"] == 2
    assert "PS-RBH" in db.tables["Governorate"]
    assert not any("RAMALLAH" in name for name in db.tables["Governorate"])


def test_a_contained_name_matches_when_no_alias_exists(monkeypatch):
    """Without an alias, "Ramallah" still identifies "Ramallah and al-Bireh X"."""
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    _seed(db, "Governorate", name="PS-RBH-X",
          label_en="Ramallah and al-Bireh Governorate", country="Palestine")
    report = cc.import_country("PS")
    assert report["matched_by"].get("contained") == 1
    assert not any("RAMALLAH" in name for name in db.tables["Governorate"])


def test_the_derived_code_identifies_a_row_whose_name_changed(monkeypatch):
    """A row created by an earlier run keeps its identity through its P-code."""
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    _seed(db, "Governorate", name="PS-JENIN", label_en="Jenin Governorate (old)",
          country="Palestine")
    report = cc.import_country("PS")
    assert report["matched_by"].get("pcode") == 1
    assert "PS-JENIN" in db.tables["Governorate"]


def test_an_ambiguous_name_is_not_a_match(monkeypatch):
    """Two rows called "Khan Younis" mean nobody gets matched by name."""
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    _seed(db, "Governorate", name="PS-KYS", label_en="Khan Younis",
          country="Palestine")
    _seed(db, "Governorate", name="PS-KYS-2", label_en="Khan Younis",
          country="Palestine")
    report = cc.import_country("PS", dry_run=True)
    assert report["matched"] < 16
    assert any(o["name"] == "Khan Younis" for o in report["orphans"]) is False
    assert report["created"] >= 1


def test_an_artefact_holding_the_source_id_defers_to_the_reference_row(monkeypatch):
    """2.9.0 created "Ramallah" holding PS0130; the record is PS-RBH, not that row."""
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    for code, label in (("PS-RBH", "Ramallah and al-Bireh"), ("PS-JEN", "Jenin"),
                        ("PS-GZA", "Gaza")):
        _seed(db, "Governorate", name=code, label_en=label, country="Palestine")
    _seed(db, "Governorate", name="PS-RAMALLAH", label_en="Ramallah",
          country="Palestine", source_feature_id="PS0130",
          extra={"source_kind": "Imported"})
    report = cc.import_country("PS", dry_run=True)
    assert report["duplicates"] == [{"doctype": "Governorate", "remove": "PS-RAMALLAH",
                                     "keep": "PS-RBH", "reason": "alias_of",
                                     "source_id": "PS0130"}]
    assert report["matched_by"].get("twin") == 1


def test_merge_duplicates_is_a_rehearsal_until_apply(monkeypatch):
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    _seed(db, "Governorate", name="PS-RBH", label_en="Ramallah and al-Bireh")
    _seed(db, "Governorate", name="PS-RAMALLAH", label_en="Ramallah",
          extra={"source_kind": "Imported"})

    rehearsal = cc.merge_duplicates(["PS"])
    assert rehearsal["safe_to_merge"] == 1
    assert rehearsal["removed"] == []
    assert rehearsal["would_remove"][0]["name"] == "PS-RAMALLAH"
    assert "PS-RAMALLAH" in db.tables["Governorate"], "a rehearsal writes nothing"

    applied = cc.merge_duplicates(["PS"], apply=True)
    assert applied["removed"] == [{"doctype": "Governorate", "name": "PS-RAMALLAH",
                                   "kept": "PS-RBH"}]
    assert sorted(db.tables["Governorate"]) == ["PS-RBH"]


def test_a_duplicate_someone_drew_on_is_never_removed(monkeypatch):
    """A row with geometry is somebody's work, not an import artefact."""
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    _seed(db, "Governorate", name="PS-RBH", label_en="Ramallah and al-Bireh")
    _seed(db, "Governorate", name="PS-RAMALLAH", label_en="Ramallah",
          extra={"source_kind": "Imported", "boundary": '{"type": "Polygon"}'})
    table = cc.find_duplicates(["PS"])
    assert table["rows"][0]["has_geometry"] is True
    assert table["rows"][0]["safe"] is False
    assert cc.merge_duplicates(["PS"], apply=True)["removed"] == []
    assert "PS-RAMALLAH" in db.tables["Governorate"]


def test_only_rows_this_importer_created_are_ever_merged(monkeypatch):
    """Two reference rows that happen to share a prefix are both left alone."""
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    _seed(db, "Governorate", name="PS-RBH", label_en="Ramallah and al-Bireh")
    _seed(db, "Governorate", name="PS-RAM", label_en="Ramallah")
    assert cc.find_duplicates(["PS"])["rows"] == []
    assert cc.merge_duplicates(["PS"], apply=True)["removed"] == []


# ---------------------------------------------------------------------------
# Fields keep their meaning
# ---------------------------------------------------------------------------


def test_only_arabic_goes_into_the_arabic_label(monkeypatch):
    db = _install(monkeypatch, countries={"JP": "Japan"})
    cc.import_country("JP", limit=3)
    rows = list(db.tables["Governorate"].values())
    assert rows, "Japan's prefectures should be stored"
    for row in rows:
        assert not (row["label_ar"] or "").strip() or "東京" not in (row["label_ar"] or "")
    assert cc.arabic_label("جنين") == "جنين"
    assert cc.arabic_label("東京都") is None
    assert cc.arabic_label(None) is None


def test_every_bulk_column_exists_on_the_doctype(monkeypatch):
    """Community has no source_feature_id; writing it would fail the insert."""
    _install(monkeypatch)
    standard = {"name", "owner", "creation", "modified", "modified_by",
                "docstatus", "idx"}
    for _level, doctype in cc.LEVEL_DOCTYPE.items():
        columns = cc._columns(doctype, cc.BASE_COLUMNS)
        assert columns, doctype
        extra = set(columns) - set(_fields(doctype)) - standard
        assert not extra, (doctype, extra)
    assert "source_feature_id" not in cc._columns("Community", cc.BASE_COLUMNS)
    assert "source_feature_id" in cc._columns("Governorate", cc.BASE_COLUMNS)


# ---------------------------------------------------------------------------
# Behaviour of the unpleasant paths
# ---------------------------------------------------------------------------


def test_a_dry_run_writes_nothing(monkeypatch):
    db = _install(monkeypatch)
    report = cc.import_country("PS", dry_run=True)
    assert report["created"] == 16 and report["dry_run"] is True
    assert db.insert_batches == 0
    assert db.tables == {}


def test_a_missing_country_document_is_reported_not_invented(monkeypatch):
    db = _install(monkeypatch, countries={})
    report = cc.import_country("PS")
    assert report["error"] == "country_document_missing"
    assert db.insert_batches == 0
    assert db.tables == {}


def test_a_child_without_an_imported_parent_is_skipped_with_a_reason(monkeypatch):
    """Egypt's districts need their governorates; a gap must not corrupt the tree."""
    db = _install(monkeypatch, countries={"EG": "Egypt"})
    report = cc.import_country("EG", levels={2})
    assert report["created"] == 0
    assert report["skipped"] == 365
    assert db.insert_batches == 0
    assert report["conflicts"][0]["reason"] == "parent_not_imported"


def test_codes_are_deterministic_unique_and_bounded():
    assert cc.derive_code("PS-RBH", "Al-Bireh", "X1") == "PS-RBH-AL-BIREH"
    used = {"PS-RBH-AL-BIREH"}
    assert cc.derive_code("PS-RBH", "Al-Bireh", "X2", used) == "PS-RBH-AL-BIREH-2"
    long_name = "A" * 80
    code = cc.derive_code("PS", long_name, "X3")
    assert len(code) <= cc.MAX_CODE_LENGTH
    assert cc.derive_code("PS", long_name, "X3") == code
    # A name with no Latin characters still produces a stable code.
    assert cc.derive_code("PS", "جنين", "X4") == cc.derive_code("PS", "جنين", "X4")


@pytest.mark.parametrize("left,right,expected", [
    ("Jenin", "jenin", "exact"),
    ("Tokyo Metropolis", "Tokyo", "prefix"),
    ("New York City", "New York", "prefix"),
    ("Jenin", "Nablus", None),
    ("A B C", "A", None),
])
def test_name_matching_is_conservative(left, right, expected):
    assert cc.names_match(left, right) == expected


def test_a_repeated_district_name_stores_both_rows(monkeypatch):
    """Egypt repeats district names inside a governorate; 22 were being collapsed."""
    db = _install(monkeypatch, countries={"EG": "Egypt"})
    first = cc.import_country("EG")
    assert first["created"] == 392
    assert len(db.tables["District"]) == 365
    assert len(db.tables["Governorate"]) == 27

    second = cc.import_country("EG")
    assert second["created"] == 0, "a second run must not add rows"
    assert second["matched"] == 392
    assert len(db.tables["District"]) == 365


def test_status_reports_the_shortfall_not_just_the_counts(monkeypatch):
    _install(monkeypatch, countries={"PS": "Palestine"})
    cc.import_country("PS")
    table = cc.status(["PS"])
    row = table["countries"][0]
    assert row["published"] == 18, "everything the source publishes"
    assert row["placeable"] == 16, "the 2 Regions have no SIRAJ level"
    assert row["stored_total"] == 16
    assert row["missing"] == 0, "nothing that *could* be stored is missing"
    assert row["surplus"] == {} and row["advice"] is None
    assert table["totals"]["unplaceable"] == 2
    assert table["totals"]["missing"] == 0
    assert table["totals"]["complete_countries"] == 1


# ---------------------------------------------------------------------------
# The endpoints the desk uses
# ---------------------------------------------------------------------------


def test_coverage_says_what_is_missing_not_just_what_exists(monkeypatch):
    db = _install(monkeypatch, countries={"PS": "Palestine", "JP": "Japan"})
    cc.import_country("PS")
    report = api.coverage(country="PS")
    row = report["countries"][0]
    assert row["country"] == "PS"
    assert row["published"] == 18  # 2 regions (no SIRAJ level) + 16 governorates
    assert row["placeable"] == 16
    assert row["stored"] == 16
    assert row["missing"] == 0, "an unplaceable level is not a missing row"
    assert row["complete"] is True
    assert row["mapping"] == {"2": 1}
    assert report["licence"] == "CC BY 4.0"
    assert len(db.tables["Governorate"]) == 16


def test_coverage_of_an_empty_site_reports_everything_missing(monkeypatch):
    _install(monkeypatch, countries={"PS": "Palestine"})
    row = api.coverage(country="PS")["countries"][0]
    assert row["stored"] == 0
    assert row["missing"] == 16, "the 2 Regions are unplaceable, not missing"
    assert row["complete"] is False


def test_levels_explains_the_source_vocabulary(monkeypatch):
    _install(monkeypatch)
    table = api.levels()
    assert next(item["doctype"] for item in table["levels"]) == "Governorate"
    japan = next(row for row in table["countries"] if row["country"] == "JP")
    assert japan["vocabulary"]["1"] == "Prefecture"
    assert japan["mapping"] == {"1": 1, "2": 2}


def test_preview_writes_nothing(monkeypatch):
    db = _install(monkeypatch)
    report = api.preview(country="PS")
    assert report["dry_run"] is True and report["created"] == 16
    assert db.tables == {}
    assert db.commits == 0, "a preview is a read: no request-path commit"


def test_run_stores_a_small_country_without_request_commit(monkeypatch):
    db = _install(monkeypatch)
    report = api.run(country="ps")
    assert report["created"] == 16
    assert len(db.tables["Governorate"]) == 16
    assert db.commits == 0, "the request path leaves the commit to Frappe"
    assert api.run(country="PS")["created"] == 0  # idempotent


def test_run_refuses_a_country_too_large_for_a_request(monkeypatch):
    _install(monkeypatch, countries={"TH": "Thailand"})
    with pytest.raises(_ValidationError) as excinfo:
        api.run(country="TH")
    assert "civil-catalogue-import --country TH" in str(excinfo.value)


def test_guest_may_not_read_or_store(monkeypatch):
    _install(monkeypatch, user="Guest", can_write=False)
    with pytest.raises(_PermissionError):
        api.coverage()
    with pytest.raises(_PermissionError):
        api.levels()
    with pytest.raises(_PermissionError):
        api.preview(country="PS")
    with pytest.raises(_PermissionError):
        api.run(country="PS")


def test_a_reader_who_cannot_write_may_read_and_preview_but_not_store(monkeypatch):
    _install(monkeypatch, user="viewer@example.com", can_write=False)
    assert api.coverage(country="PS")["totals"]["countries"] == 1
    assert api.preview(country="PS")["created"] == 16  # a dry run is a read
    with pytest.raises(_PermissionError):
        api.run(country="PS")


def test_status_shows_a_surplus_instead_of_masking_it_as_complete(monkeypatch):
    """The bench case: EG stores 512 districts against 365 published.

    ``missing`` clamps at zero, so without a surplus field 147 stray rows looked
    exactly like a clean import.
    """
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    cc.import_country("PS")
    _seed(db, "Governorate", name="PS-STRAY-1", country="Palestine")
    _seed(db, "Governorate", name="PS-STRAY-2", country="Palestine")

    row = cc.status(["PS"])["countries"][0]
    assert row["stored"]["1"] == 18, "16 imported + 2 stray (level 2 -> Governorate)"
    assert row["missing"] == 0
    assert row["surplus"] == {"2": 2}
    assert row["surplus_total"] == 2
    assert "civil-catalogue-duplicates --country PS" in row["advice"]
    assert cc.status(["PS"])["countries"][0]["advice"]
    assert cc.status(["PS"])["totals"]["surplus"] == 2

    summary = cc.summarise(cc.status(["PS"]))
    assert summary["incomplete"] == []
    assert summary["surplus"] == [
        {"country": "PS", "by_level": {"2": 2}, "surplus": 2}
    ]


def test_the_summary_shows_totals_and_only_the_countries_that_owe_rows(monkeypatch):
    """A done country must not be printed; the shortfall ones come biggest first."""
    db = _install(monkeypatch, countries={"PS": "Palestine"})
    cc.import_country("PS")
    table = cc.status(["PS"])
    summary = cc.summarise(table)

    assert summary["totals"]["missing"] == 0
    assert summary["incomplete"] == [], "a complete site has nothing to list"
    assert summary["totals"]["placeable"] == 16
    assert summary["totals"]["unplaceable"] == 2

    db.tables["Governorate"].clear()
    left = cc.summarise(cc.status(["PS"]))
    assert left["incomplete"] == [
        {"country": "PS", "placeable": 16, "stored_placeable": 0, "missing": 16}
    ]


# ---------------------------------------------------------------------------
# The hierarchy an imported row belongs to
# ---------------------------------------------------------------------------


def test_an_imported_district_points_at_its_governorate(monkeypatch):
    """2.9.0 labelled each ancestor one level too high: districts lost their parent."""
    db = _install(monkeypatch, countries={"EG": "Egypt"})
    cc.import_country("EG")
    governorates = set(db.tables["Governorate"])
    districts = list(db.tables["District"].values())
    assert districts
    for district in districts:
        assert district["governorate"] in governorates, district["name"]
        assert district["governorate"] == district["parent_pcode"]


def test_a_village_carries_its_whole_chain(monkeypatch):
    """Dominican Republic maps four levels: Region → Province → Municipality → Section."""
    db = _install(monkeypatch, countries={"DO": "Dominican Republic"})
    report = cc.import_country("DO")
    assert report["created"] >= 500
    levels = {name: set(db.tables[name]) for name in
              ("Governorate", "District", "Municipality", "Village")}
    assert all(levels.values()), levels
    for name, row in db.tables["District"].items():
        assert row["governorate"] in levels["Governorate"], name
    for name, row in db.tables["Municipality"].items():
        assert row["district"] in levels["District"], name
        assert row["governorate"] in levels["Governorate"], name
        assert db.tables["District"][row["district"]]["governorate"] == row["governorate"]
    for name, row in db.tables["Village"].items():
        assert row["municipality"] in levels["Municipality"], name
        assert row["district"] in levels["District"], name
        assert row["governorate"] in levels["Governorate"], name


def test_repair_links_rehearses_before_it_writes(monkeypatch):
    """A site imported by 2.9.0 keeps its rows; only the missing Links return."""
    db = _install(monkeypatch, countries={"DO": "Dominican Republic"})
    cc.import_country("DO")
    damaged = list(db.tables["District"].values())[:5]
    for row in damaged:
        row["governorate"] = None

    rehearsal = cc.repair_links(["DO"])
    assert rehearsal["apply"] is False
    assert rehearsal["would_fix"] >= 5
    assert rehearsal["fixed"] == 0
    assert db.tables["District"][damaged[0]["name"]]["governorate"] is None, \
        "a rehearsal writes nothing"

    applied = cc.repair_links(["DO"], apply=True)
    assert applied["fixed"] >= 5
    for row in damaged:
        assert db.tables["District"][row["name"]]["governorate"] == row["parent_pcode"]


def test_repair_links_never_touches_a_hand_made_row(monkeypatch):
    """Somebody's placement is a decision, not a gap to fill in."""
    db = _install(monkeypatch, countries={"DO": "Dominican Republic"})
    cc.import_country("DO")
    _seed(db, "District", name="DO-BY-HAND", label_en="Hand made", country="Dominican Republic",
          pcode="DO-BY-HAND", parent_pcode="DO-REGION-CIBAO-NORTE")
    row = db.tables["District"]["DO-BY-HAND"]
    assert not row.get("governorate")

    report = cc.repair_links(["DO"], apply=True)
    assert report["skipped_manual"] >= 1
    assert not db.tables["District"]["DO-BY-HAND"].get("governorate")


# ---------------------------------------------------------------------------
# When the site holds more rows than the pack publishes
# ---------------------------------------------------------------------------


def test_a_surplus_is_reported_even_when_nothing_is_safely_mergeable(monkeypatch):
    """The bench: 512 Egyptian districts against 365 published, and "0 rows".

    Two rows this importer created can be twins; merging them would be guesswork,
    so they are reported for review instead of silently ignored.
    """
    db = _install(monkeypatch, countries={"EG": "Egypt"})
    cc.import_country("EG")
    counts: dict[str, int] = {}
    for record in cc.records("EG"):
        if record[1] == 2:
            key = cc.norm_name(record[3])
            counts[key] = counts.get(key, 0) + 1
    original = next(row for row in db.tables["District"].values()
                    if counts.get(cc.norm_name(row["label_en"])) == 1)
    for suffix in ("-B", "-C"):
        _seed(db, "District", name=original["name"] + suffix,
              label_en=original["label_en"], country="Egypt",
              pcode=db.tables["District"][original["name"]]["pcode"] + suffix,
              parent_pcode=original["parent_pcode"],
              extra={"source_kind": "Imported"})

    report = cc.find_duplicates(["EG"])
    assert report["surplus"] == {"2": 2}
    assert report["safe_to_merge"] == 0, "never merge two import artefacts"
    assert report["needs_review"] >= 1
    group = next(g for g in report["review"] if g["parent"] == original["parent_pcode"])
    assert group["reason"] == "both_rows_were_imported"
    assert len(group["members"]) == 3
    assert {m["source_kind"] for m in group["members"]} == {"Imported"}


def test_a_surplus_with_no_name_twin_lists_the_rows_it_cannot_explain(monkeypatch):
    """A row the pack does not publish under that name is named, not counted."""
    db = _install(monkeypatch, countries={"EG": "Egypt"})
    cc.import_country("EG")
    _seed(db, "District", name="EG-CAIRO-SOMETHING-NEW", label_en="Something new",
          country="Egypt", pcode="EG-CAIRO-SOMETHING-NEW",
          parent_pcode="EG-CAIRO", extra={"source_kind": "Manual"})

    report = cc.find_duplicates(["EG"])
    assert report["surplus"] == {"2": 1}
    assert [row["name"] for row in report["unexplained"]] == ["EG-CAIRO-SOMETHING-NEW"]
    assert report["unexplained"][0]["source_kind"] == "Manual"
    assert report["review"] == [], "one row is not a duplicate group"


def test_a_clean_site_has_nothing_to_review(monkeypatch):
    _install(monkeypatch, countries={"PS": "Palestine"})
    cc.import_country("PS")
    report = cc.find_duplicates(["PS"])
    assert report["surplus"] == {}
    assert report["review"] == [] and report["unexplained"] == []
    assert report["safe_to_merge"] == 0


def test_a_surplus_only_lists_rows_at_the_surplus_level(monkeypatch):
    """Egypt's Governorates are all published; listing them was a bug."""
    db = _install(monkeypatch, countries={"EG": "Egypt"})
    cc.import_country("EG")
    for index in range(3):
        _seed(db, "District", name=f"EG-OLD-{index}", label_en=f"Cairo Centre {index}",
              country="Egypt", extra={"source_kind": "Imported", "source_dataset": "OSM-EG"})

    report = cc.find_duplicates(["EG"])
    assert report["surplus"] == {"2": 3}
    assert report["unexplained_counts"] == {"2": {"not_from_the_catalogue": 3}}
    assert {row["level"] for row in report["unexplained"]} == {2}, \
        "level 1 holds exactly what the pack publishes"
    assert {row["provenance"] for row in report["unexplained"]} == {"not_from_the_catalogue"}
    assert report["unexplained"][0]["source_dataset"] == "OSM-EG"


def test_a_row_without_a_parent_code_is_not_this_importers_row(monkeypatch):
    """The repair says so instead of guessing where the row belongs."""
    db = _install(monkeypatch, countries={"EG": "Egypt"})
    cc.import_country("EG")
    for index in range(2):
        _seed(db, "District", name=f"EG-OLD-{index}", label_en=f"Old {index}",
              country="Egypt", extra={"source_kind": "Imported"})

    report = cc.repair_links(["EG"])
    assert report["no_parent_code"] == 2
    assert report["would_fix"] == 0, "the imported rows are already linked"
    assert "unresolved" not in report, "the old name said nothing about why"
