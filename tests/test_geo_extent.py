# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Tests for administrative selection → map extent.

The map is bidirectional: a click yields a chain, a chain yields an extent.
These tests pin the second direction — the box, the zoom, and the order in
which sources are trusted — because a wrong zoom is invisible in a unit test
but obvious to a user who selects a governorate and stares at the whole
Levant.
"""

import math
from types import SimpleNamespace

import pytest

from siraj_research.api import geo_extent as ge

PALESTINE = (34.2, 29.4, 35.9, 33.4)
RAMALLAH = (34.85, 31.83, 35.30, 32.10)


def test_parse_bbox_accepts_every_shape():
    assert ge.parse_bbox("34.2,29.4,35.9,33.4") == PALESTINE
    assert ge.parse_bbox(" 34.2 ; 29.4 ; 35.9 ; 33.4 ") == PALESTINE
    assert ge.parse_bbox("[34.2, 29.4, 35.9, 33.4]") == PALESTINE
    assert ge.parse_bbox((34.2, 29.4, 35.9, 33.4)) == PALESTINE


def test_parse_bbox_rejects_junk_and_degenerate_boxes():
    for junk in (None, "", "1,2,3", "a,b,c,d", (0, 0, 0, 0), (0, 0), 42,
                 "10,10,10,20", "200,10,210,20"):
        assert ge.parse_bbox(junk) is None, junk


def test_parse_bbox_normalises_reversed_input():
    assert ge.parse_bbox("35.9,33.4,34.2,29.4") == PALESTINE


def test_bbox_from_row_prefers_columns_over_text():
    row = {"bbox": "0,0,1,1", "bbox_min_lon": "1", "bbox_min_lat": "2",
           "bbox_max_lon": "3", "bbox_max_lat": "4"}
    assert ge.bbox_from_row(row) == (1.0, 2.0, 3.0, 4.0)
    assert ge.bbox_from_row({"bbox": "1,2,3,4"}) == (1.0, 2.0, 3.0, 4.0)
    assert ge.bbox_from_row({"bbox": ""}) is None
    assert ge.bbox_from_row(SimpleNamespace(bbox="1,2,3,4", bbox_min_lon=None)) == (1.0, 2.0, 3.0, 4.0)


def test_zoom_grows_as_the_box_shrinks():
    country = ge.zoom_for_bbox(PALESTINE)
    governorate = ge.zoom_for_bbox(RAMALLAH)
    town = ge.zoom_for_bbox((34.95, 31.89, 34.98, 31.92))
    assert country < governorate < town
    assert 5 <= country <= 9
    assert 9 <= governorate <= 12
    assert town >= 13 and town <= ge.MAX_ZOOM


def test_zoom_reacts_to_the_viewport():
    wide = ge.zoom_for_bbox(RAMALLAH, width=1600, height=1000)
    narrow = ge.zoom_for_bbox(RAMALLAH, width=400, height=300)
    assert wide >= narrow
    assert wide - narrow in (1, 2)


def test_zoom_is_clamped():
    assert ge.zoom_for_bbox((-179.9, -85, 179.9, 85)) == ge.MIN_ZOOM
    assert ge.zoom_for_bbox((34.9, 31.9, 34.9001, 31.9001)) == ge.MAX_ZOOM


def test_zoom_matches_web_mercator_pixel_geometry():
    """One degree of longitude at the equator ≈ 2^z/360 pixels x 256."""
    bbox = (0.0, -0.5, 1.0, 0.5)
    zoom = ge.zoom_for_bbox(bbox, width=512, height=512, padding=0.0)
    pixels_per_degree = 256 * (2 ** zoom) / 360
    assert 512 / pixels_per_degree >= 1.0  # the box fits
    assert 512 / pixels_per_degree < 2.0  # and does not fit twice over


def test_span_km_uses_latitude_scaled_longitude():
    span = ge.span_km((34.0, 31.0, 35.0, 32.0))
    assert span["height_km"] == pytest.approx(111.3, abs=0.2)
    assert span["width_km"] == pytest.approx(111.32 * math.cos(math.radians(31.5)), abs=0.2)


def test_extent_payload_is_leaflet_ready():
    payload = ge.extent_payload(RAMALLAH, pcode="PS-RBH", name_en="Ramallah and al-Bireh",
                                name_ar="رام الله والبيرة", level=1, country="PS")
    assert payload["found"] is True
    assert payload["bbox"] == list(RAMALLAH)
    lat, lon = payload["center"]
    assert 31.83 < lat < 32.10 and 34.85 < lon < 35.30
    assert isinstance(payload["zoom"], int)
    assert payload["source"] == "bbox"
    assert payload["span"]["width_km"] > 0


def test_country_bbox_reads_the_bundled_natural_earth_layer():
    bbox = ge.country_bbox("PS")
    assert bbox is not None
    west, south, east, north = bbox
    assert 34.0 < west < east < 36.0
    assert 29.0 < south < north < 34.0
    assert ge.country_bbox("ps") == bbox, "codes are case-insensitive"
    assert ge.country_bbox("ZZ") is None
    assert ge.country_bbox("") is None


class FakeDb:
    def __init__(self, rows, datasets=None, governorates=None, geometry=None):
        self.rows = rows
        self.datasets = datasets or {}
        self.governorates = governorates or {}
        self.geometry = geometry or {}

    def exists(self, doctype, name):
        return doctype == "Governorate" and name in self.governorates

    def get_value(self, doctype, name, fields=None, as_dict=False):
        if doctype == "Boundary Dataset":
            return self.datasets.get(name)
        if doctype == "Governorate":
            return self.governorates.get(name)
        if doctype == "Admin Boundary Geom":
            filters = name if isinstance(name, dict) else {"parent": name}
            if filters.get("precision") not in (None, "full"):
                return None
            return self.geometry.get(filters.get("parent"))
        return None


class FakeFrappe:
    def __init__(self, db, settings=None):
        self.db = db
        self.settings = settings

    def get_all(self, doctype, filters=None, fields=None, order_by=None, limit=None):
        filters = filters or {}
        if doctype == "Governorate":
            pool = list(self.db.governorates.values())
        else:
            pool = list(self.db.rows)
        rows = [row for row in pool
                if all(row.get(key) == value for key, value in filters.items())]
        return sorted(rows, key=lambda row: row.get("level") or 0, reverse=True)[:limit or 20]

    def get_single(self, doctype):
        return self.settings


def _boundary(pcode, level, bbox, dataset="SIRAJ-OFFLINE-ADMIN", **extra):
    row = {"name": pcode, "pcode": pcode, "level": level, "dataset": dataset,
           "name_en": extra.get("name_en", pcode), "name_ar": None, "country": extra.get("country"),
           "bbox": bbox, "bbox_min_lon": None, "bbox_min_lat": None,
           "bbox_max_lon": None, "bbox_max_lat": None}
    return row


def test_resolve_extent_prefers_the_active_dataset_polygon(monkeypatch):
    rows = [
        _boundary("PS", 0, "34.2,29.4,35.9,33.4"),
        _boundary("PS-RBH", 1, "34.85,31.83,35.30,32.10"),
        _boundary("PS-RBH", 1, "34.0,31.0,36.0,33.0", dataset="LEGACY"),
    ]
    fake = FakeFrappe(FakeDb(rows, datasets={"SIRAJ-OFFLINE-ADMIN": "Complete"}),
                      settings=SimpleNamespace(active_boundary_dataset="SIRAJ-OFFLINE-ADMIN"))
    monkeypatch.setattr(ge, "frappe", fake)

    extent = ge.resolve_extent("PS-RBH")
    assert extent["found"] is True
    assert extent["level"] == 1
    assert extent["source"] == "admin_boundary"
    assert extent["bbox"] == [34.85, 31.83, 35.30, 32.10]


def test_resolve_extent_falls_back_to_the_governorate_registry(monkeypatch):
    governorates = {"Ramallah and al-Bireh": {
        "name": "Ramallah and al-Bireh", "code": "PS-RBH", "pcode": "PS-RBH",
        "label_en": "Ramallah and al-Bireh", "label_ar": "رام الله والبيرة",
        "country": "Palestine", "bbox": "34.85,31.83,35.30,32.10",
        "latitude": 31.95, "longitude": 35.1}}
    fake = FakeFrappe(FakeDb([], datasets={}, governorates=governorates))
    monkeypatch.setattr(ge, "frappe", fake)

    extent = ge.resolve_extent("PS-RBH")
    assert extent["found"] is True
    assert extent["source"] == "governorate_bbox"
    assert extent["name_ar"] == "رام الله والبيرة"


def test_resolve_extent_falls_back_to_the_bundled_country_polygon(monkeypatch):
    monkeypatch.setattr(ge, "frappe", FakeFrappe(FakeDb([])))
    extent = ge.resolve_extent("PS")
    assert extent["found"] is True
    assert extent["source"] == "natural_earth"
    assert extent["level"] == 0


def test_resolve_extent_reports_a_missing_unit_instead_of_guessing(monkeypatch):
    monkeypatch.setattr(ge, "frappe", FakeFrappe(FakeDb([])))
    extent = ge.resolve_extent("PS-XXX")
    assert extent["found"] is False
    assert extent["reason"] == "no_geometry_for_code"
    assert extent["bbox"] is None

    monkeypatch.setattr(ge, "frappe", FakeFrappe(FakeDb([])))
    extend = ge.resolve_extent(None, doctype="Governorate", name="Missing")
    assert extend["found"] is False
    assert extend["reason"] == "document_not_found"


def test_resolve_extent_reads_a_selected_document(monkeypatch):
    governorates = {"Nablus": {"name": "Nablus", "code": "PS-NBS", "pcode": "PS-NBS",
                               "label_en": "Nablus", "label_ar": "نابلس",
                               "country": "Palestine", "bbox": "35.10,32.10,35.45,32.35"}}
    monkeypatch.setattr(ge, "frappe", FakeFrappe(FakeDb([], governorates=governorates)))
    extent = ge.resolve_extent(None, doctype="Governorate", name="Nablus")
    assert extent["found"] is True
    assert extent["source"] == "record_bbox"
    assert extent["pcode"] == "PS-NBS"
    assert extent["level"] == 1


# -- country: link value vs display name --------------------------------------

def test_extent_separates_the_country_link_from_its_display_name():
    """`country` is a Link; `country_name` is what a human should read.

    On site1.local the Country document for PS is named "Palestinian
    Territory, Occupied" (Frappe's list), while the chain and the pack say
    "Palestine". An extent that returned only the link value left the two
    halves of the same UI disagreeing about the country's name.
    """
    payload = ge.extent_payload(
        [35.04886, 31.46284, 35.48161, 31.74502], pcode="PS-BTH",
        name_en="Beit Laḥm", name_ar="بيت لحم", level=1,
        country="Palestinian Territory, Occupied", source="admin_boundary")

    assert payload["country"] == "Palestinian Territory, Occupied"  # link value
    assert payload["country_code"] == "PS"
    assert payload["country_name"] == "Palestine"                   # display


def test_a_country_extent_names_itself():
    payload = ge.extent_payload(PALESTINE, pcode="PS", level=0,
                                name_en="Palestine",
                                country="Palestinian Territory, Occupied")
    assert payload["country_code"] == "PS"
    assert payload["country_name"] == "Palestine"


def test_other_reference_countries_are_labelled_too():
    payload = ge.extent_payload([34.7, 31.9, 34.9, 32.2], pcode="IL-TA",
                                name_en="Tel Aviv District", level=1,
                                country="Israel")
    assert payload["country_code"] == "IL"
    assert payload["country_name"] == "Israel"


def test_an_unknown_prefix_does_not_invent_a_name():
    """The two-letter prefix is read from the P-code; the *name* is not guessed.

    An operator dataset can carry a country outside the shipped reference list,
    so the structural code is still reported — but no label is fabricated for
    a code we know nothing about.
    """
    payload = ge.extent_payload(RAMALLAH, pcode="ZZ-XX", name_en="Nowhere", level=1)
    assert payload["country"] is None
    assert payload["country_code"] == "ZZ"
    assert payload["country_name"] is None


def test_a_unit_only_the_world_pack_has_still_fits_the_map(monkeypatch):
    """Selecting a unit outside the detail pack must still focus the map.

    The world layer exists so a click in Tokyo answers; the same question then
    arrives from the form — "I picked JP-13, show me where that is" — and the
    answer has to come from the world dataset, flagged as such rather than
    passed off as the active layer's own polygon.
    """
    rows = [
        _boundary("PS-RBH", 1, "34.85,31.83,35.30,32.10"),
        _boundary("JP-13", 1, "138.94,35.53,139.92,35.90", dataset="SIRAJ-OFFLINE-WORLD"),
    ]
    datasets = {"SIRAJ-OFFLINE-ADMIN": "Complete", "SIRAJ-OFFLINE-WORLD": "Complete"}
    fake = FakeFrappe(FakeDb(rows, datasets=datasets),
                      settings=SimpleNamespace(active_boundary_dataset="SIRAJ-OFFLINE-ADMIN"))
    monkeypatch.setattr(ge, "frappe", fake)

    extent = ge.resolve_extent("JP-13")
    assert extent["found"] is True
    assert extent["level"] == 1
    assert extent["source"] == "admin_boundary_other"
    assert extent["bbox"] == [138.94, 35.53, 139.92, 35.90]
    assert extent["zoom"] >= 9


def _wkb_hex(*polygons):
    """A MultiPolygon's WKB hex, so the fit rule reads real geometry."""
    from shapely import wkb
    from shapely.geometry import MultiPolygon, Polygon

    parts = [Polygon([(w, s), (e, s), (e, n), (w, n)]) for w, s, e, n in polygons]
    return wkb.dumps(MultiPolygon(parts)).hex()


