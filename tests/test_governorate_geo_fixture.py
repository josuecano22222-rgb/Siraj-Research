# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Tests for the governorate geo fixture loader (core install data).

Covers the install-time contract: the loader fills empty rows, is idempotent
(second run changes nothing), leaves unmatched codes untouched, respects
source-scale precedence (never overwrites imported; finer replaces coarser),
and the shipped fixture is schema-valid with every code present in the
Governorate seed.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from siraj_research.setup.governorate_geo_fixture import (
    FIXTURE_PATH,
    FIXTURE_REQUIRED_KEYS,
    FIXTURE_SOURCE_KIND,
    load_fixture,
    load_governorate_geo_fixture,
)

SEED_PATH = (
    Path(__file__).resolve().parent.parent
    / "siraj_research"
    / "setup"
    / "reference_data"
    / "governorates.json"
)


def _row(code, country="US", lat=0.0, lon=0.0, bbox=None, source_kind=None,
         source_scale=None, source_dataset=None, source_feature_id=None,
         antimeridian=0, zero_confirmed=0):
    """A Governorate row dict mirroring the fields the loader reads."""
    return {
        "code": code, "country": country, "latitude": lat, "longitude": lon,
        "bbox": bbox, "coordinate_origin_confirmed": zero_confirmed,
        "source_kind": source_kind, "source_dataset": source_dataset,
        "source_scale": source_scale, "source_feature_id": source_feature_id,
        "antimeridian_crossing": antimeridian,
    }


def _entry(code, scale="10m", antimeridian=0):
    return {
        "code": code, "latitude": 1.0, "longitude": 2.0,
        "bbox": "1.0,1.0,2.0,2.0", "antimeridian_crossing": antimeridian,
        "source_kind": FIXTURE_SOURCE_KIND,
        "source_dataset": f"Natural Earth {scale} admin_1_states_provinces",
        "source_scale": scale, "source_feature_id": f"FID-{scale}-{code}",
    }


class _FixtureFile:
    """Context manager that writes a fixture list to a temp JSON file."""

    def __init__(self, entries):
        self.entries = entries
        self._tmp = None

    def __enter__(self):
        self._tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8")
        json.dump(self.entries, self._tmp, ensure_ascii=False)
        self._tmp.close()
        return self._tmp.name

    def __exit__(self, *exc):
        Path(self._tmp.name).unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# A. Fixture schema (the shipped fixture)
# ---------------------------------------------------------------------------

class TestFixtureSchema(unittest.TestCase):
    def test_fixture_file_exists_and_is_array(self):
        self.assertTrue(FIXTURE_PATH.is_file(), f"fixture missing: {FIXTURE_PATH}")
        entries = load_fixture()
        self.assertIsInstance(entries, list)
        self.assertGreater(len(entries), 0)

    def test_every_entry_has_required_keys(self):
        for entry in load_fixture():
            for key in FIXTURE_REQUIRED_KEYS:
                self.assertIn(key, entry, f"entry {entry.get('code')} missing {key}")

    def test_entry_values_are_well_formed(self):
        for entry in load_fixture():
            self.assertIn(entry["source_scale"], {"10m", "50m", "110m"})
            self.assertEqual(entry["source_kind"], FIXTURE_SOURCE_KIND)
            self.assertIsInstance(entry["latitude"], (int, float))
            self.assertIsInstance(entry["longitude"], (int, float))
            # bbox is "W,S,E,N"
            parts = entry["bbox"].split(",")
            self.assertEqual(len(parts), 4, entry["bbox"])
            w, s, e, n = (float(p) for p in parts)
            self.assertLessEqual(w, e)
            self.assertLessEqual(s, n)
            self.assertIn(entry["antimeridian_crossing"], (0, 1))
            self.assertTrue(entry["source_feature_id"])

    def test_no_zero_pair_in_fixture(self):
        # The fixture must never carry a 0/0 coordinate (that is unset).
        for entry in load_fixture():
            self.assertFalse(
                entry["latitude"] == 0.0 and entry["longitude"] == 0.0,
                f"zero pair in fixture: {entry['code']}")


