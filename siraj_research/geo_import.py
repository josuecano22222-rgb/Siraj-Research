"""Boundary / gazetteer import pipeline (Phase 2).

Background job that reads a zipped shapefile / GeoJSON / GeoPackage the
admin uploads, normalises field names to a known mapping, reprojects to
EPSG:4326, calls shapely.make_valid, writes full-resolution and
simplified WKB to Admin Boundary (or Gazetteer Place), upserts by
pcode, reports progress via the Boundary Dataset row, and finally
bumps index_version so worker STRtree caches are invalidated.

Geospatial dependencies (pyogrio, shapely, pyproj) are OPTIONAL at
import time — the module loads fine without them, but
`start_import` returns a clear "install packages" message so the admin
knows what to do.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import stat
import tempfile
import uuid
import zipfile
from collections.abc import Iterable
from pathlib import Path
from typing import Optional

import frappe

from siraj_research.country_admin_config import normalize_country_code

# ---------------------------------------------------------------------------
# Optional dependency handling
# ---------------------------------------------------------------------------

_MISSING = []
try:
    import shapely
    import shapely.wkb
    import shapely.wkt
    from shapely.geometry import mapping, shape
    from shapely.ops import transform as sh_transform
    from shapely.ops import unary_union
    from shapely.validation import make_valid
except Exception:  # pragma: no cover
    shapely = None
    _MISSING.append("shapely")

try:
    import pyproj
    import pyproj.network

    # PROJ can fetch correction grids from cdn.proj.org while it converts coordinates.
    # The definitions that pyproj contains are enough for administrative boundaries.
    pyproj.network.set_network_enabled(active=False)
except Exception:  # pragma: no cover
    pyproj = None
    _MISSING.append("pyproj")

try:
    import pyogrio
    _IO_BACKEND = "pyogrio"
except Exception:
    pyogrio = None
    try:
        import fiona
        _IO_BACKEND = "fiona"
    except Exception:
        fiona = None
        _IO_BACKEND = None
        _MISSING.append("pyogrio (preferred) or fiona")


def geometry_ok() -> tuple[bool, list[str]]:
    """Whether shapely is present — enough for offline resolution and export.

    Uploads additionally need pyproj and pyogrio/fiona (see ``deps_ok``).
    Keeping the two questions apart matters: a bench with shapely alone can
    resolve every click and export the browser package, and demanding the
    upload stack there produced an empty package and a false
    "missing geospatial libs" error.
    """
    from siraj_research.geo_capabilities import geometry_missing

    missing = geometry_missing(shapely is not None)
    return (not missing), missing


def deps_ok() -> tuple[bool, list[str]]:
    """Whether the *upload* pipeline can run (shapely + pyproj + OGR reader)."""
    from siraj_research.geo_capabilities import upload_missing

    missing = upload_missing(shapely is not None, pyproj is not None, _IO_BACKEND)
    return (not missing), missing


# ---------------------------------------------------------------------------
# Upload handling
# ---------------------------------------------------------------------------

UPLOAD_SUBDIR = "siraj_boundary_uploads"
MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MiB raw upload ceiling
MAX_ZIP_MEMBERS = 256
MAX_ZIP_UNCOMPRESSED_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB total uncompressed ceiling


def _upload_root() -> Path:
    private = Path(frappe.get_site_path("private"))
    root = private / UPLOAD_SUBDIR
    root.mkdir(parents=True, exist_ok=True)
    return root.resolve()


def _save_upload(filedata: bytes, filename: str) -> Path:
    """Write the uploaded bytes to the site's private directory and return
    the path. Caller is responsible for cleanup.
    """
    if not filename or not isinstance(filename, str):
        frappe.throw("Invalid upload filename.", frappe.ValidationError)
    base_name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    if base_name in {"", ".", ".."}:
        frappe.throw("Invalid upload filename.", frappe.ValidationError)
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", base_name).lstrip(".")
    if not safe_name:
        frappe.throw("Invalid upload filename.", frappe.ValidationError)
    root = _upload_root()
    out = (root / f"{uuid.uuid4().hex}_{safe_name}").resolve()
    if not out.is_relative_to(root) or out == root:
        frappe.throw("Invalid upload filename.", frappe.ValidationError)
    out.write_bytes(filedata)
    return out


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0xFFFF
    return stat.S_ISLNK(mode)


def _extract_if_zip(path: Path, workdir: Path) -> list[Path]:
    """If `path` is a zip, extract its shapefile/geojson/gpkg components
    into workdir and return the path(s) of the main data file. Otherwise
    return [path].
    """
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as zf:
            members = zf.infolist()
            if len(members) > MAX_ZIP_MEMBERS:
                frappe.throw(
                    f"Archive contains too many entries ({len(members)} > {MAX_ZIP_MEMBERS}).",
                    frappe.ValidationError,
                )
            total_uncompressed = 0
            for info in members:
                if _is_zip_symlink(info):
                    frappe.throw(
                        "Archive entries must not contain symbolic links.",
                        frappe.ValidationError,
                    )
                total_uncompressed += max(0, int(info.file_size or 0))
                if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                    frappe.throw(
                        "Archive uncompressed size exceeds the allowed limit.",
                        frappe.ValidationError,
                    )
            zf.extractall(workdir)
        # Look for a primary data file inside the extracted tree.
        patterns = ("*.gpkg", "*.geojson", "*.json", "*.shp")
        found = []
        for pat in patterns:
            found.extend(sorted(workdir.rglob(pat)))
        # Filter out non-shapefile-related .shp sidecars (Fiona/pyogrio pick the .shp).
        return found or [path]
    return [path]


def _file_for_level(files: list[Path], level: int) -> Path:
    """The file for ``level`` in an archive that has one per level (OCHA, GADM)."""
    wanted = re.compile(rf"(?:adm|admin|_){level}(?!\d)", re.IGNORECASE)
    return next((path for path in files if wanted.search(path.stem)), files[0])


# ---------------------------------------------------------------------------
# Field-name heuristics
# ---------------------------------------------------------------------------

# For each field the columns that may hold it, best first and in lower case.
# ``{n}`` is the level of the dataset and ``{up}`` the level above it. Covered:
# SIRAJ and OpenStreetMap (name:en), OCHA COD-AB (adm1_en, or adm1_name since
# 2025), geoBoundaries (shapename) and GADM 4 (name_1, gid_1).
POLYGON_FIELDS = {
    "pcode": ["pcode", "adm{n}_pcode", "admin{n}pcode", "admin{n}_pcode", "shapeiso", "gid_{n}", "shape_pcode",
              "shapeid", "ocd_id", "ref_pcode", "@id", "osm_id", "osm_relation_id", "ref"],
    "name_en": ["name_en", "name:en", "adm{n}_en", "admin{n}name_en", "adm{n}_name", "admin{n}name", "admin{n}_name",
                "shapename", "name_{n}", "shape_en", "nam", "name"],
    "name_ar": ["name_ar", "name:ar", "adm{n}_ar", "admin{n}name_ar", "admin{n}_ar", "adm{n}_name1", "adm{n}_name2",
                "nl_name_{n}", "ar_name", "arname", "shape_ar", "name"],
    "parent_pcode": ["parent_pcode", "par_pcode", "adm{up}_pcode", "admin{up}pcode", "admin{up}_pcode", "gid_{up}",
                     "parent_adm", "par_id"],
    "source_id": ["@id", "gid_{n}", "shapeid", "id", "fid", "objectid", "shape_id", "ogc_fid"],
    "osm_admin_level": ["admin_level", "adminlevel"],
}

GAZETTEER_FIELDS = {
    "name_en": ["name_en", "name:en", "name", "asciiname", "placename", "full_name", "poi_name"],
    "name_ar": ["name_ar", "name:ar", "ar_name", "arabic_name"],
    "asciiname": ["asciiname", "name_ascii", "ascii"],
    "feature_code": ["feature_code", "feat_code", "fclass", "fcode"],
    "pcode": ["pcode", "geonameid", "feature_id"],
    "admin1_pcode": ["admin1_pcode", "adm1_pcode", "admin1pcode", "admin1_id"],
    "admin2_pcode": ["admin2_pcode", "adm2_pcode", "admin2pcode", "admin2_id"],
    "latitude": ["latitude", "lat", "y", "latitude_d"],
    "longitude": ["longitude", "lon", "lng", "x", "longitude_d"],
    "elevation_m": ["elevation", "dem", "elev", "gtopo30"],
    "population": ["population", "pop", "population_ppl"],
    "cc2": ["cc2", "adm0_a2"],
    "timezone": ["timezone", "tz", "tzid"],
    "modification_date": ["modification_date", "last_modified", "updated_at", "updated_date"],
    "source_id": ["geonameid", "id", "fid", "objectid", "ogc_fid"],
}

COUNTRY_FIELDS = ("iso3166-1:alpha2", "iso3166-1", "iso_a2", "iso2", "country_code", "cc", "adm0_pcode",
                  "admin0pcode", "iso3166-2", "country", "adm0_en", "adm0_name", "admin0name", "gid_0",
                  "shapegroup", "iso3", "iso", "adm0_a3")

_ARABIC = re.compile(r"[\u0600-\u06FF]")
# How the sources write "no value". Not used for codes: NA is Namibia.
_NO_NAME = {"", "na", "n/a", "none", "null"}


def _text(value) -> str:
    """A cell as text. Whole numbers may arrive as floats: 1234.0 is "1234"."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _source_level(props: dict) -> int | None:
    """The level that an OCHA, GADM or geoBoundaries file describes, or None.

    It can differ from the level in SIRAJ: Dutch municipalities are ADM2 there.
    """
    found = [re.fullmatch(r"(?:adm|admin)(\d)_?pcode|gid_(\d)", column) for column in props]
    found.append(re.fullmatch(r"adm(\d)", _text(props.get("shapetype")).lower()))
    return max((int(match.group(match.lastindex)) for match in found if match), default=None)


