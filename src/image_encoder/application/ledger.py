"""Ledger verify, export, and rebuild Application Services (ADR-007)."""

from __future__ import annotations

from pathlib import Path

from image_encoder.application.contracts import CommandResult, ExitCode, error_result
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import (
    LedgerRepository,
    ManifestIntegrityError,
    verify_manifest_checksum,
)


def verify_ledger(*, catalog_path: Path) -> CommandResult:
    """Verify SQLite integrity and foreign keys on an existing catalog."""
    if not catalog_path.is_file():
        return error_result(
            "ledger.verify",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )
    with CatalogDatabase(catalog_path) as db:
        ok, issues = db.integrity_check()
        return CommandResult(
            command="ledger.verify",
            ok=ok,
            exit_code=ExitCode.OK if ok else ExitCode.INTEGRITY_ERROR,
            summary={
                "integrity_ok": ok,
                "schema_version": db.schema_version(),
                "issues_count": len(issues),
            },
            data={"catalog_path": str(catalog_path), "issues": issues},
        )


def export_manifests(
    *,
    catalog_path: Path,
    out_dir: Path,
    dry_run: bool = False,
) -> CommandResult:
    """Export sealed ``vault-manifest.jsonl`` and ``archive-manifest.jsonl`` with ``.sha256``."""
    if not catalog_path.is_file():
        return error_result(
            "ledger.export",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
            dry_run=dry_run,
        )
    vault_path = out_dir / "vault-manifest.jsonl"
    archive_path = out_dir / "archive-manifest.jsonl"
    if dry_run:
        with CatalogDatabase(catalog_path) as db:
            counts = {
                "blobs": int(db.connection.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]),
                "assets": int(db.connection.execute("SELECT COUNT(*) FROM assets").fetchone()[0]),
                "archive_shards": int(
                    db.connection.execute("SELECT COUNT(*) FROM archive_shards").fetchone()[0]
                ),
            }
        return CommandResult(
            command="ledger.export",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary=counts,
            data={"vault_manifest": str(vault_path), "archive_manifest": str(archive_path)},
        )

    with CatalogDatabase(catalog_path) as db:
        repo = LedgerRepository(db)
        vp, vc, vsha = repo.export_vault_manifest(vault_path)
        ap, ac, asha = repo.export_archive_manifest(archive_path)

    return CommandResult(
        command="ledger.export",
        ok=True,
        exit_code=ExitCode.OK,
        dry_run=False,
        summary={"exported_manifests": 2},
        data={
            "vault_manifest": str(vp),
            "vault_checksum_file": str(vc),
            "vault_sha256": vsha,
            "archive_manifest": str(ap),
            "archive_checksum_file": str(ac),
            "archive_sha256": asha,
        },
    )


def rebuild_ledger(
    *,
    vault_manifest: Path,
    catalog_path: Path,
    archive_manifest: Path | None = None,
    dry_run: bool = False,
) -> CommandResult:
    """Rebuild a SQLite catalog from sealed JSONL manifests verified by checksum."""
    try:
        verify_manifest_checksum(vault_manifest)
        if archive_manifest is not None:
            verify_manifest_checksum(archive_manifest)
    except ManifestIntegrityError as exc:
        return error_result(
            "ledger.rebuild",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="manifest_integrity_error",
            message=str(exc),
            dry_run=dry_run,
        )

    if dry_run:
        return CommandResult(
            command="ledger.rebuild",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary={"checksums_verified": True},
            data={
                "target_catalog": str(catalog_path),
                "vault_manifest": str(vault_manifest),
                "archive_manifest": str(archive_manifest) if archive_manifest else None,
            },
        )

    try:
        with CatalogDatabase(catalog_path) as db:
            counts = LedgerRepository(db).rebuild_from_manifests(vault_manifest, archive_manifest)
            ok, issues = db.integrity_check()
    except ManifestIntegrityError as exc:
        return error_result(
            "ledger.rebuild",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="manifest_integrity_error",
            message=str(exc),
        )

    return CommandResult(
        command="ledger.rebuild",
        ok=ok,
        exit_code=ExitCode.OK if ok else ExitCode.INTEGRITY_ERROR,
        dry_run=False,
        summary=counts,
        data={"catalog_path": str(catalog_path), "issues": issues},
    )
