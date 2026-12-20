"""Phase 3B acceptance tests: volume identity, IN->WORK->OUT ingest, crash recovery, reconciliation."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from image_encoder.core.identity import compute_full_sha256
from image_encoder.core.ingest import IngestPipeline, IngestStageHook
from image_encoder.core.reconcile import reconcile_root
from image_encoder.core.volume import (
    VOLUME_MARKER_FILENAME,
    UnresolvedVolumeIdentityError,
    resolve_volume_identity,
)
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository


def _write_marker(root: Path, volume_id: str, provider_kind: str = "local_volume") -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / VOLUME_MARKER_FILENAME).write_text(
        json.dumps({"volume_id": volume_id, "provider_kind": provider_kind}),
        encoding="utf-8",
    )


def _setup_dirs(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    in_dir = tmp_path / "in_gdrive"
    work_dir = tmp_path / "work_stage"
    out_dir = tmp_path / "out_local"
    db_path = tmp_path / "local_db" / "catalog.db"
    _write_marker(in_dir, "gdrive:root-001", provider_kind="cloud_virtual")
    _write_marker(work_dir, "local:work-ssd", provider_kind="local_volume")
    _write_marker(out_dir, "local:out-drive-e", provider_kind="local_volume")
    return in_dir, work_dir, out_dir, db_path


def test_volume_identity_resolution_and_unavailable_root(tmp_path: Path) -> None:
    gdrive = tmp_path / "gdrive"
    _write_marker(gdrive, "gdrive:account-123", provider_kind="cloud_virtual")
    vol = resolve_volume_identity(gdrive)
    assert vol.volume_id == "gdrive:account-123"
    assert vol.provider_kind == "cloud_virtual"
    assert vol.is_persistent is True

    with pytest.raises(UnresolvedVolumeIdentityError):
        resolve_volume_identity(tmp_path / "nonexistent_mount")


def test_in_work_out_happy_path_and_idempotency(tmp_path: Path) -> None:
    in_dir, work_dir, out_dir, db_path = _setup_dirs(tmp_path)
    (in_dir / "2026").mkdir()
    photo = in_dir / "2026" / "IMG_001.JPG"
    zero = in_dir / "2026" / "empty.jpg"
    photo.write_bytes(b"\xff\xd8\xff\xe0" + b"PHOTO-DATA" * 1000)
    zero.write_bytes(b"")

    orig_sha = compute_full_sha256(photo)
    orig_bytes = photo.read_bytes()

    with CatalogDatabase(db_path) as db:
        assert db.schema_version() >= 2
        pipeline = IngestPipeline(db)
        first = pipeline.run_in_work_out(in_dir=in_dir, work_dir=work_dir, out_dir=out_dir)
        assert first.completed == 2
        assert first.reused_existing == 0
        assert first.failed_transient == 0
        assert first.conflicts == 0

        # Source untouched
        assert photo.read_bytes() == orig_bytes
        # Exact copy in WORK and OUT
        assert compute_full_sha256(out_dir / "2026" / "IMG_001.JPG") == orig_sha
        assert compute_full_sha256(work_dir / "2026" / "IMG_001.JPG") == orig_sha
        assert (out_dir / "2026" / "empty.jpg").stat().st_size == 0

        # Check ingest_operations evidence fields
        op_row = db.connection.execute(
            "SELECT * FROM ingest_operations WHERE source_rel_path = '2026/IMG_001.JPG'"
        ).fetchone()
        assert op_row is not None
        assert op_row["state"] == "completed"
        assert op_row["stream_sha256"] == orig_sha
        assert op_row["work_sha256"] == orig_sha
        assert op_row["out_sha256"] == orig_sha
        assert op_row["evidence_level"] == "stat_stable_plus_stream_sha256"

        # Second run is strictly idempotent (no duplicate Blobs, both reused)
        second = pipeline.run_in_work_out(in_dir=in_dir, work_dir=work_dir, out_dir=out_dir)
        assert second.completed == 2
        assert second.reused_existing == 2
        blob_count = db.connection.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]
        assert blob_count == 2  # photo + zero-byte blob

        # Rebuild into brand new DB from sealed manifest
        manifest = tmp_path / "sealed" / "vault-manifest.jsonl"
        LedgerRepository(db).export_vault_manifest(manifest)

    with CatalogDatabase(tmp_path / "rebuilt" / "catalog.db") as rdb:
        counts = LedgerRepository(rdb).rebuild_from_manifests(manifest)
        assert counts["blobs"] == 2
        assert counts["assets"] == 2
        assert counts["locations"] == 6  # 2 files * 3 roots (IN, WORK, OUT)
        ok, issues = rdb.integrity_check()
        assert ok and not issues


@pytest.mark.parametrize(
    "crash_stage",
    [
        "before_source_read",
        "during_work_write",
        "after_work_hash",
        "during_out_write",
        "after_out_write_before_commit",
    ],
)
def test_crash_recovery_at_every_stage(tmp_path: Path, crash_stage: IngestStageHook) -> None:
    in_dir, work_dir, out_dir, db_path = _setup_dirs(tmp_path)
    src_file = in_dir / "sample.png"
    src_file.write_bytes(b"\x89PNG\r\n\x1a\n" + b"X" * 200_000)
    expected_sha = compute_full_sha256(src_file)

    triggered = {"done": False}

    def _fault(stage: IngestStageHook, _rel: str) -> None:
        if stage == crash_stage and not triggered["done"]:
            triggered["done"] = True
            raise OSError(f"Simulated crash at {stage}")

    # Inject leftover .partial too
    (work_dir / "orphan.png.partial").write_bytes(b"GARBAGE")

    with CatalogDatabase(db_path) as db:
        pipeline = IngestPipeline(db)
        crashed = pipeline.run_in_work_out(
            in_dir=in_dir, work_dir=work_dir, out_dir=out_dir, on_stage=_fault
        )
        assert crashed.failed_transient == 1
        assert crashed.completed == 0
        assert crashed.orphaned_partials_removed == 1
        # No completed op or phantom Blob before recovery
        assert db.connection.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 0
        assert not (work_dir / "sample.png.partial").exists()
        assert not (out_dir / "sample.png.partial").exists()

        # Resume cleanly without fault
        resumed = pipeline.run_in_work_out(in_dir=in_dir, work_dir=work_dir, out_dir=out_dir)
        assert resumed.completed == 1
        assert resumed.failed_transient == 0
        assert compute_full_sha256(out_dir / "sample.png") == expected_sha
        assert db.connection.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 1
        ok, issues = db.integrity_check()
        assert ok and not issues


def test_homonym_conflict_and_source_change_protection(tmp_path: Path) -> None:
    in_dir, work_dir, out_dir, db_path = _setup_dirs(tmp_path)
    src = in_dir / "dup.jpg"
    src.write_bytes(b"SOURCE-BYTES")
    conflicting = out_dir / "dup.jpg"
    conflicting.write_bytes(b"DIFFERENT-EXISTING-BYTES")

    # Simulate source change during read
    changed_src = in_dir / "changing.jpg"
    changed_src.write_bytes(b"BEFORE-READ" * 100)

    def _mutate_during_read(stage: IngestStageHook, rel: str) -> None:
        if stage == "during_work_write" and rel == "changing.jpg":
            st = changed_src.stat()
            os.utime(changed_src, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))

    with CatalogDatabase(db_path) as db:
        pipeline = IngestPipeline(db)
        summary = pipeline.run_in_work_out(
            in_dir=in_dir, work_dir=work_dir, out_dir=out_dir, on_stage=_mutate_during_read
        )
        assert summary.conflicts == 1
        assert summary.source_changed == 1
        # Existing homonym MUST NOT be overwritten
        assert conflicting.read_bytes() == b"DIFFERENT-EXISTING-BYTES"
        # No partial left behind
        assert not (work_dir / "changing.jpg.partial").exists()
        assert not (out_dir / "dup.jpg.partial").exists()


def test_reconciliation_rules_without_false_certainty(tmp_path: Path) -> None:
    in_dir, work_dir, out_dir, db_path = _setup_dirs(tmp_path)
    original = in_dir / "a.jpg"
    original.write_bytes(b"UNIQUE-IMAGE-PAYLOAD" * 500)

    with CatalogDatabase(db_path) as db:
        IngestPipeline(db).run_in_work_out(in_dir=in_dir, work_dir=work_dir, out_dir=out_dir)

        # 1. Both paths present on OUT -> additional_copy
        copy_path = out_dir / "a_copy.jpg"
        copy_path.write_bytes(original.read_bytes())
        rep_copy = reconcile_root(db, out_dir, scan_complete=True)
        assert rep_copy.additional_copies == 1
        assert rep_copy.probable_moves == 0

        # 2. Incomplete scan with missing file -> NEVER declare missing
        copy_path.unlink()
        rep_incomplete = reconcile_root(db, out_dir, scan_complete=False)
        assert rep_incomplete.missing_confirmed == 0
        assert rep_incomplete.unknown_incomplete_scan == 1

        # 3. Complete scan: old a.jpg removed, new b_moved.jpg added -> probable_move
        (out_dir / "a.jpg").unlink()
        (out_dir / "b_moved.jpg").write_bytes(original.read_bytes())
        rep_move = reconcile_root(db, out_dir, scan_complete=True)
        assert rep_move.probable_moves == 1
        assert rep_move.missing_confirmed == 1  # a_copy.jpg from earlier

        # 4. Same Blob observed on a brand new fourth volume -> new_volume_location
        fourth = tmp_path / "ext_drive"
        _write_marker(fourth, "ext:usb-999", provider_kind="local_volume")
        (fourth / "backup_a.jpg").write_bytes(original.read_bytes())
        rep_new_vol = reconcile_root(db, fourth, scan_complete=True)
        assert rep_new_vol.new_volume_locations == 1