def _first_value(props: dict, columns: Iterable[str], level: int = 0, accept=bool) -> str | None:
    """The first acceptable value among ``columns`` of one feature."""
    values = (_text(props.get(column.format(n=level, up=level - 1))) for column in columns)
    return next((value for value in values if accept(value)), None)


def _read_fields(props: dict, fields: dict, level: int = 0) -> dict:
    """Map the lower-cased properties of a feature to our own field names."""
    accept = {
        "name_en": lambda value: value.casefold() not in _NO_NAME,
        "name_ar": lambda value: bool(_ARABIC.search(value)),
    }
    record = {field: _first_value(props, columns, level, accept.get(field, bool))
              for field, columns in fields.items()}
    return {field: value for field, value in record.items() if value is not None}


def _source_country(props: dict, by_code: dict[str, str], by_name: dict[str, str]) -> str | None:
    """The Country document that a feature names, by ISO code or by name."""
    values = (_text(props.get(column)) for column in COUNTRY_FIELDS)
    return next(filter(None, (_resolve_country_name(value, by_code, by_name) for value in values)), None)


def _country_lookup() -> tuple[dict[str, str], dict[str, str]]:
    """Map Country codes and names to canonical Country document names."""
    by_code: dict[str, str] = {}
    by_name: dict[str, str] = {}
    if frappe is None:
        return by_code, by_name
    try:
        rows = frappe.get_all("Country", fields=["name", "code"], limit_page_length=0)
    except Exception:
        return by_code, by_name
    for row in rows:
        name = row.get("name")
        if not name:
            continue
        by_name[str(name).strip().upper()] = name
        if row.get("code"):
            by_code[str(row["code"]).strip().upper()] = name
    return by_code, by_name


def _resolve_country_name(value, by_code: dict[str, str], by_name: dict[str, str]) -> str | None:
    """Resolve a source country tag/code to an existing Country document."""
    text = str(value or "").strip()
    if not text:
        return None
    upper = text.upper()
    if upper in by_code:
        return by_code[upper]
    if upper in by_name:
        return by_name[upper]
    match = re.match(r"^([A-Z]{2})(?:[-:_.\s]|$)", upper)
    if match and match.group(1) in by_code:
        return by_code[match.group(1)]
    return by_code.get(normalize_country_code(text))  # alpha-3 codes and other names


