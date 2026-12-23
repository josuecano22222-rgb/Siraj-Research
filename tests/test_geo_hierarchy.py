"""Pure-Python checks for the admin hierarchy bridge (no bench required)."""

from types import SimpleNamespace
from typing import ClassVar

import pytest
from _database import wire

from siraj_research import geo_hierarchy as gh


def test_normalise_chain_maps_six_levels_and_reports_gaps():
    chain = {
        "country": {"name_en": "Iraq", "pcode": "IQ"},
        "governorate": {"name_en": "Damascus", "pcode": "SY-DI"},
        "municipality": {"name_en": "Greater Damascus", "pcode": "SY-DI-DM-DM"},
    }
    entries, gaps = gh.normalise_chain(chain)
    assert set(entries) == {"country", "governorate", "municipality"}
    assert entries["municipality"]["level"] == 3
    assert [g["field"] for g in gaps] == ["district", "village", "community"]


def test_legacy_community_alias_becomes_village():
    entries, gaps = gh.normalise_chain({"community": {"name_en": "Old village", "level": 4}})
    assert "village" in entries
    assert "community" not in entries
    assert "village" not in {g["field"] for g in gaps}


def test_duplicate_alias_is_dropped_but_real_level_five_is_kept():
    entries, _ = gh.normalise_chain({
        "village": {"name_en": "Al-Midan", "pcode": "V1"},
        "community": {"name_en": "Al-Midan", "pcode": "V1", "level": 4},
    })
    assert "community" not in entries
    entries, _ = gh.normalise_chain({
        "village": {"name_en": "Al-Midan", "pcode": "V1"},
        "community": {"name_en": "Souq", "pcode": "Q1", "level": 5},
    })
    assert entries["community"]["level"] == 5


def test_gazetteer_only_fills_village_with_low_confidence():
    entries, gaps = gh.normalise_chain(
        {"country": {"name_en": "Iraq"}},
        {"name_en": "Ain al-Tamu", "distance_m": 320},
    )
    assert entries["village"]["confidence"] == "low"
    assert entries["village"]["source"] == "gazetteer_nearest"
    assert "village" not in {g["field"] for g in gaps}


def test_chain_rows_are_parent_first_and_deterministic():
    entries, _ = gh.normalise_chain({
        "country": {"name_en": "Syria", "pcode": "SY"},
        "governorate": {"name_en": "Damascus", "pcode": "SY-DI"},
        "district": {"name_en": "Damascus", "pcode": "SY-DI-DM"},
        "village": {"name_en": "Al-Midan", "pcode": "SY-DI-DM-DM-MD"},
    })
    rows = gh.chain_rows(entries)
    assert [r["field"] for r in rows] == ["governorate", "district", "village"]
    assert rows[0]["parent_code"] is None
    assert rows[1]["parent_code"] == "SY-DI"
    assert rows[2]["ancestor_codes"]["district"] == "SY-DI-DM"
    assert gh.chain_rows(entries) == rows


def test_make_code_handles_arabic_names_and_collisions():
    assert gh.make_code("IQ-BG", "بغداد", "IQ", 1) == "IQ-BG"
    derived = gh.make_code(None, "بغداد", "IQ-BG", 2)
    assert derived.startswith("D-IQ-BG-")
    assert len(derived) <= gh.MAX_CODE_LENGTH
    assert derived == gh.make_code(None, "بغداد", "IQ-BG", 2)
    assert gh.normalize_code("IQ.BG") == "IQ-BG"
    assert gh.make_code("IQ.BG", "Baghdad", "IQ", 1) == "IQ-BG"


class _FakeGeom:
    def __init__(self, area, contains):
        self.area = area
        self._contains = contains

    def contains(self, point):
        return self._contains


def test_iso_from_pcode_handles_dots_and_dashes():
    assert gh._iso_from_pcode("IL.01.123") == "IL"
    assert gh._iso_from_pcode("PS-BTH-BL") == "PS"
    assert gh._iso_from_pcode("442267") is None


