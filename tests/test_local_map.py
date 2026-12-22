"""The map that the bench draws itself: without tiles, a database or a connection."""

import io
import math

import pytest

from tests._network import load

Image = pytest.importorskip("PIL.Image")


@pytest.fixture
def local_map(monkeypatch, tmp_path):
    return load(monkeypatch, "local_map", site=tmp_path)


def colour_at(module, zoom, lat, lon):
    """The colour of the drawn map at a point."""
    n = 1 << zoom
    x = (lon + 180) / 360 * n
    y = (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    image = Image.open(io.BytesIO(module.draw(zoom, int(x), int(y)))).convert("RGB")
    assert image.size == (510, 510)
    return image.getpixel((int(x % 1 * 510), int(y % 1 * 510)))


@pytest.mark.parametrize(("lat", "lon", "land"), [
    (33.0, 44.0, True), (52.4, 5.6, True), (-25.0, 134.0, True),  # Iraq, the Netherlands, Australia
    (35.0, 18.0, False), (0.0, -30.0, False), (42.0, 51.0, False),  # Mediterranean, Atlantic, Caspian Sea
])
def test_land_and_sea_are_where_they_belong(local_map, lat, lon, land):
    red, _green, blue = colour_at(local_map, 5, lat, lon)
    assert (red > blue) is land


def test_every_zoom_and_the_edge_of_the_world_can_be_drawn(local_map):
    for zoom, x, y in ((0, 0, 0), (1, 1, 1), (19, 0, 0), (19, 2**19 - 1, 2**19 - 1)):
        assert local_map.draw(zoom, x, y).startswith(b"\x89PNG")


def test_names_of_the_view_the_most_important_first(local_map):
    names = [row["name_en"] for row in local_map.labels(38, 29, 49, 38, 6)]
    assert names[0] == "Iraq" and "Baghdad" in names and "Paris" not in names
    assert local_map.labels(38, 29, 49, 38, 6)[0]["name_ar"] == "العراق"
    local_map.frappe.readable = False
    with pytest.raises(local_map.frappe.PermissionError):
        local_map.labels(38, 29, 49, 38, 6)


def test_the_source_of_an_own_dataset_is_credited_as_text(local_map):
    assert local_map.attribution() == "Natural Earth"
    local_map.frappe.settings["active_boundary_dataset"] = "OSM-IQ"
    values = {"import_status": "Complete", "source": "© OpenStreetMap <b>contributors", "license_id": "ODbL 1.0"}
    local_map.frappe.db.get_value = lambda _doctype, name, fields: name == "OSM-IQ" and (
        values[fields] if isinstance(fields, str) else [values[field] for field in fields])
    assert local_map.attribution() == "Natural Earth · © OpenStreetMap &lt;b&gt;contributors (ODbL 1.0)"