def _country_candidates_from_dataset(dataset: str, by_code: dict[str, str]) -> list[str]:
    """Extract likely ISO-2 codes from a dataset name such as ``OSM-IL-PS``."""
    return [token for token in re.findall(r"(?<![A-Z])[A-Z]{2}(?![A-Z])", str(dataset).upper())
            if token in by_code]


def osm_level_to_siraj(value) -> int | None:
    """Map OSM ``admin_level`` to SIRAJ's six-level chain."""
    try:
        level = int(value)
    except (TypeError, ValueError):
        return None
    if level <= 2:
        return 0
    if level <= 4:
        return 1
    if level <= 6:
        return 2
    if level <= 8:
        return 3
    if level == 9:
        return 4
    return 5


def feature_hierarchy_level(record: dict, dataset_level: int) -> int:
    """Resolve the SIRAJ hierarchy level for one polygon feature.

    Sources that ship an OSM ``admin_level`` column own the mapping: an
    empty or unmappable value means the tier is unknown, so the polygon is
    imported at level 0 — geometry stays available for map pinning while
    hierarchy sync skips it — instead of being promoted into level 1.
    ``admin_level <= 2`` maps to level 0 (country) and must survive the
    mapping untouched (the old ``or level`` clobber turned it into a
    governorate). Sources without the column (GADM shapefiles) keep the
    dataset default.
    """
    if "osm_admin_level" not in record:
        return int(dataset_level)
    mapped = osm_level_to_siraj(record.get("osm_admin_level"))
    return mapped if mapped is not None else 0


# ---------------------------------------------------------------------------
# Feature iteration (abstracts over pyogrio vs fiona)
# ---------------------------------------------------------------------------

def _estimate_feature_count(file_path: Path, encoding: str = "utf-8") -> int:
    """Best-effort feature-count estimate for truthful import progress."""
    if _IO_BACKEND == "pyogrio" and pyogrio is not None:
        try:
            info = pyogrio.read_info(str(file_path), encoding=encoding)
            return max(0, int(info.get("features") or 0))
        except Exception:
            return 0
    if _IO_BACKEND == "fiona":
        try:
            import fiona as _fiona
            with _fiona.open(str(file_path), encoding=encoding) as source:
                return max(0, len(source))
        except Exception:
            return 0
    return 0


def _progress_percent(processed: int, total_estimate: int) -> int:
    """Progress stays below 100 until the job has committed its final state."""
    if total_estimate <= 0:
        return 0
    return min(99, max(0, int(processed / total_estimate * 100)))


def _iter_features(file_path: Path, encoding: str = "utf-8", batch_size: int = 500) -> Iterable[dict]:
    """Yield dicts with keys: properties (dict), geometry (shapely geom).

    ``batch_size`` controls pyogrio's ``max_features`` window so a country-
    sized shapefile never has to be decoded into worker memory at once.
    """
    if _IO_BACKEND == "pyogrio":
        return _iter_pyogrio(file_path, encoding, batch_size)
    if _IO_BACKEND == "fiona":
        return _iter_fiona(file_path, encoding)
    raise RuntimeError(
        "No vector-IO library installed. Install with: "
        "./env/bin/pip install pyogrio shapely pyproj"
    )


def _normalize_pyogrio_result(result) -> tuple[dict, tuple, object]:
    """Normalise pyogrio's changing ``raw.read`` return contract.

    pyogrio <= 0.6 returns ``(meta, field_data, geometry)``; newer releases
    return ``(meta, fids, geometry, field_data)``. Accept both so the worker
    doesn't fail after a dependency upgrade.
    """
    values = tuple(result)
    if len(values) == 4:
        meta, _fids, geometry, field_data = values
        return meta, field_data, geometry
    if len(values) == 3:
        meta, field_data, geometry = values
        return meta, field_data, geometry
    raise RuntimeError(f"Unexpected pyogrio raw.read result length: {len(values)}")


def _to_wgs84(crs):
    """A function that converts to longitude and latitude, or None if not needed.

    Compare the systems, not their names: a projected system on the WGS 84 datum
    also has "WGS 84" in its description, and its unit is the metre.
    """
    if not crs or not pyproj:
        return None
    try:
        source, target = pyproj.CRS.from_user_input(crs), pyproj.CRS.from_epsg(4326)
        if source.equals(target, ignore_axis_order=True):
            return None
        return pyproj.Transformer.from_crs(source, target, always_xy=True).transform
    except Exception as exc:
        raise ValueError(f"The coordinate system of this file is not supported: {str(crs)[:200]}") from exc


def _check_degrees(bounds) -> None:
    west, south, east, north = bounds
    if south < -90.01 or north > 90.01 or west < -360 or east > 360:
        raise ValueError(
            f"The coordinates {west:.0f}, {south:.0f} are not degrees. The file does not say which "
            "coordinate system it uses. For a shapefile, include its .prj file."
        )