def test_containing_ancestors_prefers_smallest_polygon_per_level():
    candidates = [
        {"level": 1, "pcode": "IL", "geom": _FakeGeom(100, True)},
        {"level": 2, "pcode": "IL-01", "geom": _FakeGeom(20, True)},
        {"level": 2, "pcode": "IL-02", "geom": _FakeGeom(10, False)},
        {"level": 3, "pcode": "IL-01-A", "geom": _FakeGeom(2, True)},
        {"level": 5, "pcode": "IL-01-A-Q", "geom": _FakeGeom(0.5, True)},
    ]
    ancestors = gh.containing_ancestors(4, (0, 0), candidates)
    assert set(ancestors) == {1, 2, 3}
    assert ancestors[2][1]["pcode"] == "IL-01"


def test_level_helpers_and_editable_fields():
    assert gh.field_to_level("community") == 5
    assert gh.level_spec("3")["doctype"] == "Municipality"
    assert "label_ar" in gh.editable_fields(2)
    assert "boundary" in gh.editable_fields(4)
    assert gh.hierarchy_settings()["auto_create_missing"] is True


def test_containing_ancestors_includes_country_polygon():
    candidates = [
        {"level": 0, "pcode": "IL", "country": "Israel", "geom": _FakeGeom(1000, True)},
        {"level": 2, "pcode": "IL-01", "geom": _FakeGeom(20, True)},
    ]
    ancestors = gh.containing_ancestors(3, (0, 0), candidates)
    assert set(ancestors) == {0, 2}
    assert ancestors[0][1]["country"] == "Israel"


def test_resolve_country_document_accepts_iso_codes_and_names():
    countries = {"IL": "Israel", "Israel": "Israel", "PS": "Palestinian Territory, Occupied"}
    assert gh._resolve_country_document("IL", countries) == "Israel"
    assert gh._resolve_country_document("PS-WE", countries) == "Palestinian Territory, Occupied"
    assert gh._resolve_country_document("Israel", countries) == "Israel"


class _RecordingTree:
    """Fake STRtree: records the geometry list it was built from."""

    built: ClassVar[list] = []

    def __init__(self, geoms):
        type(self).built = list(geoms)
        self._geoms = list(geoms)

    def query(self, point):
        # Mimic STRtree.query: indices into the geometry list at build time.
        return [i for i, g in enumerate(self._geoms) if g.contains(point)]


def test_sorted_strtree_builds_tree_from_sorted_records():
    """Regression: tree indices must address the *sorted* records order.

    The old code built the STRtree first and sorted records afterwards, so
    every ``records[i]`` candidate picked through a tree index pointed at the
    wrong row and hierarchy sync skipped nearly every boundary.
    """
    _RecordingTree.built = []
    records = [
        # insertion order deliberately differs from (level, pcode) order
        {"level": 5, "pcode": "IL-01-A-Z", "geom": _FakeGeom(0.5, True)},
        {"level": 0, "pcode": "IL", "geom": _FakeGeom(100, True)},
        {"level": 2, "pcode": "IL-01", "geom": _FakeGeom(20, False)},
    ]
    tree = gh._sorted_strtree(records, strtree_cls=_RecordingTree)

    # Parent-first processing order is preserved.
    assert [r["pcode"] for r in records] == ["IL", "IL-01", "IL-01-A-Z"]
    # The tree was built from that SAME order — the core regression check.
    assert _RecordingTree.built == [r["geom"] for r in records]

    # Candidates fetched through tree indices are the records that actually
    # match, not whatever row happens to sit at that position.
    candidates = [records[i] for i in tree.query((0, 0))]
    assert [c["pcode"] for c in candidates] == ["IL", "IL-01-A-Z"]


def test_sorted_strtree_empty_records_returns_none():
    assert gh._sorted_strtree([]) is None


