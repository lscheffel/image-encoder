"""Phase 3D acceptance tests: ZIP STORE shards, independent SHA-256 verification, recovery."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from image_encoder.core.archiver import (
    INTERNAL_MANIFEST_NAME,
    ArchiveStageHook,
    BlobAssociation,
    BlobToArchive,
    ShardConflictError,
    ShardIntegrityError,
    UnsupportedAtomicPromoteError,
    _promote_without_overwrite,
    blob_entry_path,
    build_shard,
    plan_shards,
    read_receipt,
    reconcile_shards_with_ledger,
    record_shard_in_ledger,
    validate_safe_member_path,
    verify_shard,
)
from image_encoder.core.identity import compute_full_sha256, generate_uuidv7
from image_encoder.core.models import AssetComponentRecord, AssetRecord, BlobRecord
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository

NOW = "2026-12-20T02:05:00+00:00"


def _make_blob_file(path: Path, data: bytes) -> tuple[str, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return compute_full_sha256(path), len(data)


def test_store_format_5mb_jpeg_zero_bytes_and_independent_verify(tmp_path: Path) -> None:
    jpg_path = tmp_path / "src" / "IMG_5MB.JPG"
    zero_path = tmp_path / "src" / "empty.jpg"
    jpg_sha, jpg_size = _make_blob_file(jpg_path, b"\xff\xd8\xff\xe0" + b"J" * 5_000_000)
    zero_sha, zero_size = _make_blob_file(zero_path, b"")

    shard_path = tmp_path / "shards" / "shard-001.zip"
    aid1 = generate_uuidv7()
    aid2 = generate_uuidv7()

    res = build_shard(
        shard_id="shard-001",
        shard_path=shard_path,
        blobs=[
            BlobToArchive(
                content_sha256=jpg_sha,
                size_bytes=jpg_size,
                source_path=jpg_path,
                associations=[
                    BlobAssociation(
                        asset_id=aid1, role="primary", original_paths=["férias/IMG_5MB.JPG"]
                    )
                ],
            ),
            BlobToArchive(
                content_sha256=zero_sha,
                size_bytes=zero_size,
                source_path=zero_path,
                associations=[BlobAssociation(asset_id=aid2, role="primary", original_paths=["empty.jpg"])],
            ),
        ],
    )

    # Confirm ZIP_STORED (no compression) and valid independent verification WITHOUT SQLite
    with zipfile.ZipFile(shard_path, "r") as zf:
        for info in zf.infolist():
            assert info.compress_type == zipfile.ZIP_STORED

    verified = verify_shard(shard_path, expected_receipt=res.receipt)
    assert verified.entry_count == 2
    assert verified.shard_sha256 == res.receipt.shard_sha256
    # Originals untouched
    assert compute_full_sha256(jpg_path) == jpg_sha
    assert zero_path.stat().st_size == 0


def test_oversized_blob_gets_exclusive_shard_and_dedup_preserves_three_assets(tmp_path: Path) -> None:
    small_a = tmp_path / "src" / "a.jpg"
    small_b = tmp_path / "src" / "b.jpg"
    huge = tmp_path / "src" / "huge.tif"
    sha_a, sz_a = _make_blob_file(small_a, b"A" * 1000)
    sha_b, sz_b = _make_blob_file(small_b, b"B" * 1000)
    sha_h, sz_h = _make_blob_file(huge, b"H" * 5000)

    a1, a2, a3, a4, a5 = (generate_uuidv7() for _ in range(5))
    planned = plan_shards(
        [
            # Same Blob shared by 3 Assets with repeated & Unicode filenames
            BlobToArchive(sha_a, sz_a, small_a, [BlobAssociation(a1, "primary", ["IMG.jpg"])]),
            BlobToArchive(sha_a, sz_a, small_a, [BlobAssociation(a2, "primary", ["IMG.jpg"])]),
            BlobToArchive(sha_a, sz_a, small_a, [BlobAssociation(a3, "primary", ["ação/férias_ç.jpg"])]),
            BlobToArchive(sha_b, sz_b, small_b, [BlobAssociation(a4, "primary", ["b.jpg"])]),
            BlobToArchive(sha_h, sz_h, huge, [BlobAssociation(a5, "primary", ["huge.tif"])]),
        ],
        target_shard_bytes=2500,
    )

    assert len(planned) == 2
    sizes = [sum(b.size_bytes for b in sh) for sh in planned]
    assert 5000 in sizes  # oversized blob isolated in its own exclusive shard
    # Find the deduplicated Blob entry for sha_a: stored once with all 3 associations
    sha_a_items = [b for sh in planned for b in sh if b.content_sha256 == sha_a]
    assert len(sha_a_items) == 1
    assert len(sha_a_items[0].associations) == 3


def test_tampered_zip_valid_crc_rejected_by_sha256(tmp_path: Path) -> None:
    src = tmp_path / "src" / "photo.jpg"
    sha, sz = _make_blob_file(src, b"REAL-ORIGINAL-CONTENT")
    tampered_zip = tmp_path / "tampered.zip"
    ep = blob_entry_path(sha)
    manifest = {
        "format_version": "1.0",
        "shard_id": "s-tamper",
        "entry_count": 1,
        "blobs": [
            {
                "content_sha256": sha,
                "size_bytes": sz,
                "entry_path": ep,
                "associations": [],
            }
        ],
    }
    # Write structurally valid ZIP with VALID CRC for DIFFERENT bytes of the same length!
    with zipfile.ZipFile(tampered_zip, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr(INTERNAL_MANIFEST_NAME, json.dumps(manifest))
        zf.writestr(ep, b"FAKE-TAMPERED-CONTENT")

    with zipfile.ZipFile(tampered_zip, "r") as zf:
        assert zf.testzip() is None  # CRC alone is blind to this tampering!

    with pytest.raises(ShardIntegrityError, match="SHA-256 mismatch"):
        verify_shard(tampered_zip)


def test_unsafe_member_paths_rejected() -> None:
    for bad in ("/etc/passwd", "../evil.jpg", "blobs/../../x", "C:\\windows\\a", "a\\b"):
        with pytest.raises(ShardIntegrityError):
            validate_safe_member_path(bad)


def test_conflict_existing_shard_never_overwritten(tmp_path: Path) -> None:
    src = tmp_path / "src" / "one.jpg"
    sha, sz = _make_blob_file(src, b"CONTENT-ONE")
    shard_path = tmp_path / "shards" / "shard-001.zip"
    items = [BlobToArchive(sha, sz, src, [BlobAssociation(generate_uuidv7(), "primary", ["one.jpg"])])]

    first = build_shard(shard_id="shard-001", shard_path=shard_path, blobs=items)
    # Exact same shard_id + intact receipt -> idempotent reuse
    reused = build_shard(shard_id="shard-001", shard_path=shard_path, blobs=items)
    assert reused.reused_existing is True
    assert reused.receipt.shard_sha256 == first.receipt.shard_sha256

    # Different shard_id at same destination -> ShardConflictError, NEVER overwritten
    with pytest.raises(ShardConflictError):
        build_shard(shard_id="shard-DIFFERENT", shard_path=shard_path, blobs=items)
    assert read_receipt(first.receipt_path).shard_id == "shard-001"


@pytest.mark.parametrize(
    "crash_stage",
    [
        "during_zip_write",
        "after_zip_close",
        "during_verify",
        "after_verify_before_promote",
        "after_promote_before_receipt",
        "after_receipt_before_commit",
    ],
)
def test_crash_boundaries_and_ledger_reconciliation(
    tmp_path: Path, crash_stage: ArchiveStageHook
) -> None:
    src = tmp_path / "src" / "pic.jpg"
    sha, sz = _make_blob_file(src, b"CRASH-TEST-BYTES" * 1000)
    shard_dir = tmp_path / "shards"
    shard_path = shard_dir / "shard-rec.zip"
    aid = generate_uuidv7()
    blobs = [BlobToArchive(sha, sz, src, [BlobAssociation(aid, "primary", ["pic.jpg"])])]

    fired = {"done": False}

    def _fault(stage: ArchiveStageHook) -> None:
        if stage == crash_stage and not fired["done"]:
            fired["done"] = True
            raise OSError(f"Simulated crash at {stage}")

    with pytest.raises(OSError):
        build_shard(shard_id="shard-rec", shard_path=shard_path, blobs=blobs, on_stage=_fault)

    # Ensure no partial file left behind
    assert not shard_path.with_name(f"{shard_path.name}.partial").exists()

    with CatalogDatabase(tmp_path / "catalog.db") as db:
        repo = LedgerRepository(db)
        repo.upsert_blob(
            BlobRecord(
                content_sha256=sha,
                size_bytes=sz,
                partial_sha256="p" * 64,
                format="jpg",
                created_at=NOW,
            )
        )
        repo.upsert_asset(AssetRecord(asset_id=aid, kind="still", created_at=NOW, updated_at=NOW))
        repo.add_asset_component(AssetComponentRecord(asset_id=aid, content_sha256=sha, role="primary"))

        if crash_stage in ("after_promote_before_receipt", "after_receipt_before_commit"):
            # Shard was already promoted — reconcile MUST discover it and rebuild receipt if missing!
            assert shard_path.is_file()
            rec_info = reconcile_shards_with_ledger(db, shard_dir, destination="terabox")
            assert rec_info["shards_reconciled"] == 1
            if crash_stage == "after_promote_before_receipt":
                assert rec_info["receipts_rebuilt"] == 1
            # Re-running reconciliation is strictly idempotent
            rec_again = reconcile_shards_with_ledger(db, shard_dir, destination="terabox")
            assert rec_again["shards_reconciled"] == 1
            assert rec_again["receipts_rebuilt"] == 0
            assert len(repo.list_archive_entries_for_asset(aid)) == 1
        else:
            # Crashed before promote -> shard must NOT exist!
            assert not shard_path.exists()
            built = build_shard(shard_id="shard-rec", shard_path=shard_path, blobs=blobs)
            verified = verify_shard(shard_path, expected_receipt=built.receipt)
            record_shard_in_ledger(db, verified, built.receipt, destination="terabox")
            assert len(repo.list_archive_entries_for_asset(aid)) == 1


def test_concurrent_promotion_allows_exactly_one_winner(tmp_path: Path) -> None:
    """W7: two concurrent promotions to the same target must never overwrite."""
    import concurrent.futures
    import threading

    tmp_a = tmp_path / "a.zip.partial"
    tmp_b = tmp_path / "b.zip.partial"
    target = tmp_path / "shard-race.zip"
    tmp_a.write_bytes(b"WINNER-A")
    tmp_b.write_bytes(b"WINNER-B")

    barrier = threading.Barrier(2)

    def _race(src: Path) -> bool:
        barrier.wait(timeout=5)
        return _promote_without_overwrite(src, target)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_race, [tmp_a, tmp_b]))

    assert results.count(True) == 1
    assert results.count(False) == 1
    assert target.read_bytes() in (b"WINNER-A", b"WINNER-B")


def test_promote_fallback_never_uses_racy_exists_plus_replace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """W4: when os.link() is unavailable, Windows uses os.rename(); POSIX fails closed."""
    import errno
    import os

    tmp = tmp_path / "shard.zip.partial"
    target = tmp_path / "shard.zip"
    tmp.write_bytes(b"DATA")

    def _no_link(_src: object, _dst: object) -> None:
        raise OSError(errno.ENOTSUP, "hard links unsupported")

    monkeypatch.setattr(os, "link", _no_link)

    if os.name == "nt":
        assert _promote_without_overwrite(tmp, target) is True
        tmp2 = tmp_path / "shard2.zip.partial"
        tmp2.write_bytes(b"OTHER")
        assert _promote_without_overwrite(tmp2, target) is False
        assert target.read_bytes() == b"DATA"
    else:
        with pytest.raises(UnsupportedAtomicPromoteError):
            _promote_without_overwrite(tmp, target)
        assert not target.exists()