def _iter_pyogrio(file_path: Path, encoding: str, batch_size: int = 500):
	"""Stream raw pyogrio features in bounded batches (no geopandas).

	``pyogrio.raw.read`` supports ``skip_features`` / ``max_features`` in
	modern releases. We call it repeatedly with a small window so memory
	usage stays flat even for a whole-country GADM layer. Older pyogrio
	versions fall back to one-shot decoding, which still works but is only
	recommended for small files.
	"""
	import numpy as np
	import pyogrio as _pyogrio

	total = 0
	try:
		info = _pyogrio.read_info(str(file_path), encoding=encoding)
		total = int(info.get("features") or 0)
	except Exception:
		pass

	offset = 0
	one_shot = False
	transformer = None
	field_names: list[str] = []
	while True:
		kwargs = dict(encoding=encoding, read_geometry=True)
		if one_shot:
			pass
		else:
			kwargs.update(skip_features=offset, max_features=max(1, batch_size))
		try:
			result = _pyogrio.raw.read(str(file_path), **kwargs)
		except TypeError:
			# pyogrio < 0.5 has no slice arguments.
			one_shot = True
			try:
				result = _pyogrio.raw.read(str(file_path), encoding=encoding,
				                           read_geometry=True)
			except TypeError:
				# Very old releases also lack `encoding`.
				result = _pyogrio.raw.read(str(file_path))
		meta, flds, geom_wkb = _normalize_pyogrio_result(result)
		if transformer is None and not field_names:
			transformer = _to_wgs84(meta.get("crs"))
			fields = meta.get("fields")
			# pyogrio returns a numpy array here; `or []` would evaluate its
			# truth value and raise "truth value of an array is ambiguous".
			field_names = list(fields if fields is not None else [])

		count = len(geom_wkb)
		if count == 0:
			break
		for i in range(count):
			props = {}
			for col_idx, name in enumerate(field_names):
				val = flds[col_idx][i] if col_idx < len(flds) else None
				if isinstance(val, np.integer):
					val = int(val)
				elif isinstance(val, np.floating):
					val = float(val) if np.isfinite(val) else None
				elif isinstance(val, bytes):
					try:
						val = val.decode(encoding or "utf-8", errors="replace")
					except Exception:
						val = None
				props[name] = val
			wkb = geom_wkb[i] if i < count else None
			geom = None
			if wkb is not None and len(wkb) > 0:
				try:
					geom = shapely.wkb.loads(bytes(wkb))
					if transformer is not None:
						geom = sh_transform(transformer, geom)
				except Exception:
					geom = None
			yield {"properties": props, "geometry": geom}

		offset += count
		if one_shot or (total and offset >= total):
			break


def _iter_fiona(file_path: Path, encoding: str):
    import fiona as _fiona
    with _fiona.open(str(file_path), encoding=encoding) as src:
        transformer = _to_wgs84(getattr(src, "crs_wkt", None) or src.crs)
        for feat in src:
            geom_raw = feat.get("geometry")
            if not geom_raw:
                continue
            try:
                geom = shape(geom_raw)
            except Exception:
                continue
            if transformer is not None and shapely is not None:
                try:
                    geom = sh_transform(transformer, geom)
                except Exception:
                    pass
            yield {"properties": dict(feat.get("properties") or {}), "geometry": geom}


def _derived_pcode(level: int, name: str | None, bounds) -> str:
    """Stable fallback code for features whose source has no ID field."""
    key = "|".join([
        str(level),
        str(name or ""),
        ",".join(f"{float(value):.7f}" for value in (bounds or ())),
    ])
    return "OSM-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:16].upper()


def _wkb_hex(geom) -> str:
    """Return hex WKB as text across Shapely 1.x/2.x."""
    value = shapely.wkb.dumps(geom, hex=True)
    if isinstance(value, bytes):
        return value.decode("ascii")
    return str(value)


# ---------------------------------------------------------------------------
# Upsert helpers
# ---------------------------------------------------------------------------

def _upsert_admin_boundary(dataset: str, level: int, record: dict, store_geojson: bool = True) -> bool:
    """Insert or update a single Admin Boundary row and its geometry child."""
    pcode = record.get("pcode")
    if not pcode:
        return False  # can't link without pcode
    existing = frappe.db.get_value("Admin Boundary",
                                   {"dataset": dataset, "pcode": pcode}, "name")
    is_new = not existing
    doc = frappe.get_doc("Admin Boundary", existing) if existing else frappe.new_doc("Admin Boundary")
    doc.dataset = dataset
    # level, pcode and country are `set_only_once` on Admin Boundary. Assign
    # them only on insert; re-importing a polygon must not rewrite them or
    # Frappe raises CannotChangeConstantError.
    if is_new or doc.get("level") in (None, ""):
        doc.level = level
    if is_new or doc.get("pcode") in (None, ""):
        doc.pcode = pcode
    # name_en is mandatory; OSM features without a name tag still need a
    # stable visible label, so fall back to the P-Code.
    doc.name_en = record.get("name_en") or doc.get("name_en") or pcode
    doc.name_ar = record.get("name_ar")
    doc.parent_pcode = record.get("parent_pcode")
    if is_new or doc.get("country") in (None, ""):
        doc.country = record.get("country")
    doc.source_id = str(record.get("source_id") or "")[:120]
    doc.centroid_lat = record.get("centroid_lat")
    doc.centroid_lon = record.get("centroid_lon")
    doc.bbox = record.get("bbox")
    for field in ("bbox_min_lon", "bbox_min_lat", "bbox_max_lon", "bbox_max_lat"):
        if hasattr(doc, field) and record.get(field) is not None:
            doc.set(field, record[field])
    # area_m2 is a bigint: write whole square metres so a float never reaches
    # the column (and so values above decimal(21,9)'s 1e12 ceiling are legal).
    area = record.get("area_m2")
    doc.area_m2 = None if area is None else round(float(area))
    hierarchy_doctype = {
        1: "Governorate", 2: "District", 3: "Municipality",
        4: "Village", 5: "Community",
    }.get(int(level))
    if hierarchy_doctype and hasattr(doc, "linked_hierarchy_doctype") \
            and not doc.get("linked_hierarchy") \
            and frappe.db.exists(hierarchy_doctype, pcode):
        doc.linked_hierarchy_doctype = hierarchy_doctype
        doc.linked_hierarchy = pcode
    if shapely and record.get("geom_full") is not None:
        # Replace geometries child rows (full + simplified).
        doc.set("geometries", [])
        for label, geom in (("full", record["geom_full"]),
                            ("simplified", record.get("geom_simplified"))):
            if geom is None:
                continue
            child = {
                "precision": label,
                "srid": 4326,
                "point_count": (sum(1 for _ in getattr(geom, 'exterior', []).coords)
                                if geom.geom_type == "Polygon"
                                else 0),
                "geom_wkb_hex": _wkb_hex(geom),
            }
            try:
                geom_meta = frappe.get_meta("Admin Boundary Geom")
                supports_geojson = geom_meta.has_field("geom_geojson")
            except Exception:
                supports_geojson = False
            if store_geojson and supports_geojson and (
                    label == "simplified" or record.get("geom_simplified") is None):
                child["geom_geojson"] = json.dumps(
                    shapely.geometry.mapping(geom), separators=(",", ":"), ensure_ascii=False)
            doc.append("geometries", child)
    doc.flags.ignore_permissions = True
    doc.save(ignore_permissions=True)
    return True


