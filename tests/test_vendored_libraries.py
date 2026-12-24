"""CI audits the versions in the manifest, so they must be those of the files."""

import json
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[1] / "siraj_research" / "public" / "vendor"
FOLDERS = {"leaflet.markercluster": "leaflet-markercluster", "topojson-client": "topojson"}
# These files do not say their version. They are identical to the published ones.
SILENT = {"leaflet.markercluster": "1.5.3", "world-atlas": "2.0.2"}


def test_the_manifest_names_the_bundled_versions():
    versions = json.loads((VENDOR / "package.json").read_text())["dependencies"]
    folders = {FOLDERS.get(name, name): name for name in versions}
    assert set(folders) == {path.name for path in VENDOR.iterdir() if path.is_dir()}
    for folder, name in folders.items():
        if name in SILENT:
            assert versions[name] == SILENT[name]
            continue
        heads = [path.read_text(encoding="utf-8")[:600] for path in (VENDOR / folder).glob("*.js")]
        assert any(versions[name] in head for head in heads), name
