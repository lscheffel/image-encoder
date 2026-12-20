"""Tests for Phase 3A: identity, hashing, SQLite WAL persistence, backups, and manifests."""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import pytest

from image_encoder.core.identity import (
    PARTIAL_CHUNK_BYTES,
    compute_file_hashes,
    compute_full_sha256,
    compute_partial_sha256,
    generate_uuidv7,
    is_valid_uuidv7,
)
from image_encoder.core.models import (
    ArchiveEntryRecord,
    ArchiveShardRecord,
    AssetComponentRecord,
    AssetRecord,
    BlobRecord,
    DerivationRecord,
    LocationRecord,
)
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import (
    LedgerRepository,
    ManifestIntegrityError,
)


def test_uuidv7_format_and_monotonicity() -> None:
    ids = [generate_uuidv7() for _ in range(50)]
    assert all(is_valid_uuidv7(i) for i in ids)
    assert len(set(ids)) == len(ids)
    assert ids == sorted(ids)
    assert not is_valid_uuidv7("not-a-uuid")
    assert not is_valid_uuidv7("550e8400-e29b-41d4-a716-446655440000")  # v4


def test_partial_hash_is_filter_only_not_identity(tmp_path: Path) -> None:
    head = b"H" * PARTIAL_CHUNK_BYTES
    tail = b"T" * PARTIAL_CHUNK_BYTES
    file_a = tmp_path / "a.bin"
    file_b = tmp_path / "b.bin"
    file_a.write_bytes(head + b"MIDDLE-AAAA" + tail)
    file_b.write_bytes(head + b"MIDDLE-BBBB" + tail)

    ha = compute_file_hashes(file_a)
    hb = compute_file_hashes(file_b)

    assert ha.partial_sha256 == hb.partial_sha256
    assert ha.content_sha256 != hb.content_sha256
    assert ha.partial_sha256 == compute_partial_sha256(file_a)
    assert ha.content_sha256 == compute_full_sha256(file_a)
    assert hb.content_sha256 == hashlib.sha256(file_b.read_bytes()).hexdigest()


def test_zero_byte_file_hashing(tmp_path: Path) -> None:
    empty = tmp_path / "empty.jpg"
    empty.write_bytes(b"")
    res = compute_file_hashes(empty)
    assert res.size_bytes == 0
    assert res.content_sha256 == hashlib.sha256(b"").hexdigest()


def test_database_pragmas_and_idempotent_migrations(tmp_path: Path) -> None:
    from image_encoder.persistence.migrations import MIGRATIONS

    latest = MIGRATIONS[-1].version
    db_path = tmp_path / "catalog.db"
    with CatalogDatabase(db_path) as db:
        assert db.schema_version() == latest
        assert db.journal_mode() == "wal"
        assert db.synchronous_level() == 2  # FULL
        assert db.foreign_keys_enabled() is True
        ok, issues = db.integrity_check()
        assert ok is True
        assert issues == []

    # Reopening must not reapply migrations or lose version
    with CatalogDatabase(db_path) as db:
        applied = db.open()
        assert applied == []
        assert db.schema_version() == latest


