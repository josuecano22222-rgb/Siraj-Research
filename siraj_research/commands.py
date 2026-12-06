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


@siraj_research.command("offline-pack-status")
@pass_context
def offline_pack_status(context):
    """Report the bundled pack, its dataset row and live coverage."""

    def run():
        from siraj_research.offline_admin import status
        return status()

    return _emit(_with_site(context, run))


#: frappe's bench helper collects ``module.commands`` (name -> command).
commands = [siraj_research]