def test_sorted_strtree_with_real_shapely_candidates_align():
    pytest.importorskip("shapely")
    from shapely.geometry import Point, box

    records = [
        # scrambled insertion order: level 4 first, country last-but-inserted
        {"level": 4, "pcode": "XX-C", "geom": box(5, 5, 6, 6)},
        {"level": 0, "pcode": "XX", "geom": box(0, 0, 10, 10)},
        {"level": 2, "pcode": "XX-B", "geom": box(1, 1, 4, 4)},
        {"level": 1, "pcode": "XX-A", "geom": box(0.5, 0.5, 8, 8)},
    ]
    tree = gh._sorted_strtree(records)
    assert [r["pcode"] for r in records] == ["XX", "XX-A", "XX-B", "XX-C"]

    point = Point(2, 2)
    hits = [records[i] for i in tree.query(point)]
    assert {h["pcode"] for h in hits} == {"XX", "XX-A", "XX-B"}
    assert all(h["geom"].intersects(point) for h in hits)


def test_sync_hierarchy_spatial_country_inherits_despite_scrambled_rows(monkeypatch):
    """End-to-end guard: sync must find the country polygon for child rows.

    SQL has no ORDER BY, so rows arrive in arbitrary order. The country
    polygon is inserted LAST here — with a tree built before the sort, the
    district's candidate lookup misses it and the row is skipped (the ~97%
    skip regression observed on OSM-IL-PS).
    """
    pytest.importorskip("shapely")
    import sys
    import types

    from shapely import wkb as shapely_wkb
    from shapely.geometry import box

    # sync imports geo_import, which imports frappe unconditionally.
    monkeypatch.setitem(sys.modules, "frappe", types.ModuleType("frappe"))
    import siraj_research.geo_import as geo_import

    monkeypatch.setattr(geo_import, "deps_ok", lambda: (True, []))
    monkeypatch.setattr(geo_import, "shapely", sys.modules.get("shapely") or __import__("shapely"))

    def _row(name, pcode, level, name_en, geom, country=None):
        hex_wkb = shapely_wkb.dumps(geom).hex()
        return SimpleNamespace(
            name=name, pcode=pcode, level=level, name_en=name_en, name_ar=None,
            country=country, parent_pcode=None,
            centroid_lat=geom.centroid.y, centroid_lon=geom.centroid.x,
            bbox=None, source_id=None,
            simplified_wkb=hex_wkb, full_wkb=hex_wkb,
        )

    village_geom = box(6, 6, 8, 8)
    district_geom = box(2, 2, 5, 5)
    country_geom = box(0, 0, 10, 10)
    rows = [
        # Deliberately adversarial order: country LAST.
        _row("BV", "OSM-VILL", 4, "Village Q", village_geom),
        _row("BD", "OSM-DIST", 2, "District Q", district_geom),
        _row("BC", "OSM-CTRY", 0, "Israel", country_geom, country="Israel"),
    ]

    fake_frappe = SimpleNamespace(
        db=SimpleNamespace(sql=lambda *a, **k: rows, commit=lambda: None),
        get_all=lambda *a, **k: [{"name": "Israel", "code": "IL"}],
    )
    monkeypatch.setattr(gh, "frappe", fake_frappe)
    monkeypatch.setattr(gh, "_country_names", lambda: {"IL": "Israel", "Israel": "Israel"})

    created = []

    def _fake_upsert(entry, parent_name, **kwargs):
        created.append((entry["code"], entry["field"], parent_name))
        return {"name": entry["code"], "status": "created"}

    monkeypatch.setattr(gh, "upsert_level", _fake_upsert)

    result = gh.sync_hierarchy_from_boundaries("OSM-TEST")

    assert result["synced"] == 2, result
    assert result["skipped"] == 0, result
    # District and village both attach to the country found via the tree.
    assert ("OSM-DIST", "district", "Israel") in created
    assert ("OSM-VILL", "village", "Israel") in created


