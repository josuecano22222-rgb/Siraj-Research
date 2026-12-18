# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Pure phone-number helpers for the Person phone table.

No ``frappe`` import: this module is unit-testable in the pure-Python CI gate
and is reused by the Person controller and any search/matching path. Normal
forms are derived for *matching only*; the verbatim ``phone_number`` the user
typed is always kept as-is on the row.

Matching rule (documented): a query matches a stored ``normalized_number`` when

1. **Full normalized equality** — ``normalize_phone(query) == normalized_number``; or
2. **Suffix match** — the last 9 digits of the query's digit string equal the
   last 9 digits of the stored number's digit string.

The suffix rule lets a local format (``0591234567``), a digits-only form
(``970591234567``) and an international form (``+970 59 123 4567``) all find
the same stored ``+970591234567`` row.

**Known limitation (documented, not yet fixed):** the suffix rule matches on
the last 9 digits of the digit string and ignores the country/region prefix.
The same 9-digit tail can recur across countries, so a query from one country
can false-match a stored number from another. For example ``+970591234567``
(Palestine) and ``+966591234567`` (Saudi Arabia) share the 9-digit suffix
``591234567`` and would match each other under this rule. This is an accepted
trade-off of the matching rule — full equality catches the identical form,
and the suffix rule only broadens the match. The behaviour is intentionally
left as-is; correcting it (e.g. requiring a country-code agreement before the
suffix test) would change matching and needs a separate decision.
"""

from __future__ import annotations

import re

#: Separators the design lists for stripping: spaces, dashes, parentheses.
_SEPARATORS = re.compile(r"[ \-()]")


def normalize_phone(value):
    """Return the canonical normalized form of a phone number, or ``None``.

    Strips spaces, dashes and parentheses; keeps a leading ``+``; converts a
    leading ``00`` international prefix to ``+``. A value containing letters,
    or empty after normalization, is rejected with ``None``.
    """
    text = str(value or "").strip()
    if not text:
        return None
    core = _SEPARATORS.sub("", text)
    plus = core.startswith("+")
    if plus:
        core = core[1:]
    # A leading 00 is the international prefix -> +.
    if core.startswith("00"):
        core = core[2:]
        plus = True
    # The remainder must be digits only (ASCII or any Unicode digit run).
    if not core or not core.isdigit():
        return None
    return ("+" if plus else "") + core


def phone_matches(query, normalized_number):
    """Whether ``query`` matches a stored ``normalized_number``.

    See the module docstring for the full-equality + last-9-digit-suffix rule.
    """
    if not query or not normalized_number:
        return False
    q = normalize_phone(query)
    if q is None:
        return False
    if q == normalized_number:
        return True
    q_digits = q.lstrip("+")
    n_digits = str(normalized_number).lstrip("+")
    q_suffix = q_digits[-9:]
    n_suffix = n_digits[-9:]
    return bool(q_suffix) and bool(n_suffix) and q_suffix == n_suffix


def find_duplicate_normalized(rows):
    """Return the set of normalized numbers that appear more than once.

    ``rows`` is a list of dicts with a ``normalized_number`` key (the controller
    normalizes before calling this). Invalid/empty normalized values are skipped.
    """
    seen = set()
    duplicates = set()
    for row in rows or []:
        n = normalize_phone(row.get("normalized_number"))
        if n is None:
            continue
        if n in seen:
            duplicates.add(n)
        seen.add(n)
    return duplicates


def validate_single_primary(rows):
    """Enforce at most one ``is_primary`` row.

    Returns ``(ok, count)``. A single row with no primary is allowed — the
    controller must not guess a primary. Only more than one primary is
    rejected, and then ``count`` is how many rows claim to be primary.

    The count, not a sentence: the module is pure (no Frappe, no
    translator), so the controller formats the message in the user's
    language. Baking English here produced mixed-language errors on an
    Arabic Desk.
    """
    primaries = [r for r in (rows or []) if r.get("is_primary")]
    if len(primaries) > 1:
        return False, len(primaries)
    return True, None
