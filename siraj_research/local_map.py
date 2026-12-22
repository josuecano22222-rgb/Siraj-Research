"""A map that the bench draws from the boundaries it holds.

It appears wherever no map tile is available: without a connection, while a
provider is slow, and where nobody has looked before. The app contains all
countries, the bundled world pack their first level, and each site adds the
boundaries it imports. Names are left to the browser, which has the fonts for
them and knows the user's language (``labels``).
"""

from __future__ import annotations

import io
import json
import math
from functools import lru_cache
from pathlib import Path

import frappe
from frappe.rate_limiter import rate_limit
from PIL import Image, ImageDraw

from siraj_research.geo_import import shapely

SIZE = 510  # a width by which the browser recognises a drawn tile
_MARGIN = 0.05  # part of a tile that is drawn beyond its edge, to hide the cut
_MAX_LATITUDE = 85.0511287798066
_SEA, _LAND = "#d3e2ea", "#f4f0e4"
#: Colour, line width and first zoom of each administrative level.
_LEVELS = {0: ("#7d6b4f", 3, 0), 1: ("#ab9b7b", 2, 5), 2: ("#c4b797", 2, 7), 3: ("#d3c9b0", 1, 9),
           4: ("#ddd5c1", 1, 11), 5: ("#ddd5c1", 1, 12)}
#: First zoom at which the site's boundaries are finer than the bundled overview.
_DETAIL_ZOOM = 4
_WORLD_PACK = "SIRAJ-OFFLINE-WORLD"
_MAX_LABELS = 80


def _tile_bounds(z: int, x: int, y: int) -> tuple[float, float, float, float]:
	"""West, south, east and north of a tile with its margin."""
	n = 1 << z

	def latitude(row: float) -> float:
		return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / n))))

	return ((x - _MARGIN) / n * 360 - 180, latitude(min(n, y + 1 + _MARGIN)),
	        (x + 1 + _MARGIN) / n * 360 - 180, latitude(max(0, y - _MARGIN)))


def _deepest_level(zoom: int) -> int:
	return max(level for level, (_colour, _width, first) in _LEVELS.items() if zoom >= first)


def _datasets() -> list[str]:
	"""The complete datasets to draw: the world pack below the site's own choice."""
	active = frappe.get_cached_doc("Geo Settings").get("active_boundary_dataset")
	return [name for name in dict.fromkeys((_WORLD_PACK, active)) if name
	        and frappe.db.get_value("Boundary Dataset", name, "import_status") == "Complete"]


def attribution() -> str:
	"""Who made the data of the drawn map. Licences such as ODbL require to say so."""
	names = ["Natural Earth"]
	for dataset in _datasets():
		source, licence = frappe.db.get_value("Boundary Dataset", dataset, ["source", "license_id"])
		if dataset != _WORLD_PACK and source:
			names.append(frappe.utils.escape_html(f"{source} ({licence})" if licence else source))
	return " · ".join(names)


def _boundaries(datasets: list[str], bounds: tuple, deepest: int) -> list:
	"""``(level, country code, area, rings)`` of the site's units that cross ``bounds``."""
	if not datasets or not shapely:
		return []
	west, south, east, north = bounds
	unit, geom = frappe.qb.DocType("Admin Boundary"), frappe.qb.DocType("Admin Boundary Geom")
	country = frappe.qb.DocType("Country")
	rows = (
		frappe.qb.from_(unit).join(geom).on((geom.parent == unit.name) & (geom.precision == "full"))
		.left_join(country).on(country.name == unit.country)
		.select(unit.level, country.code, geom.geom_wkb_hex)
		.where(unit.dataset.isin(datasets) & (unit.level <= deepest))
		.where((unit.bbox_min_lon <= east) & (unit.bbox_max_lon >= west))
		.where((unit.bbox_min_lat <= north) & (unit.bbox_max_lat >= south))
	).run(as_dict=True)
	found = []
	for row in rows:
		try:
			shape = shapely.from_wkb(bytes.fromhex(row.geom_wkb_hex))
			area, part = shape.area, shapely.clip_by_rect(shape, west, south, east, north)
		except (ValueError, TypeError, shapely.errors.ShapelyError):
			continue  # one damaged row must not empty the map
		rings = [(list(polygon.exterior.coords), [list(hole.coords) for hole in polygon.interiors])
		         for polygon in shapely.get_parts(part) if polygon.geom_type == "Polygon"]
		if rings:
			found.append((int(row.level or 0), row.code, area, rings))
	return found


@lru_cache(maxsize=1)
def _overview() -> tuple:
	"""The bundled countries, 1:110 million: available on every site, without a library."""
	path = Path(__file__).parent / "public" / "natural_earth" / "110m" / "ne_110m_admin_0_countries.geojson"
	countries = []
	for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
		geometry, known = feature["geometry"], feature["properties"]
		polygons = geometry["coordinates"] if geometry["type"] == "MultiPolygon" else [geometry["coordinates"]]
		points = [point for rings in polygons for point in rings[0]]
		longitudes, latitudes = [point[0] for point in points], [point[1] for point in points]
		countries.append({
			"code": known["ISO_A2_EH"].lower(), "name_en": known["NAME_EN"], "name_ar": known["NAME_AR"],
			"lat": known["LABEL_Y"], "lon": known["LABEL_X"], "level": 0, "rank": known["LABELRANK"],
			"area": (max(longitudes) - min(longitudes)) * (max(latitudes) - min(latitudes)),
			"rings": [(rings[0], rings[1:]) for rings in polygons],
		})
	return tuple(sorted(countries, key=lambda country: country["rank"]))


