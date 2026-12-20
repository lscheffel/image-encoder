"""Defensive streaming copy and intra-volume atomic promotion (P3B-02, P3B-05)."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from image_encoder.core.identity import PARTIAL_CHUNK_BYTES, compute_full_sha256

COPY_BUFFER_BYTES = 1024 * 1024  # 1 MiB
PARTIAL_SUFFIX = ".partial"

EVIDENCE_STAT_STABLE = "stat_stable_plus_stream_sha256"
EVIDENCE_STAT_CHANGED = "source_stat_changed_during_read"
EVIDENCE_COPY_MISMATCH = "staged_sha256_or_size_mismatch"


class TransferIntegrityError(RuntimeError):
    """Raised when source mutates during read or destination verification fails."""


class DestinationConflictError(FileExistsError):
    """Raised when a homonymous destination file exists with different bytes."""


@dataclass(frozen=True)
class TransferReceipt:
    """Verifiable evidence produced by a single defensive copy."""

    source_size_before: int
    source_mtime_ns_before: int
    source_size_after: int
    source_mtime_ns_after: int
    transferred_bytes: int
    stream_sha256: str
    partial_sha256: str
    dest_sha256: str
    evidence_level: str


def partial_path_for(dest: Path) -> Path:
    """Return the intra-volume ``.partial`` path adjacent to ``dest``."""
    return dest.with_name(f"{dest.name}{PARTIAL_SUFFIX}")


def cleanup_orphaned_partials(root: Path) -> list[Path]:
    """Remove leftover ``*.partial`` files under ``root`` (never deletes real media files)."""
    if not root.exists():
        return []
    removed: list[Path] = []
    for p in sorted(root.rglob(f"*{PARTIAL_SUFFIX}")):
        if p.is_file():
            p.unlink(missing_ok=True)
            removed.append(p)
    return removed


def copy_defensively(
    src: Path,
    dst: Path,
    *,
    buffer_bytes: int = COPY_BUFFER_BYTES,
    on_write_chunk: Callable[[int], None] | None = None,
    on_after_hash: Callable[[str], None] | None = None,
    allow_existing_same_hash: bool = True,
) -> TransferReceipt:
    """Copy ``src`` to ``dst`` via ``dst.partial`` with pre/post stat and SHA-256 verification.

    Note (P3B-02): stability of ``st_size`` and ``st_mtime_ns`` before/after reading does NOT
    formally prove OS-level immutability during the entire read window. The returned
    ``evidence_level`` records the exact strength of verification actually obtained.
    """
    before = src.stat()
    dst.parent.mkdir(parents=True, exist_ok=True)

    # Check homonym on destination before writing anything.
    if dst.exists():
        existing_sha = compute_full_sha256(dst, buffer_bytes=buffer_bytes)
        src_sha = compute_full_sha256(src, buffer_bytes=buffer_bytes)
        if existing_sha == src_sha and allow_existing_same_hash:
            after_same = src.stat()
            if before.st_size != after_same.st_size or before.st_mtime_ns != after_same.st_mtime_ns:
                raise TransferIntegrityError(
                    f"Source changed during homonym check: {src} ({EVIDENCE_STAT_CHANGED})"
                )
            partial_fp = _partial_digest_from_file(dst, before.st_size)
            return TransferReceipt(
                source_size_before=before.st_size,
                source_mtime_ns_before=before.st_mtime_ns,
                source_size_after=after_same.st_size,
                source_mtime_ns_after=after_same.st_mtime_ns,
                transferred_bytes=before.st_size,
                stream_sha256=src_sha,
                partial_sha256=partial_fp,
                dest_sha256=existing_sha,
                evidence_level=EVIDENCE_STAT_STABLE,
            )
        raise DestinationConflictError(
            f"Destination exists with different content: {dst} "
            f"(existing={existing_sha[:12]}, source={src_sha[:12]})"
        )

    tmp = partial_path_for(dst)
    if tmp.exists():
        tmp.unlink(missing_ok=True)

    stream_h = hashlib.sha256()
    partial_h = hashlib.sha256()
    partial_h.update(f"{before.st_size}:".encode())
    head = bytearray()
    tail = bytearray()
    transferred = 0

    try:
        with src.open("rb") as fin, tmp.open("wb") as fout:
            while True:
                chunk = fin.read(buffer_bytes)
                if not chunk:
                    break
                stream_h.update(chunk)
                if len(head) < PARTIAL_CHUNK_BYTES:
                    need = PARTIAL_CHUNK_BYTES - len(head)
                    head.extend(chunk[:need])
                if before.st_size > PARTIAL_CHUNK_BYTES:
                    if len(chunk) >= PARTIAL_CHUNK_BYTES:
                        tail = bytearray(chunk[-PARTIAL_CHUNK_BYTES:])
                    else:
                        tail.extend(chunk)
                        if len(tail) > PARTIAL_CHUNK_BYTES:
                            del tail[:-PARTIAL_CHUNK_BYTES]
                fout.write(chunk)
                transferred += len(chunk)
                if on_write_chunk is not None:
                    on_write_chunk(transferred)
            fout.flush()
            os.fsync(fout.fileno())

        after = src.stat()
        stream_sha = stream_h.hexdigest()
        partial_h.update(head)
        partial_h.update(tail)
        partial_sha = partial_h.hexdigest()

        if on_after_hash is not None:
            on_after_hash(stream_sha)

        if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
            raise TransferIntegrityError(
                f"Source changed during read: {src} ({EVIDENCE_STAT_CHANGED})"
            )
        if transferred != before.st_size:
            raise TransferIntegrityError(
                f"Transferred bytes ({transferred}) != source size ({before.st_size}): {src}"
            )

        staged_size = tmp.stat().st_size
        staged_sha = compute_full_sha256(tmp, buffer_bytes=buffer_bytes)
        if staged_size != transferred or staged_sha != stream_sha:
            raise TransferIntegrityError(
                f"Destination verification failed for {dst} ({EVIDENCE_COPY_MISMATCH})"
            )

        # Intra-volume atomic rename: tmp is adjacent to dst.
        os.replace(tmp, dst)

        return TransferReceipt(
            source_size_before=before.st_size,
            source_mtime_ns_before=before.st_mtime_ns,
            source_size_after=after.st_size,
            source_mtime_ns_after=after.st_mtime_ns,
            transferred_bytes=transferred,
            stream_sha256=stream_sha,
            partial_sha256=partial_sha,
            dest_sha256=staged_sha,
            evidence_level=EVIDENCE_STAT_STABLE,
        )
    except Exception:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        raise


def _partial_digest_from_file(path: Path, size: int) -> str:
    digest = hashlib.sha256()
    digest.update(f"{size}:".encode())
    if size == 0:
        return digest.hexdigest()
    with path.open("rb") as fh:
        digest.update(fh.read(PARTIAL_CHUNK_BYTES))
        if size > PARTIAL_CHUNK_BYTES:
            fh.seek(max(size - PARTIAL_CHUNK_BYTES, 0))
            digest.update(fh.read(PARTIAL_CHUNK_BYTES))
    return digest.hexdigest()