def test_sync_hierarchy_skips_nameless_rows_but_keeps_them_as_parents(monkeypatch):
    """Nameless features (name_en fell back to the pcode) never enter the hierarchy.

    They must not appear as hash-labelled rows, but their geometry still
    participates in spatial parent inference — children walk past them to
    the next named ancestor instead of being dropped or parented to a
    row that does not exist.
    """
    pytest.importorskip("shapely")
    import sys
    import types

    from shapely import wkb as shapely_wkb
    from shapely.geometry import box

    monkeypatch.setitem(sys.modules, "frappe", types.ModuleType("frappe"))
    import siraj_research.geo_import as geo_import

    monkeypatch.setattr(geo_import, "deps_ok", lambda: (True, []))
    monkeypatch.setattr(geo_import, "shapely", sys.modules.get("shapely") or __import__("shapely"))

    def _row(name, pcode, level, name_en, geom, country=None):
        hex_wkb = shapely_wkb.dumps(geom).hex()
        return SimpleNamespace(
            name=name, pcode=pcode, level=level, name_en=name_en, name_ar=None,
            country=country, parent_pcode=None,
            centroid_lat=geom.centroid.y, centroid_lon=geom.centroid.x,
            bbox=None, source_id=None,
            simplified_wkb=hex_wkb, full_wkb=hex_wkb,
        )

    village_geom = box(6, 6, 8, 8)
    # Nameless district CONTAINS the village: inference must walk past it.
    district_geom = box(1, 1, 9, 9)
    country_geom = box(0, 0, 10, 10)
    rows = [
        _row("BV", "OSM-VILL", 4, "Village Q", village_geom),
        _row("BD", "OSM-DIST", 2, "OSM-DIST", district_geom),  # name_en == pcode
        _row("BC", "OSM-CTRY", 0, "Israel", country_geom, country="Israel"),
    ]

    fake_frappe = SimpleNamespace(
        db=SimpleNamespace(sql=lambda *a, **k: rows, commit=lambda: None),
        get_all=lambda *a, **k: [{"name": "Israel", "code": "IL"}],
    )
    monkeypatch.setattr(gh, "frappe", fake_frappe)
    monkeypatch.setattr(gh, "_country_names", lambda: {"IL": "Israel", "Israel": "Israel"})

    created = []

    def _fake_upsert(entry, parent_name, **kwargs):
        created.append((entry["code"], entry["field"], parent_name))
        return {"name": entry["code"], "status": "created"}

    monkeypatch.setattr(gh, "upsert_level", _fake_upsert)

    result = gh.sync_hierarchy_from_boundaries("OSM-TEST")

    assert result["unnamed"] == 1, result
    assert result["synced"] == 1, result
    assert result["skipped"] == 0, result
    # The nameless district never becomes a row; the village still attaches
    # to the country (its geometry routed inference, the row did not exist).
    assert created == [("OSM-VILL", "village", "Israel")], created


class _DupError(Exception):
    """Stands in for frappe.DuplicateEntryError in pure-Python tests."""


def test_upsert_level_duplicate_rechecks_with_lock_without_committing(monkeypatch):
    """A concurrent duplicate is reused via a current read, not an early commit."""

    class _DB:
        def __init__(self):
            self.concurrent_row = False
            self.savepoints = []
            self.rollbacks = []
            self.releases = []
            self.commits = 0

        def exists(self, doctype, filters):
            return None  # the initial consistent read misses the racing row

        def savepoint(self, name):
            self.savepoints.append(name)

        def rollback(self, *, save_point=None):
            self.rollbacks.append(save_point)

        def release_savepoint(self, name):
            self.releases.append(name)

        def get_value(self, doctype, filters, fieldname, for_update=False):
            assert for_update is True
            return "IQ-BA" if self.concurrent_row and filters == "IQ-BA" else None

        def commit(self):
            self.commits += 1

    db = _DB()

    class _Doc:
        def insert(self, ignore_permissions=False):
            db.concurrent_row = True
            raise _DupError("Duplicate entry 'IQ-BA' for key 'PRIMARY'")

    fake = SimpleNamespace(
        db=db,
        DuplicateEntryError=_DupError,
        get_doc=lambda *a, **k: _Doc(),
        has_permission=lambda *a, **k: True,
    )
    monkeypatch.setattr(gh, "frappe", fake)
    wire(monkeypatch, fake)
    entry = {
        "doctype": "Governorate",
        "code": "IQ-BA",
        "pcode": "IQ-BA",
        "label_en": "Basra",
        "level": 1,
        "parent_field": None,
    }
    result = gh.upsert_level(entry, None)
    assert result == {"code": "IQ-BA", "name": "IQ-BA", "status": "existing"}
    assert len(db.savepoints) == len(db.rollbacks) == len(db.releases) == 1
    assert db.commits == 0


