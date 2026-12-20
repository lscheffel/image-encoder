"""Streaming ZIP STORE shard archiver, independent verifier, and reconciler (Phase 3D).

Design invariants:
- P3D-01: Two distinct manifests: internal ``archive-manifest.json`` (content identity)
  and external ``<shard>.receipt.json`` (physical package identity). Verification
  works completely independently of SQLite.
- P3D-02: ``ZIP_STORED`` + ``allowZip64=True`` + streaming writes. Shards target a
  configurable byte limit (default 300 MiB); Blobs are never split across shards.
- P3D-03: Full verification reopens the ZIP, checks member paths, runs ``testzip()``,
  and streams every Blob recomputing size + SHA-256 against the internal manifest.
- P3D-04: Intra-volume ``.partial`` promotion NEVER silently overwrites an existing
  shard with different content.
- P3D-05: Crash recovery & reconciliation discover promoted shards missing receipts
  or SQLite commits without creating duplicates.
"""

from __future__ import annotations

import hashlib
import json
import os
import posixpath
import zipfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from image_encoder.core.identity import compute_full_sha256
from image_encoder.core.models import ArchiveEntryRecord, ArchiveShardRecord
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository

PACKAGER_VERSION = "0.1.0"
INTERNAL_MANIFEST_NAME = "archive-manifest.json"
MANIFEST_FORMAT_VERSION = "1.0"
DEFAULT_TARGET_SHARD_BYTES = 300 * 1024 * 1024  # 300 MiB
STREAM_BUFFER_BYTES = 1024 * 1024  # 1 MiB

ArchiveStageHook = Literal[
    "during_zip_write",
    "after_zip_close",
    "during_verify",
    "after_verify_before_promote",
    "after_promote_before_receipt",
    "after_receipt_before_commit",
]


class ShardIntegrityError(ValueError):
    """Raised when a ZIP shard fails structure, CRC, path-safety, or SHA-256 verification."""


class ShardConflictError(FileExistsError):
    """Raised when a destination shard already exists with different bytes."""


class UnsupportedAtomicPromoteError(RuntimeError):
    """Raised when the filesystem provides no atomic no-overwrite promotion primitive."""


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def validate_safe_member_path(name: str) -> None:
    """Reject absolute paths, backslashes, drive prefixes, and ``..`` traversal."""
    if not name or "\x00" in name:
        raise ShardIntegrityError(f"Invalid empty or NUL member path: {name!r}")
    if name.startswith("/") or name.startswith("\\") or "\\" in name:
        raise ShardIntegrityError(f"Unsafe absolute or backslash member path: {name!r}")
    if len(name) >= 2 and name[1] == ":" and name[0].isalpha():
        raise ShardIntegrityError(f"Unsafe drive-qualified member path: {name!r}")
    norm = posixpath.normpath(name)
    if norm.startswith("..") or norm.startswith("/") or "/../" in f"/{norm}/":
        raise ShardIntegrityError(f"Unsafe path traversal in member: {name!r}")


def blob_entry_path(content_sha256: str) -> str:
    """Return canonical content-addressed internal path for a Blob inside a shard."""
    sha = content_sha256.lower()
    if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        raise ValueError(f"Invalid SHA-256 hex digest: {content_sha256!r}")
    return f"blobs/{sha[:2]}/{sha}"


def receipt_path_for(shard_path: Path) -> Path:
    """Return the adjacent external receipt JSON path for a shard file."""
    return shard_path.with_name(f"{shard_path.name}.receipt.json")


@dataclass(frozen=True)
class BlobAssociation:
    """Logical Asset/Location provenance preserved inside the shard manifest."""

    asset_id: str
    role: str
    original_paths: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class BlobToArchive:
    """Input item describing a single immutable Blob to store once in a shard."""

    content_sha256: str
    size_bytes: int
    source_path: Path
    associations: list[BlobAssociation]


@dataclass(frozen=True)
class InternalManifestEntry:
    """Single Blob descriptor inside ``archive-manifest.json``."""

    content_sha256: str
    size_bytes: int
    entry_path: str
    associations: list[dict[str, Any]]


