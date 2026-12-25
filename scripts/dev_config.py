"""Single source of truth for resolving and bootstrapping the fixed dev SQLite catalog.

Never uses per-run temporary paths and never places the development catalog inside
``$HOME/corpora/image-encoder-corpus``. Reuses ``CatalogDatabase.open()`` so schema
creation and migrations follow the canonical repository mechanism.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from image_encoder.persistence.database import CatalogDatabase

APP_DIR_NAME = "image-encoder"
DEV_CATALOG_FILENAME = "catalog.sqlite"


def resolve_dev_catalog_path(override: str | Path | None = None) -> Path:
    """Resolve the single persistent, cross-platform development catalog path.

    Priority:
    1. Explicit ``override`` (``CATALOG=<path>`` or ``--catalog <path>``).
    2. Platform-standard per-user local data directory:
       - Windows: ``%LOCALAPPDATA%\\image-encoder\\dev\\catalog.sqlite``
       - macOS:   ``~/Library/Application Support/image-encoder/dev/catalog.sqlite``
       - POSIX:   ``$XDG_DATA_HOME/image-encoder/dev/catalog.sqlite``
                  (fallback: ``~/.local/share/image-encoder/dev/catalog.sqlite``)
    """
    if override is not None and str(override).strip():
        return Path(str(override).strip()).expanduser().resolve(strict=False)

    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        return (base / APP_DIR_NAME / "dev" / DEV_CATALOG_FILENAME).resolve(strict=False)

    if sys.platform == "darwin":
        return (
            Path.home() / "Library" / "Application Support" / APP_DIR_NAME / "dev" / DEV_CATALOG_FILENAME
        ).resolve(strict=False)

    xdg_data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data_home) if xdg_data_home else Path.home() / ".local" / "share"
    return (base / APP_DIR_NAME / "dev" / DEV_CATALOG_FILENAME).resolve(strict=False)


def ensure_dev_catalog(override: str | Path | None = None) -> Path:
    """Resolve the canonical dev catalog path and apply canonical migrations idempotently."""
    catalog_path = resolve_dev_catalog_path(override)
    db = CatalogDatabase(catalog_path)
    db.open()
    db.close()
    return catalog_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Resolve/bootstrap the fixed dev SQLite catalog.")
    parser.add_argument("--override", default=None, help="Optional CATALOG override path.")
    parser.add_argument(
        "--ensure",
        action="store_true",
        help="Ensure the directory exists and apply CatalogDatabase migrations.",
    )
    args = parser.parse_args(argv)
    path = ensure_dev_catalog(args.override) if args.ensure else resolve_dev_catalog_path(args.override)
    sys.stdout.write(f"{path}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