def test_upsert_level_duplicate_raises_when_current_read_is_empty(monkeypatch):
    """Unknown duplicates are still surfaced without committing the caller's transaction."""

    class _DB:
        def __init__(self):
            self.savepoints = []
            self.rollbacks = []
            self.releases = []
            self.commits = 0

        def exists(self, doctype, filters):
            return None

        def savepoint(self, name):
            self.savepoints.append(name)

        def rollback(self, *, save_point=None):
            self.rollbacks.append(save_point)

        def release_savepoint(self, name):
            self.releases.append(name)

        def get_value(self, doctype, filters, fieldname, for_update=False):
            assert for_update is True
            return None

        def commit(self):
            self.commits += 1

    db = _DB()

    class _Doc:
        def insert(self, ignore_permissions=False):
            raise _DupError("Duplicate entry 'IQ-BA' for key 'PRIMARY'")

    fake = SimpleNamespace(
        db=db,
        DuplicateEntryError=_DupError,
        get_doc=lambda *a, **k: _Doc(),
        has_permission=lambda *a, **k: True,
    )
    monkeypatch.setattr(gh, "frappe", fake)
    wire(monkeypatch, fake)
    entry = {
        "doctype": "Governorate",
        "code": "IQ-BA",
        "pcode": "IQ-BA",
        "label_en": "Basra",
        "level": 1,
        "parent_field": None,
    }
    with pytest.raises(_DupError):
        gh.upsert_level(entry, None)
    assert len(db.savepoints) == len(db.rollbacks) == len(db.releases) == 1
    assert db.commits == 0


def test_reference_country_labels_cover_bilingual_aliases():
    labels = gh._reference_country_labels()
    assert labels.get("palestine") == "PS"
    assert labels.get("فلسطين") == "PS"
    assert labels.get("united states") == "US"
    assert labels.get("israel") == "IL"


def test_resolve_country_never_mints_a_country_from_derived_codes(monkeypatch):
    import types as t

    def _boom(*args, **kwargs):  # pragma: no cover - a create attempt is the bug
        raise AssertionError("must not create a Country from a derived code")

    fake = t.SimpleNamespace(
        db=t.SimpleNamespace(exists=lambda *a, **k: None, get_value=lambda *a, **k: None),
        has_permission=lambda *a, **k: True,
        get_doc=_boom,
    )
    monkeypatch.setattr(gh, "frappe", fake)
    monkeypatch.setattr("siraj_research.countries.frappe", fake)
    assert gh._resolve_country("OSM-ABCDEF0123456789") is None
    assert gh._resolve_country("OSM-ABCDEF") is None
    assert gh._resolve_country("9Province") is None


