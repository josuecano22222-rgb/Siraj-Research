"""Controller for the Natural Earth Vector Pack admin DocType.

The DocType is the operational surface for the Natural Earth Vector pack:
administrators select the provisioning source and scale tiers, queue a long
background job, and inspect the resulting pack, manifest and offline ZIP
archive.
"""

from __future__ import annotations

import json

import frappe
from frappe.model.document import Document

from siraj_research import natural_earth_vector as nev
from siraj_research.natural_earth_catalog import SCALES, all_layers


class NaturalEarthVectorPack(Document):
    """DocType controller for the Natural Earth Vector Pack admin DocType.

    Frappe's ``remove_orphan_doctypes`` (run on every migrate) resolves the
    controller by importing this module and looking up a class whose name is
    the scrubbed DocType name (``NaturalEarthVectorPack``). If that class is
    absent, the import is treated as failed and the DocType is deleted as an
    "orphan" — so this class must exist even though the whitelisted entry
    points below are module-level functions (preserving the existing call
    surface for tests, API and the admin UI).
    """

    pass


def _scales_from_doc(doc) -> list:
    scales = []
    for field, code in (("scale_110m", "110m"), ("scale_50m", "50m"),
                        ("scale_10m", "10m")):
        if getattr(doc, field, None):
            scales.append(code)
    return scales


def _get_writable_pack_doc(docname: str | None):
    """Load one pack record and authorize both reading and writing that row."""
    if not frappe.has_permission("Natural Earth Vector Pack", "write"):
        frappe.throw("Administrator role required", frappe.PermissionError)
    name = docname or frappe.form_dict.name
    doc = frappe.get_doc("Natural Earth Vector Pack", name)
    if not (
        frappe.has_permission("Natural Earth Vector Pack", "read", doc=doc)
        and frappe.has_permission("Natural Earth Vector Pack", "write", doc=doc)
    ):
        frappe.throw("Not permitted to update this pack.", frappe.PermissionError)
    return doc


@frappe.whitelist(methods=["GET", "POST"])
def get_catalog_layers(scale: str | None = None) -> list:
    """Catalog layers for the UI picker (optionally filtered by scale)."""
    if scale and scale not in SCALES:
        frappe.throw("Unknown scale", frappe.ValidationError)
    layers = []
    for entry in all_layers():
        if scale and entry["scale"] != scale:
            continue
        layers.append({
            "name": entry["file"],
            "scale": entry["scale"],
            "category": entry["category"],
            "kind": entry["kind"],
            "description": entry["description"],
            "bytes": entry["bytes"],
        })
    return layers


@frappe.whitelist(methods=["POST"])
def refresh_status(docname: str | None = None) -> dict:
    """Re-read the pack manifest and refresh the doc's statistics."""
    doc = _get_writable_pack_doc(docname)
    stats = nev.pack_stats()
    doc.file_count = stats["pack_layers"]
    doc.total_bytes = stats["pack_bytes"]
    doc.zip_ready = 1 if stats["zip_ready"] else 0
    doc.pack_location = str(nev.pack_root())
    # Do not overwrite the worker's active state when an administrator checks
    # the files while a long provisioning job is still running.
    if doc.status != "Provisioning":
        if stats["pack_ready"]:
            doc.status = "Ready"
            doc.message = ""
        else:
            doc.status = "Empty"
    doc.save(ignore_permissions=True)
    return {
        "status": doc.status,
        "file_count": doc.file_count,
        "total_bytes": doc.total_bytes,
        "zip_ready": bool(doc.zip_ready),
        "available_scales": stats["available_scales"],
    }


def _provision_job_id(docname: str) -> str:
    return f"siraj-natural-earth-vector-pack:{docname}"


def _provision_job_is_active(docname: str) -> bool:
    """Check whether this pack already has a queued or running RQ job."""
    from frappe.utils.background_jobs import get_job_status

    status = get_job_status(_provision_job_id(docname))
    status = str(getattr(status, "value", status)).lower()
    return status in ("queued", "started")


