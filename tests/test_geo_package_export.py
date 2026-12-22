"""The offline map package: built once, private to the site, never of older data."""

import sys
import types
from types import SimpleNamespace

import pytest

pytest.importorskip("werkzeug")

ROW = [0, "IQ", "", "Iraq", None, [], "Iraq", "Iraq"]


@pytest.fixture()
def site(monkeypatch, tmp_path):
    stub = types.ModuleType("frappe")
    stub.whitelist = lambda *a, **k: (lambda fn: fn)
    monkeypatch.setitem(sys.modules, "frappe", stub)
    from siraj_research.api import geo_package

    site = SimpleNamespace(
        module=geo_package, may_read=True, status="Complete", request=None, form={}, response={}, builds=0,
        versions={"OSM-IQ": 3, "PLACES": 1}, polygons=[ROW], file=tmp_path / "siraj_geo_package.json",
        settings={"active_boundary": "OSM-IQ", "active_gazetteer": None})

    def throw(message, exception):
        raise exception(message)

    def build(dataset, gazetteer=None):
        site.builds += 1
        return {"etag": geo_package._etag(dataset, gazetteer), "dataset": dataset, "version": 3,
                "polygons": site.polygons, "places": []}

    monkeypatch.setattr(geo_package, "build_package", build)
    monkeypatch.setattr(geo_package, "_settings", lambda: site.settings)
    monkeypatch.setattr(geo_package, "frappe", SimpleNamespace(
        PermissionError=PermissionError, throw=throw, has_permission=lambda *a: site.may_read,
        get_site_path=lambda *parts: str(tmp_path / parts[-1]),
        get_all=lambda doctype, filters, fields: [
            {"name": name, "index_version": site.versions[name]} for name in filters["name"][1]],
        db=SimpleNamespace(get_value=lambda *a: site.status),
        request=None, form_dict=site.form, response=site.response))
    return site


def test_the_package_is_built_once_and_then_served_from_the_private_folder(site):
    first, second = site.module.current(), site.module.current()
    assert site.builds == 1
    assert first.get_json() == second.get_json()
    assert second.get_json()["polygons"] == [ROW]
    assert second.headers["Cache-Control"].startswith("private")
    assert [path.name for path in site.file.parent.iterdir()] == [site.file.name], "no drafts are left"


def test_a_client_that_has_the_package_gets_nothing_but_a_304(site):
    site.form["version"] = "OSM-IQ:3.2"
    assert site.module.current() == ""
    assert (site.response["http_status_code"], site.builds) == (304, 0)


@pytest.mark.parametrize("change", ["polygons", "places", "another dataset"])
def test_new_data_replaces_the_saved_package(site, change):
    site.settings["active_gazetteer"] = "PLACES"
    old = site.module.current().get_json()["etag"]
    if change == "another dataset":
        site.versions["OSM-NL"] = 3
        site.settings["active_boundary"] = "OSM-NL"
    else:
        site.versions["OSM-IQ" if change == "polygons" else "PLACES"] += 1
    site.form["version"] = old
    new = site.module.current().get_json()["etag"]
    assert new != old
    assert site.builds == 2


def test_the_package_needs_permission_to_read_places(site):
    site.module.current()
    site.may_read = False
    with pytest.raises(PermissionError):
        site.module.current()


def test_a_half_imported_dataset_is_not_saved(site):
    site.status = "Running"
    assert site.module.current()["polygons"] == [ROW]
    assert site.module.export_offline_package()["skipped"] == "import_in_progress"
    assert not site.file.exists()


def test_an_export_without_polygons_keeps_the_last_good_package(site):
    assert site.module.export_offline_package()["written"] is True
    saved = site.file.read_text()
    site.polygons = []
    assert site.module.export_offline_package()["skipped"] == "empty_package"
    assert site.file.read_text() == saved