def test_resolve_country_maps_reference_label_before_creating(monkeypatch):
    import types as t

    def get_value(doctype, filters, fieldname, for_update=False):
        if filters == {"code": "ps"}:  # as Frappe stores it
            return "Palestinian Territory, Occupied"
        return None

    fake = t.SimpleNamespace(
        db=t.SimpleNamespace(exists=lambda *a, **k: None, get_value=get_value),
        has_permission=lambda *a, **k: True,
        get_doc=lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not create")),
    )
    monkeypatch.setattr(gh, "frappe", fake)
    monkeypatch.setattr("siraj_research.countries.frappe", fake)
    assert gh._resolve_country("Palestine") == "Palestinian Territory, Occupied"
    # Arabic reference label resolves through the same map.
    assert gh._resolve_country("فلسطين") == "Palestinian Territory, Occupied"


def _country_resolver_fake(*, rows=(), duplicate_race=False):

    state = {"rows": list(rows), "duplicate_race": duplicate_race, "inserts": 0}

    class _DB:
        def __init__(self):
            self.savepoints = []
            self.rollbacks = []
            self.releases = []
            self.commits = 0

        def _find(self, filters):
            if isinstance(filters, str):
                filters = {"name": filters}
            for row in state["rows"]:
                if all(row.get(key) == value for key, value in filters.items()):
                    return row["name"]
            return None

        def exists(self, doctype, filters):
            assert doctype == "Country"
            return self._find(filters)

        def get_value(self, doctype, filters, fieldname, for_update=False):
            assert doctype == "Country"
            return self._find(filters)

        def savepoint(self, name):
            self.savepoints.append(name)

        def rollback(self, *, save_point=None):
            self.rollbacks.append(save_point)

        def release_savepoint(self, name):
            self.releases.append(name)

        def commit(self):
            self.commits += 1

    db = _DB()

    class _CountryDoc:
        def __init__(self, values):
            self.values = values
            self.name = values["country_name"]

        def insert(self, ignore_permissions=False):
            state["inserts"] += 1
            row = {
                "name": self.name,
                "country_name": self.values["country_name"],
                "code": self.values["code"],
            }
            if state["duplicate_race"]:
                state["duplicate_race"] = False
                state["rows"].append(row)  # concurrent transaction already committed
                raise _DupError("Duplicate entry for Country")
            state["rows"].append(row)
            return self

    fake = SimpleNamespace(
        db=db,
        DuplicateEntryError=_DupError,
        has_permission=lambda *a, **k: True,
        get_doc=lambda values: _CountryDoc(values),
    )
    return fake, state


def test_resolve_country_accepts_alpha2_alpha3_name_and_rejects_unknown(monkeypatch):
    fake, state = _country_resolver_fake(
        rows=[{"name": "United States", "country_name": "United States", "code": "us"}]
    )
    monkeypatch.setattr(gh, "frappe", fake)
    monkeypatch.setattr("siraj_research.countries.frappe", fake)
    assert gh._resolve_country("US") == "United States"
    assert gh._resolve_country("USA") == "United States"
    assert gh._resolve_country("United States") == "United States"
    assert gh._resolve_country("ZZZ") is None
    assert gh._resolve_country("ZZ") is None
    assert state["inserts"] == 0


def test_resolve_country_creates_recognized_alpha3_with_alpha2_code(monkeypatch):
    fake, state = _country_resolver_fake()
    monkeypatch.setattr(gh, "frappe", fake)
    monkeypatch.setattr("siraj_research.countries.frappe", fake)
    wire(monkeypatch, fake)
    assert gh._resolve_country("USA") == "United States"
    assert state["rows"] == [{
        "name": "United States", "country_name": "United States", "code": "us"
    }]
    assert len(fake.db.savepoints) == len(fake.db.releases) == 1
    assert fake.db.rollbacks == []


def test_resolve_country_duplicate_race_reuses_alpha2_row_without_commit(monkeypatch):
    fake, state = _country_resolver_fake(duplicate_race=True)
    monkeypatch.setattr(gh, "frappe", fake)
    monkeypatch.setattr("siraj_research.countries.frappe", fake)
    wire(monkeypatch, fake)
    assert gh._resolve_country("USA") == "United States"
    assert len(state["rows"]) == 1
    assert len(fake.db.rollbacks) == len(fake.db.releases) == 1
    assert fake.db.commits == 0


