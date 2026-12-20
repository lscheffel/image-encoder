"""Phase 4C tests for ADR-009 handoff contracts, lifecycle, recovery, and CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from image_encoder.application.handoff import (
    cancel_handoff,
    create_handoff,
    dispatch_handoff,
    get_handoff_status,
    reconcile_handoff_return,
)
from image_encoder.cli.main import main as cli_main
from image_encoder.core.handoff.contracts import (
    HandoffSecurityError,
    ensure_confined_path,
    read_manifest,
)
from image_encoder.core.identity import compute_file_hashes, generate_uuidv7
from image_encoder.core.models import AssetComponentRecord, AssetRecord, BlobRecord
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository


def _seed_catalog(catalog_path: Path, src_path: Path) -> tuple[str, str]:
    """Create a catalog with one Blob and one Asset for ``src_path``."""
    hashes = compute_file_hashes(src_path)
    asset_id = generate_uuidv7()
    now = "2026-12-20T00:00:00+00:00"
    with CatalogDatabase(catalog_path) as db:
        repo = LedgerRepository(db)
        repo.upsert_blob(
            BlobRecord(
                content_sha256=hashes.content_sha256,
                size_bytes=hashes.size_bytes,
                partial_sha256=hashes.partial_sha256,
                format="jpg",
                created_at=now,
            )
        )
        repo.upsert_asset(
            AssetRecord(
                asset_id=asset_id,
                kind="still",
                created_at=now,
                updated_at=now,
                gate_status="pending",
            )
        )
        repo.add_asset_component(
            AssetComponentRecord(
                asset_id=asset_id,
                content_sha256=hashes.content_sha256,
                role="primary",
            )
        )
    return asset_id, hashes.content_sha256


def test_handoff_lifecycle_create_dispatch_reconcile_and_idempotency(tmp_path: Path) -> None:
    catalog_path = tmp_path / "catalog.db"
    journal_dir = tmp_path / "journal"
    handoff_root = tmp_path / "handoffs"
    src = tmp_path / "foto férias ção.jpg"
    src.write_bytes(b"original-image-bytes-phase4c")
    asset_id, src_sha = _seed_catalog(catalog_path, src)

    # Create
    c1 = create_handoff(
        handoff_root=handoff_root,
        request_id="req-001",
        image_encoder_asset_id=asset_id,
        source_path=src,
        source_blob_sha256=src_sha,
        requested_ops=["rotate_d4"],
        recipe={"delta": "R90"},
    )
    assert c1.ok is True
    assert c1.summary["state"] == "pending"
    assert c1.summary["reused_existing"] is False

    # Idempotent create with identical fingerprint
    c2 = create_handoff(
        handoff_root=handoff_root,
        request_id="req-001",
        image_encoder_asset_id=asset_id,
        source_path=src,
        source_blob_sha256=src_sha,
        requested_ops=["rotate_d4"],
        recipe={"delta": "R90"},
    )
    assert c2.ok is True
    assert c2.summary["reused_existing"] is True

    # Divergent fingerprint conflict
    c3 = create_handoff(
        handoff_root=handoff_root,
        request_id="req-001",
        image_encoder_asset_id=asset_id,
        source_path=src,
        source_blob_sha256=src_sha,
        requested_ops=["rotate_d4"],
        recipe={"delta": "R180"},
    )
    assert c3.ok is False
    assert c3.errors[0].code == "request_fingerprint_conflict"

    # Dispatch (idempotent)
    d1 = dispatch_handoff(handoff_root=handoff_root, request_id="req-001")
    d2 = dispatch_handoff(handoff_root=handoff_root, request_id="req-001")
    assert d1.ok is True and d1.summary["state"] == "dispatched"
    assert d2.ok is True and d2.summary["reused_existing"] is True

    # Simulate external result inside exclusive request dir
    out_dir = handoff_root / "req-001" / "out"
    out_dir.mkdir(parents=True)
    result_file = out_dir / "foto férias ção-rotated.jpg"
    result_file.write_bytes(b"rotated-image-bytes-phase4c")
    res_sha = compute_file_hashes(result_file).content_sha256

    r1 = reconcile_handoff_return(
        catalog_path=catalog_path,
        journal_dir=journal_dir,
        handoff_root=handoff_root,
        request_id="req-001",
        result_path=result_file,
        source_blob_sha256_echo=src_sha,
        expected_result_blob_sha256=res_sha,
        fallback_reason="FILTER_PIXEL_REENCODE",
        operations_applied=["rotate_d4"],
        lossless=False,
    )
    assert r1.ok is True
    assert r1.summary["state"] == "verified"
    assert r1.summary["result_blob_sha256"] == res_sha
    assert r1.data["return"]["fallback_reason"] == "FILTER_PIXEL_REENCODE"

    # Reconcile idempotency
    r2 = reconcile_handoff_return(
        catalog_path=catalog_path,
        journal_dir=journal_dir,
        handoff_root=handoff_root,
        request_id="req-001",
        result_path=result_file,
        source_blob_sha256_echo=src_sha,
    )
    assert r2.ok is True
    assert r2.summary["reused_existing"] is True

    # Verified result conflict with different bytes
    other_result = out_dir / "other.jpg"
    other_result.write_bytes(b"different-bytes")
    r3 = reconcile_handoff_return(
        catalog_path=catalog_path,
        journal_dir=journal_dir,
        handoff_root=handoff_root,
        request_id="req-001",
        result_path=other_result,
    )
    assert r3.ok is False
    assert r3.errors[0].code == "verified_result_conflict"


def test_handoff_unsupported_crop_rejected(tmp_path: Path) -> None:
    src = tmp_path / "a.jpg"
    src.write_bytes(b"abc")
    res = create_handoff(
        handoff_root=tmp_path / "ho",
        request_id="req-crop",
        image_encoder_asset_id="asset-1",
        source_path=src,
        source_blob_sha256=compute_file_hashes(src).content_sha256,
        requested_ops=["geometric_crop"],
    )
    assert res.ok is False
    assert res.errors[0].code == "unsupported_operation"


def test_handoff_stale_never_promotes_and_cancelled_blocks_reconcile(tmp_path: Path) -> None:
    catalog_path = tmp_path / "catalog.db"
    journal_dir = tmp_path / "journal"
    handoff_root = tmp_path / "handoffs"
    src = tmp_path / "img.jpg"
    src.write_bytes(b"src-bytes")
    asset_id, src_sha = _seed_catalog(catalog_path, src)

    create_handoff(
        handoff_root=handoff_root,
        request_id="req-stale",
        image_encoder_asset_id=asset_id,
        source_path=src,
        source_blob_sha256=src_sha,
        requested_ops=["rotate_d4"],
    )
    out = handoff_root / "req-stale" / "out"
    out.mkdir(parents=True)
    res_file = out / "res.jpg"
    res_file.write_bytes(b"stale-result")

    stale = reconcile_handoff_return(
        catalog_path=catalog_path,
        journal_dir=journal_dir,
        handoff_root=handoff_root,
        request_id="req-stale",
        result_path=res_file,
        mark_stale=True,
    )
    assert stale.ok is True
    assert stale.summary["state"] == "stale"
    assert stale.summary["promoted"] is False

    # Cancel flow
    create_handoff(
        handoff_root=handoff_root,
        request_id="req-cancel",
        image_encoder_asset_id=asset_id,
        source_path=src,
        source_blob_sha256=src_sha,
        requested_ops=["rotate_d4"],
    )
    cancelled = cancel_handoff(
        handoff_root=handoff_root,
        request_id="req-cancel",
        reason="user_aborted",
    )
    assert cancelled.ok is True
    assert cancelled.summary["state"] == "cancelled"

    out_c = handoff_root / "req-cancel" / "out"
    out_c.mkdir(parents=True)
    res_c = out_c / "late.jpg"
    res_c.write_bytes(b"late-bytes")
    blocked = reconcile_handoff_return(
        catalog_path=catalog_path,
        journal_dir=journal_dir,
        handoff_root=handoff_root,
        request_id="req-cancel",
        result_path=res_c,
    )
    assert blocked.ok is False
    assert blocked.errors[0].code == "illegal_transition"


def test_handoff_source_echo_mismatch_and_path_escape(tmp_path: Path) -> None:
    catalog_path = tmp_path / "catalog.db"
    journal_dir = tmp_path / "journal"
    handoff_root = tmp_path / "handoffs"
    src = tmp_path / "img.jpg"
    src.write_bytes(b"src-bytes-2")
    asset_id, src_sha = _seed_catalog(catalog_path, src)

    create_handoff(
        handoff_root=handoff_root,
        request_id="req-sec",
        image_encoder_asset_id=asset_id,
        source_path=src,
        source_blob_sha256=src_sha,
        requested_ops=["rotate_d4"],
    )
    # Path escape outside request dir
    outside = tmp_path / "escape.jpg"
    outside.write_bytes(b"outside")
    esc = reconcile_handoff_return(
        catalog_path=catalog_path,
        journal_dir=journal_dir,
        handoff_root=handoff_root,
        request_id="req-sec",
        result_path=outside,
    )
    assert esc.ok is False
    assert esc.errors[0].code == "security_path_violation"

    # Source echo mismatch
    out = handoff_root / "req-sec" / "out"
    out.mkdir(parents=True)
    res_file = out / "ok.jpg"
    res_file.write_bytes(b"edited")
    mis = reconcile_handoff_return(
        catalog_path=catalog_path,
        journal_dir=journal_dir,
        handoff_root=handoff_root,
        request_id="req-sec",
        result_path=res_file,
        source_blob_sha256_echo="0" * 64,
    )
    assert mis.ok is False
    assert mis.errors[0].code == "source_echo_mismatch"
    assert read_manifest(handoff_root / "req-sec" / "handoff.json").state == "failed"


def test_handoff_rejects_symlink_escape(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(b"secret")
    link = root / "link.jpg"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted in this environment")
    with pytest.raises(HandoffSecurityError):
        ensure_confined_path(root, link)


def test_handoff_cli_json_envelope_and_unknown_field_preservation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    src = tmp_path / "cli_test.jpg"
    src.write_bytes(b"cli-bytes")
    src_sha = compute_file_hashes(src).content_sha256
    handoff_root = tmp_path / "ho"

    rc = cli_main(
        [
            "handoff",
            "create",
            "--handoff-root",
            str(handoff_root),
            "--request-id",
            "req-cli",
            "--asset-id",
            "asset-cli",
            "--source-path",
            str(src),
            "--source-sha256",
            src_sha,
            "--format",
            "json",
        ]
    )
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["command"] == "handoff.create"
    assert payload["summary"]["state"] == "pending"

    # Inject unknown forward-compatible field and verify preservation
    mpath = handoff_root / "req-cli" / "handoff.json"
    raw = json.loads(mpath.read_text(encoding="utf-8"))
    raw["future_ext"] = {"v": 99}
    mpath.write_text(json.dumps(raw), encoding="utf-8")

    st = get_handoff_status(handoff_root=handoff_root, request_id="req-cli")
    assert st.ok is True
    assert st.data["future_ext"] == {"v": 99}
