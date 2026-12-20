"""Catalog scan, status, and reconcile Application Services (ADR-007)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from image_encoder.application.contracts import CommandResult, ExitCode, error_result
from image_encoder.core.reconcile import reconcile_root
from image_encoder.core.volume import (
    VOLUME_MARKER_FILENAME,
    UnresolvedVolumeIdentityError,
    resolve_volume_identity,
)
from image_encoder.persistence.database import CatalogDatabase


def scan_root(
    *,
    catalog_path: Path,
    root_dir: Path,
    volume_id: str | None = None,
    dry_run: bool = False,
) -> CommandResult:
    """Read-only inventory of files and volume identity under ``root_dir``."""
    _ = catalog_path  # Kept for uniform contract; scan never mutates catalog.
    try:
        vol = resolve_volume_identity(root_dir, explicit_volume_id=volume_id)
    except UnresolvedVolumeIdentityError as exc:
        return error_result(
            "catalog.scan",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="unresolved_volume_identity",
            message=str(exc),
            dry_run=dry_run,
        )

    resolved = root_dir.resolve()
    files = sorted(
        p
        for p in resolved.rglob("*")
        if p.is_file() and not p.name.endswith(".partial") and p.name != VOLUME_MARKER_FILENAME
    )
    total_bytes = sum(p.stat().st_size for p in files)
    by_ext: dict[str, int] = {}
    for p in files:
        ext = p.suffix.lower().lstrip(".") or "(none)"
        by_ext[ext] = by_ext.get(ext, 0) + 1

    return CommandResult(
        command="catalog.scan",
        ok=True,
        exit_code=ExitCode.OK,
        dry_run=dry_run,
        summary={"files_found": len(files), "total_bytes": total_bytes},
        data={
            "volume_id": vol.volume_id,
            "provider_kind": vol.provider_kind,
            "is_persistent": vol.is_persistent,
            "by_extension": by_ext,
        },
    )


def catalog_status(*, catalog_path: Path) -> CommandResult:
    """Return read-only summary counts across the operational SQLite Ledger."""
    if not catalog_path.is_file():
        return error_result(
            "catalog.status",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    with CatalogDatabase(catalog_path) as db:
        conn = db.connection
        counts: dict[str, Any] = {
            "blobs": int(conn.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]),
            "assets": int(conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]),
            "derivations": int(conn.execute("SELECT COUNT(*) FROM derivations").fetchone()[0]),
            "locations_active": int(
                conn.execute("SELECT COUNT(*) FROM locations WHERE link_state = 'active'").fetchone()[0]
            ),
            "locations_missing": int(
                conn.execute("SELECT COUNT(*) FROM locations WHERE link_state = 'missing'").fetchone()[0]
            ),
            "locations_moved": int(
                conn.execute("SELECT COUNT(*) FROM locations WHERE link_state = 'moved'").fetchone()[0]
            ),
            "ingest_completed": int(
                conn.execute(
                    "SELECT COUNT(*) FROM ingest_operations WHERE state = 'completed'"
                ).fetchone()[0]
            ),
            "ingest_pending_or_failed": int(
                conn.execute(
                    "SELECT COUNT(*) FROM ingest_operations WHERE state != 'completed'"
                ).fetchone()[0]
            ),
            "dedup_candidates_pending": int(
                conn.execute(
                    "SELECT COUNT(*) FROM dedup_candidates WHERE decision = 'pending_review'"
                ).fetchone()[0]
            ),
            "archive_shards": int(
                conn.execute("SELECT COUNT(*) FROM archive_shards").fetchone()[0]
            ),
        }
        schema_ver = db.schema_version()

    return CommandResult(
        command="catalog.status",
        ok=True,
        exit_code=ExitCode.OK,
        summary=counts,
        data={"catalog_path": str(catalog_path), "schema_version": schema_ver},
    )


def reconcile_catalog_root(
    *,
    catalog_path: Path,
    root_dir: Path,
    volume_id: str | None = None,
    scan_complete: bool = True,
    dry_run: bool = False,
) -> CommandResult:
    """Reconcile observed files under ``root_dir`` against persisted ``locations``."""
    try:
        vol = resolve_volume_identity(root_dir, explicit_volume_id=volume_id)
    except UnresolvedVolumeIdentityError as exc:
        return error_result(
            "catalog.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="unresolved_volume_identity",
            message=str(exc),
            dry_run=dry_run,
        )

    if dry_run:
        resolved = root_dir.resolve()
        observed = [
            p
            for p in resolved.rglob("*")
            if p.is_file() and not p.name.endswith(".partial") and p.name != VOLUME_MARKER_FILENAME
        ]
        return CommandResult(
            command="catalog.reconcile",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary={"observed_files": len(observed), "scan_complete": scan_complete},
            data={"volume_id": vol.volume_id, "root_dir": str(resolved)},
        )

    if not catalog_path.is_file():
        return error_result(
            "catalog.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    with CatalogDatabase(catalog_path) as db:
        report = reconcile_root(
            db,
            root_dir,
            volume_id=vol.volume_id,
            scan_complete=scan_complete,
        )

    return CommandResult(
        command="catalog.reconcile",
        ok=True,
        exit_code=ExitCode.OK,
        dry_run=False,
        summary={
            "unchanged": report.unchanged,
            "additional_copies": report.additional_copies,
            "probable_moves": report.probable_moves,
            "new_volume_locations": report.new_volume_locations,
            "missing_confirmed": report.missing_confirmed,
            "unknown_incomplete_scan": report.unknown_incomplete_scan,
        },
        data={
            "volume_id": report.volume_guid,
            "scan_complete": report.scan_complete,
            "events": [
                {
                    "classification": e.classification,
                    "volume_guid": e.volume_guid,
                    "relative_path": e.relative_path,
                    "content_sha256": e.content_sha256,
                    "related_path": e.related_path,
                }
                for e in report.events
            ],
        },
    )
