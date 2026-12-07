# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""The exported package must be reachable, not merely written.

On the reference bench the export reported ``"written": true`` with 95
polygons and a 191 KB file, while ``/assets/siraj_research/data/geo-package.json``
returned 404 (the file sat behind a ``sites/assets`` link that did not expose
the new subdirectory). Writing is not serving: these tests pin the link repair
and the client-side fallback that keep a shapely-only, offline bench usable.
"""

import os
from pathlib import Path

from siraj_research.geo_assets import ensure_asset_link

ROOT = Path(__file__).resolve().parents[1]


def _bench(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A miniature bench: apps/<app>/<app>/public + sites/assets."""
    public = tmp_path / "apps" / "siraj_research" / "siraj_research" / "public"
    (public / "data").mkdir(parents=True)
    package = public / "data" / "geo-package.json"
    package.write_text('{"polygons": [1, 2]}', encoding="utf-8")
    assets = tmp_path / "sites" / "assets"
    assets.mkdir(parents=True)
    return public, assets, package


def test_missing_app_link_is_created(tmp_path):
    public, assets, package = _bench(tmp_path)
    result = ensure_asset_link(package, public, assets)

    assert result["created"] is True
    assert result["readable"] is True
    assert result["url"] == "/assets/siraj_research/data/geo-package.json"
    assert (assets / "siraj_research" / "data" / "geo-package.json").is_file()
    # the link is relative, so the bench stays movable
    assert not os.path.isabs(os.readlink(assets / "siraj_research"))


def test_existing_good_link_is_left_alone(tmp_path):
    public, assets, package = _bench(tmp_path)
    os.symlink(os.path.relpath(public, assets), assets / "siraj_research")

    result = ensure_asset_link(package, public, assets)

    assert result["created"] is False and result["repaired"] is False
    assert result["readable"] is True


def test_stale_link_is_repointed(tmp_path):
    """A link left over from another checkout silently 404s the package."""
    public, assets, package = _bench(tmp_path)
    elsewhere = tmp_path / "old" / "public"
    elsewhere.mkdir(parents=True)
    os.symlink(os.path.relpath(elsewhere, assets), assets / "siraj_research")

    result = ensure_asset_link(package, public, assets)

    assert result["repaired"] is True
    assert result["readable"] is True
    assert (assets / "siraj_research").resolve() == public.resolve()


def test_real_assets_directory_gets_the_subdirectory_link(tmp_path):
    """Bench images that copy public/ instead of linking it still work."""
    public, assets, package = _bench(tmp_path)
    real = assets / "siraj_research"
    real.mkdir()
    (real / "css").mkdir()

    result = ensure_asset_link(package, public, assets)

    assert result["repaired"] is True
    assert result["readable"] is True


def test_dangling_link_is_repaired(tmp_path):
    public, assets, package = _bench(tmp_path)
    os.symlink("../gone", assets / "siraj_research")

    result = ensure_asset_link(package, public, assets)

    assert result["readable"] is True
    assert result["repaired"] is True


def test_missing_assets_dir_is_reported_not_raised(tmp_path):
    public, _assets, package = _bench(tmp_path)

    result = ensure_asset_link(package, public, tmp_path / "nowhere")

    assert result["readable"] is False
    assert "assets directory is missing" in result["error"]


def test_file_outside_public_is_refused(tmp_path):
    public, assets, _package = _bench(tmp_path)
    outside = tmp_path / "stray.json"
    outside.write_text("{}", encoding="utf-8")

    result = ensure_asset_link(outside, public, assets)

    assert result["readable"] is False
    assert "outside the app's public directory" in result["error"]


def test_export_reports_serving_not_only_writing():
    source = (ROOT / "siraj_research/api/geo_package.py").read_text(encoding="utf-8")
    assert '"asset": _serve_check(target)' in source
    assert "def _serve_check(" in source
    assert 'get_bench_path()' in source


def test_bootstrap_mode_falls_back_to_the_api():
    """An unserved static file must not leave the map without an index."""
    client = (ROOT / "siraj_research/public/js/siraj-geo.js").read_text(encoding="utf-8")
    start = client.index("function fetchPackage(etag)")
    block = client[start:start + 700]
    assert "fetchStaticPackage(etag).catch(() => fetchApiPackage(etag))" in block
    assert "fetchApiPackage(etag).catch(() => fetchStaticPackage(etag))" in block