def test_make_code_fits_long_pcodes_into_the_64_char_field():
    """The hierarchy DocTypes' code field is Data(64); GeoNames ADM3+ codes
    can exceed it (e.g. Bosnia's M-BA-01-...-CENTRALNI-DISTRIKT = 65 chars).
    Long P-Codes must be shortened deterministically with a digest suffix —
    a plain slice would collide on any two codes sharing 64 characters."""
    long_a = "M-BA-01-HERCEGOVA-KO-NERETVANSKI-KANTON-MOSTAR-CENTRALNI-DISTRIKT"
    long_b = long_a + "-SIBENIK"  # shares the first 64 characters
    assert len(long_a) == 65
    code_a = gh.make_code(long_a, "Mostar Centralni", "BA.01", 3)
    code_b = gh.make_code(long_b, "Mostar Sibenik", "BA.01", 3)
    assert len(code_a) <= gh.MAX_CODE_LENGTH <= 64
    assert len(code_b) <= gh.MAX_CODE_LENGTH
    # Deterministic and collision-free where a plain [:64] would collide.
    assert code_a == gh.make_code(long_a, "Mostar Centralni", "BA.01", 3)
    assert code_a != code_b
    # Short codes are untouched.
    assert gh.make_code("PS-NGZ-JA", "Jabalia", "PS-NGZ", 2) == "PS-NGZ-JA"


def test_normalise_chain_keeps_fallback_confidence_and_distance():
    entries, gaps = gh.normalise_chain({
        "country": {"name_en": "Palestinian Territory, Occupied"},
        "municipality": {"name_en": "جباليا", "pcode": "OSM-612A",
                         "source": "nearest_record", "confidence": "low",
                         "distance_m": 240.5},
    })
    # Polygon evidence stays high; fallback fills keep their honest labels.
    assert entries["country"]["confidence"] == "high"
    assert entries["municipality"]["confidence"] == "low"
    assert entries["municipality"]["source"] == "nearest_record"
    assert entries["municipality"]["distance_m"] == 240.5
    assert [g["field"] for g in gaps] == [
        "governorate", "district", "village", "community"]


QUERIED_POINT = (30.123456, 36.654321)


def _link_point(monkeypatch, chain, *, polygons=None, nearest_place=None):
    """Run link_resolved_chain for QUERIED_POINT; return what reached each shared row."""
    polygons = polygons or {}

    class _DB:
        def get_value(self, doctype, filters, fields=None, as_dict=False):
            assert doctype == "Admin Boundary"
            return polygons.get(filters["pcode"])

    monkeypatch.setattr(gh, "frappe", type("F", (), {"db": _DB()})())
    monkeypatch.setattr(gh, "_resolve_country", lambda value: "Jordan" if value else None)
    monkeypatch.setattr(gh, "hierarchy_settings", lambda: {
        "auto_create_missing": True, "link_gazetteer_as_village": True})
    written = {}

    def upsert(entry, parent_name, *, lat=None, lon=None, dataset=None, create_missing=True):
        written[entry["doctype"]] = (lat, lon)
        return {"code": entry["code"], "name": entry["code"], "status": "created"}

    monkeypatch.setattr(gh, "upsert_level", upsert)
    gh.link_resolved_chain({
        "admin_chain": chain, "nearest_place": nearest_place, "dataset": "TEST-JO",
        "lat": QUERIED_POINT[0], "lon": QUERIED_POINT[1],
    })
    return written


def test_shared_rows_receive_the_polygon_centre_not_the_queried_point(monkeypatch):
    written = _link_point(monkeypatch, {
        "country": {"name_en": "Jordan", "pcode": "JO"},
        "governorate": {"name_en": "Zone", "pcode": "JO-ZZ"},
        "district": {"name_en": "Unmapped", "pcode": "JO-ZZ-99"},
    }, polygons={"JO-ZZ": {"name": "b1", "bbox": "36,30,38,32",
                           "centroid_lat": 31.0, "centroid_lon": 37.0}})
    assert written["Governorate"] == (31.0, 37.0)
    # No reference geometry: the row stays blank instead of taking the point.
    assert written["District"] == (None, None)
    assert QUERIED_POINT not in written.values()


