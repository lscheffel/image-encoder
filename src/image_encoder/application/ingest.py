"""Defensive IN -> WORK -> OUT ingest Application Services (ADR-007)."""

from __future__ import annotations

from pathlib import Path

from image_encoder.application.contracts import CommandError, CommandResult, ExitCode, error_result
from image_encoder.core.ingest import IngestPipeline
from image_encoder.core.volume import (
    VOLUME_MARKER_FILENAME,
    UnresolvedVolumeIdentityError,
    resolve_volume_identity,
)
from image_encoder.persistence.database import CatalogDatabase


def run_ingest(
    *,
    command: str = "ingest.run",
    catalog_path: Path,
    in_dir: Path,
    work_dir: Path,
    out_dir: Path,
    in_volume_id: str | None = None,
    work_volume_id: str | None = None,
    out_volume_id: str | None = None,
    dry_run: bool = False,
) -> CommandResult:
    """Execute or simulate unidirectional defensive ``IN -> WORK -> OUT`` ingestion."""
    in_root = in_dir.resolve()
    work_root = work_dir.resolve()
    out_root = out_dir.resolve()

    if in_root in (work_root, out_root):
        return error_result(
            command,
            exit_code=ExitCode.INVALID_USAGE,
            code="invalid_topology",
            message="Phase 4A supports only unidirectional IN -> WORK -> OUT.",
            dry_run=dry_run,
        )
    if in_root in work_root.parents or in_root in out_root.parents:
        return error_result(
            command,
            exit_code=ExitCode.INVALID_USAGE,
            code="invalid_topology",
            message="WORK and OUT must not be located inside IN.",
            dry_run=dry_run,
        )

    try:
        src_vol = resolve_volume_identity(in_root, explicit_volume_id=in_volume_id)
    except UnresolvedVolumeIdentityError as exc:
        return error_result(
            command,
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="unresolved_volume_identity",
            message=str(exc),
            dry_run=dry_run,
        )

    if dry_run:
        candidates = sorted(
            p
            for p in in_root.rglob("*")
            if p.is_file() and not p.name.endswith(".partial") and p.name != VOLUME_MARKER_FILENAME
        )
        return CommandResult(
            command=command,
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary={"files_planned": len(candidates)},
            data={
                "source_volume_id": src_vol.volume_id,
                "in_dir": str(in_root),
                "work_dir": str(work_root),
                "out_dir": str(out_root),
            },
        )

    try:
        with CatalogDatabase(catalog_path) as db:
            summary = IngestPipeline(db).run_in_work_out(
                in_dir=in_root,
                work_dir=work_root,
                out_dir=out_root,
                in_volume_id=in_volume_id,
                work_volume_id=work_volume_id,
                out_volume_id=out_volume_id,
            )
    except UnresolvedVolumeIdentityError as exc:
        return error_result(
            command,
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="unresolved_volume_identity",
            message=str(exc),
        )
    except ValueError as exc:
        return error_result(
            command,
            exit_code=ExitCode.INVALID_USAGE,
            code="invalid_ingest_request",
            message=str(exc),
        )

    has_issues = (summary.failed_transient + summary.source_changed + summary.conflicts) > 0
    errors = [
        CommandError(code=item.state, message=f"{item.source_rel_path}: {item.error_message}")
        for item in summary.items
        if item.state != "completed" and item.error_message
    ]
    return CommandResult(
        command=command,
        ok=not has_issues,
        exit_code=ExitCode.PARTIAL_OR_CONFLICT if has_issues else ExitCode.OK,
        dry_run=False,
        summary={
            "completed": summary.completed,
            "reused_existing": summary.reused_existing,
            "failed_transient": summary.failed_transient,
            "source_changed": summary.source_changed,
            "conflicts": summary.conflicts,
            "orphaned_partials_removed": summary.orphaned_partials_removed,
        },
        data={
            "items": [
                {
                    "operation_id": item.operation_id,
                    "source_rel_path": item.source_rel_path,
                    "state": item.state,
                    "content_sha256": item.content_sha256,
                    "asset_id": item.asset_id,
                    "reused_existing": item.reused_existing,
                }
                for item in summary.items
            ]
        },
        errors=errors,
    )
