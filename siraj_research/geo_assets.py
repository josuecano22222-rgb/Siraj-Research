# Copyright (c) 2026, SIRAJ and contributors
# For license information, please see license.txt
"""Make the exported offline package actually reachable by the browser.

Frappe serves ``/assets/<app>/…`` from ``<bench>/sites/assets/<app>``, which is
normally a symlink to ``apps/<app>/<app>/public`` created at install time. When
that link lives outside the export path (a copied ``assets`` tree, a bench
whose link predates a new subdirectory, a container image that flattened the
symlink), the package is written to disk and still 404s in the browser — the
client then has no index at all and every click falls back to bbox guessing.

This module repairs the link and reports what an HTTP client would see, so
``export`` can say ``"readable": true`` instead of leaving the operator to
discover it in devtools. It is frappe-free, so it can be tested directly.
"""
from __future__ import annotations

import os
from pathlib import Path


def _lexists(path: Path) -> bool:
    """`Path.exists()` follows symlinks; a dangling link still needs repair."""
    return os.path.lexists(path)


def ensure_asset_link(public_file: str | Path, public_root: str | Path,
                      assets_dir: str | Path, app: str = "siraj_research") -> dict:
    """Ensure ``assets_dir/app/<rel>`` reaches ``public_file``.

    ``public_root`` is the app's ``public`` directory and ``public_file`` a file
    inside it. The link is repaired in place (per-app symlink, or a link for the
    file's subdirectory when ``assets_dir/app`` is a real directory). Nothing
    raises: a failure is reported, because an export that wrote the file is
    still useful information.
    """
    public_file = Path(public_file)
    public_root = Path(public_root).resolve()
    assets_dir = Path(assets_dir)
    link = assets_dir / app
    result = {
        "assets_dir": str(assets_dir),
        "link": str(link),
        "public_root": str(public_root),
        "created": False,
        "repaired": False,
        "readable": False,
        "url": None,
    }
    try:
        relative = public_file.resolve().relative_to(public_root)
    except Exception:
        result["error"] = "file is outside the app's public directory"
        return result
    result["url"] = f"/assets/{app}/{relative.as_posix()}"
    served = link / relative

    try:
        if not assets_dir.is_dir():
            result["error"] = "assets directory is missing"
            return result

        if not _lexists(link):
            os.symlink(os.path.relpath(public_root, link.parent), link)
            result["created"] = True
        elif link.is_symlink() and link.resolve() != public_root:
            # A stale link pointing at an older checkout: repoint it.
            os.unlink(link)
            os.symlink(os.path.relpath(public_root, link.parent), link)
            result["repaired"] = True
        elif not link.is_symlink() and not (link / relative.parent).exists():
            # A real directory (copied assets): link just the subdirectory.
            parent_in_public = public_root / relative.parent
            parent_in_link = link / relative.parent
            parent_in_link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.path.relpath(parent_in_public, parent_in_link.parent),
                       parent_in_link)
            result["repaired"] = True

        result["readable"] = served.is_file()
        if not result["readable"]:
            result["error"] = "the link exists but does not expose the file"
    except Exception as exc:  # pragma: no cover - permissions, odd filesystems
        result["error"] = str(exc)
        result["readable"] = served.is_file()
    return result