def _provision_parameters(doc) -> tuple[list[str], list[str] | None]:
    scales = _scales_from_doc(doc)
    if not scales:
        frappe.throw("Select at least one scale tier", frappe.ValidationError)

    if doc.source not in nev.PROVISION_SOURCES:
        frappe.throw("Unknown provisioning source", frappe.ValidationError)

    layers = None
    if doc.layers_json:
        try:
            layers = json.loads(doc.layers_json)
        except (TypeError, ValueError):
            frappe.throw("Layers JSON is invalid", frappe.ValidationError)
        if not isinstance(layers, list) or not all(isinstance(name, str) for name in layers):
            frappe.throw("Layers JSON must be an array of layer names", frappe.ValidationError)
    return scales, layers


def _run_provision_job(
    docname: str,
    scales: list[str],
    layers: list[str] | None,
    source: str,
    mirror_path: str | None,
) -> dict:
    """Long-queue worker; the whitelisted request only validates and enqueues."""
    doc = frappe.get_doc("Natural Earth Vector Pack", docname)
    log_lines = [f"Provisioning source={source} scales={scales}"]
    try:
        manifest = nev.provision_pack(
            scales,
            layers=layers,
            source=source,
            mirror_path=mirror_path,
        )
        stats = manifest["stats"]
        log_lines.append(f"Done: {stats['file_count']} files, {stats['total_bytes']} bytes")
        if manifest.get("missing"):
            log_lines.append(f"Missing: {len(manifest['missing'])} layers")

        doc.status = "Ready"
        doc.message = ""
        doc.file_count = stats["file_count"]
        doc.total_bytes = stats["total_bytes"]
        doc.zip_ready = 1 if nev.zip_path().is_file() else 0
        doc.pack_location = str(nev.pack_root())
        doc.last_provisioned = frappe.utils.now()
        doc.provision_log = "\n".join(log_lines)
        doc.save(ignore_permissions=True)
        frappe.clear_cache()
        return {"ok": True, "status": doc.status, **stats, "missing": manifest.get("missing", [])}
    except Exception as exc:
        log_lines.append(f"ERROR: {type(exc).__name__}: {exc}")
        doc.status = "Failed"
        doc.message = (
            str(exc)
            if isinstance(exc, nev.NaturalEarthPackError)
            else "Provisioning failed due to an internal error. See the Error Log."
        )
        doc.provision_log = "\n".join(log_lines)
        doc.save(ignore_permissions=True)
        if not isinstance(exc, nev.NaturalEarthPackError):
            try:
                frappe.log_error(
                    title=f"Natural Earth Vector provisioning failed: {docname}",
                    message=frappe.get_traceback(),
                )
            except Exception:
                pass
        return {"ok": False, "status": doc.status}


@frappe.whitelist(methods=["GET", "POST"])
def get_provision_status(docname: str | None = None) -> dict:
    """Return the persisted state for an administrator's provisioning poll."""
    doc = _get_writable_pack_doc(docname)
    return {"status": doc.status, "message": doc.message or ""}


@frappe.whitelist(methods=["POST"])
def run_provision(docname: str | None = None) -> dict:
    """Queue Natural Earth provisioning on Frappe's long worker queue."""
    doc = _get_writable_pack_doc(docname)
    scales, layers = _provision_parameters(doc)
    if doc.status == "Provisioning" and _provision_job_is_active(doc.name):
        frappe.throw("Provisioning is already queued or running.", frappe.ValidationError)

    job_id = _provision_job_id(doc.name)
    doc.status = "Provisioning"
    doc.message = "Queued — waiting for a background worker."
    doc.provision_log = ""
    doc.save(ignore_permissions=True)
    try:
        frappe.enqueue(
            _run_provision_job,
            queue="long",
            timeout=6 * 60 * 60,
            job_id=job_id,
            deduplicate=True,
            enqueue_after_commit=True,
            docname=doc.name,
            scales=scales,
            layers=layers,
            source=doc.source,
            mirror_path=doc.mirror_path or None,
        )
    except Exception:
        doc.status = "Failed"
        doc.message = "Could not queue provisioning. See the Error Log."
        doc.provision_log = "Could not enqueue the provisioning job."
        doc.save(ignore_permissions=True)
        try:
            frappe.log_error(
                title=f"Natural Earth Vector provisioning enqueue failed: {doc.name}",
                message=frappe.get_traceback(),
            )
        except Exception:
            pass
        return {"queued": False, "status": doc.status}
    return {"queued": True, "status": doc.status, "job_id": job_id}
