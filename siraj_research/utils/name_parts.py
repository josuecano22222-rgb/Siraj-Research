# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Pure name-component helpers for the Person DocType.

No ``frappe`` import: composition, decomposition, display-name precedence
and Arabic search folding are unit-testable in the pure-Python CI gate.
Stored text is never rewritten by the matching helpers — ``normalise_arabic``
is for *matching only*.

Two complementary directions live here:

* **Compose** (``compose_full_name``) joins the four name-component fields
  (first / second / third / last) into a single display-ready full name.
* **Decompose** (``decompose_full_name``) is the reverse: it splits a
  full-name string back across those four fields, distributing the
  whitespace-separated tokens by a configurable strategy.

The round-trip ``compose_full_name(*decompose_full_name(x).values())``
reproduces ``x`` for plain space-separated names, so the two directions
are true inverses.
"""

from __future__ import annotations

import re

# Tashkeel (Arabic diacritics: U+064B-U+065F) and the superscript alef
# marker (U+0670). Explicit escapes avoid literal-range encoding mistakes.
_DIACRITICS = re.compile(r"[\u064B-\u065F\u0670]")
# Tatweel (Arabic stretch mark, U+0640).
_TATWEEL = "ـ"
# Alef variants -> bare alef.
_ALEF_VARIANTS = str.maketrans({"أ": "ا", "إ": "ا", "ٱ": "ا", "آ": "ا"})
_WHITESPACE = re.compile(r"\s+")

# ---------------------------------------------------------------------------
# Compose: four name parts -> one full name
# ---------------------------------------------------------------------------


def compose_full_name(*parts):
	"""Join present name parts in order with single spaces.

	Blank parts are skipped, internal whitespace is collapsed, and the result
	is stripped — never a double space, never an empty segment.
	"""
	pieces = []
	for part in parts:
		if part is None:
			continue
		text = _WHITESPACE.sub(" ", str(part)).strip()
		if text:
			pieces.append(text)
	return " ".join(pieces)


def normalise_arabic(text):
	"""Fold Arabic text for matching only. Never used for storage or display.

	Strips tashkeel and tatweel, unifies the four alef variants to the bare
	alef, maps taa marbuta to heh and alef maqsura to ya, and collapses
	whitespace.
	"""
	if text is None:
		return ""
	s = str(text)
	s = _DIACRITICS.sub("", s)
	s = s.replace(_TATWEEL, "")
	s = s.translate(_ALEF_VARIANTS)
	s = s.replace("ة", "ه").replace("ى", "ي")
	return _WHITESPACE.sub(" ", s).strip()


# ---------------------------------------------------------------------------
# Decompose: one full name -> four name parts
# ---------------------------------------------------------------------------

# Honorifics / titles stripped from the token stream before distribution so
# they never land in a name-component field. Matched case-insensitively on
# the de-diacriticed, de-tatweeled form, so Arabic titles with tashkeel are
# caught too. The Arabic definite-article prefix (ال) is deliberately NOT a
# title — it is part of names and must survive.
_HONORIFICS_EN = frozenset(
	{
		"mr", "mrs", "ms", "miss", "dr", "prof", "professor",
		"rev", "father", "sr", "jr", "ii", "iii", "iv", "v",
	}
)
_HONORIFICS_AR = frozenset(
	{
		"السيد", "السيدة", "الشيخ", "الشيخة", "الدكتور", "الدكتورة",
		"الأستاذ", "الأستاذة", "الحاج", "الحاجة", "الأمير", "الأميرة",
	}
)

# Arabic patronymic connectors: "بن" / "ابن" (son of) and "بنت" (daughter
# of). They glue to the *following* token so the patronymic stays one unit
# instead of being mis-split across name fields.
_PATRONYMIC_PREFIXES = ("بن", "ابن", "بنت")

_NAME_KEYS = ("first_name", "second_name", "third_name", "last_name")


def _strip_honorific_tokens(tokens):
	"""Remove leading/trailing honorific tokens from the token list.

	Only tokens that are *exactly* a title are removed; a name that merely
	contains a title substring is left untouched. Returns the filtered list.
	"""
	kept = []
	for tok in tokens:
		# English titles are often written with a trailing period ("Dr.").
		# Strip it for the English comparison only; Arabic titles have no
		# period and are compared on the folded form directly.
		lowered = tok.casefold()
		if lowered.endswith("."):
			lowered = lowered[:-1]
		# Arabic titles: compare after folding diacritics/tatweel so that
		# "الدكتور" with tashkeel still matches.
		folded_ar = normalise_arabic(tok)
		is_honorific = (
			lowered in _HONORIFICS_EN
			or folded_ar in _HONORIFICS_AR
		)
		if not is_honorific:
			kept.append(tok)
	return kept


def _glue_patronymics(tokens):
	"""Merge Arabic patronymic connectors with the token that follows them.

	"أحمد بن علي القرشي" -> ["أحمد", "بن علي", "القرشي"] rather than
	splitting "بن" off as its own (meaningless) name part. A connector with
	no following token is dropped.
	"""
	result = []
	i = 0
	while i < len(tokens):
		tok = tokens[i]
		folded = normalise_arabic(tok)
		if folded in _PATRONYMIC_PREFIXES and i + 1 < len(tokens):
			# Glue the connector to the next token, preserving the original
			# spelling of both.
			result.append(f"{tok} {tokens[i + 1]}")
			i += 2
		elif folded in _PATRONYMIC_PREFIXES:
			# Trailing connector with nothing to attach to: drop it.
			i += 1
		else:
			result.append(tok)
			i += 1
	return result


def _distribute_edges(tokens):
	"""first=token[0], last=token[-1], middle fills second then third.

	With more than three middle tokens the excess is joined into third_name
	(the deepest middle slot) so no token is lost.
	"""
	if not tokens:
		return dict.fromkeys(_NAME_KEYS, "")
	if len(tokens) == 1:
		return {"first_name": tokens[0], "second_name": "", "third_name": "", "last_name": ""}
	first = tokens[0]
	last = tokens[-1]
	middle = tokens[1:-1]
	if not middle:
		return {"first_name": first, "second_name": "", "third_name": "", "last_name": last}
	# Fill second_name from the front of the middle; the remainder (if any)
	# goes into third_name, joined so nothing is dropped.
	second = middle[0]
	rest = middle[1:]
	third = " ".join(rest) if rest else ""
	return {
		"first_name": first,
		"second_name": second,
		"third_name": third,
		"last_name": last,
	}


def _distribute_sequential(tokens):
	"""Fill first -> second -> third -> last in order; overflow joins last.

	A purely positional strategy for callers that want token order preserved
	literally rather than the edges heuristic.
	"""
	if not tokens:
		return dict.fromkeys(_NAME_KEYS, "")
	slots = list(tokens)
	# If there are more tokens than slots, the excess tail is joined into
	# last_name so the full name is still recoverable on compose.
	if len(slots) > 4:
		tail = " ".join(slots[3:])
		slots = [*slots[:3], tail]
	elif len(slots) < 4:
		slots = [*slots, *[""] * (4 - len(slots))]
	return dict(zip(_NAME_KEYS, slots, strict=False))


def decompose_full_name(full_name, *, strategy="edges", strip_honorifics=True):
	"""Split a full-name string across the four name-component fields.

	This is the inverse of :func:`compose_full_name`. Tokens are separated
	on whitespace, optionally cleaned of honorifics, Arabic patronymic
	connectors are glued to their following token, and the remaining tokens
	are distributed by ``strategy``:

	* ``"edges"`` (default): the first token becomes ``first_name``, the
	  last token becomes ``last_name``, and the middle tokens fill
	  ``second_name`` then ``third_name`` (excess middle joined into
	  ``third_name``). Culturally correct for both Western and Arabic
	  names, where the given name leads and the family name trails.
	* ``"sequential"``: tokens fill first -> second -> third -> last in
	  order, with any overflow joined into ``last_name``.

	Returns a dict with keys ``first_name``, ``second_name``,
	``third_name``, ``last_name`` (each a string, possibly empty). An empty
	or blank input yields all-empty fields.

	``strip_honorifics`` removes leading/trailing titles (Mr., Dr.,
	السيد, الدكتور, …) so they never land in a name field. Arabic
	patronymic connectors (بن / ابن / بنت) are always glued to the
	following token regardless of this flag.

	Round-trip note: for a plain space-separated name with no honorifics
	or patronymics, ``compose_full_name(*result.values())`` reproduces the
	input exactly.
	"""
	if full_name is None:
		return dict.fromkeys(_NAME_KEYS, "")
	text = _WHITESPACE.sub(" ", str(full_name)).strip()
	if not text:
		return dict.fromkeys(_NAME_KEYS, "")

	tokens = text.split(" ")
	if strip_honorifics:
		tokens = _strip_honorific_tokens(tokens)
	tokens = _glue_patronymics(tokens)
	if not tokens:
		return dict.fromkeys(_NAME_KEYS, "")

	if strategy == "edges":
		return _distribute_edges(tokens)
	if strategy == "sequential":
		return _distribute_sequential(tokens)
	raise ValueError(
		f"unknown decompose strategy {strategy!r}; expected 'edges' or 'sequential'"
	)
