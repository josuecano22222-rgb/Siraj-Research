# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""A person may have more than one spouse — the row, the rules, the mirror.

The desk asked for three marital options (Married / Single / Divorced) and for a
way to record several spouses. One more Select option answers the first; the
second is answered by making a **marriage a row**, not a field: the
``Person Marriage`` child table holds one row per union, each with its own
status and dates, and optionally pointing at the spouse's own Person record so
the same fact appears in both dossiers.

These tests pin the DocType shape and the pure rules. The controller wiring
(the reciprocal row actually being written) needs a site and lives in
``siraj_research/tests/test_person_family.py``.
"""

import json
from datetime import date
from pathlib import Path

from siraj_research.utils.family import build_family_summary
from siraj_research.utils.marriage import (
	derive_marital_status,
	is_current_union,
	newest_union,
	reciprocal_index,
	reciprocal_payload,
	union_problems,
)

DOCTYPES = Path("siraj_research/siraj_research/doctype")


def load(folder: str) -> dict:
	return json.loads((DOCTYPES / folder / f"{folder}.json").read_text(encoding="utf-8"))


def person() -> dict:
	return load("person")


def fields_of(doc: dict) -> dict:
	return {field["fieldname"]: field for field in doc["fields"]}


class TestTheDocType:
	def test_it_is_a_child_table_like_the_other_family_rows(self):
		doc = load("person_marriage")
		assert doc["istable"] == 1
		assert doc["autoname"] == "hash"
		assert doc["permissions"] == []
		assert doc["module"] == "Siraj Research"
		assert doc["description"]

	def test_field_order_matches_fields(self):
		doc = load("person_marriage")
		assert doc["field_order"] == [field["fieldname"] for field in doc["fields"]]

	def test_a_union_carries_its_own_status_and_dates(self):
		fields = fields_of(load("person_marriage"))
		assert fields["status"]["options"].split("\n") == [
			"Married", "Divorced", "Widowed", "Separated",
		]
		for name in ("marriage_date", "end_date", "marriage_date_as_stated",
					 "end_date_as_stated", "marriage_place", "notes"):
			assert name in fields, name
		assert fields["is_current"]["read_only"] == 1

	def test_the_spouse_may_be_linked_or_only_named(self):
		fields = fields_of(load("person_marriage"))
		assert fields["person"]["fieldtype"] == "Link"
		assert fields["person"]["options"] == "Person"
		assert not fields["person"].get("reqd"), "naming the spouse is enough"
		assert not fields["spouse_name"].get("reqd")

	def test_the_person_form_has_the_table_and_the_derived_pointer(self):
		fields = fields_of(person())
		assert fields["marriages"]["fieldtype"] == "Table"
		assert fields["marriages"]["options"] == "Person Marriage"
		assert fields["current_spouse"]["fieldtype"] == "Link"
		assert fields["current_spouse"]["options"] == "Person"
		assert fields["current_spouse"]["read_only"] == 1
		# v2.10.2: the section shows/hides with the marital status, like Spouse and
		# Children — hidden for a person recorded as Single — but the rows themselves
		# keep it on screen, so a recorded union is never hidden by a status change.
		gate = "eval:doc.marital_status != 'Single' || (doc.marriages && doc.marriages.length)"
		assert fields["sb_marriages"]["depends_on"] == gate
		assert "marriages" in gate and "length" in gate


class TestTheRules:
	def test_a_union_is_current_until_it_says_otherwise(self):
		assert is_current_union("Married", None) == 1
		assert is_current_union("Married", "2019-04-01") == 0
		assert is_current_union("Divorced", None) == 0
		assert is_current_union(None, None) == 0

	def test_the_status_follows_the_rows_when_it_can(self):
		# Any ongoing union → Married, however many earlier ones there were.
		assert derive_marital_status([("Married", None), ("Divorced", "2004-01-01")]) == "Married"
		assert derive_marital_status([("Divorced", "2004-01-01")]) == "Divorced"
		# Widowed and Separated are union facts the three-option field cannot
		# express; the field is left as typed rather than flattened into a lie.
		assert derive_marital_status([("Widowed", "2018-02-02")]) is None
		assert derive_marital_status([("Divorced", "2004-01-01"), ("Widowed", "2018-02-02")]) is None
		# No rows: nothing is derived, legacy records keep what was typed.
		assert derive_marital_status([]) is None

	def test_a_union_reports_every_problem_it_has(self):
		tokens = union_problems(
			spouse_person="PER-0001", spouse_name=None, status="Married",
			marriage_date="2030-01-01", end_date="2000-01-01",
			person_name="PER-0001", today=date(2026, 12, 3),
		)
		assert "self_marriage" in tokens
		assert "end_before_start" in tokens
		assert "ongoing_with_end" in tokens
		assert "future_marriage" in tokens

	def test_a_union_needs_a_spouse_of_some_kind(self):
		assert union_problems(
			spouse_person=None, spouse_name="  ", status="Married",
		) == ["spouse_missing"]
		assert union_problems(
			spouse_person=None, spouse_name="Amina", status="Married",
		) == []

	def test_a_clean_union_has_no_problems(self):
		assert union_problems(
			spouse_person="PER-0002", spouse_name="Amina", status="Divorced",
			marriage_date="2001-06-01", end_date="2009-09-09",
			person_name="PER-0001", today=date(2026, 12, 3),
		) == []


class TestTheReciprocalRow:
	def rows(self):
		return [
			{"person": "PER-0002", "marriage_date": "2010-05-01", "status": "Married"},
			{"person": "PER-0002", "marriage_date": None, "status": "Divorced"},
			{"person": "PER-0003", "marriage_date": None, "status": "Married"},
		]

	def test_a_dated_union_finds_its_reciprocal(self):
		assert reciprocal_index(self.rows(), "PER-0002", "2010-05-01") == 0

	def test_an_undated_union_matches_only_an_unambiguous_row(self):
		# One undated row for PER-0003 → that is this union.
		assert reciprocal_index([{"person": "PER-0003", "marriage_date": None}], "PER-0003") == 0
		# Two undated rows for the same person are ambiguous: never guess.
		ambiguous = [
			{"person": "PER-0003", "marriage_date": None},
			{"person": "PER-0003", "marriage_date": None},
		]
		assert reciprocal_index(ambiguous, "PER-0003") is None

	def test_the_payload_describes_the_same_union_from_the_other_side(self):
		row = {
			"person": "PER-0002", "status": "Married", "marriage_date": "2010-05-01",
			"marriage_date_as_stated": "spring 2010", "end_date": None,
			"end_date_as_stated": None, "marriage_place": None, "notes": "second wife",
		}
		payload = reciprocal_payload(row, "PER-0001", "Yusuf Karim")
		assert payload["person"] == "PER-0001"
		assert payload["spouse_name"] == "Yusuf Karim"
		assert payload["status"] == "Married"
		assert payload["is_current"] == 1
		assert payload["notes"] == "second wife"
		assert "person_name" not in payload

	def test_newest_union_prefers_the_ongoing_one(self):
		rows = [
			{"status": "Divorced", "end_date": "2004-01-01", "marriage_date": "1995-01-01",
			 "person": "PER-0002"},
			{"status": "Married", "end_date": None, "marriage_date": "2010-05-01",
			 "person": "PER-0003"},
		]
		assert newest_union(rows)["person"] == "PER-0003"
		assert newest_union(rows, ongoing_only=False)["person"] == "PER-0003"
		assert newest_union([{"status": "Divorced", "end_date": "2004-01-01"}]) is None


class TestTheSummary:
	def build(self, **data):
		base = {"marital_status": "Married", "spouse_name": "Amina", "children_count": 0,
				"grandchildren_count": 0, "siblings_count": 0}
		base.update(data)
		return build_family_summary(base, translate=lambda s: s)

	def test_unions_and_the_current_spouse_are_named(self):
		summary = self.build(marriages_count=2, current_spouse_name="Amina")
		assert summary == "Married · Spouse: Amina · Marriages: 2 · Current spouse: Amina"

	def test_a_record_without_rows_reads_exactly_as_before(self):
		assert self.build() == "Married · Spouse: Amina"

	def test_a_divorce_is_stated(self):
		assert self.build(marital_status="Divorced", spouse_name=None) == "Divorced"


class TestTheBackfill:
	"""Legacy dossiers: the flat spouse fields become the first row, or nothing."""

	def flat(self, **overrides):
		row = {
			"name": "PER-0001", "spouse_name": "Amina", "marital_status": "Married",
			"marriage_date": "1998-04-02", "marriage_date_as_stated": "spring 1998",
			"marriage_place": "Ramallah", "spouse_notes": "from the 1998 file",
		}
		row.update(overrides)
		return row

	def test_a_married_flat_record_becomes_one_open_union(self):
		from siraj_research.marriages import plan_row

		planned = plan_row(self.flat())
		assert planned["spouse_name"] == "Amina"
		assert planned["status"] == "Married"
		assert planned["marriage_date"] == "1998-04-02"
		assert planned["marriage_date_as_stated"] == "spring 1998"
		assert planned["marriage_place"] == "Ramallah"
		assert planned["notes"] == "from the 1998 file"

	def test_a_divorced_flat_record_becomes_a_divorced_union(self):
		from siraj_research.marriages import plan_row

		assert plan_row(self.flat(marital_status="Divorced"))["status"] == "Divorced"

	def test_a_status_that_proves_nothing_is_not_converted(self):
		from siraj_research.marriages import plan_row

		for status in ("", "Single", "Widowed", None):
			assert plan_row(self.flat(marital_status=status)) is None, status

	def test_a_record_without_a_spouse_name_is_not_converted(self):
		from siraj_research.marriages import plan_row

		assert plan_row(self.flat(spouse_name="   ")) is None

	def test_zero_examined_says_why(self):
		"""`examined: 0` on a real bench must not read as a broken command."""
		import sys
		import types

		fake = types.ModuleType("frappe")
		fake.get_all = lambda *args, **kwargs: []
		fake.db = types.SimpleNamespace(count=lambda *args, **kwargs: 412, commit=lambda: None)
		module = sys.modules["siraj_research.marriages"]
		previous = module.frappe
		module.frappe = fake
		try:
			report = module.backfill(10)
			assert report["examined"] == 0
			assert report["persons_total"] == 412, "the archive size is stated, not implied"
			assert "hint" in report and "nothing to convert" in report["hint"]
		finally:
			module.frappe = previous

	def test_a_union_proved_without_a_name_is_counted_not_invented(self):
		import sys
		import types

		fake = types.ModuleType("frappe")
		fake.get_all = lambda *args, **kwargs: [
			{"name": "PER-0009", "spouse_name": None, "marital_status": "Married",
			 "marriage_date": "1974-05-05", "marriage_date_as_stated": None,
			 "marriage_place": None},
		]
		fake.db = types.SimpleNamespace(count=lambda *args, **kwargs: 1, commit=lambda: None)
		module = sys.modules["siraj_research.marriages"]
		previous = module.frappe
		module.frappe = fake
		try:
			report = module.backfill(10, apply=True)
			assert report["skipped_no_name"] == 1
			assert report["created"] == 0, "a union with no name cannot be saved as a row"
		finally:
			module.frappe = previous

	def test_the_backfill_is_a_rehearsal_until_asked(self):
		import sys
		import types

		created: list[dict] = []

		class _Doc(dict):
			def append(self, fieldname, payload):
				self[fieldname] = [payload]

			def save(self):
				created.append(dict(self))

		fake = types.ModuleType("frappe")
		fake.get_all = lambda *args, **kwargs: [
			{"name": "PER-0001", "spouse_name": "Amina", "marital_status": "Married",
			 "marriage_date": None, "marriage_date_as_stated": None,
			 "marriage_place": None, "spouse_notes": None},
			{"name": "PER-0002", "spouse_name": "Huda", "marital_status": "Single",
			 "marriage_date": None, "marriage_date_as_stated": None,
			 "marriage_place": None, "spouse_notes": None},
		]
		fake.db = types.SimpleNamespace(
			count=lambda *args, **kwargs: 0,
			commit=lambda: None,
		)
		fake.get_doc = lambda doctype, name: _Doc(name=name)
		module = sys.modules["siraj_research.marriages"]
		previous = module.frappe
		module.frappe = fake
		try:
			rehearsal = module.backfill(10)
			assert rehearsal["would_create"] == 1
			assert rehearsal["created"] == 0
			assert rehearsal["skipped_ambiguous"] == 1
			assert not created, "a rehearsal writes nothing"

			applied = module.backfill(10, apply=True)
			assert applied["created"] == 1
			assert created[0]["marriages"][0]["status"] == "Married"
		finally:
			module.frappe = previous
