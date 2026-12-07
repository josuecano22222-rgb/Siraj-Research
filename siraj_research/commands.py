# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Bench commands for SIRAJ Research.

Loaded automatically by frappe's bench helper via ``{app}.commands``;
the module must expose a ``commands`` iterable (see
frappe/utils/bench_helper.py get_app_commands).

Usage:

    bench --site <site> siraj-research load-demo-data
    bench --site <site> siraj-research remove-demo-data
    bench --site <site> siraj-research isolate-demo-data
"""

from __future__ import annotations

import click
from frappe.commands import get_site, pass_context


@click.group("siraj-research")
@pass_context
def siraj_research(context):
    """SIRAJ Research dataset commands."""


def _with_site(context, fn):
    """Run ``fn`` inside an initialised site connection, then commit."""
    import frappe

    site = get_site(context)
    frappe.init(site=site)
    frappe.connect()
    try:
        result = fn()
        frappe.db.commit()
        return result
    finally:
        frappe.destroy()


@siraj_research.command("load-demo-data")
@pass_context
def load_demo_data(context):
    """Load the fictional [DEMO] dataset (idempotent, safe to re-run)."""

    def run():
        from siraj_research.setup.demo_data import seed_demo_data
        return seed_demo_data()

    return _with_site(context, run)


@siraj_research.command("remove-demo-data")
@pass_context
def remove_demo_data(context):
    """Remove every [DEMO] record (manifest first, tag sweep as fallback)."""

    def run():
        from siraj_research.setup.demo_data import teardown_demo_data
        return teardown_demo_data()

    return _with_site(context, run)


@siraj_research.command("isolate-demo-data")
@pass_context
def isolate_demo_data(context):
    """Report demo records per DocType and how to isolate them."""

    def run():
        from siraj_research.setup.demo_data import demo_status
        return demo_status()

    return _with_site(context, run)


def _emit(result):
    """Print a command's result, then return it.

    Click discards return values, so a command that only ``return``s is a
    silent command — unacceptable for an operator who has to paste the result
    back. ``bench execute`` already prints; the CLI must too.
    """
    import json

    try:
        text = json.dumps(result, indent=2, ensure_ascii=False, default=str)
    except Exception:  # pragma: no cover - defensive
        text = str(result)
    click.echo(text)
    return result


@siraj_research.command("install-offline-pack")
@click.option("--no-activate", is_flag=True, default=False,
              help="Import without making the pack the active boundary layer.")
@click.option("--no-export", is_flag=True, default=False,
              help="Do not rebuild the browser package afterwards.")
@click.option("--force", is_flag=True, default=False,
              help="Re-import even when the dataset already carries this pack.")
@pass_context
def install_offline_pack(context, no_activate, no_export, force):
    """Import the bundled offline administrative pack (idempotent).

    Ships inside the app: no download, no upload, no internet. Creates the
    ``SIRAJ-OFFLINE-ADMIN`` Boundary Dataset, its country + first-level
    polygons, activates it and rebuilds the browser package, so a map click
    resolves country and governorate locally.
    """

    def run():
        from siraj_research.offline_admin import import_pack
        return import_pack(activate=not no_activate, export=not no_export, force=force)

    return _emit(_with_site(context, run))


@siraj_research.command("install-world-pack")
@click.option("--force", is_flag=True, default=False,
              help="Re-import every polygon instead of resuming what is already there.")
@click.option("--limit", default=0, type=int, show_default=True,
              help="Write at most this many polygons and stop (0 = no limit); "
                   "run it again to continue.")
@pass_context
def install_world_pack(context, force, limit):
    """Import the bundled **world** pack: every country, every first-level unit.

    A fallback layer, not a replacement: it never becomes the active dataset and
    never rebuilds the browser package, so the detail pack keeps answering first
    and the map payload stays small. 239 countries + 4 488 first-level units from
    Natural Earth 1:10m (public domain), fully offline.
    """

    def run():
        from siraj_research.world_pack import import_world_pack
        return import_world_pack(force=force, limit=limit)

    return _emit(_with_site(context, run))


@siraj_research.command("world-audit")
@pass_context
def world_audit(context):
    """Audit the world dataset's Country links (read-only: writes nothing).

    Reports polygons with a valid link, a missing link, a link to a Country
    document that does not exist, and ISO codes the site cannot match — plus
    the one case that looks fine and is not: a link whose Country's own code
    disagrees with the P-code prefix.
    """

    def run():
        from siraj_research.geo_audit import audit
        return audit()

    return _emit(_with_site(context, run))


@siraj_research.command("depth-status")
@click.option("--country", default="", help="One ISO code, e.g. PS (default: every country with data).")
@pass_context
def depth_status(context, country):
    """How deep the geography goes, per country — declared, catalogued, proven.

    Read-only. "Declared" is the form's promise, "catalogued" what ships as
    reference records, "proven" what a bundled boundary can actually determine.
    The three are different numbers, and this prints all of them so nobody has
    to infer the third from the first.
    """

    def run():
        from siraj_research import geo_depth

        geometry = geo_depth.geometry_map()
        wanted = [country.strip().upper()] if country else None
        table = geo_depth.matrix(countries=wanted, geometry=geometry)
        if wanted:
            for row in table["rows"]:
                table.setdefault("focus", []).append({
                    "country": row["country"],
                    "proven_to": row["proof_depth"],
                    "next": row["frontier"],
                })
        return table

    return _emit(_with_site(context, run))


@siraj_research.command("world-pack-status")
@pass_context
def world_pack_status(context):
    """Report the bundled world pack, its dataset row and row count."""

    def run():
        from siraj_research.world_pack import status
        return status()

    return _emit(_with_site(context, run))


@siraj_research.command("offline-pack-status")
@pass_context
def offline_pack_status(context):
    """Report the bundled pack, its dataset row and live coverage."""

    def run():
        from siraj_research.offline_admin import status
        return status()

    return _emit(_with_site(context, run))


@siraj_research.command("civil-catalogue-status")
@click.option("--country", default="", help="One ISO code, e.g. PS (default: all 194).")
@click.option("--summary", is_flag=True, default=False,
              help="Totals plus only the countries still missing rows.")
@pass_context
def civil_catalogue_status(context, country, summary):
    """What the bundled civil catalogue publishes, and what this site stores.

    Read-only. Prints, per country, the published records per level, the SIRAJ
    level each source level maps to, the rows already stored, and the shortfall.
    ""missing": 0" is the only line that means a country is fully stored.
    """

    def run():
        from siraj_research import civil_catalogue

        wanted = [country.strip().upper()] if country else None
        table = civil_catalogue.status(wanted)
        return civil_catalogue.summarise(table) if summary else table

    return _emit(_with_site(context, run))


@siraj_research.command("civil-catalogue-import")
@click.option("--country", default="", help="One ISO code (default: every country in the pack).")
@click.option("--levels", default="", help="Comma-separated SIRAJ levels, e.g. 1,2 (default: all).")
@click.option("--limit", default=0, help="Rows per country (default: every row).")
@click.option("--dry-run", is_flag=True, default=False,
              help="Report what would be stored; write nothing.")
@click.option("--create-countries", is_flag=True, default=False,
              help="Create a missing Country row instead of skipping the country.")
@click.option("--place-orphans", is_flag=True, default=False,
              help="Keep records whose source publishes no parent, under the country.")
@pass_context
def civil_catalogue_import(context, country, levels, limit, dry_run, create_countries,
                           place_orphans):
    """Store every published level in Country → Governorate → … → Community.

    Idempotent: a second run matches what the first wrote (source id, then name)
    and creates nothing. Commits every 100 rows, so an interrupted run resumes.
    Palestine in one line::

        bench --site <site> siraj-research civil-catalogue-import --country PS
    """

    def run():
        from siraj_research import civil_catalogue

        wanted_levels = None
        if levels:
            wanted_levels = {int(part) for part in levels.split(",") if part.strip()}
        codes = [country.strip().upper()] if country else None
        return civil_catalogue.import_catalogue(
            codes, levels=wanted_levels, per_country_limit=limit,
            dry_run=dry_run, create_countries=create_countries,
            place_orphans=place_orphans)

    return _emit(_with_site(context, run))


@siraj_research.command("marriages-backfill")
@click.option("--limit", default=0, type=int,
              help="How many flat-spouse Person records to read (default 200).")
@click.option("--apply", is_flag=True, default=False,
              help="Write the marriage row. Without it this is a rehearsal.")
@pass_context
def marriages_backfill(context, limit, apply):
    """Give existing single-spouse dossiers their first marriage row.

    `Person Marriage` (v2.10.0) is the record of unions, so a dossier that only
    fills `spouse_name` / `marriage_date` would lose its spouse the moment a
    second marriage is added. This converts what those fields prove — Married,
    Divorced — into one row, and reports the rest as ambiguous instead of
    inventing a union. A rehearsal is the default.
    """

    def run():
        from siraj_research import marriages

        return marriages.backfill(limit or marriages.DEFAULT_LIMIT, apply=apply)

    return _emit(_with_site(context, run))


@siraj_research.command("dangling-links")
@click.option("--doctype", default="", help="One DocType, e.g. Place (default: every one).")
@click.option("--apply", is_flag=True, default=False,
              help="Re-point values that are a real pcode/code. Writes nothing else.")
@click.option("--clear", is_flag=True, default=False,
              help="Also unset values that answer to nothing. Rewrites data; report first.")
@pass_context
def dangling_links(context, doctype, apply, clear):
    """Administrative Links that point at a document which does not exist.

    A Link is stored as text and nothing validates it on write, so a site can
    hold "Governorate: IL-D" from a dataset that is no longer imported — and the
    form says "did not match any results." every time it opens. This finds them
    all, re-points the ones whose value is a real pcode/code (with --apply), and
    names the rest so a person can decide what they should have been.
    """

    def run():
        from siraj_research import links

        wanted = [doctype.strip()] if doctype else None
        return links.repair(wanted, apply=apply, clear=clear)

    return _emit(_with_site(context, run))


@siraj_research.command("civil-catalogue-repair-links")
@click.option("--country", default="", help="One ISO code, e.g. EG (default: all 194).")
@click.option("--apply", is_flag=True, default=False,
              help="Write the Links. Without it this is a rehearsal.")
@pass_context
def civil_catalogue_repair_links(context, country, apply):
    """Restore the parent Links imported rows were created without.

    Until 2.9.3 the importer labelled each ancestor one level too high: a
    District kept no Governorate, a Municipality carried a District's name in its
    Governorate field. The P-code says where every imported row belongs, so this
    fills the Links from it. Rows made by hand are never touched.
    """

    def run():
        from siraj_research import civil_catalogue

        codes = [country.strip().upper()] if country else None
        return civil_catalogue.repair_links(codes, apply=apply)

    return _emit(_with_site(context, run))


@siraj_research.command("civil-catalogue-duplicates")
@click.option("--country", default="", help="One ISO code (default: every country).")
@click.option("--apply", is_flag=True, default=False,
              help="Remove the duplicates that are safe to remove (default: report only).")
@pass_context
def civil_catalogue_duplicates(context, country, apply):
    """Rows an import created beside the reference row they duplicated.

    Version 2.9.0 did not read the reference aliases, so Palestine gained a
    second "Ramallah" next to PS-RBH. This finds such rows by name and alias,
    proves they are safe to remove — no children, no geometry — and removes them
    only with ``--apply``. Without it, nothing is written.
    """

    def run():
        from siraj_research import civil_catalogue

        codes = [country.strip().upper()] if country else None
        return civil_catalogue.merge_duplicates(codes, apply=apply)

    return _emit(_with_site(context, run))


#: frappe's bench helper collects ``module.commands`` (name -> command).
commands = [siraj_research]
