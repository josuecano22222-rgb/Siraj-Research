"""What this server holds itself, and what it would ask other servers for.

*Geo Settings → Offline use* shows this list, so that an administrator sees before
a journey or an outage what will work. ``overview`` contacts nobody; only
``check_connection`` does, and an administrator starts it.

State of a resource:

* ``local``: on this server and in use;
* ``import``: on this server, but not in use yet;
* ``download``: not here; ``text`` tells how to get it;
* ``remote``: only another server can answer; ``text`` tells whether it does;
* ``off``: switched off.
"""

from __future__ import annotations

import datetime as dt
import json
from importlib.metadata import PackageNotFoundError, version
from urllib.parse import urlsplit

import frappe
from frappe import _

from siraj_research import (
	connectivity,
	geo_online,
	local_maps,
	natural_earth_catalog,
	natural_earth_vector,
	offline_bootstrap,
	tile_cache,
	world_pack,
)
from siraj_research.geo_capabilities import INSTALL


def _row(group: str, name: str, state: str, text: str = "", size: int | None = None) -> dict:
	return {"group": group, "name": name, "state": state, "text": text, "size": size}


def _libraries() -> list[dict]:
	group = _("Program libraries")
	rows = []
	for name, use in (("shapely", _("Finds the region of a point and draws the local map.")),
	                  ("pyproj", _("Reads files with other coordinate systems.")),
	                  ("pyogrio", _("Reads shapefiles and GeoPackages."))):
		try:
			installed = version(name)
		except PackageNotFoundError:
			rows.append(_row(group, name, "download", " ".join((use, _("Install it with: {0}").format(INSTALL[name])))))
			continue
		if name == "pyproj":
			import pyproj.database

			use = _("{0} coordinate systems (EPSG {1}).").format(
				f"{len(pyproj.database.get_codes('EPSG', 'CRS')):,}",
				pyproj.database.get_database_metadata("EPSG.VERSION")) + " " + use
		rows.append(_row(group, f"{name} {installed}", "local", use))
	files = [path for path in offline_bootstrap.wheels_path().glob("*") if path.is_file()]
	rows.append(_row(group, _("Copies for a new installation"), "local" if files else "download",
	                 _("{0} files in {1}").format(len(files), offline_bootstrap.wheels_path()) if files
	                 else _('"Prepare offline use" keeps them on this server.'),
	                 sum(path.stat().st_size for path in files) or None))
	return rows


def _boundaries() -> list[dict]:
	group = _("Boundaries and places")
	settings = frappe.get_cached_doc("Geo Settings")
	rows = [_row(group, _("World overview"), "local", _("Countries and large cities. They are part of the app."))]
	fields = ["import_status", "feature_count", "imported_at"]
	world = frappe.db.get_value("Boundary Dataset", world_pack.DATASET_CODE, fields, as_dict=True)
	if world and world.import_status == "Complete":
		rows.append(_row(group, _("World boundaries"), "local",
		                 _("{0} countries and first-level units").format(f"{world.feature_count:,}")))
	else:
		rows.append(_row(group, _("World boundaries"), "import",
		                 _('They are part of the app. "Prepare offline use" imports them.')))
	for field, name, missing in (
			("active_boundary_dataset", _("Active boundaries"),
			 _("None is active. Points are resolved to countries and first-level units only.")),
			("active_gazetteer_dataset", _("Active places"),
			 _("None is active. The nearest settlement of a point is not named."))):
		code = settings.get(field)
		data = frappe.db.get_value("Boundary Dataset", code, fields, as_dict=True) if code else None
		if not data:
			rows.append(_row(group, name, "off", missing))
			continue
		text = _("{0} entries").format(f"{data.feature_count or 0:,}")
		if data.imported_at:
			text += " · " + frappe.utils.format_date(data.imported_at)
		rows.append(_row(group, f"{name}: {code}", "local" if data.import_status == "Complete" else "import", text))
	package = frappe.get_site_path("private", "siraj_geo_package.json")
	try:
		with open(package, "rb") as handle:
			size = handle.seek(0, 2)
		rows.append(_row(group, _("Package for the browsers"), "local",
		                 _("With it a browser resolves points without this server."), size))
	except OSError:
		rows.append(_row(group, _("Package for the browsers"), "import",
		                 _("It is built when the first browser asks for it.")))
	return rows


def _world_map() -> list[dict]:
	group = _("World map in detail")
	have = set(natural_earth_vector.available_scales())
	rows = []
	for scale in ("50m", "10m"):
		size = sum(layer["bytes"] for layer in natural_earth_catalog.layers_for_scale(scale))
		rows.append(_row(group, "Natural Earth 1:" + scale, "local" if scale in have else "download",
		                 "" if scale in have else _("Fetch it under Natural Earth Vector Pack."), size))
	return rows


