# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Tests for the Natural Earth Vector integration.

Covers the catalog, the bundled 1:110m tier, pack manifest handling,
scale-tier selection, layer serving and hermetic local-mirror provisioning
(with the site paths mocked to a temp directory, so no real pack is
written during the test run).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import mock

import frappe
from frappe.tests.utils import FrappeTestCase

from siraj_research import natural_earth_vector as nev
from siraj_research.natural_earth_catalog import (
    LAYERS,
    SCALES,
    get_layer,
    layers_for_scale,
    scale_for_zoom,
)


class TestNaturalEarthCatalog(FrappeTestCase):
    def test_full_catalog_size(self):
        assert len(LAYERS) == 206, "catalog must cover the full Natural Earth GeoJSON set"

    def test_scale_counts(self):
        assert len(layers_for_scale("110m")) == 32
        assert len(layers_for_scale("50m")) == 45
        assert len(layers_for_scale("10m")) == 129

    def test_scales_declared(self):
        assert set(SCALES) == {"10m", "50m", "110m"}

    def test_every_layer_has_metadata(self):
        for name, meta in LAYERS.items():
            assert name.startswith("ne_"), name
            assert meta["scale"] in SCALES, name
            assert meta["category"] in ("cultural", "physical"), name
            assert meta["description"], name

    def test_get_layer(self):
        assert get_layer("ne_110m_land.geojson")["scale"] == "110m"
        assert get_layer("ne_does_not_exist.geojson") is None

    def test_scale_for_zoom_tiers(self):
        assert scale_for_zoom(0) == "110m"
        assert scale_for_zoom(3.99) == "110m"
        assert scale_for_zoom(4) == "50m"
        assert scale_for_zoom(6.99) == "50m"
        assert scale_for_zoom(7) == "10m"
        assert scale_for_zoom(20) == "10m"


class TestBundledTier(FrappeTestCase):
    def test_bundled_manifest_complete(self):
        manifest = nev.bundled_manifest()
        assert manifest["kind"] == "bundle"
        assert manifest["scale"] == "110m"
        layers = manifest["layers"]
        assert len(layers) == 32, "bundled tier must ship all 1:110m layers"
        for name, meta in layers.items():
            assert get_layer(name), f"bundled layer {name} not in catalog"
            assert meta["sha256"] and meta["bytes"] > 0
        assert manifest["stats"]["file_count"] == len(layers)

    def test_read_bundled_layer(self):
        text = nev.read_layer("ne_110m_land.geojson")
        assert text is not None
        geojson = json.loads(text)
        assert geojson["type"] == "FeatureCollection"
        assert len(geojson["features"]) > 0

    def test_unknown_layer_raises(self):
        try:
            nev.read_layer("ne_99m_not_a_layer.geojson")
            raise AssertionError("unknown layer must raise")
        except nev.NaturalEarthPackError:
            pass

    def test_layer_etag(self):
        etag = nev.layer_etag("ne_110m_land.geojson")
        assert etag and etag.startswith("ne-ne_110m_land.geojson:")

    def test_available_layers_110m(self):
        layers = nev.available_layers("110m")
        assert len(layers) == 32
        assert all(l["source"] == "bundle" for l in layers)


class TestManifestValidation(FrappeTestCase):
    def _base(self, **over):
        manifest = {
            "name": "natural_earth_vector",
            "scales": ["110m"],
            "source": {"repo": "r", "ref": "m", "data_version": "v", "license": "public domain"},
            "layers": {},
            "stats": {"file_count": 0, "total_bytes": 0},
        }
        manifest.update(over)
        return manifest

    def test_valid(self):
        m = self._base(layers={"ne_110m_land.geojson": {"sha256": "ab", "bytes": 1}},
                       stats={"file_count": 1, "total_bytes": 1})
        assert nev.validate_manifest(m) is m

    def test_missing_key(self):
        m = self._base()
        del m["layers"]
        try:
            nev.validate_manifest(m)
            raise AssertionError()
        except nev.NaturalEarthPackError:
            pass

    def test_bad_scale(self):
        try:
            nev.validate_manifest(self._base(scales=["99m"]))
            raise AssertionError()
        except nev.NaturalEarthPackError:
            pass

    def test_unknown_layer(self):
        try:
            nev.validate_manifest(self._base(layers={"ne_bad.geojson": {"sha256": "x"}},
                                             stats={"file_count": 1, "total_bytes": 0}))
            raise AssertionError()
        except nev.NaturalEarthPackError:
            pass

    def test_stats_mismatch(self):
        try:
            nev.validate_manifest(self._base(
                layers={"ne_110m_land.geojson": {"sha256": "ab", "bytes": 1}},
                stats={"file_count": 5, "total_bytes": 1}))
            raise AssertionError()
        except nev.NaturalEarthPackError:
            pass