def test_gazetteer_village_is_anchored_on_the_gazetteer_place(monkeypatch):
    written = _link_point(
        monkeypatch, {"country": {"name_en": "Jordan", "pcode": "JO"}},
        nearest_place={"name_en": "Azraq", "pcode": "G1", "distance_m": 900,
                       "latitude": 31.83, "longitude": 36.82})
    assert written == {"Village": (31.83, 36.82)}


@pytest.mark.parametrize("stored, expected", [
    ((0, 0), (31.0, 37.0)),      # unset pair: filled
    ((51.5, 0), (51.5, 0)),      # on the prime meridian: a real point, not half-empty
    ((0, 32.5), (0, 32.5)),      # on the equator
])
def test_blank_spatial_fields_are_filled_as_one_pair(monkeypatch, stored, expected):
    class _Doc:
        doctype = "Governorate"

        def __init__(self):
            self.latitude, self.longitude = stored
            self.pcode = self.bbox = self.source_dataset = self.boundary = None
            self.coordinate_origin_confirmed = 0

        def get(self, field):
            return getattr(self, field, None)

        def set(self, field, value):
            setattr(self, field, value)

        def save(self):
            pass

    monkeypatch.setattr(gh, "frappe", type("F", (), {"has_permission": staticmethod(lambda *a, **k: True)})())
    doc = _Doc()
    gh._write_spatial_fields(doc, {"pcode": "JO-ZZ"}, 31.0, 37.0, "TEST-JO")
    assert (doc.latitude, doc.longitude) == expected
    assert doc.pcode == "JO-ZZ"


@pytest.mark.parametrize("pcode, label_en, label_ar, expected", [
    ("IQ-AN", "Al Anbar", None, "IQ-AN"),
    pytest.param("IQG01", "Al-Anbar", None, "IQ-AN", id="another code system"),
    pytest.param("IQG15", "Ninewa", "نينوى", "IQ-NI", id="only the Arabic name is known"),
    pytest.param("IQ-NI", "Al-Anbar", None, "IQ-AN", id="outdated code of another unit"),
    pytest.param("IQ-NI", "Mosul Vilayet", None, "IQ-NI", id="unknown name, known code"),
    pytest.param("IQ-X1", "Springfield", None, None, id="two units with the name"),
    pytest.param("IQ-X2", "Atlantis", None, None, id="unknown"),
])
def test_a_unit_is_recognised_by_its_name_before_its_code(monkeypatch, pcode, label_en, label_ar, expected):
    rows = [
        {"name": "IQ-AN", "pcode": "IQ-AN", "label_en": "Al Anbar", "label_ar": "الأنبار"},
        {"name": "IQ-NI", "pcode": "IQ-NI", "label_en": "Nineveh", "label_ar": "نينوى"},
        {"name": "S1", "pcode": "S1", "label_en": "Springfield", "label_ar": ""},
        {"name": "S2", "pcode": "S2", "label_en": "Springfield", "label_ar": ""},
    ]

    def exists(doctype, wanted):
        filters = wanted if isinstance(wanted, dict) else {"name": wanted}
        found = [row for row in rows if all(row.get(key) == value for key, value in filters.items() if key != "country")]
        return found[0]["name"] if len(found) == 1 else None

    monkeypatch.setattr(gh, "frappe", SimpleNamespace(
        get_all=lambda *args, **kwargs: rows, db=SimpleNamespace(exists=exists)))
    entry = {"pcode": pcode, "label_en": label_en, "label_ar": label_ar, "parent_field": "country"}
    assert gh._find_existing_level(entry, "Iraq", "Governorate", pcode) == expected
