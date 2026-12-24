"""Pure classification of coordinate pairs stored in Siraj doctypes (no Frappe import).

Frappe stores Float columns as NOT NULL with default 0, so an unset location reads back as
``(0, 0)``. ``utils.coordinates.map_point`` treats that pair as unset unless the record's
``coordinate_origin_confirmed`` flag is set. This module names each case for inventory work.
"""

from __future__ import annotations

#: Governorate levels that the current map policy needs a point for.
MAP_REQUIRED_LEVELS = frozenset({1, 2})


def pair_kind(latitude, longitude) -> str:
	"""Describe a stored pair without judging it against the record's country."""
	if latitude is None or longitude is None:
		return "null"
	if abs(latitude) > 90 or abs(longitude) > 180:
		return "out_of_range"
	if latitude == 0 and longitude == 0:
		return "zero_pair"
	if latitude == 0 or longitude == 0:
		return "one_zero"
	return "valid_nonzero"


def classify_record(doctype, admin_level, latitude, longitude) -> str:
	"""One record's category (taxonomy in docs/hierarchy/zero-coordinate-inventory.md)."""
	kind = pair_kind(latitude, longitude)
	if kind == "out_of_range":
		return "invalid_coordinate"
	if kind in ("valid_nonzero", "one_zero"):
		return "legitimate_but_unverified_coordinate"
	if kind == "null":
		return "missing_coordinate"
	# zero pair: the stored sentinel for "no location"
	if doctype == "Governorate" and admin_level in (None, 0):
		return "unlevelled_record_classification_pending"
	if doctype == "Governorate" and admin_level in MAP_REQUIRED_LEVELS:
		return "placeholder_zero_missing_required"
	return "placeholder_zero_not_required_by_current_policy"
