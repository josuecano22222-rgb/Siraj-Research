"""Translation coverage + quality gates (no bench required).

- every __(...)/_(...)/DocType/report source has an ar.csv row
- ar.csv satisfies the locale contract (Arabic, placeholder parity, no dupes)
- seed reference data carries real Arabic labels (no Latin transliterations,
  bidi control junk, mojibake, or in-country duplicates)
"""

from pathlib import Path

from siraj_research.setup.translation_audit import (
    audit_locale_csv,
    audit_reference_data,
    audit_workspace_content,
    coverage_gaps,
    extract_app_sources,
)


def test_every_app_source_is_translated():
    gaps = coverage_gaps(Path("siraj_research"))
    assert not gaps, (
        "Sources missing from translations/ar.csv (translate them, then re-run): "
        + "; ".join(sorted(repr(g) for g in gaps))
    )


def test_locale_csv_contract():
    findings = audit_locale_csv(Path("siraj_research/translations/ar.csv"))
    assert not findings, f"ar.csv quality findings: {findings}"


def test_reference_data_arabic_labels():
    findings = audit_reference_data(Path("siraj_research/setup/reference_data"))
    assert not findings, f"reference data label_ar findings: {findings}"


def test_workspace_content_uses_locale_translations_without_mixing_languages():
    """Workspace source stays English; the matching Arabic lives in ar.csv."""
    findings = audit_workspace_content(Path("siraj_research"))
    assert not findings, f"workspace content not bilingual: {findings}"


def test_records_view_strings_reach_the_audit():
    """siraj-records-view.js takes its translator as an argument.

    That keeps it testable without Frappe, but it also means its literals never
    appear inside a bare __(...) call. The audit matches tr(<expr>, '...') so
    they are still caught: without that, a new chip could ship untranslated and
    every existing check would stay green.
    """
    sources = extract_app_sources(Path("siraj_research"))
    required = {
        "Approximate",
        "City-level",
        "Region-level",
        "Country-level",
        "Centroid",
        "Precision unknown",
        "Inferred",
        "Coordinates are approximate (±{0} m)",
        "No records match the filters.",
        "No located records in this dataset.",
        "Scroll the list to load more",
        "Sort records",
    }
    missing = required - sources
    assert not missing, f"records view strings invisible to the audit: {sorted(missing)}"