class TestLocalMirrorProvisioning(FrappeTestCase):
    """Provisioning into a temp pack dir with mocked site paths."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ne-pack-test-"))
        self.site = self.tmp / "site"
        # The mirror must live inside the site (provision_pack enforces this
        # path-confinement guard), so place it under the site root.
        self.mirror = self.site / "mirror"
        (self.mirror / "geojson").mkdir(parents=True)
        self.pack = self.site / "private" / "natural_earth_vector"
        self._patches = [
            mock.patch.object(nev, "_site_root", return_value=self.site),
            mock.patch.object(nev, "pack_root", return_value=self.pack),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in self._patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _copy_bundled(self, *names):
        for name in names:
            src = nev.bundled_root() / name
            assert src.is_file(), f"bundled source missing: {name}"
            shutil.copy(src, self.mirror / "geojson" / name)

    def test_git_provision_checks_out_geojson_and_is_repeatable(self):
        upstream = self.site / "upstream"
        upstream.mkdir()
        (upstream / "geojson").mkdir()
        (upstream / "other" / "nested").mkdir(parents=True)
        (upstream / "geojson" / "ne_110m_land.geojson").write_text(
            '{"type":"FeatureCollection","features":[]}', encoding="utf-8"
        )
        (upstream / "other" / "nested" / "unneeded.json").write_text("{}", encoding="utf-8")
        subprocess.run(["git", "init", str(upstream)], check=True, capture_output=True, text=True)
        subprocess.run(
            ["git", "-C", str(upstream), "config", "user.email", "audit@example.invalid"],
            check=True, capture_output=True, text=True,
        )
        subprocess.run(
            ["git", "-C", str(upstream), "config", "user.name", "Audit Test"],
            check=True, capture_output=True, text=True,
        )
        subprocess.run(["git", "-C", str(upstream), "add", "--all"], check=True, capture_output=True, text=True)
        subprocess.run(
            ["git", "-C", str(upstream), "commit", "-m", "fixture"],
            check=True, capture_output=True, text=True,
        )

        clone = self.site / "clone-checkout"
        checked_out = nev._clone_repo(clone, str(upstream))
        self.assertTrue((checked_out / "geojson" / "ne_110m_land.geojson").is_file())
        self.assertFalse((checked_out / "other" / "nested" / "unneeded.json").exists())

        real_clone = nev._clone_repo
        with mock.patch.object(nev, "_clone_repo", side_effect=lambda dest: real_clone(dest, str(upstream))):
            for _ in range(2):
                manifest = nev.provision_pack(
                    ["110m"], layers=["ne_110m_land.geojson"], source="git_clone"
                )
                self.assertEqual(manifest["stats"]["file_count"], 1)
        self.assertEqual(list(self.pack.glob("_clone-*")), [])

    def test_provision_local_mirror(self):
        self._copy_bundled("ne_110m_land.geojson", "ne_110m_lakes.geojson")
        manifest = nev.provision_pack(
            ["110m"],
            layers=["ne_110m_land.geojson", "ne_110m_lakes.geojson"],
            source="local_mirror",
            mirror_path=str(self.mirror),
        )
        assert manifest["stats"]["file_count"] == 2
        assert (self.pack / "ne_110m_land.geojson").is_file()
        assert (self.pack / "manifest.json").is_file()

        # The pack is readable and its manifest validates.
        loaded = nev.read_manifest()
        assert loaded["stats"]["file_count"] == 2
        text = nev.read_layer("ne_110m_land.geojson")
        assert text and json.loads(text)["type"] == "FeatureCollection"

        # Offline ZIP archive compiled from the pack.
        assert nev.zip_path().is_file()

    def test_provision_skips_missing_layers(self):
        self._copy_bundled("ne_110m_land.geojson")
        manifest = nev.provision_pack(
            ["110m"],
            layers=["ne_110m_land.geojson", "ne_110m_lakes.geojson"],
            source="local_mirror",
            mirror_path=str(self.mirror),
        )
        assert manifest["stats"]["file_count"] == 1
        assert "ne_110m_lakes.geojson" in manifest["missing"]

    def test_provision_rejects_mirror_outside_site(self):
        outside = self.tmp / "elsewhere"
        outside.mkdir()
        try:
            nev.provision_pack(
                ["110m"],
                layers=["ne_110m_land.geojson"],
                source="local_mirror",
                mirror_path=str(outside),
            )
            raise AssertionError("mirror outside the site must be rejected")
        except nev.NaturalEarthPackError:
            pass

    def test_provision_rejects_layer_symlink_outside_mirror(self):
        outside = self.tmp / "outside.geojson"
        outside.write_text('{"private":"must not be copied"}', encoding="utf-8")
        layer_link = self.mirror / "geojson" / "ne_110m_land.geojson"
        layer_link.symlink_to(outside)

        with self.assertRaises(nev.NaturalEarthPackError):
            nev.provision_pack(
                ["110m"],
                layers=["ne_110m_land.geojson"],
                source="local_mirror",
                mirror_path=str(self.mirror),
            )

    def test_provision_empty_result_raises(self):
        try:
            nev.provision_pack(
                ["110m"],
                layers=["ne_110m_land.geojson"],
                source="local_mirror",
                mirror_path=str(self.mirror),
            )
            raise AssertionError("no provisionable layers must raise")
        except nev.NaturalEarthPackError:
            pass


class TestScaleFallback(FrappeTestCase):
    def test_falls_back_to_available_tier(self):
        with mock.patch.object(nev, "available_scales", return_value=["110m"]):
            assert nev.scale_for_zoom_with_fallback(8) == "110m"
        with mock.patch.object(nev, "available_scales",
                               return_value=["110m", "50m"]):
            assert nev.scale_for_zoom_with_fallback(8) == "50m"
            assert nev.scale_for_zoom_with_fallback(2) == "110m"


class TestApiEndpoints(FrappeTestCase):
    def test_layer_endpoint_serves_bundled(self):
        from siraj_research.api.natural_earth_vector import layer
        resp = layer("ne_110m_land.geojson")
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        geojson = json.loads(body)
        assert geojson["type"] == "FeatureCollection"

    def test_layer_endpoint_404_unknown(self):
        from siraj_research.api.natural_earth_vector import layer
        resp = layer("ne_99m_missing.geojson")
        assert resp.status_code == 404

    def test_catalog_endpoint(self):
        from siraj_research.api.natural_earth_vector import catalog
        data = catalog()
        assert data["layer_count"] == 206
        assert "110m" in data["available_scales"]

    def test_index_endpoint(self):
        from siraj_research.api.natural_earth_vector import index
        data = index("110m")
        assert data["count"] == 32

    def test_provision_endpoint_requires_admin(self):
        from siraj_research.api.natural_earth_vector import provision
        try:
            frappe.set_user("Guest")
            with self.assertRaises(frappe.PermissionError):
                provision()
        finally:
            frappe.set_user("Administrator")


class TestDocTypeController(FrappeTestCase):
    def test_pack_status_and_provision_require_exact_document_write(self):
        from siraj_research.siraj_research.doctype.natural_earth_vector_pack import (
            natural_earth_vector_pack,
        )

        pack_doc = mock.MagicMock(doctype="Natural Earth Vector Pack")
        checks = []

        def has_permission(doctype, ptype="read", doc=None, **kwargs):
            checks.append((doctype, ptype, doc))
            if doc is None:
                return ptype == "write"
            return ptype == "read"

        with mock.patch.object(frappe, "has_permission", side_effect=has_permission), \
             mock.patch.object(frappe, "get_doc", return_value=pack_doc), \
             mock.patch.object(nev, "pack_stats") as pack_stats, \
             mock.patch.object(nev, "provision_pack") as provision_pack:
            for method in (
                natural_earth_vector_pack.refresh_status,
                natural_earth_vector_pack.run_provision,
            ):
                with self.assertRaises(frappe.PermissionError):
                    method("PACK-ROW")

        self.assertIn(("Natural Earth Vector Pack", "read", pack_doc), checks)
        self.assertIn(("Natural Earth Vector Pack", "write", pack_doc), checks)
        pack_stats.assert_not_called()
        provision_pack.assert_not_called()

    def test_legacy_provision_endpoint_cannot_run_synchronously(self):
        from siraj_research.api import natural_earth_vector

        previous_user = frappe.session.user
        try:
            frappe.set_user("Administrator")
            with (
                mock.patch.object(frappe, "has_permission", return_value=True),
                mock.patch.object(nev, "provision_pack") as provision_pack,
            ):
                with self.assertRaises(frappe.ValidationError):
                    natural_earth_vector.provision()
            provision_pack.assert_not_called()
        finally:
            frappe.set_user(previous_user)

    def test_run_provision_enqueues_long_worker(self):
        from siraj_research.siraj_research.doctype.natural_earth_vector_pack import (
            natural_earth_vector_pack,
        )

        pack_doc = mock.MagicMock(doctype="Natural Earth Vector Pack")
        pack_doc.name = "PACK-QUEUE"
        pack_doc.status = "Empty"
        pack_doc.scale_110m = 1
        pack_doc.scale_50m = 0
        pack_doc.scale_10m = 0
        pack_doc.layers_json = ""
        pack_doc.source = "git_clone"
        pack_doc.mirror_path = ""

        with (
            mock.patch.object(frappe, "has_permission", return_value=True),
            mock.patch.object(frappe, "get_doc", return_value=pack_doc),
            mock.patch.object(frappe, "enqueue") as enqueue,
        ):
            result = natural_earth_vector_pack.run_provision("PACK-QUEUE")

        self.assertTrue(result["queued"])
        self.assertEqual(result["status"], "Provisioning")
        self.assertEqual(result["job_id"], "siraj-natural-earth-vector-pack:PACK-QUEUE")
        self.assertEqual(pack_doc.status, "Provisioning")
        enqueue.assert_called_once()
        method = enqueue.call_args.args[0]
        args = enqueue.call_args.kwargs
        self.assertIs(method, natural_earth_vector_pack._run_provision_job)
        self.assertEqual(args["queue"], "long")
        self.assertEqual(args["timeout"], 6 * 60 * 60)
        self.assertTrue(args["deduplicate"])
        self.assertTrue(args["enqueue_after_commit"])
        self.assertEqual(args["scales"], ["110m"])
        self.assertIsNone(args["layers"])
        pack_doc.save.assert_called_once_with(ignore_permissions=True)

    def test_get_provision_status_requires_writable_pack(self):
        from siraj_research.siraj_research.doctype.natural_earth_vector_pack import (
            natural_earth_vector_pack,
        )

        pack_doc = mock.MagicMock(doctype="Natural Earth Vector Pack")
        pack_doc.status = "Failed"
        pack_doc.message = "Provisioning failed"
        with (
            mock.patch.object(frappe, "has_permission", return_value=True),
            mock.patch.object(frappe, "get_doc", return_value=pack_doc),
        ):
            result = natural_earth_vector_pack.get_provision_status("PACK-QUEUE")
        self.assertEqual(result, {"status": "Failed", "message": "Provisioning failed"})

    def test_get_catalog_layers(self):
        from siraj_research.siraj_research.doctype.natural_earth_vector_pack.natural_earth_vector_pack import (
            get_catalog_layers,
        )
        layers = get_catalog_layers("110m")
        assert len(layers) == 32
        assert all(l["scale"] == "110m" for l in layers)

    def test_doctype_registered(self):
        if not frappe.db.exists("DocType", "Natural Earth Vector Pack"):
            return  # not migrated on this site; nothing to assert
        doc = frappe.get_doc({
            "doctype": "Natural Earth Vector Pack",
            "source": "local_mirror",
            "scale_110m": 1,
        })
        doc.insert(ignore_permissions=True)
        self.addCleanup(lambda: frappe.delete_doc(
            "Natural Earth Vector Pack", doc.name, force=1, ignore_permissions=True
        ) if frappe.db.exists("Natural Earth Vector Pack", doc.name) else None)
        assert doc.name