# ---------------------------------------------------------------------------
# B. Static: every fixture code exists in the Governorate seed
# ---------------------------------------------------------------------------

class TestFixtureCodesInSeed(unittest.TestCase):
    def test_every_fixture_code_is_a_seed_code(self):
        seed_codes = {row["code"] for row in json.loads(SEED_PATH.read_text())}
        fixture_codes = {entry["code"] for entry in load_fixture()}
        self.assertTrue(fixture_codes, "fixture is empty")
        missing = fixture_codes - seed_codes
        self.assertFalse(missing, f"fixture codes not in seed: {sorted(missing)[:20]}")

    def test_fixture_codes_are_unique(self):
        codes = [e["code"] for e in load_fixture()]
        self.assertEqual(len(codes), len(set(codes)), "duplicate codes in fixture")


# ---------------------------------------------------------------------------
# C. Loader behavior (pure-Python, injected rows + apply callback)
# ---------------------------------------------------------------------------

class TestLoaderFillsEmpties(unittest.TestCase):
    def test_empty_row_is_filled(self):
        with _FixtureFile([_entry("US-MN")]) as path:
            applied = []
            report = load_governorate_geo_fixture(
                apply=lambda code, u: applied.append((code, u)),
                rows=[_row("US-MN")], fixture_path=path)
        self.assertEqual(report["filled"], 1)
        self.assertEqual(report["already_set"], 0)
        self.assertEqual(report["unmatched"], 0)
        self.assertEqual(len(applied), 1)
        code, updates = applied[0]
        self.assertEqual(code, "US-MN")
        self.assertEqual(updates["latitude"], 1.0)
        self.assertEqual(updates["source_scale"], "10m")
        self.assertEqual(updates["source_kind"], FIXTURE_SOURCE_KIND)
        self.assertEqual(updates["antimeridian_crossing"], 0)

    def test_report_reconciles(self):
        with _FixtureFile([_entry("US-MN"), _entry("ZZ-99")]) as path:
            report = load_governorate_geo_fixture(
                rows=[_row("US-MN")], fixture_path=path)
        self.assertEqual(
            report["total"],
            report["filled"] + report["already_set"] + report["unmatched"])


class TestLoaderIdempotent(unittest.TestCase):
    def test_second_run_changes_nothing(self):
        # First run fills; second run must report already_set, no new applies.
        with _FixtureFile([_entry("US-MN", scale="10m")]) as path:
            rows = [_row("US-MN")]
            first_applied = []
            r1 = load_governorate_geo_fixture(
                apply=lambda code, u: (first_applied.append((code, u)),
                                       rows.__setitem__(0, {**rows[0], **u})),
                rows=rows, fixture_path=path)
            self.assertEqual(r1["filled"], 1)

            second_applied = []
            r2 = load_governorate_geo_fixture(
                apply=lambda code, u: second_applied.append((code, u)),
                rows=rows, fixture_path=path)
        self.assertEqual(r2["filled"], 0)
        self.assertEqual(r2["already_set"], 1)
        self.assertEqual(second_applied, [])

    def test_second_run_same_scale_no_upgrade(self):
        with _FixtureFile([_entry("US-MN", scale="10m")]) as path:
            rows = [_row("US-MN", source_kind="Online", source_scale="10m",
                        lat=1.0, lon=2.0, bbox="1.0,1.0,2.0,2.0")]
            r = load_governorate_geo_fixture(rows=rows, fixture_path=path)
        self.assertEqual(r["filled"], 0)
        self.assertEqual(r["already_set"], 1)


