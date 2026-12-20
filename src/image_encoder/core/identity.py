"""Encapsulated RFC 9562 UUIDv7 generation and Blob hashing services.

Design constraints:
- P3-01: Python 3.12 stdlib ``uuid`` lacks native UUIDv7 (added in Python 3.14).
  All UUIDv7 generation is encapsulated in ``generate_uuidv7`` so callers never
  couple to the underlying implementation or external packages.
- Requirement A: ``partial_sha256`` is strictly a candidate-filter fingerprint
  for fast reconciliation. Only full ``content_sha256`` establishes Blob identity.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

PARTIAL_CHUNK_BYTES = 64 * 1024  # 64 KiB head + 64 KiB tail
HASH_READ_BUFFER_BYTES = 1024 * 1024  # 1 MiB streaming buffer

_UUID7_LOCK = threading.Lock()
_UUID7_LAST_MS = 0
_UUID7_SEQ = 0


def generate_uuidv7() -> str:
    """Return a monotonically increasing RFC 9562 UUIDv7 string (thread-safe)."""
    global _UUID7_LAST_MS, _UUID7_SEQ
    with _UUID7_LOCK:
        unix_ms = time.time_ns() // 1_000_000
        if unix_ms <= _UUID7_LAST_MS:
            unix_ms = _UUID7_LAST_MS
            _UUID7_SEQ += 1
            if _UUID7_SEQ > 0xFFF:
                unix_ms += 1
                _UUID7_LAST_MS = unix_ms
                _UUID7_SEQ = 0
        else:
            _UUID7_LAST_MS = unix_ms
            _UUID7_SEQ = secrets.randbits(12)
        rand_a = _UUID7_SEQ

    rand_b = secrets.randbits(62)
    value = (
        ((unix_ms & 0xFFFFFFFFFFFF) << 80)
        | (0x7 << 76)
        | ((rand_a & 0xFFF) << 64)
        | (0x2 << 62)
        | (rand_b & 0x3FFFFFFFFFFFFFFF)
    )
    return str(uuid.UUID(int=value))


def is_valid_uuidv7(value: str) -> bool:
    """Return True if ``value`` is a canonical RFC 9562 UUIDv7 string."""
    try:
        parsed = uuid.UUID(value)
    except ValueError:
        return False
    return parsed.version == 7 and str(parsed) == value.lower()


@dataclass(frozen=True)
class FileHashResult:
    """Hash pair computed from a file's bytes."""

    size_bytes: int
    partial_sha256: str  # Filter only; never used as Blob identity.
    content_sha256: str  # Authoritative Blob identity.


def compute_partial_sha256(path: Path, *, chunk_bytes: int = PARTIAL_CHUNK_BYTES) -> str:
    """Compute a fast candidate-filter fingerprint from file size, head, and tail bytes.

    WARNING: Do NOT use this value as Blob identity. Always confirm with ``compute_full_sha256``.
    """
    size = path.stat().st_size
    digest = hashlib.sha256()
    digest.update(f"{size}:".encode())
    if size == 0:
        return digest.hexdigest()

    with path.open("rb") as fh:
        head = fh.read(chunk_bytes)
        digest.update(head)
        if size > chunk_bytes:
            tail_offset = max(size - chunk_bytes, 0)
            fh.seek(tail_offset)
            digest.update(fh.read(chunk_bytes))
    return digest.hexdigest()


def compute_full_sha256(path: Path, *, buffer_bytes: int = HASH_READ_BUFFER_BYTES) -> str:
    """Compute the authoritative full-file SHA-256 hex digest using streaming reads."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(buffer_bytes)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def compute_file_hashes(
    path: Path,
    *,
    partial_chunk_bytes: int = PARTIAL_CHUNK_BYTES,
    buffer_bytes: int = HASH_READ_BUFFER_BYTES,
) -> FileHashResult:
    """Compute both ``partial_sha256`` and authoritative ``content_sha256`` in a single pass."""
    size = path.stat().st_size
    full_h = hashlib.sha256()
    partial_h = hashlib.sha256()
    partial_h.update(f"{size}:".encode())

    if size == 0:
        return FileHashResult(
            size_bytes=0,
            partial_sha256=partial_h.hexdigest(),
            content_sha256=full_h.hexdigest(),
        )

    head = bytearray()
    tail = bytearray()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(buffer_bytes)
            if not chunk:
                break
            full_h.update(chunk)
            if len(head) < partial_chunk_bytes:
                need = partial_chunk_bytes - len(head)
                head.extend(chunk[:need])
            if size > partial_chunk_bytes:
                if len(chunk) >= partial_chunk_bytes:
                    tail = bytearray(chunk[-partial_chunk_bytes:])
                else:
                    tail.extend(chunk)
                    if len(tail) > partial_chunk_bytes:
                        del tail[:-partial_chunk_bytes]

    partial_h.update(head)
    partial_h.update(tail)
    return FileHashResult(
        size_bytes=size,
        partial_sha256=partial_h.hexdigest(),
        content_sha256=full_h.hexdigest(),
    )
