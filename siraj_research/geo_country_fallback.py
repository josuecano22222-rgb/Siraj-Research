"""Country-level fallback that needs **no site data at all**.

Why this exists
---------------
Coordinate resolution used to require an active Boundary Dataset. On a site
where none is imported (the shipped default — ``Geo Settings.active_boundary_dataset``
is empty), ``geo_resolve._resolve_one`` returned an empty ``admin_chain`` with the
warning ``no_active_dataset``. Nothing downstream could fill a field: the country
Link was left blank, the governorate Link was left blank, and no error was shown
anywhere. The same empty setting produced an empty browser package, which is why
the map worker reported ``0 polygons, 0 places``.

The bundled Natural Earth 1:110m pack ships inside the app
(``public/natural_earth/110m``) and already answers "which country contains this
point" for 177 countries. Using it here means the *country* level resolves on a
fresh install, offline, with zero provisioning — the previous behaviour was
"nothing at all".

Accuracy
--------
1:110m is a coarse generalisation of the world: ~1:10 000 000. It is good enough
to place a point in a country for inland locations and **not** good enough to
adjudicate a border. Therefore:

* results are always marked ``confidence: "low"`` and
  ``source: "natural-earth-110m"``, and the caller adds the warning
  ``country_from_natural_earth``;
* a point that no 110m polygon contains (coastal simplification, or an area the
  generalisation dropped) returns ``None`` — this module never guesses the
  nearest country, because writing a wrong country into a research record is
  worse than writing nothing;
* deeper levels (governorate, district, …) are *never* invented here.

The authoritative path stays the site's imported boundary data; this is the
floor, not the ceiling.
"""

from __future__ import annotations

from typing import Any

from siraj_research.natural_earth_geography import (
	NaturalEarthGeographyError,
	find_country,
)

SOURCE = "natural-earth-110m"
CONFIDENCE = "low"


def _text(value: Any) -> str:
	text = str(value or "").strip()
	return "" if text in ("-99", "null", "None", "nan") else text


def _iso2(properties: dict) -> str | None:
	"""Two-letter ISO code, or ``None`` when Natural Earth does not carry one.

	``ISO_A2`` is ``-99`` for a handful of features (France, Norway, …).
	Frappe's Country ``code`` is validated as exactly two characters, so an
	unusable value must stay ``None`` rather than leak through as a fake code.
	"""
	code = _text(properties.get("ISO_A2")).upper()
	return code if len(code) == 2 and code.isalpha() else None


def country_at(latitude: Any, longitude: Any) -> dict | None:
	"""Return the country containing a WGS84 point, from bundled geometry.

	``None`` means "the bundled 1:110m generalisation does not place this point
	in a country" — ocean, or a corner of the world the generalisation dropped.
	It is never an error, and it is never a guess.
	"""
	try:
		lat = float(latitude)
		lon = float(longitude)
	except (TypeError, ValueError):
		return None
	if not (-90 <= lat <= 90 and -180 <= lon <= 180):
		return None
	if lat == 0 and lon == 0:
		# Unset Frappe Float pair, not the Gulf of Guinea.
		return None
	try:
		properties = find_country(lon, lat)
	except (NaturalEarthGeographyError, OSError, ValueError):
		return None
	if not properties:
		return None
	name_en = _text(properties.get("NAME_EN")) or _text(properties.get("NAME"))
	if not name_en:
		return None
	iso3 = _text(properties.get("ADM0_A3")).upper() or None
	return {
		"pcode": _iso2(properties),
		"iso3": iso3 if iso3 and len(iso3) == 3 and iso3.isalpha() else None,
		"name_en": name_en,
		"name_ar": _text(properties.get("NAME_AR")) or None,
		"source": SOURCE,
		"confidence": CONFIDENCE,
	}


def chain_entry(latitude: Any, longitude: Any) -> dict | None:
	"""``country_at`` shaped as an ``admin_chain["country"]`` entry.

	The chain entry is what ``geo_hierarchy.link_resolved_chain`` and the client
	normaliser already understand, so nothing downstream needs a new shape.
	"""
	country = country_at(latitude, longitude)
	if not country:
		return None
	entry = {
		"pcode": country["pcode"],
		"name_en": country["name_en"],
		"name_ar": country["name_ar"],
		"source": country["source"],
		"confidence": country["confidence"],
	}
	if country["iso3"]:
		entry["iso3"] = country["iso3"]
	return entry