def test_a_unit_trailed_by_islands_fits_its_main_part(monkeypatch):
    """Tokyo Metropolis reaches the Ogasawara group 1 000 km south.

    Fitting its stored box put the map at zoom 4 in the middle of the Pacific,
    so a form that had just resolved "Tokyo" showed empty ocean. The main part
    is what a user means by the unit; the whole box is still reported.
    """
    rows = [_boundary("JP-13", 1, "138.9230,24.2121,153.9856,35.8773",
                      dataset="SIRAJ-OFFLINE-WORLD")]
    geometry = {"JP-13": _wkb_hex((138.923, 35.490, 139.886, 35.877),   # Honshu part
                                  (142.1, 27.0, 142.2, 27.1),           # an island
                                  (153.9, 24.2, 154.0, 24.3))}          # another
    fake = FakeFrappe(FakeDb(rows, datasets={"SIRAJ-OFFLINE-WORLD": "Complete"},
                             geometry=geometry),
                      settings=SimpleNamespace(active_boundary_dataset="SIRAJ-OFFLINE-ADMIN"))
    monkeypatch.setattr(ge, "frappe", fake)

    extent = ge.resolve_extent("JP-13")
    assert extent["found"] is True
    assert extent["fit"] == "largest_part"
    assert extent["bbox"] == [138.923, 35.49, 139.886, 35.877]
    assert extent["bbox_all"] == [138.923, 24.2121, 153.9856, 35.8773]
    assert extent["zoom"] >= 9   # downtown Tokyo, not the North Pacific
    assert extent["span"]["width_km"] < 200