class TestLoaderUnmatched(unittest.TestCase):
    def test_unmatched_code_is_untouched(self):
        with _FixtureFile([_entry("ZZ-99")]) as path:
            applied = []
            report = load_governorate_geo_fixture(
                apply=lambda code, u: applied.append((code, u)),
                rows=[_row("US-MN")], fixture_path=path)
        self.assertEqual(report["unmatched"], 1)
        self.assertEqual(report["filled"], 0)
        self.assertEqual(applied, [])
        self.assertIn("ZZ-99", report["unmatched_codes"])

    def test_summary_only_omits_unmatched_codes(self):
        with _FixtureFile([_entry("ZZ-99")]) as path:
            report = load_governorate_geo_fixture(
                rows=[_row("US-MN")], fixture_path=path, summary_only=True)
        self.assertNotIn("unmatched_codes", report)
        self.assertEqual(report["unmatched"], 1)


class TestLoaderPrecedence(unittest.TestCase):
    def test_never_overwrite_imported(self):
        # Row holds an imported Admin Boundary result -> fixture must not touch it.
        with _FixtureFile([_entry("US-MN", scale="10m")]) as path:
            rows = [_row("US-MN", source_kind="Imported",
                        source_scale="admin-boundary",
                        lat=5.0, lon=6.0, bbox="5.0,5.0,6.0,6.0")]
            applied = []
            r = load_governorate_geo_fixture(
                apply=lambda code, u: applied.append((code, u)),
                rows=rows, fixture_path=path)
        self.assertEqual(r["filled"], 0)
        self.assertEqual(r["already_set"], 1)
        self.assertEqual(applied, [])

    def test_finer_replaces_coarser(self):
        # Row at 110m; fixture at 10m -> upgrade.
        with _FixtureFile([_entry("US-MN", scale="10m")]) as path:
            rows = [_row("US-MN", source_kind="Online", source_scale="110m",
                        lat=1.0, lon=2.0, bbox="1.0,1.0,2.0,2.0")]
            applied = []
            r = load_governorate_geo_fixture(
                apply=lambda code, u: applied.append((code, u)),
                rows=rows, fixture_path=path)
        self.assertEqual(r["filled"], 1)
        self.assertEqual(applied[0][1]["source_scale"], "10m")

    def test_coarser_never_downgrades(self):
        # Row at 10m; fixture at 110m -> no downgrade.
        with _FixtureFile([_entry("US-MN", scale="110m")]) as path:
            rows = [_row("US-MN", source_kind="Online", source_scale="10m",
                        lat=1.0, lon=2.0, bbox="1.0,1.0,2.0,2.0")]
            r = load_governorate_geo_fixture(rows=rows, fixture_path=path)
        self.assertEqual(r["filled"], 0)
        self.assertEqual(r["already_set"], 1)

    def test_partial_row_not_upgraded(self):
        # Partial row (lat set, lon/bbox empty) -> skipped, not upgraded.
        with _FixtureFile([_entry("US-MN", scale="10m")]) as path:
            rows = [_row("US-MN", source_kind="Online", source_scale="110m",
                        lat=1.0, lon=0.0, bbox=None)]
            r = load_governorate_geo_fixture(rows=rows, fixture_path=path)
        self.assertEqual(r["filled"], 0)
        self.assertEqual(r["already_set"], 1)

    def test_zero_pair_row_is_empty_and_filled(self):
        # 0/0 with no confirmation counts as unset -> filled.
        with _FixtureFile([_entry("US-MN", scale="10m")]) as path:
            rows = [_row("US-MN", lat=0.0, lon=0.0, bbox=None)]
            applied = []
            r = load_governorate_geo_fixture(
                apply=lambda code, u: applied.append((code, u)),
                rows=rows, fixture_path=path)
        self.assertEqual(r["filled"], 1)
        self.assertEqual(len(applied), 1)

    def test_zero_pair_confirmed_is_not_overwritten_by_same_scale(self):
        # 0/0 but coordinate_origin_confirmed -> populated at rank 99 (manual)
        # -> same/coarser fixture cannot upgrade (manual is not NE-finer).
        with _FixtureFile([_entry("US-MN", scale="110m")]) as path:
            rows = [_row("US-MN", lat=0.0, lon=0.0, bbox=None,
                        source_kind="Manual", source_scale=None,
                        zero_confirmed=1)]
            r = load_governorate_geo_fixture(rows=rows, fixture_path=path)
        self.assertEqual(r["filled"], 0)
        self.assertEqual(r["already_set"], 1)


