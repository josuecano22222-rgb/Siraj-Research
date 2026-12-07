# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Marriage records: one row per union, not one field per spouse (pure helpers).

A person may marry more than once — in sequence, or at the same time. One flat
`spouse_name` field cannot hold that, and a second field for "spouse 2" only
moves the problem. So a marriage is a **row**: the `Person Marriage` child table
holds one row per union, each with its own status, dates and place, and each
optionally pointing at the spouse's own `Person` record.

The rules, kept here as pure functions so they can be tested without a bench:

* **A union is ongoing while it says ``Married`` and has no end date.** Neither
  half alone is enough: a divorce often has no recorded date, and a date alone
  does not say how the union ended.
* **The person-level marital status is derived from the rows** when there are
  rows: ``Married`` while any union is ongoing, ``Divorced`` when every union
  ended in divorce, and untouched otherwise — ``Widowed`` and ``Separated`` are
  union facts the three-option field cannot express, so it is left as typed
  rather than flattened into a wrong answer.
* **The reciprocal row** on the spouse's own record is found by the pair
  ``(person, marriage_date)``; when neither side has a date, a single undated
  reciprocal row is the same union. Two undated reciprocal rows are ambiguous,
  and ambiguity appends a new row rather than guessing which one to rewrite.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date

#: Every status a single union can carry, in the order the form offers them.
UNION_STATUSES = ("Married", "Divorced", "Widowed", "Separated")

#: The status that means "this union has not ended".
ONGOING = "Married"

#: Fields a reciprocal row carries, so both dossiers describe one fact.
MIRRORED_FIELDS = (
    "status",
    "marriage_date",
    "marriage_date_as_stated",
    "end_date",
    "end_date_as_stated",
    "marriage_place",
    "notes",
)


def _as_date(value) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def is_current_union(status: str | None, end_date=None) -> int:
    """1 when the union is still going: marked Married and not yet ended."""
    return 1 if (status or "") == ONGOING and not end_date else 0


def derive_marital_status(unions: Iterable[tuple[str | None, object]]) -> str | None:
    """The person-level status the rows can prove, or ``None`` when they cannot.

    ``None`` is not a failure: it means "keep whatever the field says", which is
    the honest answer for a widowed or separated person and for a record whose
    marriages have not been entered yet.
    """
    rows = [(status, end_date) for status, end_date in unions]
    if not rows:
        return None
    if any(is_current_union(status, end_date) for status, end_date in rows):
        return "Married"
    if all((status or "") == "Divorced" for status, _ in rows):
        return "Divorced"
    return None


def union_problems(
    *,
    spouse_person: str | None,
    spouse_name: str | None,
    status: str | None,
    marriage_date=None,
    end_date=None,
    person_name: str | None = None,
    today: date | None = None,
) -> list[str]:
    """Tokens for everything wrong with one union; the caller translates them.

    Tokens rather than sentences so the form's language is applied where the
    row number is known, and so the rules can be tested without a translator.
    """
    problems: list[str] = []
    if person_name and spouse_person and spouse_person == person_name:
        problems.append("self_marriage")
    if not spouse_person and not (spouse_name or "").strip():
        problems.append("spouse_missing")
    if status and status not in UNION_STATUSES:
        problems.append("unknown_status")
    start, end = _as_date(marriage_date), _as_date(end_date)
    if start and end and end < start:
        problems.append("end_before_start")
    if (status or "") == ONGOING and end:
        problems.append("ongoing_with_end")
    reference = today or date.today()
    if start and start > reference:
        problems.append("future_marriage")
    if end and end > reference:
        problems.append("future_end")
    return problems


def newest_union(rows: Iterable[Mapping], ongoing_only: bool = True) -> Mapping | None:
    """The most recent union — the newest ongoing one by default.

    ISO dates sort as text, and an undated union sorts first, so "newest" never
    invents a date it does not have.
    """
    candidates = [
        row for row in rows or []
        if not ongoing_only or is_current_union(row.get("status"), row.get("end_date"))
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda row: str(row.get("marriage_date") or ""))


def reciprocal_index(rows: Iterable[Mapping], person_name: str, marriage_date=None) -> int | None:
    """Which row on the spouse's record already describes this union, if any.

    Matched on ``(person == the other partner, marriage_date)``. With no date on
    either side, a *single* undated reciprocal row is accepted; two or more are
    ambiguous and ``None`` is returned so the caller adds a row instead of
    silently rewriting the wrong one.
    """
    wanted = _as_date(marriage_date)
    undated: list[int] = []
    for index, row in enumerate(rows or []):
        if (row.get("person") or "") != person_name:
            continue
        row_date = _as_date(row.get("marriage_date"))
        if wanted and row_date == wanted:
            return index
        if not wanted and not row_date:
            undated.append(index)
    if not wanted and len(undated) == 1:
        return undated[0]
    return None


def reciprocal_payload(row: Mapping, self_name: str, self_label: str | None) -> dict:
    """The values the spouse's own record should carry for this same union."""
    payload = {field: row.get(field) for field in MIRRORED_FIELDS}
    payload["person"] = self_name
    payload["spouse_name"] = self_label or self_name
    payload["status"] = row.get("status") or ONGOING
    payload["is_current"] = is_current_union(payload["status"], payload.get("end_date"))
    return payload