@dataclass(frozen=True)
class ExternalShardReceipt:
    """External receipt identifying the physical ZIP shard package."""

    format_version: str
    shard_id: str
    shard_filename: str
    size_bytes: int
    shard_sha256: str
    entry_count: int
    internal_manifest_sha256: str
    packager_version: str
    created_at: str


@dataclass(frozen=True)
class ShardVerificationResult:
    """Result of full independent verification (requires zero SQLite access)."""

    shard_path: Path
    shard_id: str
    shard_sha256: str
    size_bytes: int
    entry_count: int
    internal_manifest_sha256: str
    blobs: list[InternalManifestEntry]


@dataclass(frozen=True)
class ShardBuildResult:
    """Outcome of building or reusing a single archive shard."""

    shard_path: Path
    receipt_path: Path
    receipt: ExternalShardReceipt
    reused_existing: bool = False


def plan_shards(
    items: list[BlobToArchive],
    *,
    target_shard_bytes: int = DEFAULT_TARGET_SHARD_BYTES,
) -> list[list[BlobToArchive]]:
    """Partition deduplicated Blobs into independent shards without ever splitting a Blob."""
    if target_shard_bytes <= 0:
        raise ValueError("target_shard_bytes must be > 0.")

    # Deduplicate by content_sha256 while merging associations (never store duplicate bytes).
    by_sha: dict[str, BlobToArchive] = {}
    for item in sorted(items, key=lambda x: x.content_sha256):
        sha = item.content_sha256.lower()
        if sha not in by_sha:
            by_sha[sha] = BlobToArchive(
                content_sha256=sha,
                size_bytes=item.size_bytes,
                source_path=item.source_path,
                associations=list(item.associations),
            )
        else:
            existing = by_sha[sha]
            existing.associations.extend(item.associations)

    shards: list[list[BlobToArchive]] = []
    current: list[BlobToArchive] = []
    current_bytes = 0

    for blob in by_sha.values():
        if blob.size_bytes > target_shard_bytes:
            if current:
                shards.append(current)
                current = []
                current_bytes = 0
            shards.append([blob])  # Exclusive shard for oversized Blob
            continue

        if current and (current_bytes + blob.size_bytes > target_shard_bytes):
            shards.append(current)
            current = []
            current_bytes = 0

        current.append(blob)
        current_bytes += blob.size_bytes

    if current:
        shards.append(current)

    return shards