def draw(z: int, x: int, y: int) -> bytes:
	"""A PNG tile with land, sea and the boundaries that suit the zoom."""
	datasets = _datasets()
	shapes = _boundaries(datasets, _tile_bounds(z, x, y), _deepest_level(z)) if z >= _DETAIL_ZOOM else []
	finer = {code for level, code, _area, _rings in shapes if level == 0}
	if not (finer and _WORLD_PACK in datasets):  # else the site has every country in detail
		shapes += [(0, row["code"], row["area"], row["rings"]) for row in _overview() if row["code"] not in finer]
	world = SIZE * (1 << z)

	def project(ring) -> list[tuple[float, float]]:
		points = []
		for point in ring:
			latitude = math.radians(max(-_MAX_LATITUDE, min(_MAX_LATITUDE, point[1])))
			points.append(((point[0] + 180) / 360 * world - x * SIZE,
			               (1 - math.asinh(math.tan(latitude)) / math.pi) / 2 * world - y * SIZE))
		return points

	image = Image.new("RGB", (SIZE, SIZE), _SEA)
	canvas = ImageDraw.Draw(image)
	lines = []
	# Large units first: a country inside another one then covers its hole.
	for level, _code, _area, polygons in sorted(shapes, key=lambda shape: -shape[2]):
		for outline, holes in polygons:
			outline, holes = project(outline), [project(hole) for hole in holes]
			if level == 0 and len(outline) > 2:
				canvas.polygon(outline, fill=_LAND)
				for hole in holes:
					if len(hole) > 2:
						canvas.polygon(hole, fill=_SEA)
			lines.append((level, [outline, *holes]))
	for level, rings in sorted(lines, key=lambda line: -line[0]):
		colour, width, _first = _LEVELS[min(level, max(_LEVELS))]
		for ring in rings:
			canvas.line(ring, fill=colour, width=width, joint="curve")
	buffer = io.BytesIO()
	image.quantize(32).save(buffer, "PNG")
	return buffer.getvalue()


@frappe.whitelist(methods=["GET"])
@rate_limit(limit=600, seconds=60, ip_based=False, user_based=True)
def labels(west: float, south: float, east: float, north: float, zoom: int) -> list[dict]:
	"""Names of the units and places in view, the most important first."""
	if frappe.session.user == "Guest" or not frappe.has_permission("Place", "read"):
		frappe.throw(frappe._("No permission to access map tiles"), frappe.PermissionError)
	west, south, east, north = (frappe.utils.flt(value) for value in (west, south, east, north))
	zoom = frappe.utils.cint(zoom)

	def in_view(rows) -> list[dict]:
		return [{key: row[key] for key in ("name_en", "name_ar", "lat", "lon", "level") if key in row}
		        for row in rows if south <= row["lat"] <= north and west <= row["lon"] <= east]

	datasets, deepest = _datasets(), _deepest_level(zoom - 1)
	units = frappe.get_list(
		"Admin Boundary", limit=_MAX_LABELS, order_by="level asc, area desc",
		fields=["name_en", "name_ar", "level", "centroid_lat as lat", "centroid_lon as lon", "country.code as code",
		        # An unknown area comes last; PostgreSQL would sort the empty value first.
		        {"IFNULL": ["area_m2", 0], "as": "area"}],
		filters=[["dataset", "in", datasets], ["level", "between", [max(0, deepest - 1), deepest]],
		         ["centroid_lat", "between", [south, north]], ["centroid_lon", "between", [west, east]]],
	) if datasets else []
	finer = {row["code"] for row in units}
	countries = in_view(row for row in _overview() if row["code"] not in finer) if _WORLD_PACK not in datasets else []
	places = in_view(_cities())[:_MAX_LABELS] if zoom >= 4 else []
	if zoom >= 9:
		places += frappe.get_list(
			"Gazetteer Place", limit=_MAX_LABELS, order_by="population desc",
			fields=["name_en", "name_ar", "latitude as lat", "longitude as lon"],
			filters=[["latitude", "between", [south, north]], ["longitude", "between", [west, east]]],
		)
	return (countries + in_view(units) + places)[:2 * _MAX_LABELS]


@lru_cache(maxsize=1)
def _cities() -> tuple:
	path = Path(__file__).parent / "public" / "natural_earth" / "110m" / "ne_110m_populated_places.geojson"
	cities = []
	for feature in json.loads(path.read_text(encoding="utf-8"))["features"]:
		known = {key.lower(): value for key, value in feature["properties"].items()}
		cities.append({"name_en": known["name_en"] or known["name"], "name_ar": known["name_ar"],
		               "lat": known["latitude"], "lon": known["longitude"], "rank": known["scalerank"]})
	return tuple(sorted(cities, key=lambda city: city["rank"]))