def _upsert_gazetteer(dataset: str, record: dict) -> bool:
    """Insert or update one coordinate-bearing gazetteer feature."""
    lat = record.get("latitude")
    lon = record.get("longitude")
    if lat is None or lon is None:
        return False
    if record.get("source_id"):
        key = {"dataset": dataset, "source_id": record["source_id"]}
    else:  # Float columns keep nine decimals
        key = {"dataset": dataset, "latitude": round(lat, 9), "longitude": round(lon, 9),
               "name_en": record.get("name_en")}
    existing = frappe.db.exists("Gazetteer Place", key)
    doc = frappe.get_doc("Gazetteer Place", existing) if existing else frappe.new_doc("Gazetteer Place")
    doc.dataset = dataset
    for k in ("feature_code", "pcode", "name_en", "name_ar", "asciiname",
              "admin1_pcode", "admin2_pcode", "latitude", "longitude",
              "elevation_m", "population", "cc2", "timezone",
              "modification_date", "source_id", "country"):
        if record.get(k) is not None:
            setattr(doc, k, record[k])
    doc.flags.ignore_permissions = True
    doc.save(ignore_permissions=True)
    return True


# ---------------------------------------------------------------------------
# Main background job
# ---------------------------------------------------------------------------

def _set_status(doc, **kw):
    for k, v in kw.items():
        setattr(doc, k, v)
    doc.db_update()
    frappe.db.commit()


def import_boundary_job(dataset_name: str, file_path_str: str, is_gazetteer: bool = False):
    """Long-running RQ worker entry point.

    Parameters
    ----------
    dataset_name : str
        Name of the Boundary Dataset DocType (already saved with
        import_status='Queued').
    file_path_str : str
        Absolute path to the saved upload on disk.
    is_gazetteer : bool
        If True the file is treated as a point gazetteer (Gazetteer Place);
        otherwise it is polygon/multipolygon (Admin Boundary).
    """
    ok, missing = deps_ok()
    if not ok:
        doc = frappe.get_doc("Boundary Dataset", dataset_name)
        _set_status(doc, import_status="Failed",
                    import_log="Missing Python packages: " + ", ".join(missing)
                    + ". Install with ./env/bin/pip install pyogrio shapely pyproj")
        return
    file_path = Path(file_path_str)
    doc = frappe.get_doc("Boundary Dataset", dataset_name)
    # A folder of its own: two imports may run at the same time.
    workdir = Path(tempfile.mkdtemp(prefix="extract-", dir=file_path.parent))
    try:
        _set_status(doc, import_status="Running", import_progress=0, import_log="")
        level = int(doc.level or 0)
        data_file = _file_for_level(_extract_if_zip(file_path, workdir), level)
        encoding = doc.encoding or "utf-8"
        batch_size = max(50, int(doc.import_batch_size or 500))
        store_geojson = bool(getattr(doc, "store_geojson", 1))
        by_code, by_name = _country_lookup()
        dataset_countries = _country_candidates_from_dataset(dataset_name, by_code)
        only_country = by_code[dataset_countries[0]] if len(dataset_countries) == 1 else None
        total_estimate = _estimate_feature_count(data_file, encoding)
        count = processed = unnamed = repeated = 0
        codes = set()
        source_level = None

        for feat in _iter_features(data_file, encoding, batch_size):
            processed += 1
            props = {k.lower(): v for k, v in (feat["properties"] or {}).items()}
            country = _source_country(props, by_code, by_name) or only_country
            if is_gazetteer:
                record = _gazetteer_record(props, feat["geometry"])
                saved = _upsert_gazetteer(dataset_name, {**record, "country": country}) if record else False
            else:
                source_level = _source_level(props)
                record = _polygon_record(props, feat["geometry"], level if source_level is None else source_level,
                                         float(doc.simplification_tolerance_m or 0))
                if record:
                    record["country"] = country
                    feature_level = feature_hierarchy_level(record, level)
                    if feature_level == 0:
                        record.setdefault("name_en", country)
                    if not record.get("pcode"):
                        record["pcode"] = _derived_pcode(
                            feature_level, record.get("name_en") or record.get("name_ar"), record["geom_full"].bounds)
                    repeated += record["pcode"] in codes
                    codes.add(record["pcode"])
                saved = bool(record) and _upsert_admin_boundary(dataset_name, feature_level, record, store_geojson)
            if saved:
                count += 1
                unnamed += not (record.get("name_en") or record.get("name_ar"))
            if processed % batch_size == 0:
                _require_names(count, unnamed, props)
                _set_status(
                    doc,
                    import_progress=_progress_percent(processed, total_estimate),
                    feature_count=count,
                    last_processed_offset=processed,
                )
        if not count:
            raise ValueError(f"No usable feature in {data_file.name} ({processed} read).")
        _require_names(count, unnamed, props)
        notes = [f"Imported {count} features from {data_file.name}"]
        if processed > count:
            notes.append(f"{processed - count} had no usable geometry or position")
        if unnamed:
            notes.append(f"{unnamed} have no name")
        if repeated:
            notes.append(f"{repeated} repeated the code of an earlier feature and replaced it")
        if source_level not in (None, level):
            notes.append(f"the file describes level {source_level} and was stored as level {level}")
        # Done: bump index_version so STRtree caches invalidate.
        doc.reload()
        doc.db_set({
            "import_status": "Complete",
            "feature_count": count,
            "import_progress": 100,
            "imported_at": frappe.utils.now(),
            "index_version": (doc.index_version or 0) + 1,
            "import_log": "; ".join(notes),
            "last_processed_offset": processed,
        }, update_modified=False)
        frappe.db.commit()
    except Exception as e:
        frappe.db.rollback()
        try:
            doc = frappe.get_doc("Boundary Dataset", dataset_name)
            _set_status(doc, import_status="Failed", import_log=f"{type(e).__name__}: {e}")
        except Exception:
            pass
        raise
    finally:
        # The upload itself stays for audit, under the site's private files.
        shutil.rmtree(workdir, ignore_errors=True)