def test_a_mainland_shaped_unit_keeps_its_whole_extent(monkeypatch):
    """Queensland is 12° wide because it *is* 12° wide — no trimming."""
    rows = [_boundary("AU-QLD", 1, "138.0,-29.2,153.6,-9.9")]
    geometry = {"AU-QLD": _wkb_hex((138.0, -29.2, 153.6, -10.0))}
    fake = FakeFrappe(FakeDb(rows, datasets={"SIRAJ-OFFLINE-ADMIN": "Complete"},
                             geometry=geometry),
                      settings=SimpleNamespace(active_boundary_dataset="SIRAJ-OFFLINE-ADMIN"))
    monkeypatch.setattr(ge, "frappe", fake)

    extent = ge.resolve_extent("AU-QLD")
    assert extent["fit"] == "stored"
    assert extent["bbox"] == [138.0, -29.2, 153.6, -9.9]
    assert "bbox_all" not in extent


def test_a_country_is_never_trimmed_to_its_largest_part(monkeypatch):
    """Indonesia is an archipelago; its country extent must stay an archipelago."""
    rows = [_boundary("ID", 0, "95.0,-11.0,141.0,6.1")]
    geometry = {"ID": _wkb_hex((95.0, -11.0, 106.0, 6.1), (130.0, -8.0, 141.0, 0.0))}
    fake = FakeFrappe(FakeDb(rows, datasets={"SIRAJ-OFFLINE-ADMIN": "Complete"},
                             geometry=geometry),
                      settings=SimpleNamespace(active_boundary_dataset="SIRAJ-OFFLINE-ADMIN"))
    monkeypatch.setattr(ge, "frappe", fake)

    extent = ge.resolve_extent("ID")
    assert extent["fit"] == "stored"
    assert extent["bbox"] == [95.0, -11.0, 141.0, 6.1]


