"""Unidirectional IN -> WORK -> OUT defensive ingest pipeline with crash recovery (Phase 3B)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from image_encoder.core.identity import compute_full_sha256, generate_uuidv7
from image_encoder.core.models import (
    AssetComponentRecord,
    AssetKind,
    AssetRecord,
    BlobRecord,
    IngestOpState,
    LocationRecord,
)
from image_encoder.core.transfer import (
    DestinationConflictError,
    TransferIntegrityError,
    cleanup_orphaned_partials,
    copy_defensively,
)
from image_encoder.core.volume import VOLUME_MARKER_FILENAME, VolumeIdentity, resolve_volume_identity
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository

IngestStageHook = Literal[
    "before_source_read",
    "during_work_write",
    "after_work_hash",
    "during_out_write",
    "after_out_write_before_commit",
]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _infer_asset_kind(rel_path: str) -> AssetKind:
    ext = Path(rel_path).suffix.lower()
    if ext in {".mov", ".mp4"}:
        return "video"
    if ext in {".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif", ".avif", ".tif", ".tiff", ".bmp"}:
        return "still"
    return "other"


def _infer_format(rel_path: str) -> str:
    ext = Path(rel_path).suffix.lower().lstrip(".")
    return ext if ext else "unknown"


@dataclass(frozen=True)
class IngestItemResult:
    """Outcome of processing a single source file."""

    operation_id: str
    source_rel_path: str
    state: IngestOpState
    content_sha256: str | None = None
    asset_id: str | None = None
    error_message: str | None = None
    reused_existing: bool = False


@dataclass
class IngestBatchSummary:
    """Aggregated summary for a single ``IN -> WORK -> OUT`` run."""

    completed: int = 0
    reused_existing: int = 0
    failed_transient: int = 0
    source_changed: int = 0
    conflicts: int = 0
    orphaned_partials_removed: int = 0
    items: list[IngestItemResult] = field(default_factory=list)


class IngestPipeline:
    """Executes safe, idempotent, resumable ``IN -> WORK -> OUT`` ingestion.

    Source directory (``in_dir``) is treated as strictly read-only.
    """

    def __init__(self, db: CatalogDatabase) -> None:
        self._db = db
        self._repo = LedgerRepository(db)

    def _register_storage_root(self, identity: VolumeIdentity, root_path: Path) -> None:
        now = _utc_now()
        with self._db.connection:
            self._db.connection.execute(
                """
                INSERT INTO storage_roots (
                    volume_id, provider_kind, mount_alias, root_path,
                    resolution_method, is_persistent, created_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(volume_id) DO UPDATE SET
                    provider_kind = excluded.provider_kind,
                    mount_alias = excluded.mount_alias,
                    root_path = excluded.root_path,
                    resolution_method = excluded.resolution_method,
                    is_persistent = excluded.is_persistent,
                    last_seen_at = excluded.last_seen_at
                """,
                (
                    identity.volume_id,
                    identity.provider_kind,
                    identity.mount_alias,
                    str(root_path.resolve()),
                    identity.resolution_method,
                    int(identity.is_persistent),
                    now,
                    now,
                ),
            )

    def _get_or_create_operation(
        self,
        *,
        source_vol: VolumeIdentity,
        source_rel_path: str,
        work_vol: VolumeIdentity,
        out_vol: VolumeIdentity,
    ) -> tuple[str, IngestOpState, str | None, str | None]:
        conn = self._db.connection
        row = conn.execute(
            """
            SELECT operation_id, state, content_sha256, asset_id
            FROM ingest_operations
            WHERE source_volume_id = ? AND source_rel_path = ?
            """,
            (source_vol.volume_id, source_rel_path),
        ).fetchone()
        if row is not None:
            return (
                str(row["operation_id"]),
                row["state"],
                str(row["content_sha256"]) if row["content_sha256"] else None,
                str(row["asset_id"]) if row["asset_id"] else None,
            )

        op_id = generate_uuidv7()
        now = _utc_now()
        with conn:
            conn.execute(
                """
                INSERT INTO ingest_operations (
                    operation_id, source_volume_id, source_rel_path,
                    work_volume_id, work_rel_path, out_volume_id, out_rel_path,
                    state, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    op_id,
                    source_vol.volume_id,
                    source_rel_path,
                    work_vol.volume_id,
                    source_rel_path,
                    out_vol.volume_id,
                    source_rel_path,
                    now,
                    now,
                ),
            )
        return op_id, "pending", None, None

    def _update_operation(self, op_id: str, **fields: object) -> None:
        fields["updated_at"] = _utc_now()
        cols = ", ".join(f"{k} = ?" for k in fields)
        vals = list(fields.values()) + [op_id]
        with self._db.connection:
            self._db.connection.execute(
                f"UPDATE ingest_operations SET {cols} WHERE operation_id = ?",
                vals,
            )

    def run_in_work_out(
        self,
        *,
        in_dir: Path,
        work_dir: Path,
        out_dir: Path,
        in_volume_id: str | None = None,
        work_volume_id: str | None = None,
        out_volume_id: str | None = None,
        on_stage: Callable[[IngestStageHook, str], None] | None = None,
    ) -> IngestBatchSummary:
        """Ingest every non-partial, non-marker file from ``in_dir`` via ``work_dir`` to ``out_dir``."""
        in_root = in_dir.resolve()
        work_root = work_dir.resolve()
        out_root = out_dir.resolve()

        if in_root in (work_root, out_root):
            raise ValueError("Phase 3B supports only unidirectional IN -> WORK -> OUT.")
        if in_root in work_root.parents or in_root in out_root.parents:
            raise ValueError("WORK and OUT must not be located inside IN.")

        work_root.mkdir(parents=True, exist_ok=True)
        out_root.mkdir(parents=True, exist_ok=True)

        source_vol = resolve_volume_identity(in_root, explicit_volume_id=in_volume_id)
        work_vol = resolve_volume_identity(work_root, explicit_volume_id=work_volume_id)
        out_vol = resolve_volume_identity(out_root, explicit_volume_id=out_volume_id)

        self._register_storage_root(source_vol, in_root)
        self._register_storage_root(work_vol, work_root)
        self._register_storage_root(out_vol, out_root)

        summary = IngestBatchSummary()
        removed_work = cleanup_orphaned_partials(work_root)
        removed_out = cleanup_orphaned_partials(out_root)
        summary.orphaned_partials_removed = len(removed_work) + len(removed_out)

        source_files = sorted(
            p
            for p in in_root.rglob("*")
            if p.is_file()
            and not p.name.endswith(".partial")
            and p.name != VOLUME_MARKER_FILENAME
        )

        for src_path in source_files:
            rel_path = src_path.relative_to(in_root).as_posix()
            res = self._process_one(
                src_path=src_path,
                rel_path=rel_path,
                work_path=work_root / rel_path,
                out_path=out_root / rel_path,
                source_vol=source_vol,
                work_vol=work_vol,
                out_vol=out_vol,
                on_stage=on_stage,
            )
            summary.items.append(res)
            if res.state == "completed":
                summary.completed += 1
                if res.reused_existing:
                    summary.reused_existing += 1
            elif res.state == "failed_transient":
                summary.failed_transient += 1
            elif res.state == "source_changed":
                summary.source_changed += 1
            elif res.state == "conflict":
                summary.conflicts += 1

        return summary

    def _process_one(
        self,
        *,
        src_path: Path,
        rel_path: str,
        work_path: Path,
        out_path: Path,
        source_vol: VolumeIdentity,
        work_vol: VolumeIdentity,
        out_vol: VolumeIdentity,
        on_stage: Callable[[IngestStageHook, str], None] | None,
    ) -> IngestItemResult:
        op_id, current_state, existing_sha, existing_asset_id = self._get_or_create_operation(
            source_vol=source_vol,
            source_rel_path=rel_path,
            work_vol=work_vol,
            out_vol=out_vol,
        )

        # Resume check: only trust 'completed' if the OUT file actually exists with matching SHA-256.
        if (
            current_state == "completed"
            and existing_sha is not None
            and out_path.is_file()
            and compute_full_sha256(out_path) == existing_sha
        ):
            return IngestItemResult(
                operation_id=op_id,
                source_rel_path=rel_path,
                state="completed",
                content_sha256=existing_sha,
                asset_id=existing_asset_id,
                reused_existing=True,
            )

        try:
            if on_stage is not None:
                on_stage("before_source_read", rel_path)

            self._update_operation(op_id, state="staging", error_message=None)

            def _work_chunk_hook(_n: int) -> None:
                if on_stage is not None:
                    on_stage("during_work_write", rel_path)

            def _work_hash_hook(_sha: str) -> None:
                if on_stage is not None:
                    on_stage("after_work_hash", rel_path)

            stage_receipt = copy_defensively(
                src_path,
                work_path,
                on_write_chunk=_work_chunk_hook if on_stage is not None else None,
                on_after_hash=_work_hash_hook if on_stage is not None else None,
            )

            self._update_operation(
                op_id,
                state="staged",
                source_size_before=stage_receipt.source_size_before,
                source_mtime_ns_before=stage_receipt.source_mtime_ns_before,
                source_size_after=stage_receipt.source_size_after,
                source_mtime_ns_after=stage_receipt.source_mtime_ns_after,
                transferred_bytes=stage_receipt.transferred_bytes,
                stream_sha256=stage_receipt.stream_sha256,
                partial_sha256=stage_receipt.partial_sha256,
                work_sha256=stage_receipt.dest_sha256,
                evidence_level=stage_receipt.evidence_level,
            )

            self._update_operation(op_id, state="promoting")

            def _out_chunk_hook(_n: int) -> None:
                if on_stage is not None:
                    on_stage("during_out_write", rel_path)

            out_receipt = copy_defensively(
                work_path,
                out_path,
                on_write_chunk=_out_chunk_hook if on_stage is not None else None,
            )
            if out_receipt.dest_sha256 != stage_receipt.dest_sha256:
                raise TransferIntegrityError(
                    f"OUT sha256 ({out_receipt.dest_sha256}) != WORK sha256 ({stage_receipt.dest_sha256})"
                )

            if on_stage is not None:
                on_stage("after_out_write_before_commit", rel_path)

            now = _utc_now()
            content_sha = out_receipt.dest_sha256
            asset_id = existing_asset_id or generate_uuidv7()

            # Single transactional commit of Blob + Asset + Locations + operation completion.
            with self._db.connection:
                self._db.connection.execute(
                    """
                    INSERT INTO blobs (
                        content_sha256, size_bytes, partial_sha256, format, created_at
                    ) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(content_sha256) DO NOTHING
                    """,
                    (
                        content_sha,
                        stage_receipt.transferred_bytes,
                        stage_receipt.partial_sha256,
                        _infer_format(rel_path),
                        now,
                    ),
                )
                self._db.connection.execute(
                    """
                    INSERT INTO assets (
                        asset_id, kind, ingest_status, dedup_status, edit_status,
                        encode_status, gate_status, retention_status, created_at, updated_at
                    ) VALUES (?, ?, 'staged', 'unique', 'none', 'pending', 'pending', 'active_local', ?, ?)
                    ON CONFLICT(asset_id) DO UPDATE SET
                        ingest_status = 'staged',
                        updated_at = excluded.updated_at
                    """,
                    (asset_id, _infer_asset_kind(rel_path), now, now),
                )
                self._db.connection.execute(
                    """
                    INSERT INTO asset_components (asset_id, content_sha256, role)
                    VALUES (?, ?, 'primary')
                    ON CONFLICT(asset_id, content_sha256, role) DO NOTHING
                    """,
                    (asset_id, content_sha),
                )

                for vol, mtime_ns in (
                    (source_vol, stage_receipt.source_mtime_ns_after),
                    (work_vol, work_path.stat().st_mtime_ns),
                    (out_vol, out_path.stat().st_mtime_ns),
                ):
                    self._db.connection.execute(
                        """
                        INSERT INTO locations (
                            content_sha256, volume_guid, relative_path, mount_alias,
                            mtime_ns, last_seen_at, link_state
                        ) VALUES (?, ?, ?, ?, ?, ?, 'active')
                        ON CONFLICT(volume_guid, relative_path) DO UPDATE SET
                            content_sha256 = excluded.content_sha256,
                            mount_alias = excluded.mount_alias,
                            mtime_ns = excluded.mtime_ns,
                            last_seen_at = excluded.last_seen_at,
                            link_state = 'active'
                        """,
                        (content_sha, vol.volume_id, rel_path, vol.mount_alias, mtime_ns, now),
                    )

                self._db.connection.execute(
                    """
                    UPDATE ingest_operations
                    SET out_sha256 = ?,
                        content_sha256 = ?,
                        asset_id = ?,
                        state = 'completed',
                        error_message = NULL,
                        updated_at = ?
                    WHERE operation_id = ?
                    """,
                    (content_sha, content_sha, asset_id, now, op_id),
                )

            return IngestItemResult(
                operation_id=op_id,
                source_rel_path=rel_path,
                state="completed",
                content_sha256=content_sha,
                asset_id=asset_id,
                reused_existing=False,
            )
        except DestinationConflictError as exc:
            self._update_operation(op_id, state="conflict", error_message=str(exc))
            return IngestItemResult(
                operation_id=op_id,
                source_rel_path=rel_path,
                state="conflict",
                error_message=str(exc),
            )
        except TransferIntegrityError as exc:
            self._update_operation(op_id, state="source_changed", error_message=str(exc))
            return IngestItemResult(
                operation_id=op_id,
                source_rel_path=rel_path,
                state="source_changed",
                error_message=str(exc),
            )
        except OSError as exc:
            self._update_operation(op_id, state="failed_transient", error_message=str(exc))
            return IngestItemResult(
                operation_id=op_id,
                source_rel_path=rel_path,
                state="failed_transient",
                error_message=str(exc),
            )
        finally:
            # Keep unused model imports clearly referenced by repository contract.
            _ = (AssetComponentRecord, AssetRecord, BlobRecord, LocationRecord)