def test_close_reopen_backup_and_manifest_rebuild(tmp_path: Path) -> None:
    now = "2026-12-20T01:45:00+00:00"
    db_path = tmp_path / "local" / "catalog.db"
    backup_path = tmp_path / "backups" / "catalog-backup.db"
    vault_manifest = tmp_path / "sealed" / "vault-manifest.jsonl"
    archive_manifest = tmp_path / "sealed" / "archive-manifest.jsonl"

    orig_sha = "a" * 64
    live_vid_sha = "b" * 64
    edited_sha = "c" * 64
    opt_sha = "d" * 64
    asset_id = generate_uuidv7()
    deriv_edit_id = generate_uuidv7()
    deriv_opt_id = generate_uuidv7()

    with CatalogDatabase(db_path) as db:
        repo = LedgerRepository(db)
        repo.upsert_blob(
            BlobRecord(
                content_sha256=orig_sha,
                size_bytes=5_000_000,
                partial_sha256="1" * 64,
                format="heic",
                width=4032,
                height=3024,
                bit_depth=10,
                is_hdr=True,
                icc_name="Display P3",
                created_at=now,
            )
        )
        repo.upsert_blob(
            BlobRecord(
                content_sha256=live_vid_sha,
                size_bytes=2_000_000,
                partial_sha256="2" * 64,
                format="mov",
                created_at=now,
            )
        )
        repo.upsert_blob(
            BlobRecord(
                content_sha256=edited_sha,
                size_bytes=4_200_000,
                partial_sha256="3" * 64,
                format="jpg",
                width=3024,
                height=4032,
                bit_depth=8,
                created_at=now,
            )
        )
        repo.upsert_blob(
            BlobRecord(
                content_sha256=opt_sha,
                size_bytes=480_000,
                partial_sha256="4" * 64,
                format="avif",
                width=2560,
                height=1920,
                bit_depth=10,
                is_hdr=True,
                created_at=now,
            )
        )
        repo.upsert_asset(
            AssetRecord(
                asset_id=asset_id,
                kind="live_photo",
                ingest_status="staged",
                dedup_status="unique",
                edit_status="edited_returned",
                encode_status="encoded",
                gate_status="approved",
                retention_status="archived_shard",
                created_at=now,
                updated_at=now,
            )
        )
        repo.add_asset_component(
            AssetComponentRecord(asset_id=asset_id, content_sha256=orig_sha, role="primary")
        )
        repo.add_asset_component(
            AssetComponentRecord(asset_id=asset_id, content_sha256=live_vid_sha, role="live_video")
        )
        repo.add_derivation(
            DerivationRecord(
                derivation_id=deriv_edit_id,
                asset_id=asset_id,
                parent_blob_sha256=orig_sha,
                child_blob_sha256=edited_sha,
                kind="edited",
                tool="image-rotation",
                tool_version="0.9.0",
                recipe_json='{"d4": "rot90"}',
                fallback_reason="FILTER_PIXEL_REENCODE",
                gate_result_json='{"passed": true}',
                created_at=now,
            )
        )
        repo.add_derivation(
            DerivationRecord(
                derivation_id=deriv_opt_id,
                asset_id=asset_id,
                parent_blob_sha256=edited_sha,
                child_blob_sha256=opt_sha,
                kind="optimized",
                tool="ffmpeg-libaom",
                tool_version="7.0",
                recipe_json='{"crf": 25, "pix_fmt": "yuv420p10le"}',
                gate_result_json='{"passed": true, "savings_pct": 88.5}',
                created_at=now,
            )
        )
        repo.upsert_location(
            LocationRecord(
                content_sha256=orig_sha,
                volume_guid="VOL-E-1234",
                relative_path="2026/12/IMG_0001.HEIC",
                mount_alias="E:\\",
                mtime_ns=1700000000,
                last_seen_at=now,
                link_state="active",
            )
        )
        repo.upsert_archive_shard(
            ArchiveShardRecord(
                shard_filename="originals-2026-12-part-001.zip",
                shard_sha256="f" * 64,
                size_bytes=300_000_000,
                entry_count=52,
                destination="terabox",
                uploaded_at=now,
                verified_at=now,
            )
        )
        repo.add_archive_entry(
            ArchiveEntryRecord(
                shard_filename="originals-2026-12-part-001.zip",
                asset_id=asset_id,
                content_sha256=orig_sha,
                entry_path="2026/12/IMG_0001.HEIC",
            )
        )

        # Online backup safe under WAL
        db.backup_to(backup_path)
        repo.export_vault_manifest(vault_manifest)
        repo.export_archive_manifest(archive_manifest)

    # Verify online backup independently
    with CatalogDatabase(backup_path) as bdb:
        brepo = LedgerRepository(bdb)
        assert brepo.get_asset(asset_id) is not None
        assert len(brepo.list_derivations_for_asset(asset_id)) == 2
        ok, issues = bdb.integrity_check()
        assert ok and not issues

    # Rebuild from sealed manifests into a brand new empty DB
    rebuilt_path = tmp_path / "rebuilt" / "catalog.db"
    with CatalogDatabase(rebuilt_path) as rdb:
        rrepo = LedgerRepository(rdb)
        counts = rrepo.rebuild_from_manifests(vault_manifest, archive_manifest)
        assert counts == {
            "blobs": 4,
            "assets": 1,
            "asset_components": 2,
            "derivations": 2,
            "locations": 1,
            "gate_evaluations": 0,
            "gate_projections": 0,
            "archive_shards": 1,
            "archive_entries": 1,
        }
        rebuilt_asset = rrepo.get_asset(asset_id)
        assert rebuilt_asset is not None
        assert rebuilt_asset.kind == "live_photo"
        assert rebuilt_asset.retention_status == "archived_shard"
        assert len(rrepo.list_asset_components(asset_id)) == 2
        assert len(rrepo.list_derivations_for_asset(asset_id)) == 2
        assert len(rrepo.list_locations_for_blob(orig_sha)) == 1
        assert len(rrepo.list_archive_entries_for_asset(asset_id)) == 1
        ok, issues = rdb.integrity_check()
        assert ok and not issues

    # Tampered manifest must be rejected
    tampered = vault_manifest.read_text(encoding="utf-8") + "\n"
    vault_manifest.write_text(tampered, encoding="utf-8")
    with CatalogDatabase(tmp_path / "tampered.db") as tdb, pytest.raises(ManifestIntegrityError):
        LedgerRepository(tdb).rebuild_from_manifests(vault_manifest)


def test_foreign_key_and_check_constraints_enforced(tmp_path: Path) -> None:
    with CatalogDatabase(tmp_path / "constraints.db") as db:
        repo = LedgerRepository(db)
        with pytest.raises(sqlite3.IntegrityError):
            repo.add_asset_component(
                AssetComponentRecord(asset_id=generate_uuidv7(), content_sha256="x" * 64, role="primary")
            )
        with pytest.raises(sqlite3.IntegrityError):
            repo.upsert_blob(
                BlobRecord(
                    content_sha256="z" * 64,
                    size_bytes=-1,
                    partial_sha256="p" * 64,
                    format="jpg",
                    created_at="2026-12-20T00:00:00+00:00",
                )
            )