def test_a_small_unit_is_not_even_asked_for_its_geometry(monkeypatch):
    """PS-RBH is 0.45° wide; the fit rule must not cost a geometry read."""
    calls = []

    class CountingDb(FakeDb):
        def get_value(self, doctype, name, fields=None, as_dict=False):
            if doctype == "Admin Boundary Geom":
                calls.append(name)
            return super().get_value(doctype, name, fields, as_dict)

    rows = [_boundary("PS-RBH", 1, "34.85,31.83,35.30,32.10")]
    fake = FakeFrappe(CountingDb(rows, datasets={"SIRAJ-OFFLINE-ADMIN": "Complete"}),
                      settings=SimpleNamespace(active_boundary_dataset="SIRAJ-OFFLINE-ADMIN"))
    monkeypatch.setattr(ge, "frappe", fake)

    extent = ge.resolve_extent("PS-RBH")
    assert extent["fit"] == "stored"
    assert extent["bbox"] == [34.85, 31.83, 35.30, 32.10]
    assert calls == []


# ---------------------------------------------------------------------------
# The endpoint the desk calls: it must answer, never 500
# ---------------------------------------------------------------------------


class _ApiFrappe(FakeFrappe):
    """The whitelisted wrapper's dependencies, without a bench."""

    PermissionError = RuntimeError

    def __init__(self, db, settings=None):
        super().__init__(db, settings)
        self.logged = []

    @staticmethod
    def has_permission(*args, **kwargs):
        return True

    @staticmethod
    def whitelist(*args, **kwargs):
        return lambda function: function

    def log_error(self, message, title=None):
        self.logged.append((title, message))

    @staticmethod
    def get_traceback():
        return "Traceback (most recent call last): ..."


