# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Pure name-component helpers for the Person DocType.

No ``frappe`` import: composition, display-name precedence and Arabic search
folding are unit-testable in the pure-Python CI gate. Stored text is never
rewritten — ``normalise_arabic`` is for *matching only*.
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
