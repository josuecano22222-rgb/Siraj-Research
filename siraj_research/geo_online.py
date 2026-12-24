"""External reverse geocoding: an optional addition to the local hierarchy.

Local polygons and the gazetteer answer first (:mod:`siraj_research.api.geo_resolve`).
A geocoder is asked only while *Geo Settings → Enable online geocoder fallback* is
on, levels are missing (``should_fallback``) and a user asks for it (``offer``).
The local answer is on the screen by then and stays if the geocoder fails.

* Answers are stored on disk, so they remain after a restart and without a
  connection. An expired answer is used when the service cannot be reached.
* Only the coordinates leave the bench, rounded to about 10 metres.
* All workers share one queue, because public services count requests per site.
* ``siraj_geocoder_url`` in ``site_config.json`` names an own server that answers
  like the chosen provider, for example Nominatim in the own network.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

try:  # pragma: no cover - bench only
    import frappe
except Exception:  # pragma: no cover - pure-Python tests
    frappe = None  # type: ignore[assignment]

#: Longest wait for a turn, in seconds. The user already has the local answer.
MAX_WAIT = 2.0
_TIMEOUT = 4.0
_KEEP_EXPIRED_DAYS = 365

PROVIDERS = ("Nominatim (OpenStreetMap)", "Esri World Geocoding",
             "Photon (Komoot)", "Google Geocoding")

# Which address keys each provider uses for the SIRAJ levels. Earlier entries
# win; this keeps a well-known "city" ahead of a generic "county".
CHAIN_KEYS = {
	"country": ("country", "country_code", "CountryCode"),
	"governorate": ("state", "region", "Region", "province", " Governorate"),
	"district": ("county", "district", "Subregion", "County", "District"),
	"municipality": ("city", "town", "municipality", "City", "Town", "Municipality"),
	"village": ("village", "hamlet", "Village", "locality"),
	"community": ("neighbourhood", "neighbourhood_name", "suburb", "quarter",
	              "Neighborhood", "Neighbourhood", "Suburb", "Quarter"),
}


def _settings() -> dict:
	defaults = {
		"enabled": False,
		"provider": PROVIDERS[0],
		"api_key": "",
		"rate_limit_per_min": 30,
		"min_interval_s": 1,
		"cache_days": 30,
		"fallback_when": "Missing any level",
	}
	if frappe is None:
		return defaults
	s = frappe.get_cached_doc("Geo Settings")
	enabled = bool(s.online_geocoder_enabled)
	return {
		"enabled": enabled,
		"provider": s.online_provider or defaults["provider"],
		# The field itself holds asterisks; Frappe stores the value encrypted.
		"api_key": (s.get_password("online_api_key", raise_exception=False) or "") if enabled else "",
		"rate_limit_per_min": int(s.online_rate_limit_per_min or defaults["rate_limit_per_min"]),
		"min_interval_s": int(s.online_min_interval_s or defaults["min_interval_s"]),
		"cache_days": int(s.online_cache_days or 0),
		"fallback_when": s.online_fallback_when or defaults["fallback_when"],
	}


def _answers() -> Path:
	return Path(frappe.get_site_path("private", "offline-cache", "geocoder"))


def _answer_path(provider: str, lat: float, lon: float) -> Path:
	# The name must not show the location to someone who lists the folder.
	digest = hashlib.sha256(f"{provider}|{lat}|{lon}".encode()).hexdigest()
	return _answers() / digest[:2] / f"{digest}.json"


def _stored(path: Path) -> tuple[dict, float] | None:
	"""A stored answer and its age in days."""
	try:
		return json.loads(path.read_text(encoding="utf-8")), (time.time() - path.stat().st_mtime) / 86400
	except (OSError, ValueError):
		return None


def _store(path: Path, answer: dict) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	with tempfile.NamedTemporaryFile("w", dir=path.parent, suffix=".tmp", delete=False, encoding="utf-8") as handle:
		json.dump(answer, handle, ensure_ascii=False)
	os.replace(handle.name, path)


def stored_answers() -> int:
	return sum(1 for _path in _answers().glob("*/*.json"))


def prune_answers() -> int:
	"""Daily job: delete answers that expired long ago."""
	limit = time.time() - _KEEP_EXPIRED_DAYS * 86400
	removed = 0
	for path in _answers().glob("*/*"):
		if path.stat().st_mtime < limit:
			path.unlink(missing_ok=True)
			removed += 1
	return removed


def _wait_for_turn(host: str, cfg: dict) -> None:
	"""Keep the interval between requests of all workers together."""
	from siraj_research.connectivity import Unavailable

	interval = max(60.0 / max(1, cfg["rate_limit_per_min"]), float(max(0, cfg["min_interval_s"])))
	key = f"siraj_geocoder_turn:{host}"
	with frappe.cache.lock(frappe.cache.make_key(key + ":lock"), timeout=3, blocking_timeout=1):
		now = time.time()
		turn = max(now, frappe.cache.get_value(key, expires=True, use_local_cache=False) or 0)
		if turn - now > MAX_WAIT:
			raise Unavailable(host, "busy", turn)
		frappe.cache.set_value(key, turn + interval, expires_in_sec=int(interval) + 60)
	time.sleep(turn - now)


def _entry(value: Any, source: str, confidence: str = "medium") -> dict | None:
	if isinstance(value, dict):
		name = value.get("name") or value.get("label_en") or value.get("name_en")
		code = value.get("code") or value.get("pcode") or value.get("osm_id")
		label_ar = value.get("name_ar")
	else:
		name, code, label_ar = value, None, None
	if name in (None, ""):
		return None
	entry = {
		"name_en": str(name),
		"name_ar": str(label_ar) if label_ar else None,
		"pcode": str(code) if code else None,
		"source": source,
		"confidence": confidence,
	}
	return entry


def _from_keyed(address: dict, source: str) -> dict:
	chain: dict[str, dict] = {}
	lower = {str(k).lower(): v for k, v in (address or {}).items()}
	for field, keys in CHAIN_KEYS.items():
		for key in keys:
			value = lower.get(key.lower().strip())
			if value:
				entry = _entry(value, source, "medium")
				if entry:
					chain[field] = entry
					break
	return chain


def parse_nominatim(payload: dict) -> dict:
	address = payload.get("address") or {}
	chain = _from_keyed(address, "nominatim")
	code = address.get("country_code")
	if code and chain.get("country"):
		chain["country"]["pcode"] = str(code).upper()
	place = _entry(payload.get("name") or address.get("name"), "nominatim", "medium")
	return {
		"provider": PROVIDERS[0],
		"admin_chain": chain,
		"nearest_place": place,
	}


def parse_esri(payload: dict) -> dict:
	address = ((payload or {}).get("address") or {})
	chain = _from_keyed(address, "esri")
	if not chain.get("country") and address.get("Country"):
		chain["country"] = _entry(address["Country"], "esri") or {}
	place = _entry(address.get("Address") or address.get("PlaceName"), "esri", "medium")
	return {"provider": PROVIDERS[1], "admin_chain": chain,
	        "nearest_place": place}


def parse_photon(payload: dict) -> dict:
	features = (payload or {}).get("features") or []
	if not features:
		return {"provider": PROVIDERS[2], "admin_chain": {}, "nearest_place": None}
	props = features[0].get("properties") or {}
	chain = _from_keyed(props, "photon")
	code = props.get("countrycode")
	if code and chain.get("country"):
		chain["country"]["pcode"] = str(code).upper()
	place = _entry(props.get("name"), "photon", "medium")
	return {"provider": PROVIDERS[2], "admin_chain": chain,
	        "nearest_place": place}


def parse_google(payload: dict) -> dict:
	results = (payload or {}).get("results") or []
	if not results:
		return {"provider": PROVIDERS[3], "admin_chain": {}, "nearest_place": None}
	types_to_level = {
		"country": "country",
		"administrative_area_level_1": "governorate",
		"administrative_area_level_2": "district",
		"administrative_area_level_3": "municipality",
		"locality": "municipality",
		"postal_town": "municipality",
		"administrative_area_level_4": "village",
		"sublocality": "community",
		"neighborhood": "community",
	}
	chain: dict[str, dict] = {}
	for component in results[0].get("address_components") or []:
		types = component.get("types") or []
		short_name = component.get("short_name")
		long_name = component.get("long_name")
		for type_name in types:
			if type_name not in types_to_level:
				continue
			field = types_to_level[type_name]
			if field in chain:
				continue
			entry = _entry(long_name, "google", "medium")
			if entry:
				entry["pcode"] = short_name if type_name == "country" else entry["pcode"]
				chain[field] = entry
			break
	place = _entry(results[0].get("name"), "google", "medium")
	return {"provider": PROVIDERS[3], "admin_chain": chain,
	        "nearest_place": place}


PARSERS = {
	PROVIDERS[0]: (parse_nominatim, "https://nominatim.openstreetmap.org/reverse"),
	PROVIDERS[1]: (parse_esri, "https://geocode-api.arcgis.com/arcgis/rest/services/World/GeocodeServer/reverseGeocode"),
	PROVIDERS[2]: (parse_photon, "https://photon.komoot.io/reverse"),
	PROVIDERS[3]: (parse_google, "https://maps.googleapis.com/maps/api/geocode/json"),
}


def _address(provider: str) -> str:
	return frappe.conf.get("siraj_geocoder_url") or PARSERS[provider][1]


def _request(provider: str, lat: float, lon: float, cfg: dict) -> tuple[str, dict]:
	"""Address and headers of a request. Only what the hierarchy needs is asked for."""
	key = cfg["api_key"]
	if provider == PROVIDERS[0]:
		# Zoom 14 is a suburb or village; 18 would ask for a building.
		query = {"format": "jsonv2", "lat": lat, "lon": lon, "zoom": 14, "addressdetails": 1}
	elif provider == PROVIDERS[1]:
		query = {"location": f"{lon},{lat}", "f": "json", "outFields": "*", **({"token": key} if key else {})}
	elif provider == PROVIDERS[2]:
		query = {"lat": lat, "lon": lon, "limit": 1}
	else:
		query = {"latlng": f"{lat},{lon}", "key": key, "language": "en"}
	return f"{_address(provider)}?{urlencode(query)}", {"Accept-Language": "en"}


def _is_json_object(body: bytes) -> bool:
	try:
		return isinstance(json.loads(body), dict)
	except ValueError:
		return False


def _host(provider: str) -> str:
	return urlsplit(_address(provider)).hostname or ""


def status() -> dict:
	"""``disabled``, ``possible`` or ``unavailable`` with the reason in ``text``. Asks nobody."""
	from siraj_research import connectivity

	cfg = _settings()
	if not cfg["enabled"] or cfg["provider"] not in PARSERS:
		return {"state": "disabled"}
	host = _host(cfg["provider"])
	if connectivity.available(host):
		return {"state": "possible", "provider": cfg["provider"]}
	return {"state": "unavailable", "provider": cfg["provider"],
	        "text": connectivity.reason_text(connectivity.state(host)["reason"])}


def probe() -> dict[str, dict]:
	"""A small question for ``connectivity.check``: a public square in Amsterdam."""
	cfg = _settings()
	if not cfg["enabled"] or cfg["provider"] not in PARSERS:
		return {}
	url, headers = _request(cfg["provider"], 52.3731, 4.8926, cfg)
	return {url: {"headers": headers}}


def offer(resolution: dict, lat: float, lon: float) -> dict | None:
	"""What the user can be offered for a point with this local answer. Asks nobody.

	None if the geocoder is off or has nothing to add. ``state`` is that of
	``status``, or ``stored`` if its answer is on this server already.
	"""
	cfg = _settings()
	if cfg["provider"] not in PARSERS or not should_fallback(resolution, cfg):
		return None
	if _stored(_answer_path(cfg["provider"], round(lat, 4), round(lon, 4))):
		return {"state": "stored", "provider": cfg["provider"]}
	return status()


def lookup(lat: float, lon: float) -> dict:
	"""The administrative chain of a point according to the configured service.

	Never raises for a network problem: the local answer stands, and ``error``
	holds the reason (see ``connectivity.reason_text``).
	"""
	from siraj_research import connectivity

	empty = {"provider": None, "admin_chain": {}, "nearest_place": None}
	cfg = _settings()
	provider = cfg["provider"]
	if not cfg["enabled"]:
		return {**empty, "skipped": "disabled"}
	if provider not in PARSERS or (provider == PROVIDERS[3] and not cfg["api_key"]):
		return {**empty, "provider": provider, "error": "refused"}
	lat, lon = round(lat, 4), round(lon, 4)
	path = _answer_path(provider, lat, lon)
	stored = _stored(path)
	if stored and stored[1] < cfg["cache_days"]:
		return {**stored[0], "cached": True}
	url, headers = _request(provider, lat, lon, cfg)
	host = _host(provider)
	try:
		if connectivity.available(host):  # otherwise fail at once, without waiting for a turn
			_wait_for_turn(host, cfg)
		body = connectivity.fetch(url, headers=headers, timeout=_TIMEOUT, usable=_is_json_object)
		answer = PARSERS[provider][0](json.loads(body or b"{}"))
	except connectivity.Unavailable as problem:
		if stored:
			return {**stored[0], "cached": True, "expired": True}
		return {**empty, "provider": provider, "error": problem.reason}
	except Exception:  # the lock is taken, or the answer has an unknown form
		frappe.logger("siraj_research").warning("Geocoder %s failed", host, exc_info=True)
		return {**empty, "provider": provider, "error": "error"}
	if cfg["cache_days"] > 0:
		_store(path, answer)
	return {**answer, "cached": False}


def should_fallback(resolution: dict, cfg: dict | None = None) -> bool:
	"""Whether the geocoder could add to a local answer, according to Geo Settings."""
	from siraj_research.country_admin_config import configured_country_code, get_country_levels

	cfg = cfg or _settings()
	if not cfg["enabled"]:
		return False
	if cfg["fallback_when"] == "Always":
		return True
	chain = resolution.get("admin_chain") or {}
	country = chain.get("country")
	if not country or cfg["fallback_when"] == "Missing country":
		return not country
	code = configured_country_code(country.get("pcode")) or configured_country_code(country.get("name_en"))
	# A country without a configuration has the levels that its boundaries happen to have.
	levels = {level["id"] for level in get_country_levels(code)} if code else {"governorate"}
	return not levels <= {level for level, entry in chain.items() if entry}