@pytest.fixture()
def api(monkeypatch):
    """The whitelisted endpoints only exist when `frappe` does, so install it first."""
    import importlib
    import sys

    def make(rows=None, governorates=None):
        fake = _ApiFrappe(FakeDb(rows or [], governorates=governorates or {}),
                          settings=SimpleNamespace(active_boundary_dataset=None))
        monkeypatch.setitem(sys.modules, "frappe", fake)
        importlib.reload(ge)
        monkeypatch.setattr(ge, "frappe", fake)
        return fake

    yield make
    monkeypatch.delitem(sys.modules, "frappe", raising=False)
    importlib.reload(ge)


def test_a_selection_that_does_not_exist_is_an_answer_not_a_500(api):
    """The desk held "Governorate: IL-D" from a dataset that is gone."""
    api()
    payload = ge.admin_extent(doctype="Governorate", name="IL-D")
    assert payload["found"] is False
    assert payload["reason"] == "document_not_found"
    assert payload["bbox"] is None


def test_the_selection_may_arrive_as_one_object(api):
    """The map sends {doctype, name}; binding that to `pcode` was a 500 class."""
    api()
    payload = ge.admin_extent({"doctype": "Municipality",
                               "name": "M-IL-D-RAMAT-NEGEV-REGIONAL-COUNCIL"})
    assert payload["found"] is False
    assert payload["reason"] == "document_not_found"


def test_an_unsupported_doctype_is_refused_before_any_query(api):
    api()
    payload = ge.admin_extent(doctype="Not A Doctype", name="x")
    assert payload["reason"] == "unsupported_doctype"


def test_a_failure_inside_the_lookup_returns_its_own_diagnosis(api, monkeypatch):
    fake = api()

    def boom(*args, **kwargs):
        raise ValueError("the boundary table is unhappy")

    monkeypatch.setattr(ge, "resolve_extent", boom)
    payload = ge.admin_extent(doctype="Governorate", name="IL-D")
    assert payload["found"] is False
    assert payload["reason"] == "server_error"
    assert payload["error"]["type"] == "ValueError"
    assert "unhappy" in payload["error"]["message"]
    assert fake.logged and fake.logged[0][0] == "admin_extent", "the traceback is kept"