def _require_names(count: int, unnamed: int, props: dict) -> None:
    """Stop an import that reads no name at all instead of calling it complete."""
    if count and unnamed == count:
        raise ValueError(
            "No column with names was recognised. Rename one to name_en or name_ar. "
            f"Columns of this file: {', '.join(sorted(props)) or 'none'}"
        )


def _gazetteer_record(props: dict, geom) -> dict | None:
    """One gazetteer row, or None without a position."""
    record = _read_fields(props, GAZETTEER_FIELDS)
    try:
        record["latitude"], record["longitude"] = float(record["latitude"]), float(record["longitude"])
    except (KeyError, ValueError):
        if geom is None or geom.is_empty:
            return None
        point = geom.representative_point()
        record["latitude"], record["longitude"] = point.y, point.x
    _check_degrees((record["longitude"], record["latitude"]) * 2)
    return record


def _polygon_record(props: dict, geom, level: int, tolerance_m: float) -> dict | None:
    """One Admin Boundary row, or None if the feature is not an area."""
    if not shapely:
        raise RuntimeError("shapely required for polygon import")
    if geom is not None and not geom.is_valid:
        geom = make_valid(geom)
    if geom is not None and geom.geom_type == "GeometryCollection":  # areas and stray lines after a repair
        geom = unary_union([part for part in geom.geoms if part.geom_type in ("Polygon", "MultiPolygon")])
    if geom is None or geom.is_empty or geom.geom_type not in ("Polygon", "MultiPolygon"):
        return None
    bounds = geom.bounds
    _check_degrees(bounds)
    record = _read_fields(props, POLYGON_FIELDS, level)
    if any(column in props for column in POLYGON_FIELDS["osm_admin_level"]):
        record.setdefault("osm_admin_level", None)  # present but empty: the level is unknown
    point = geom.representative_point()
    record.update({
        "centroid_lat": point.y,
        "centroid_lon": point.x,
        "bbox": ",".join(f"{value:.6f}" for value in bounds),
        "bbox_min_lon": bounds[0],
        "bbox_min_lat": bounds[1],
        "bbox_max_lon": bounds[2],
        "bbox_max_lat": bounds[3],
        "area_m2": _area_m2(geom, point),
        "geom_full": geom,
    })
    if tolerance_m > 0:
        record["geom_simplified"] = geom.simplify(tolerance_m / 111320.0, preserve_topology=True)
    return record


def _area_m2(geom, centre) -> float | None:
    """Area in square metres, in an equidistant projection around the feature."""
    if not pyproj:
        return None
    try:
        local = pyproj.Proj(proj="aeqd", lat_0=centre.y, lon_0=centre.x, datum="WGS84", units="m")
        to_local = pyproj.Transformer.from_proj(pyproj.CRS.from_epsg(4326), local, always_xy=True).transform
        return sh_transform(to_local, geom).area
    except Exception:
        return None


def _map_country_label(name_en, name_ar, by_code: dict, by_name: dict):
    """Map a level-0 label (English or Arabic) to an existing Country name.

    Nothing is created here: an unmappable label is reported as unresolved
    so the operator can add the Country row first. ``by_code``/``by_name``
    come from :func:`_country_lookup`.
    """
    from siraj_research.geo_hierarchy import _reference_country_code
    for value in (name_en, name_ar):
        text = str(value or "").strip()
        if not text:
            continue
        hit = _resolve_country_name(text, by_code, by_name)
        if hit:
            return hit
        code = _reference_country_code(text)
        if code:
            return by_code.get(str(code).upper())
    return None


def _partition_country_for_remainder(dataset: str, by_code: dict, established: set) -> str | None:
    """Country for rows a two-country extract must contain by construction.

    A dataset code like ``OSM-IL-PS`` lists the only two ISO countries its
    extract can contain. When exactly one of the two is already
    established for some rows and the other appears nowhere, every still
    unresolved row belongs to the missing country — the dataset's own
    name is the authority, and no level-0 polygon is required on that
    side (Gaza/West Bank ship no country polygon in this extract).

    Single-country or world datasets, both countries already present, and
    neither present all return ``None`` so the evidence passes stay in
    charge.
    """
    tokens = _country_candidates_from_dataset(dataset, by_code)
    if len(tokens) != 2:
        return None
    names = {by_code[token] for token in tokens}
    seen = names & established
    missing = names - established
    if len(seen) == 1 and len(missing) == 1:
        return missing.pop()
    return None


