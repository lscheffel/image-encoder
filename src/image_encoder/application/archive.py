"""Archive shard planning, creation, independent verification, and reconciliation (ADR-007)."""

from __future__ import annotations

from pathlib import Path

from image_encoder.application.contracts import CommandResult, ExitCode, error_result
from image_encoder.core.archiver import (
    DEFAULT_TARGET_SHARD_BYTES,
    BlobAssociation,
    BlobToArchive,
    ShardConflictError,
    ShardIntegrityError,
    UnsupportedAtomicPromoteError,
    build_shard,
    plan_shards,
    read_receipt,
    receipt_path_for,
    reconcile_shards_with_ledger,
    record_shard_in_ledger,
    verify_shard,
)
from image_encoder.persistence.database import CatalogDatabase


def _collect_blobs_to_archive(db: CatalogDatabase) -> list[BlobToArchive]:
    """Gather unique Blobs with an active local Location and all logical Asset associations."""
    rows = db.connection.execute(
        """
        SELECT
            b.content_sha256,
            b.size_bytes,
            c.asset_id,
            c.role,
            l.relative_path,
            sr.root_path
        FROM blobs b
        JOIN asset_components c ON c.content_sha256 = b.content_sha256
        JOIN locations l ON l.content_sha256 = b.content_sha256 AND l.link_state = 'active'
        JOIN storage_roots sr ON sr.volume_id = l.volume_guid
        ORDER BY b.content_sha256, c.asset_id, l.relative_path
        """
    ).fetchall()

    by_sha: dict[str, BlobToArchive] = {}
    seen_assoc: dict[str, set[tuple[str, str]]] = {}
    for r in rows:
        sha = str(r["content_sha256"])
        src_path = Path(str(r["root_path"])) / str(r["relative_path"])
        if sha not in by_sha:
            if not src_path.is_file():
                continue
            by_sha[sha] = BlobToArchive(
                content_sha256=sha,
                size_bytes=int(r["size_bytes"]),
                source_path=src_path,
                associations=[],
            )
            seen_assoc[sha] = set()
        key = (str(r["asset_id"]), str(r["role"]))
        if key not in seen_assoc[sha]:
            seen_assoc[sha].add(key)
            by_sha[sha].associations.append(
                BlobAssociation(
                    asset_id=key[0],
                    role=key[1],
                    original_paths=[str(r["relative_path"])],
                )
            )
        else:
            for assoc in by_sha[sha].associations:
                if assoc.asset_id == key[0] and assoc.role == key[1]:
                    rel = str(r["relative_path"])
                    if rel not in assoc.original_paths:
                        assoc.original_paths.append(rel)
    return list(by_sha.values())


