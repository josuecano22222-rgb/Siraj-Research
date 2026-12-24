"""Shared decimal-degree parsing for migration/audit and candidate map consumers.

WGS84 is a policy assumption, never inferred from a coordinate pair. Return
exact Decimal values
 rendering as a binary float can lose display precision.
"""

import math
import re
from decimal import Decimal, InvalidOperation

DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.")
DECIMAL = re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$")


def parse_coordinate(value, *, max_length=None):
	"""Return (blank|invalid|valid, Decimal or None), without bounds or rounding.

	Scientific notation is accepted only for actual numeric legacy values.
	Strings support Arabic/Persian digits and decimal separator. An optional
	text-length cap is used by candidate storage, not legacy map previews.
	"""
	if value is None or (isinstance(value, str) and not value.strip()):
		return "blank", None
	if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
		return "invalid", None
	if isinstance(value, float) and not math.isfinite(value):
		return "invalid", None
	try:
		text = str(value).strip().translate(DIGITS)
		if (max_length is not None and len(text) > max_length) or (
			isinstance(value, str) and not DECIMAL.fullmatch(text)
		):
			return "invalid", None
		number = Decimal(text)
		return ("valid", number) if number.is_finite() else ("invalid", None)
	except (InvalidOperation, ValueError, OverflowError):
		return "invalid", None


def bounded_coordinate(value, limit, *, max_length=None):
	status, number = parse_coordinate(value, max_length=max_length)
	if status != "valid":
		return status, None
	if number.copy_abs() > limit:
		return "invalid", None
	return "valid", number


def map_number(value, limit):
	"""Approximate a valid coordinate for map rendering, never for storage."""
	status, number = bounded_coordinate(value, limit)
	if status != "valid":
		return None
	try:
		return float(number)
	except (ValueError, OverflowError):
		return None


UNSET_PAIR_STATES = ("unset", "partial", "invalid")


def usable_pair(latitude, longitude, *, origin_confirmed=False):
    """THE coordinate-sentinel contract: a usable ``(lat, lon)`` float pair, or None.

    Every consumer that asks "is there a location?" must use this (or
    ``pair_state``), never a per-field test. Rules:

    - a pair is usable only when both values parse, are finite and are in range;
    - ``(0, 0)`` is the stored "no location" sentinel (Frappe Float columns are
      NOT NULL, default 0) and is unusable unless ``origin_confirmed``;
    - a single zero is a real coordinate (equator or meridian) and is usable.
    """
    lat, lon = map_number(latitude, 90), map_number(longitude, 180)
    if lat is None or lon is None:
        return None
    if lat == 0 and lon == 0 and not origin_confirmed:
        return None
    return lat, lon


def pair_state(latitude, longitude, *, origin_confirmed=False):
    """Classify a stored pair: ``usable``, ``unset``, ``partial`` or ``invalid``.

    - ``unset``: both blank, or the unconfirmed zero sentinel;
    - ``partial``: exactly one value blank (never fill it half at a time);
    - ``invalid``: present but not a usable pair (bad digits, out of range).
    """
    lat_blank = latitude is None or (isinstance(latitude, str) and not latitude.strip())
    lon_blank = longitude is None or (isinstance(longitude, str) and not longitude.strip())
    if lat_blank and lon_blank:
        return "unset"
    if lat_blank or lon_blank:
        return "partial"
    if usable_pair(latitude, longitude, origin_confirmed=origin_confirmed) is not None:
        return "usable"
    if map_number(latitude, 90) == 0 and map_number(longitude, 180) == 0 and not origin_confirmed:
        return "unset"
    return "invalid"


def map_point(latitude, longitude, *, origin_confirmed=False):
    """Return a usable ``(lat, lon)`` float pair, or None when unset or invalid.

    Kept for existing callers; delegates to ``usable_pair``, the single authority.
    """
    return usable_pair(latitude, longitude, origin_confirmed=origin_confirmed)