def repair_dataset_countries(dataset: str) -> dict:
    """Re-derive ``Admin Boundary.country`` with a four-pass repair.

    The polygon importer trusts a ``country``/``cc``/ISO property when the
    source file carries one, and because ``country`` is ``set_only_once``,
    a wrong value stamped by an early import can never be corrected by
    re-importing. This repair re-derives every row of the dataset:

    1. level-0 rows resolve their own bilingual label;
    2. other rows inherit from the smallest level-0 polygon containing
       their centroid;
    3. spatial containment inheritance (district over village, ...);
    4. the dataset partition: for a two-country code (``OSM-IL-PS``),
       whatever the spatial passes could not place belongs to the
       dataset's second declared country by construction — this is what
       clears a stale default on the side with no level-0 polygon;
    5. hierarchy-link evidence and further containment iterate to a
       fixpoint for datasets the partition rule does not cover.

    Rows that still cannot be mapped are left untouched and reported as
    ``unresolved`` with a name sample. ``methods`` reports how many rows
    each pass resolved, and ``index_version`` is bumped so live resolver
    caches (keyed by dataset + version) reload the repaired rows.
    """
    if frappe is None:
        raise RuntimeError("bench required")
    if shapely is None:
        raise RuntimeError("shapely is required to repair countries")

    # Geometry for every row: pass A needs the level-0 set, pass B needs
    # containment by rows this run has already resolved (districts cover
    # their villages even when no level-0 polygon exists).
    geom_by_name: dict = {}
    for row in frappe.db.sql(
            """SELECT ag.parent, ag.`geom_wkb_hex`
               FROM `tabAdmin Boundary Geom` ag
               JOIN `tabAdmin Boundary` ab ON ab.name = ag.parent
               WHERE ag.`precision` = 'full' AND ab.dataset = %s""",
            (dataset,), as_dict=True):
        try:
            geom = shapely.wkb.loads(bytes.fromhex(row.geom_wkb_hex))
        except Exception:
            continue
        if geom is not None and not geom.is_empty:
            geom_by_name[row.parent] = geom
    by_code, by_name = _country_lookup()
    targets = frappe.db.sql(
        """SELECT name, level, pcode, name_en, name_ar, centroid_lat, centroid_lon,
                  country, linked_hierarchy_doctype, linked_hierarchy
           FROM `tabAdmin Boundary` WHERE dataset = %s""",
        (dataset,), as_dict=True)
    l0 = [(geom_by_name[r.name], r) for r in targets
          if int(r.level or 0) == 0 and r.name in geom_by_name]

    def _point(row):
        from siraj_research.utils.coordinates import usable_pair

        # A stored centroid counts only when it is a usable pair; the unset (0, 0) falls
        # through to the polygon's own centroid, never to a null-island point.
        pair = usable_pair(row.centroid_lat, row.centroid_lon)
        if pair is not None:
            return shapely.geometry.Point(pair[1], pair[0])
        geom = geom_by_name.get(row.name)
        return geom.centroid if geom is not None else None

    resolved: dict = {}
    methods: dict = {}

    def _mark(row, value, method):
        resolved[row.name] = value
        methods[method] = methods.get(method, 0) + 1

    # Pass A1: level-0 rows resolve their own bilingual label.
    for row in targets:
        if int(row.level or 0) == 0 and row.name not in resolved:
            value = _map_country_label(row.name_en, row.name_ar, by_code, by_name)
            if value:
                _mark(row, value, "level0_label")
    # Pass A2: other rows inherit from the smallest level-0 polygon that
    # contains their centroid.
    for row in targets:
        if row.name in resolved:
            continue
        pt = _point(row)
        if pt is None:
            continue
        best = None
        best_area = None
        for geom, l0row in l0:
            if geom.contains(pt):
                area = geom.area
                if best_area is None or area < best_area:
                    best_area, best = area, l0row
        if best is not None:
            value = _map_country_label(best.name_en, best.name_ar, by_code, by_name)
            if value:
                _mark(row, value, "level0_contains")

    # Pass B (spatial): inherit from the smallest already-resolved polygon
    # that contains the centroid. Run once before any hierarchy evidence so
    # containment — not stored links — decides the border-strip rows.
    hierarchy_doctypes = {1: "Governorate", 2: "District", 3: "Municipality",
                          4: "Village", 5: "Community"}

    def _inherit_containment(method: str) -> bool:
        changed = False
        resolved_geoms = [(geom_by_name[r.name], resolved[r.name])
                          for r in targets
                          if r.name in resolved and r.name in geom_by_name]
        if not resolved_geoms:
            return False
        for row in targets:
            if row.name in resolved:
                continue
            pt = _point(row)
            if pt is None:
                continue
            best = None
            best_area = None
            for geom, value in resolved_geoms:
                if geom.contains(pt):
                    area = geom.area
                    if best_area is None or area < best_area:
                        best_area, best = area, value
            if best is not None:
                _mark(row, best, method)
                changed = True
        return changed

    _inherit_containment("contains_resolved")

    # Dataset partition: every row the spatial passes could not place
    # belongs, by construction, to the dataset's second declared country
    # (the first being the only one established so far). This is what
    # finally replaces the stale 'United States' default on the side of
    # the extract that ships no level-0 polygon.
    partition = _partition_country_for_remainder(dataset, by_code, set(resolved.values()))
    if partition:
        for row in targets:
            if row.name not in resolved:
                _mark(row, partition, "dataset_partition")

    # Passes C/B iterate to a fixpoint: a hierarchy link (C) or an
    # enclosing repaired polygon (B) can still fill anything left — e.g.
    # datasets whose code names no countries.
    for _round in range(4):
        changed = False
        # Pass C: the row's own hierarchy record already carries a valid
        # Country link (dynamic link or same-pcode hierarchy row).
        for row in targets:
            if row.name in resolved:
                continue
            candidates = []
            if row.linked_hierarchy and row.linked_hierarchy_doctype:
                candidates.append((row.linked_hierarchy_doctype, row.linked_hierarchy))
            doctype = hierarchy_doctypes.get(int(row.level or 0))
            if doctype and row.pcode:
                candidates.append((doctype, row.pcode))
            for doctype, docname in candidates:
                value = frappe.db.get_value(doctype, docname, "country")
                if value:
                    _mark(row, value, "hierarchy")
                    changed = True
                    break
        if _inherit_containment("contains_resolved"):
            changed = True
        if not changed:
            break

    updated = 0
    per_country: dict = {}
    unresolved_names = []
    for row in targets:
        value = resolved.get(row.name)
        if not value:
            unresolved_names.append(row.name)
            continue
        per_country[value] = per_country.get(value, 0) + 1
        if (row.country or None) != value:
            # ``country`` is set_only_once in the UI; a data repair goes
            # through db.set_value, which bypasses that validation.
            frappe.db.set_value("Admin Boundary", row.name, "country", value,
                                update_modified=False)
            updated += 1
    current = int(frappe.db.get_value("Boundary Dataset", dataset, "index_version") or 0)
    frappe.db.set_value("Boundary Dataset", dataset, "index_version",
                        current + 1, update_modified=False)
    frappe.db.commit()
    # After this, re-export the offline package (export_offline_package):
    # the browser worker embeds the same country values and would keep
    # serving the poisoned data otherwise.
    return {"dataset": dataset, "checked": len(targets),
            "updated": updated, "unresolved": len(unresolved_names),
            "unresolved_sample": unresolved_names[:10],
            "methods": methods, "countries": per_country,
            "level0_polygons": len(l0)}