def plan_archive_shards(
    *,
    catalog_path: Path,
    target_bytes: int = DEFAULT_TARGET_SHARD_BYTES,
) -> CommandResult:
    """Plan independent ZIP STORE shards without creating any files."""
    if target_bytes <= 0:
        return error_result(
            "archive.plan",
            exit_code=ExitCode.INVALID_USAGE,
            code="invalid_target_bytes",
            message="target_bytes must be > 0.",
        )
    if not catalog_path.is_file():
        return error_result(
            "archive.plan",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    with CatalogDatabase(catalog_path) as db:
        items = _collect_blobs_to_archive(db)
    shards = plan_shards(items, target_shard_bytes=target_bytes)
    return CommandResult(
        command="archive.plan",
        ok=True,
        exit_code=ExitCode.OK,
        summary={
            "shards_planned": len(shards),
            "blobs_planned": sum(len(s) for s in shards),
            "total_bytes": sum(b.size_bytes for s in shards for b in s),
        },
        data={
            "shards": [
                {
                    "shard_id": f"shard-{idx:03d}",
                    "entry_count": len(sh),
                    "size_bytes": sum(b.size_bytes for b in sh),
                }
                for idx, sh in enumerate(shards, start=1)
            ]
        },
    )


def create_archive_shards(
    *,
    catalog_path: Path,
    archive_dir: Path,
    target_bytes: int = DEFAULT_TARGET_SHARD_BYTES,
    destination: str = "terabox",
    dry_run: bool = False,
) -> CommandResult:
    """Build, independently verify, atomically promote, and record ZIP STORE shards."""
    if target_bytes <= 0:
        return error_result(
            "archive.create",
            exit_code=ExitCode.INVALID_USAGE,
            code="invalid_target_bytes",
            message="target_bytes must be > 0.",
            dry_run=dry_run,
        )
    if not catalog_path.is_file():
        return error_result(
            "archive.create",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
            dry_run=dry_run,
        )

    with CatalogDatabase(catalog_path) as db:
        items = _collect_blobs_to_archive(db)
        shards = plan_shards(items, target_shard_bytes=target_bytes)
        if dry_run:
            return CommandResult(
                command="archive.create",
                ok=True,
                exit_code=ExitCode.OK,
                dry_run=True,
                summary={
                    "shards_planned": len(shards),
                    "blobs_planned": sum(len(s) for s in shards),
                },
                data={"archive_dir": str(archive_dir)},
            )

        created: list[dict[str, object]] = []
        reused = 0
        try:
            for idx, sh in enumerate(shards, start=1):
                shard_id = f"shard-{idx:03d}"
                shard_path = archive_dir / f"{shard_id}.zip"
                built = build_shard(shard_id=shard_id, shard_path=shard_path, blobs=sh)
                if built.reused_existing:
                    reused += 1
                verified = verify_shard(built.shard_path, expected_receipt=built.receipt)
                record_shard_in_ledger(db, verified, built.receipt, destination=destination)
                created.append(
                    {
                        "shard_id": shard_id,
                        "shard_path": str(built.shard_path),
                        "shard_sha256": built.receipt.shard_sha256,
                        "entry_count": built.receipt.entry_count,
                        "size_bytes": built.receipt.size_bytes,
                        "reused_existing": built.reused_existing,
                    }
                )
        except ShardConflictError as exc:
            return error_result(
                "archive.create",
                exit_code=ExitCode.PARTIAL_OR_CONFLICT,
                code="shard_conflict",
                message=str(exc),
            )
        except ShardIntegrityError as exc:
            return error_result(
                "archive.create",
                exit_code=ExitCode.INTEGRITY_ERROR,
                code="shard_integrity_error",
                message=str(exc),
            )
        except UnsupportedAtomicPromoteError as exc:
            return error_result(
                "archive.create",
                exit_code=ExitCode.ENVIRONMENT_ERROR,
                code="unsupported_atomic_promote",
                message=str(exc),
            )

    return CommandResult(
        command="archive.create",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"shards_total": len(created), "reused_existing": reused},
        data={"shards": created},
    )


def verify_archive_shard(*, shard_path: Path) -> CommandResult:
    """Independently verify a ZIP STORE shard WITHOUT requiring SQLite."""
    if not shard_path.is_file():
        return error_result(
            "archive.verify",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="shard_not_found",
            message=f"Shard file not found: {shard_path}",
        )
    rpath = receipt_path_for(shard_path)
    expected_receipt = read_receipt(rpath) if rpath.is_file() else None
    try:
        verified = verify_shard(shard_path, expected_receipt=expected_receipt)
    except ShardIntegrityError as exc:
        return error_result(
            "archive.verify",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="shard_integrity_error",
            message=str(exc),
        )

    return CommandResult(
        command="archive.verify",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"entry_count": verified.entry_count, "size_bytes": verified.size_bytes},
        data={
            "shard_id": verified.shard_id,
            "shard_path": str(verified.shard_path),
            "shard_sha256": verified.shard_sha256,
            "internal_manifest_sha256": verified.internal_manifest_sha256,
            "receipt_checked": expected_receipt is not None,
        },
    )


def reconcile_archive_dir(
    *,
    catalog_path: Path,
    archive_dir: Path,
    destination: str = "terabox",
    dry_run: bool = False,
) -> CommandResult:
    """Discover promoted ZIP shards, rebuild missing receipts, and reconcile SQLite."""
    if not archive_dir.is_dir():
        return error_result(
            "archive.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="archive_dir_not_found",
            message=f"Archive directory not found: {archive_dir}",
            dry_run=dry_run,
        )
    if dry_run:
        zips = sorted(archive_dir.glob("*.zip"))
        missing_receipts = sum(1 for z in zips if not receipt_path_for(z).is_file())
        return CommandResult(
            command="archive.reconcile",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary={"shards_found": len(zips), "missing_receipts": missing_receipts},
        )
    if not catalog_path.is_file():
        return error_result(
            "archive.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    try:
        with CatalogDatabase(catalog_path) as db:
            info = reconcile_shards_with_ledger(db, archive_dir, destination=destination)
    except ShardIntegrityError as exc:
        return error_result(
            "archive.reconcile",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="shard_integrity_error",
            message=str(exc),
        )

    return CommandResult(
        command="archive.reconcile",
        ok=True,
        exit_code=ExitCode.OK,
        summary=info,
        data={"archive_dir": str(archive_dir), "destination": destination},
    )