def _map_tiles() -> list[dict]:
	group = _("Map tiles")
	settings = tile_cache._settings()
	rows = [_row(group, _("Local map"), "local",
	             _("This server draws it from its boundaries. It appears wherever no other tile is available."))]
	for name, spec in tile_cache._enabled_layers(settings).items():
		pack = local_maps.pack(tile_cache.PACKS[name]) if name in tile_cache.PACKS else None
		if pack:
			rows.append(_row(group, spec["label"], "local", _("Map pack, zoom {0} to {1}").format(
				pack["minzoom"], pack["maxzoom"])))
			continue
		depth = tile_cache._manifest_depth(name)
		provider = tile_cache._provider(name, settings)
		notes = [provider.get("text") or urlsplit(spec["url"]).hostname]
		if depth is not None:
			notes.append(_("Downloaded in advance up to zoom {0}.").format(depth))
		elif spec.get("download"):
			notes.append(_("The provider permits to download an area in advance."))
		rows.append(_row(group, spec["label"], "off" if provider["state"] == "disabled" else "remote", " · ".join(notes)))
	stored = frappe.get_cached_doc("Geo Settings")
	rows.append(_row(group, _("Stored tiles"), "local", _("{0} tiles, counted last night").format(
		f"{stored.tile_cache_count or 0:,}"), round((stored.tile_cache_size_mb or 0) * 1024 * 1024) or None))
	return rows


def _geocoder() -> list[dict]:
	group = _("Geocoder")
	known = geo_online.status()
	if known["state"] == "disabled":
		return [_row(group, _("External geocoder"), "off", _("Points are resolved with local data only."))]
	return [_row(group, known["provider"], "remote", known.get("text") or _("It is asked when a user presses the button.")),
	        _row(group, _("Stored answers"), "local", _("{0} answers").format(geo_online.stored_answers()))]


def _others() -> list[dict]:
	"""The only regular request of Frappe itself. *Work offline* does not cover it."""
	quiet = frappe.get_system_settings("disable_system_update_notification")
	return [_row(_("Frappe"), _("Search for updates"), "off" if quiet else "remote", "" if quiet else _(
		"Frappe asks api.github.com once a week. System Settings → Disable System Update Notification stops it."))]


def _servers() -> list[dict]:
	"""What is known about each server that this site uses."""
	settings = tile_cache._settings()
	hosts = {urlsplit(spec["url"]).hostname for spec in tile_cache._enabled_layers(settings).values()}
	hosts |= {urlsplit(url).hostname for url in geo_online.probe()}
	rows = []
	for host in sorted(filter(None, hosts)):
		known = connectivity.state(host)
		rows.append({"host": host, "state": known["state"], "text": connectivity.reason_text(known.get("reason") or ""),
		             "answered_at": _moment(known.get("answered_at")), "retry_at": _moment(known.get("retry_at"))})
	return rows


def _moment(timestamp: float | None) -> str | None:
	if not timestamp:
		return None
	moment = dt.datetime.fromtimestamp(timestamp, dt.UTC)
	return str(frappe.utils.convert_utc_to_system_timezone(moment).replace(tzinfo=None, microsecond=0))


def _preparation() -> dict:
	"""The state of *Prepare offline use* and the last messages of its job."""
	settings = frappe.get_doc("Geo Settings")
	try:
		lines = offline_bootstrap.progress_path().read_text(encoding="utf-8").splitlines()
		messages = [json.loads(line) for line in lines]
	except (OSError, ValueError):
		messages = []
	problems = [row for row in messages if row.get("level") in ("warning", "error")][-5:]
	active, status = offline_bootstrap._is_bootstrap_job_active(), settings.bootstrap_last_status or ""
	if not active and status in ("queued", "running", "stop requested"):
		status = "interrupted"  # the worker was stopped before the job could say so
	return {
		"active": active,
		"status": status,
		"stopping": bool(settings.bootstrap_stop_requested),
		"step": messages[-1]["message"] if messages else "",
		"problems": [f"{row['stage']}: {row['message']}" for row in problems],
	}


def _downloads() -> dict:
	"""What *Prepare offline use* may fetch: the layers and the deepest zoom of the active area."""
	names = offline_bootstrap.download_layers() if offline_bootstrap.online_setup_allowed() else []
	catalog = tile_cache.layers()
	area = offline_bootstrap.dataset_bbox(
		frappe.get_cached_doc("Geo Settings").get("active_boundary_dataset")) if names else None
	return {"allowed": offline_bootstrap.online_setup_allowed(),
	        "layers": [catalog[name]["label"] for name in names if name in catalog] if area else [],
	        "largest_zoom": offline_bootstrap.largest_zoom(area) if area else None}


@frappe.whitelist(methods=["GET"])
def overview() -> dict:
	"""Everything that *Geo Settings → Offline use* shows."""
	frappe.has_permission("Geo Settings", "write", throw=True)
	return {
		"works_offline": not connectivity.enabled(),
		"preparation": _preparation(),
		"downloads": _downloads(),
		"servers": _servers(),
		"resources": [*_boundaries(), *_map_tiles(), *_world_map(), *_geocoder(), *_libraries(), *_others()],
	}


@frappe.whitelist(methods=["POST"])
def check_connection() -> dict:
	"""Ask each server that this site uses for one small answer, also those that failed lately."""
	frappe.has_permission("Geo Settings", "write", throw=True)
	settings = tile_cache._settings()
	asked, addresses = set(), dict(geo_online.probe())
	for spec in tile_cache._enabled_layers(settings).values():
		host = urlsplit(spec["url"]).hostname
		if settings.allow_fetch and host not in asked:
			asked.add(host)
			addresses[tile_cache.tile_url(spec, settings, "base", spec["min_zoom"], 0, 0)] = tile_cache.fetch_options()
	connectivity.check(addresses)
	return overview()