def verify_shard(
    shard_path: Path,
    *,
    expected_receipt: ExternalShardReceipt | None = None,
    buffer_bytes: int = STREAM_BUFFER_BYTES,
) -> ShardVerificationResult:
    """Verify ZIP structure, member paths, CRC, every Blob's size + SHA-256, and package SHA-256.

    Operates completely independently of SQLite (P3D-01, P3D-03).
    """
    if not shard_path.is_file():
        raise ShardIntegrityError(f"Shard file not found: {shard_path}")

    physical_size = shard_path.stat().st_size
    with zipfile.ZipFile(shard_path, mode="r", allowZip64=True) as zf:
        infos = zf.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ShardIntegrityError(f"Duplicate member names in shard: {shard_path.name}")
        for name in names:
            validate_safe_member_path(name)

        if INTERNAL_MANIFEST_NAME not in names:
            raise ShardIntegrityError(f"Missing {INTERNAL_MANIFEST_NAME} in {shard_path.name}")

        manifest_bytes = zf.read(INTERNAL_MANIFEST_NAME)
        manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
        try:
            manifest_data = json.loads(manifest_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ShardIntegrityError(f"Invalid {INTERNAL_MANIFEST_NAME}: {exc}") from exc

        if manifest_data.get("format_version") != MANIFEST_FORMAT_VERSION:
            raise ShardIntegrityError(
                f"Unsupported internal manifest format_version: {manifest_data.get('format_version')!r}"
            )
        shard_id = str(manifest_data.get("shard_id", ""))
        raw_blobs = manifest_data.get("blobs")
        if not shard_id or not isinstance(raw_blobs, list):
            raise ShardIntegrityError("Internal manifest missing shard_id or blobs list.")

        entries: list[InternalManifestEntry] = []
        expected_members: set[str] = {INTERNAL_MANIFEST_NAME}
        for rb in raw_blobs:
            entry = InternalManifestEntry(
                content_sha256=str(rb["content_sha256"]).lower(),
                size_bytes=int(rb["size_bytes"]),
                entry_path=str(rb["entry_path"]),
                associations=list(rb.get("associations", [])),
            )
            validate_safe_member_path(entry.entry_path)
            expected_members.add(entry.entry_path)
            entries.append(entry)

        if manifest_data.get("entry_count") != len(entries):
            raise ShardIntegrityError("Internal manifest entry_count does not match blobs length.")

        actual_members = set(names)
        if actual_members != expected_members:
            extra = sorted(actual_members - expected_members)
            missing = sorted(expected_members - actual_members)
            raise ShardIntegrityError(
                f"Shard member mismatch (extra={extra}, missing={missing})"
            )

        bad_crc = zf.testzip()
        if bad_crc is not None:
            raise ShardIntegrityError(f"ZIP CRC check failed on member: {bad_crc}")

        # Full cryptographic verification of every Blob entry (beyond CRC/testzip).
        for entry in entries:
            h = hashlib.sha256()
            read_bytes = 0
            with zf.open(entry.entry_path, mode="r") as member:
                while True:
                    chunk = member.read(buffer_bytes)
                    if not chunk:
                        break
                    h.update(chunk)
                    read_bytes += len(chunk)
            actual_sha = h.hexdigest()
            if read_bytes != entry.size_bytes:
                raise ShardIntegrityError(
                    f"Size mismatch for {entry.entry_path}: expected {entry.size_bytes}, got {read_bytes}"
                )
            if actual_sha != entry.content_sha256:
                raise ShardIntegrityError(
                    f"SHA-256 mismatch for {entry.entry_path}: "
                    f"expected {entry.content_sha256}, got {actual_sha}"
                )

    shard_sha = compute_full_sha256(shard_path, buffer_bytes=buffer_bytes)

    if expected_receipt is not None:
        if expected_receipt.shard_sha256.lower() != shard_sha.lower():
            raise ShardIntegrityError(
                f"Package SHA-256 mismatch for {shard_path.name}: "
                f"receipt={expected_receipt.shard_sha256}, actual={shard_sha}"
            )
        if expected_receipt.size_bytes != physical_size:
            raise ShardIntegrityError(
                f"Package size mismatch for {shard_path.name}: "
                f"receipt={expected_receipt.size_bytes}, actual={physical_size}"
            )
        if expected_receipt.entry_count != len(entries):
            raise ShardIntegrityError("Receipt entry_count mismatch.")
        if expected_receipt.internal_manifest_sha256.lower() != manifest_sha.lower():
            raise ShardIntegrityError("Receipt internal_manifest_sha256 mismatch.")

    return ShardVerificationResult(
        shard_path=shard_path,
        shard_id=shard_id,
        shard_sha256=shard_sha,
        size_bytes=physical_size,
        entry_count=len(entries),
        internal_manifest_sha256=manifest_sha,
        blobs=entries,
    )


def _fsync_file(path: Path) -> None:
    """Flush file data to storage. Note: directory-entry durability depends on OS/FS."""
    with path.open("rb+") as fh:
        fh.flush()
        os.fsync(fh.fileno())


def _write_receipt_atomic(receipt_path: Path, receipt: ExternalShardReceipt) -> Path:
    tmp = receipt_path.with_name(f"{receipt_path.name}.partial")
    payload = (json.dumps(asdict(receipt), indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    with tmp.open("wb") as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, receipt_path)
    return receipt_path


def read_receipt(receipt_path: Path) -> ExternalShardReceipt:
    data = json.loads(receipt_path.read_text(encoding="utf-8"))
    return ExternalShardReceipt(
        format_version=str(data["format_version"]),
        shard_id=str(data["shard_id"]),
        shard_filename=str(data["shard_filename"]),
        size_bytes=int(data["size_bytes"]),
        shard_sha256=str(data["shard_sha256"]),
        entry_count=int(data["entry_count"]),
        internal_manifest_sha256=str(data["internal_manifest_sha256"]),
        packager_version=str(data["packager_version"]),
        created_at=str(data["created_at"]),
    )


def _promote_without_overwrite(tmp_path: Path, final_path: Path) -> bool:
    """Promote ``tmp_path`` to ``final_path`` atomically without ever overwriting an existing file.

    Strategy:
    1. Prefer ``os.link()`` + ``unlink()`` (atomic no-overwrite on POSIX and Windows NTFS).
    2. On Windows, if ``os.link()`` is unsupported, fall back to ``os.rename()``, which raises
       ``FileExistsError`` atomically when the destination already exists.
    3. On non-Windows platforms without ``os.link()``, fail closed with
       ``UnsupportedAtomicPromoteError`` — never use a racy ``exists() + os.replace()`` window.

    Returns True if promoted cleanly, False if ``final_path`` already existed.
    """
    try:
        os.link(tmp_path, final_path)
    except FileExistsError:
        return False
    except OSError as exc:
        if os.name == "nt":
            try:
                os.rename(tmp_path, final_path)
                return True
            except FileExistsError:
                return False
            except OSError as rename_exc:
                raise UnsupportedAtomicPromoteError(
                    f"Neither os.link() nor os.rename() succeeded for {final_path}: {rename_exc}"
                ) from rename_exc
        raise UnsupportedAtomicPromoteError(
            f"Atomic no-overwrite promotion unavailable on this filesystem for {final_path}: {exc}"
        ) from exc

    tmp_path.unlink(missing_ok=True)
    return True


def build_shard(
    *,
    shard_id: str,
    shard_path: Path,
    blobs: list[BlobToArchive],
    on_stage: Callable[[ArchiveStageHook], None] | None = None,
    buffer_bytes: int = STREAM_BUFFER_BYTES,
) -> ShardBuildResult:
    """Stream-build, verify, atomically promote (no overwrite), and receipt a ZIP STORE shard."""
    if not blobs:
        raise ValueError("Cannot build an empty shard.")

    final_path = shard_path
    final_path.parent.mkdir(parents=True, exist_ok=True)
    rpath = receipt_path_for(final_path)
    tmp_path = final_path.with_name(f"{final_path.name}.partial")

    # Build canonical internal manifest payload.
    manifest_entries: list[dict[str, Any]] = []
    for b in blobs:
        ep = blob_entry_path(b.content_sha256)
        validate_safe_member_path(ep)
        manifest_entries.append(
            {
                "content_sha256": b.content_sha256.lower(),
                "size_bytes": b.size_bytes,
                "entry_path": ep,
                "associations": [asdict(a) for a in b.associations],
            }
        )
    internal_manifest = {
        "format_version": MANIFEST_FORMAT_VERSION,
        "shard_id": shard_id,
        "entry_count": len(manifest_entries),
        "blobs": manifest_entries,
    }
    manifest_bytes = json.dumps(internal_manifest, indent=2, ensure_ascii=False, sort_keys=True).encode(
        "utf-8"
    )

    if tmp_path.exists():
        tmp_path.unlink(missing_ok=True)

    # Check pre-existing shard BEFORE writing a new one.
    if final_path.exists():
        return _handle_existing_shard(final_path, rpath, expected_shard_id=shard_id)

    try:
        with zipfile.ZipFile(
            tmp_path,
            mode="w",
            compression=zipfile.ZIP_STORED,
            allowZip64=True,
        ) as zf:
            zf.writestr(INTERNAL_MANIFEST_NAME, manifest_bytes)
            for b in blobs:
                ep = blob_entry_path(b.content_sha256)
                with b.source_path.open("rb") as fin, zf.open(ep, mode="w", force_zip64=True) as fout:
                    while True:
                        chunk = fin.read(buffer_bytes)
                        if not chunk:
                            break
                        fout.write(chunk)
                        if on_stage is not None:
                            on_stage("during_zip_write")

        _fsync_file(tmp_path)

        if on_stage is not None:
            on_stage("after_zip_close")

        if on_stage is not None:
            on_stage("during_verify")

        verified = verify_shard(tmp_path, buffer_bytes=buffer_bytes)

        if on_stage is not None:
            on_stage("after_verify_before_promote")

        promoted = _promote_without_overwrite(tmp_path, final_path)
        if not promoted:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            return _handle_existing_shard(final_path, rpath, expected_shard_id=shard_id)

        if on_stage is not None:
            on_stage("after_promote_before_receipt")

        receipt = ExternalShardReceipt(
            format_version=MANIFEST_FORMAT_VERSION,
            shard_id=shard_id,
            shard_filename=final_path.name,
            size_bytes=verified.size_bytes,
            shard_sha256=verified.shard_sha256,
            entry_count=verified.entry_count,
            internal_manifest_sha256=verified.internal_manifest_sha256,
            packager_version=PACKAGER_VERSION,
            created_at=_utc_now(),
        )
        _write_receipt_atomic(rpath, receipt)

        if on_stage is not None:
            on_stage("after_receipt_before_commit")

        return ShardBuildResult(
            shard_path=final_path,
            receipt_path=rpath,
            receipt=receipt,
            reused_existing=False,
        )
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise


def _handle_existing_shard(
    final_path: Path,
    rpath: Path,
    *,
    expected_shard_id: str,
) -> ShardBuildResult:
    if not rpath.is_file():
        raise ShardConflictError(
            f"Existing shard without verifiable receipt requires reconciliation: {final_path}"
        )
    existing_receipt = read_receipt(rpath)
    verified = verify_shard(final_path, expected_receipt=existing_receipt)
    if verified.shard_id != expected_shard_id:
        raise ShardConflictError(
            f"Destination shard exists with different shard_id: "
            f"existing={verified.shard_id}, expected={expected_shard_id}"
        )
    return ShardBuildResult(
        shard_path=final_path,
        receipt_path=rpath,
        receipt=existing_receipt,
        reused_existing=True,
    )


def record_shard_in_ledger(
    db: CatalogDatabase,
    verified: ShardVerificationResult,
    receipt: ExternalShardReceipt,
    *,
    destination: str,
) -> None:
    """Persist verified shard and entry associations idempotently into SQLite Ledger."""
    repo = LedgerRepository(db)
    now = _utc_now()
    repo.upsert_archive_shard(
        ArchiveShardRecord(
            shard_filename=receipt.shard_filename,
            shard_sha256=receipt.shard_sha256,
            size_bytes=receipt.size_bytes,
            entry_count=receipt.entry_count,
            destination=destination,
            uploaded_at=None,
            verified_at=now,
        )
    )
    for blob_entry in verified.blobs:
        for assoc in blob_entry.associations:
            aid = str(assoc.get("asset_id", ""))
            if not aid:
                continue
            repo.add_archive_entry(
                ArchiveEntryRecord(
                    shard_filename=receipt.shard_filename,
                    asset_id=aid,
                    content_sha256=blob_entry.content_sha256,
                    entry_path=blob_entry.entry_path,
                )
            )


def reconcile_shards_with_ledger(
    db: CatalogDatabase,
    archive_dir: Path,
    *,
    destination: str = "terabox",
) -> dict[str, int]:
    """Discover promoted ``*.zip`` shards, rebuild missing receipts, and reconcile SQLite (P3D-05)."""
    reconciled = 0
    receipts_rebuilt = 0
    for zpath in sorted(archive_dir.glob("*.zip")):
        rpath = receipt_path_for(zpath)
        if rpath.is_file():
            receipt = read_receipt(rpath)
            verified = verify_shard(zpath, expected_receipt=receipt)
        else:
            verified = verify_shard(zpath)
            receipt = ExternalShardReceipt(
                format_version=MANIFEST_FORMAT_VERSION,
                shard_id=verified.shard_id,
                shard_filename=zpath.name,
                size_bytes=verified.size_bytes,
                shard_sha256=verified.shard_sha256,
                entry_count=verified.entry_count,
                internal_manifest_sha256=verified.internal_manifest_sha256,
                packager_version=PACKAGER_VERSION,
                created_at=_utc_now(),
            )
            _write_receipt_atomic(rpath, receipt)
            receipts_rebuilt += 1
        record_shard_in_ledger(db, verified, receipt, destination=destination)
        reconciled += 1
    return {"shards_reconciled": reconciled, "receipts_rebuilt": receipts_rebuilt}