def _propagate_country_evidence(rows: list, rounds: int = 4,
                                authoritative: dict | None = None) -> dict:
    """Derive countries for repair-scope rows from trusted neighbours.

    ``rows`` items are dicts with ``key`` (opaque, e.g. ``(doctype, name)``),
    ``scoped`` (True for rows whose country is suspect — auto-fill created
    or re-stamped them while the resolver was wrong), ``country`` (current
    value or None) and ``neighbor_keys`` (row keys reachable through the
    hierarchy's ancestor link fields).

    ``authoritative`` maps row keys to evidence that outranks everything
    else — typically the already-repaired boundary twin of the row
    (same P-Code, spatially re-derived). Authoritative keys become
    trusted immediately, are written when their stored value differs, and
    feed the neighbour propagation.

    Rows outside the scope with a non-empty country start out trusted.
    Scoped rows inherit a country from any trusted neighbour; once they
    have evidence-backed values they become trusted themselves, so the
    evidence walks arbitrary hops (district → municipality → village …)
    up to ``rounds`` iterations. Scoped rows without evidence are left
    out of the result — they must not be overwritten blindly.
    """
    adjacency: dict = {}
    def _link(a, b):
        adjacency.setdefault(a, set()).add(b)
        adjacency.setdefault(b, set()).add(a)
    for row in rows:
        for neighbor in row.get("neighbor_keys") or []:
            _link(row["key"], neighbor)
    trusted: dict = {}
    for row in rows:
        if not row["scoped"] and row.get("country"):
            trusted[row["key"]] = row["country"]
    by_key = {row["key"]: row for row in rows}
    derived: dict = {}
    for key, value in (authoritative or {}).items():
        if key not in by_key or not value:
            continue
        trusted[key] = value
        if (by_key[key].get("country") or None) != value:
            derived[key] = value
    for _ in range(max(1, rounds)):
        changed = False
        for row in rows:
            if not row["scoped"] or row["key"] in trusted:
                continue
            for neighbor in adjacency.get(row["key"], ()):
                if neighbor in trusted:
                    value = trusted[neighbor]
                    derived[row["key"]] = value
                    trusted[row["key"]] = value
                    changed = True
                    break
        if not changed:
            break
    return derived


def repair_hierarchy_countries(dataset: str) -> dict:
    """Fix hierarchy rows stamped by coordinate auto-fill from neighbours.

    While the resolver returned the wrong country, ``hierarchy_for_point``
    with ``create_missing`` created (or updated) hierarchy rows whose
    ``country`` link points at the wrong Country — typically ``United
    States``. The boundary-country repair trusts those rows as evidence,
    so they poison boundary rows in turn (and containment then propagates
    the wrong value to every enclosed row).

    Run **after** :func:`repair_dataset_countries`: each scoped row's
    boundary twin (same P-Code) is then authoritative evidence and wins
    outright. Remaining rows trust every real-named row with a country
    and propagate evidence over the ancestor link fields (governorate /
    district / municipality / village) to a fixpoint. Scope is
    ``source_dataset`` = the dataset or a derived ``OSM-`` name.
    Only evidence-backed values are written (via ``db.set_value`` because
    ``country`` is ``set_only_once``); rows without evidence are reported
    in ``still_suspect`` and left untouched. ``index_version`` is bumped
    so resolver caches reload.
    """
    if frappe is None:
        raise RuntimeError("bench required")
    specs = (
        ("Governorate", ()),
        ("District", ("governorate",)),
        ("Municipality", ("governorate", "district")),
        ("Village", ("governorate", "district", "municipality")),
        ("Community", ("governorate", "district", "municipality", "village")),
    )
    nodes = []
    for doctype, links in specs:
        fields = ["name", "country", "source_dataset", *links]
        for row in frappe.get_all(doctype, fields=fields, limit_page_length=0):
            name = row.get("name")
            if not name:
                continue
            scoped = bool(row.get("source_dataset") == dataset) or str(name).startswith("OSM-")
            neighbor_keys = []
            for link in links:
                parent = row.get(link)
                if parent:
                    neighbor_keys.append((link.title(), parent))
            nodes.append({"key": (doctype, name), "scoped": scoped,
                          "country": row.get("country") or None,
                          "neighbor_keys": neighbor_keys})
    # Authoritative evidence: the boundary twin (same P-Code) of each row,
    # AFTER repair_dataset_countries has re-derived it spatially. Run the
    # boundary repair first — twins read here must already be repaired.
    hierarchy_by_level = {1: "Governorate", 2: "District", 3: "Municipality",
                          4: "Village", 5: "Community"}
    authoritative: dict = {}
    scoped_keys = {node["key"] for node in nodes if node["scoped"]}
    for row in frappe.db.sql(
            """SELECT pcode, level, country FROM `tabAdmin Boundary`
               WHERE dataset = %s AND country <> '' AND pcode IS NOT NULL""",
            (dataset,), as_dict=True):
        doctype = hierarchy_by_level.get(int(row.level or 0))
        if doctype and (doctype, row.pcode) in scoped_keys:
            authoritative[(doctype, row.pcode)] = row.country
    derived = _propagate_country_evidence(nodes, authoritative=authoritative)
    updated = 0
    per_country: dict = {}
    for (doctype, name), value in sorted(derived.items()):
        per_country[value] = per_country.get(value, 0) + 1
        frappe.db.set_value(doctype, name, "country", value, update_modified=False)
        updated += 1
    still_suspect = sorted(
        f"{node['key'][0]}:{node['key'][1]}" for node in nodes
        if node["scoped"] and (node["country"] or "") == "United States"
        and node["key"] not in derived)
    current = int(frappe.db.get_value("Boundary Dataset", dataset, "index_version") or 0)
    frappe.db.set_value("Boundary Dataset", dataset, "index_version",
                        current + 1, update_modified=False)
    frappe.db.commit()
    scoped_count = sum(1 for n in nodes if n["scoped"])
    return {"dataset": dataset, "scoped_rows": scoped_count,
            "updated": updated, "countries": per_country,
            "still_suspect_sample": still_suspect[:10],
            "still_suspect": len(still_suspect)}