class TestLoaderByScale(unittest.TestCase):
    def test_by_scale_counts(self):
        entries = [
            _entry("US-MN", scale="10m"),
            _entry("US-CA", scale="50m"),
            _entry("US-NY", scale="110m"),
        ]
        with _FixtureFile(entries) as path:
            rows = [_row(c) for c in ("US-MN", "US-CA", "US-NY")]
            r = load_governorate_geo_fixture(rows=rows, fixture_path=path)
        self.assertEqual(r["by_scale"], {"10m": 1, "50m": 1, "110m": 1})
        self.assertEqual(r["filled"], 3)


class TestSeedWritePath(unittest.TestCase):
    """Regression for the install-hook DB write (real-bench path).

    The loader tests above pass a custom ``apply`` callback, so they never
    reach ``frappe.db.set_value``. The install hook's own write path was
    called with ``frappe.db.set(..., filters=...)`` -- but Frappe v15's
    ``Database`` has no ``set`` method (only ``set_value``), so the call
    raised during ``install-app`` and failed the Server CI job while the
    pure-Python tests stayed green. Inject a fake ``frappe`` into the
    module namespace (NOT ``sys.modules`` -- that leaks across tests) and
    pin the exact write call.
    """

    def test_seed_writes_via_set_value_not_set(self):
        from types import SimpleNamespace

        import siraj_research.setup.governorate_geo_fixture as mod

        entries = [_entry("US-MN", scale="10m"), _entry("US-CA", scale="10m")]
        rows = [_row("US-MN"), _row("US-CA")]

        set_value_calls: list[tuple] = []
        set_calls: list[tuple] = []

        class _FakeDB:
            def get_all(self, doctype, fields=None, limit_page_length=None,
                        **kwargs):
                return [dict(r) for r in rows]

            def exists(self, doctype, filters=None, **kwargs):
                return True

            def set_value(self, doctype, filters, field,
                          update_modified=True, **kwargs):
                set_value_calls.append(
                    (doctype, dict(filters), dict(field), update_modified))

            def set(self, *args, **kwargs):  # must never be called
                set_calls.append((args, kwargs))

        fake_frappe = SimpleNamespace(db=_FakeDB())
        saved = (mod.frappe, mod._HAS_FRAPPE, mod.FIXTURE_PATH)
        mod.frappe = fake_frappe
        mod._HAS_FRAPPE = True
        try:
            with _FixtureFile(entries) as path:
                mod.FIXTURE_PATH = Path(path)
                report = mod.seed_governorate_geo()
        finally:
            mod.frappe, mod._HAS_FRAPPE, mod.FIXTURE_PATH = saved

        self.assertEqual(report["filled"], 2)
        self.assertEqual(set_calls, [], "install hook must not call frappe.db.set")
        self.assertEqual(len(set_value_calls), 2)
        codes = set()
        for doctype, filters, field, update_modified in set_value_calls:
            self.assertEqual(doctype, mod.GOVERNORATE_DOCTYPE)
            self.assertFalse(update_modified)
            self.assertIn("code", filters)
            codes.add(filters["code"])
            for key in ("latitude", "longitude", "bbox", "source_kind",
                        "source_scale"):
                self.assertIn(key, field)
        self.assertEqual(codes, {"US-MN", "US-CA"})


if __name__ == "__main__":
    unittest.main()
