"""Focused tests for GUI-2 pure application contracts (Progress, Cancellation, Keyset Pagination)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

import image_encoder.application.encode as encode_mod
from image_encoder.adapters.ffmpeg_encoder import FfmpegEncoderAdapter
from image_encoder.application.catalog import list_assets, list_derivations
from image_encoder.application.contracts import (
    ExitCode,
    InvalidCursorError,
    ProgressEvent,
    SimpleCancellationToken,
    compute_query_fingerprint,
    decode_keyset_cursor,
    encode_keyset_cursor,
    safe_emit_progress,
)
from image_encoder.application.encode import execute_encode, plan_encode
from image_encoder.application.quality_gate import build_default_composite_inspector, list_review_queue
from image_encoder.core.encoder.contracts import EncodeError, MetadataPolicy, validate_transition
from image_encoder.core.encoder.journal import EncodeJournal
from image_encoder.persistence.database import CatalogDatabase


def _seed_catalog(catalog_path: Path) -> None:
    with CatalogDatabase(catalog_path) as db:
        conn = db.connection
        for i in range(1, 5):
            sha = f"{i:064x}"
            aid = f"asset-{i:02d}"
            ts = "2026-12-24T00:00:00Z" if i in (2, 3) else f"2026-12-24T00:00:0{i}Z"
            conn.execute(
                """
                INSERT INTO blobs (content_sha256, size_bytes, partial_sha256, format, created_at)
                VALUES (?, ?, ?, 'jpeg', ?)
                """,
                (sha, 1000 + i, sha[:16], ts),
            )
            conn.execute(
                """
                INSERT INTO assets (
                    asset_id, kind, ingest_status, dedup_status, edit_status,
                    encode_status, gate_status, retention_status, created_at, updated_at
                ) VALUES (?, 'still', 'staged', 'unique', 'none', 'pending', 'pending', 'active_local', ?, ?)
                """,
                (aid, ts, ts),
            )
            if i <= 3:
                child_sha = f"{(i + 100):064x}"
                conn.execute(
                    """
                    INSERT INTO blobs (content_sha256, size_bytes, partial_sha256, format, created_at)
                    VALUES (?, ?, ?, 'avif', ?)
                    """,
                    (child_sha, 500 + i, child_sha[:16], ts),
                )
                conn.execute(
                    """
                    INSERT INTO derivations (
                        derivation_id, asset_id, parent_blob_sha256, child_blob_sha256,
                        kind, tool, tool_version, recipe_json, fallback_reason, gate_result_json, created_at
                    ) VALUES (?, ?, ?, ?, 'optimized', 'ffmpeg', '7.1', '{}', NULL, '{}', ?)
                    """,
                    (f"deriv-{i:02d}", aid, sha, child_sha, ts),
                )
                verdict = "review_required" if i in (1, 3) else "passed"
                reasons = json.dumps(["missing_metadata"] if i == 1 else ["unverified_color"])
                conn.execute(
                    """
                    INSERT INTO gate_evaluations (
                        evaluation_id, asset_id, derivation_id, original_blob_sha256, candidate_blob_sha256,
                        profile_id, profile_version, profile_fingerprint_sha256, rules_version,
                        original_validity, adapters_json, hard_gates_json, soft_metrics_json,
                        integrity_verdict, efficiency_verdict, reason_codes_json, warnings_json, evaluated_at
                    ) VALUES (?, ?, ?, ?, ?, 'sdr_default', '1.0', 'fp', '1.0', 'valid',
                              '{}', '{}', '{}', ?, 'not_evaluated', ?, '["w1"]', ?)
                    """,
                    (f"eval-{i:02d}", aid, f"deriv-{i:02d}", sha, child_sha, verdict, reasons, ts),
                )


# --- ProgressEvent & safe_emit_progress ---


def test_progress_event_honesty_and_callback_resilience() -> None:
    ev_indet = ProgressEvent(command="scan", message="Scanning", determinate=True)
    assert ev_indet.determinate is False

    ev_zero = ProgressEvent(command="scan", message="Scanning", current=0, total=0, determinate=True)
    assert ev_zero.determinate is False

    ev_det = ProgressEvent(command="encode", message="Item 1", current=1, total=3, determinate=True)
    assert ev_det.determinate is True

    def _boom(_ev: ProgressEvent) -> None:
        raise RuntimeError("broken sse consumer")

    # Must never propagate consumer exceptions.
    safe_emit_progress(_boom, ev_det)


# --- CancellationToken & promotion_intent invariant ---


def test_cancellation_token_and_promotion_intent_guard() -> None:
    tok = SimpleCancellationToken()
    assert tok.is_cancelled() is False
    assert tok.reason() is None

    tok.cancel("user_requested")
    assert tok.is_cancelled() is True
    assert tok.reason() == "user_requested"

    # Second cancel preserves original reason.
    tok.cancel("second_reason")
    assert tok.reason() == "user_requested"

    # Core FSM refuses cancellation after durable promotion_intent.
    with pytest.raises(EncodeError, match="promotion_intent"):
        validate_transition("promoting", "cancelled", has_promotion_intent=True)


def test_execute_encode_pre_cancelled_emits_single_terminal_event(tmp_path: Path) -> None:
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg missing")
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    work = tmp_path / "work"
    jdir = tmp_path / "journal"
    cat = tmp_path / "catalog.sqlite"
    plan = tmp_path / "plan.json"
    src.mkdir()
    img = src / "sample.png"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
            "-i", "testsrc2=size=64x64:rate=1", "-frames:v", "1", str(img),
        ],
        check=True,
        shell=False,
    )
    pres = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=plan,
        profile_id="sdr_default",
        uncalibrated_perceptual_opt_in=True,
        metadata_policy=MetadataPolicy(),
    )
    assert pres.ok

    events: list[ProgressEvent] = []
    tok = SimpleCancellationToken()
    tok.cancel("abort_before_start")
    res = execute_encode(
        plan_path=plan,
        source_root=src,
        work_root=work,
        dest_root=dst,
        catalog_path=cat,
        journal_dir=jdir,
        progress_callback=events.append,
        cancellation_token=tok,
        operation_id="op-cancel-01",
    )
    assert res.ok is False
    assert res.exit_code == ExitCode.INTERRUPTED
    assert res.summary["cancelled"] is True
    assert res.summary["cancellation_applied"] is True
    assert res.summary["reason"] == "abort_before_start"
    terminals = [e for e in events if e.state in ("completed", "failed", "cancelled")]
    assert len(terminals) == 1
    assert terminals[0].state == "cancelled"
    assert terminals[0].operation_id == "op-cancel-01"


# --- Keyset cursor encoding / validation ---


def test_cursor_validation_rejects_bad_version_and_fingerprint() -> None:
    fp = compute_query_fingerprint("catalog.assets", {"kind": "still"})
    cur = encode_keyset_cursor(
        query_fingerprint_sha256=fp,
        sort_key="2026-12-24T00:00:00Z",
        item_id="asset-01",
    )
    assert decode_keyset_cursor(cur, expected_query_fingerprint=fp) == (
        "2026-12-24T00:00:00Z",
        "asset-01",
    )
    with pytest.raises(InvalidCursorError, match="does not match"):
        decode_keyset_cursor(cur, expected_query_fingerprint="different-fp")
    with pytest.raises(InvalidCursorError, match="Malformed"):
        decode_keyset_cursor("not-valid-base64!!!", expected_query_fingerprint=fp)


# --- Read-only keyset pagination services over real SQLite WAL ---


def test_keyset_pagination_assets_derivations_review_queue(tmp_path: Path) -> None:
    cat = tmp_path / "catalog.sqlite"
    _seed_catalog(cat)

    # Assets: 4 rows, page size 2 (04Z > 01Z > 00Z tie: asset-03 > asset-02).
    p1 = list_assets(catalog_path=cat, limit=2)
    assert p1.ok
    assert p1.data["consistency"] == "per_page_read_snapshot"
    assert p1.data["assurance_scope"] == "structural_only"
    assert [i["asset_id"] for i in p1.data["items"]] == ["asset-04", "asset-01"]
    assert p1.data["next_cursor"] is not None

    p2 = list_assets(catalog_path=cat, limit=2, cursor=p1.data["next_cursor"])
    assert p2.ok
    assert [i["asset_id"] for i in p2.data["items"]] == ["asset-03", "asset-02"]
    assert p2.data["next_cursor"] is None

    # Cursor from unfiltered query must be rejected when filter changes.
    bad = list_assets(catalog_path=cat, limit=2, kind="still", cursor=p1.data["next_cursor"])
    assert bad.ok is False
    assert bad.exit_code == ExitCode.INVALID_USAGE
    assert bad.errors[0].code == "invalid_cursor"

    # Limit bounds enforced.
    bad_lim = list_assets(catalog_path=cat, limit=999)
    assert bad_lim.ok is False
    assert bad_lim.errors[0].code == "invalid_limit"

    # Derivations: 3 rows total (01Z > 00Z tie: deriv-03 > deriv-02).
    d1 = list_derivations(catalog_path=cat, limit=2)
    assert d1.ok
    assert [i["derivation_id"] for i in d1.data["items"]] == ["deriv-01", "deriv-03"]
    d2 = list_derivations(catalog_path=cat, limit=2, cursor=d1.data["next_cursor"])
    assert [i["derivation_id"] for i in d2.data["items"]] == ["deriv-02"]
    assert d2.data["next_cursor"] is None

    # Review queue: only eval-01 (01Z) and eval-03 (00Z) have review_required.
    rq = list_review_queue(catalog_path=cat, limit=10)
    assert rq.ok
    assert [i["evaluation_id"] for i in rq.data["items"]] == ["eval-01", "eval-03"]
    assert rq.data["items"][0]["assurance_scope"] == "structural_only"
    assert rq.data["items"][0]["parameters_calibrated"] is False
    assert rq.data["items"][0]["warnings"] == ["w1"]

    rq_filtered = list_review_queue(catalog_path=cat, reason="missing_metadata")
    assert rq_filtered.ok
    assert [i["evaluation_id"] for i in rq_filtered.data["items"]] == ["eval-01"]


# --- GUI-2.1 (C2): Deterministic cancellation boundary tests around promotion_intent ---


def _prepare_single_item_encode(tmp_path: Path) -> dict[str, Path]:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    work = tmp_path / "work"
    jdir = tmp_path / "journal"
    cat = tmp_path / "catalog.sqlite"
    plan = tmp_path / "plan.json"
    src.mkdir()
    img = src / "sample.png"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
            "-i", "testsrc2=size=64x64:rate=1", "-frames:v", "1", str(img),
        ],
        check=True,
        shell=False,
    )
    pres = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=plan,
        profile_id="sdr_default",
        uncalibrated_perceptual_opt_in=True,
        metadata_policy=MetadataPolicy(),
    )
    assert pres.ok
    return {"src": src, "dst": dst, "work": work, "jdir": jdir, "cat": cat, "plan": plan}


def _read_journal_events(jdir: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for jf in sorted((jdir / "encode").rglob("*.jsonl")):
        for line in jf.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(json.loads(line))
    return events


def test_cancellation_during_encode_before_promotion_intent(tmp_path: Path) -> None:
    if shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None:
        pytest.skip("ffmpeg/ffprobe missing")
    paths = _prepare_single_item_encode(tmp_path)
    tok = SimpleCancellationToken()
    events: list[ProgressEvent] = []
    real_enc = FfmpegEncoderAdapter()

    class _CancelAfterEncode(FfmpegEncoderAdapter):
        def encode(self, *args: Any, **kwargs: Any) -> Any:
            res = real_enc.encode(*args, **kwargs)
            tok.cancel("cancelled_during_encode")
            return res

    res = execute_encode(
        plan_path=paths["plan"],
        source_root=paths["src"],
        work_root=paths["work"],
        dest_root=paths["dst"],
        catalog_path=paths["cat"],
        journal_dir=paths["jdir"],
        encoder_adapter=_CancelAfterEncode(),
        inspector=build_default_composite_inspector(),
        progress_callback=events.append,
        cancellation_token=tok,
        operation_id="op-c2-encode",
    )
    assert res.ok is False
    assert res.exit_code == ExitCode.INTERRUPTED
    assert res.summary["cancellation_applied"] is True
    assert res.summary["reason"] == "cancelled_during_encode"

    jevs = _read_journal_events(paths["jdir"])
    etypes = [e["event_type"] for e in jevs]
    assert "promotion_intent" not in etypes
    assert "cancelled" in etypes
    assert any(e["event_type"] == "cancelled" and e["payload"]["stage"] == "post_encode" for e in jevs)

    # No partial or promoted output files.
    assert list(paths["dst"].rglob("*.avif")) == []
    assert list(paths["dst"].rglob("*.partial")) == []
    assert list(paths["work"].rglob("*.partial")) == []

    terminals = [e for e in events if e.state in ("completed", "failed", "cancelled")]
    assert len(terminals) == 1
    assert terminals[0].state == "cancelled"


def test_cancellation_after_evaluation_before_promotion_intent(tmp_path: Path) -> None:
    if (
        shutil.which("ffmpeg") is None
        or shutil.which("ffprobe") is None
        or shutil.which("exiftool") is None
    ):
        pytest.skip("ffmpeg/ffprobe/exiftool missing")
    paths = _prepare_single_item_encode(tmp_path)
    tok = SimpleCancellationToken()
    events: list[ProgressEvent] = []
    real_inspector = build_default_composite_inspector()

    class _CancelAfterInspect:
        def __getattr__(self, name: str) -> Any:
            return getattr(real_inspector, name)

        def inspect(self, path: Path) -> Any:
            res = real_inspector.inspect(path)
            tok.cancel("cancelled_after_evaluation")
            return res

    res = execute_encode(
        plan_path=paths["plan"],
        source_root=paths["src"],
        work_root=paths["work"],
        dest_root=paths["dst"],
        catalog_path=paths["cat"],
        journal_dir=paths["jdir"],
        inspector=_CancelAfterInspect(),
        progress_callback=events.append,
        cancellation_token=tok,
        operation_id="op-c2-eval",
    )
    assert res.ok is False
    assert res.exit_code == ExitCode.INTERRUPTED
    assert res.summary["cancellation_applied"] is True
    assert res.summary["reason"] == "cancelled_after_evaluation"

    jevs = _read_journal_events(paths["jdir"])
    etypes = [e["event_type"] for e in jevs]
    assert "promotion_intent" not in etypes
    assert any(
        e["event_type"] == "cancelled" and e["payload"]["stage"] == "pre_promotion_intent" for e in jevs
    )

    assert list(paths["dst"].rglob("*.avif")) == []
    assert list(paths["dst"].rglob("*.partial")) == []
    assert list(paths["work"].rglob("*.partial")) == []

    terminals = [e for e in events if e.state in ("completed", "failed", "cancelled")]
    assert len(terminals) == 1
    assert terminals[0].state == "cancelled"


def test_cancellation_after_promotion_intent_does_not_interrupt_promotion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if (
        shutil.which("ffmpeg") is None
        or shutil.which("ffprobe") is None
        or shutil.which("exiftool") is None
    ):
        pytest.skip("ffmpeg/ffprobe/exiftool missing")
    paths = _prepare_single_item_encode(tmp_path)
    tok = SimpleCancellationToken()
    events: list[ProgressEvent] = []
    real_append = EncodeJournal.append

    def _cancel_after_durable_intent(self: EncodeJournal, *args: Any, **kwargs: Any) -> Any:
        result = real_append(self, *args, **kwargs)
        if kwargs.get("event_type") == "promotion_intent":
            tok.cancel("cancelled_after_promotion_intent")
        return result

    monkeypatch.setattr(encode_mod.EncodeJournal, "append", _cancel_after_durable_intent)

    res = execute_encode(
        plan_path=paths["plan"],
        source_root=paths["src"],
        work_root=paths["work"],
        dest_root=paths["dst"],
        catalog_path=paths["cat"],
        journal_dir=paths["jdir"],
        inspector=build_default_composite_inspector(),
        progress_callback=events.append,
        cancellation_token=tok,
        operation_id="op-c2-post-intent",
    )
    # Atomic promotion MUST complete and NEVER return ExitCode.INTERRUPTED.
    assert res.ok is True
    assert res.exit_code == ExitCode.OK
    assert res.summary["optimized"] + res.summary["copied_original"] == 1

    jevs = _read_journal_events(paths["jdir"])
    etypes = [e["event_type"] for e in jevs]
    assert "promotion_intent" in etypes
    assert "completed" in etypes
    assert "cancelled" not in etypes

    # Final destination exists and no partial leftovers remain.
    dest_files = [p for p in paths["dst"].rglob("*") if p.is_file() and not p.name.endswith(".lock")]
    assert len(dest_files) >= 1
    assert list(paths["dst"].rglob("*.partial")) == []

    terminals = [e for e in events if e.state in ("completed", "failed", "cancelled")]
    assert len(terminals) == 1
    assert terminals[0].state == "completed"


def _prepare_copy_original_item(tmp_path: Path) -> dict[str, Any]:
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    work = tmp_path / "work"
    jdir = tmp_path / "journal"
    cat = tmp_path / "catalog.sqlite"
    plan = tmp_path / "plan.json"
    src.mkdir()
    # Extension in PROTECTED_COPY_EXTS natively triggers intended_action='copy_original'.
    payload = b"protected-copy-original-content-gui22"
    raw = src / "protected.avif"
    raw.write_bytes(payload)
    pres = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=plan,
        profile_id="sdr_default",
        uncalibrated_perceptual_opt_in=True,
        metadata_policy=MetadataPolicy(),
    )
    assert pres.ok
    assert pres.data["items"][0]["intended_action"] == "copy_original"
    return {
        "src": src,
        "dst": dst,
        "work": work,
        "jdir": jdir,
        "cat": cat,
        "plan": plan,
        "expected_sha": pres.data["items"][0]["source_blob_sha256"],
    }


def test_copy_original_cancellation_before_promotion_intent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _prepare_copy_original_item(tmp_path)
    tok = SimpleCancellationToken()
    events: list[ProgressEvent] = []
    real_sha = encode_mod.compute_full_sha256

    def _cancel_after_pre_hash(path: Path) -> str:
        digest = real_sha(path)
        if path.name == "protected.avif":
            tok.cancel("cancelled_before_copy_original_intent")
        return digest

    monkeypatch.setattr(encode_mod, "compute_full_sha256", _cancel_after_pre_hash)

    res = execute_encode(
        plan_path=paths["plan"],
        source_root=paths["src"],
        work_root=paths["work"],
        dest_root=paths["dst"],
        catalog_path=paths["cat"],
        journal_dir=paths["jdir"],
        progress_callback=events.append,
        cancellation_token=tok,
        operation_id="op-copy-orig-pre",
    )
    assert res.ok is False
    assert res.exit_code == ExitCode.INTERRUPTED
    assert res.summary["cancellation_applied"] is True
    assert res.summary["reason"] == "cancelled_before_copy_original_intent"

    jevs = _read_journal_events(paths["jdir"])
    etypes = [e["event_type"] for e in jevs]
    assert "promotion_intent" not in etypes
    cancelled_evs = [e for e in jevs if e["event_type"] == "cancelled"]
    assert len(cancelled_evs) == 1
    assert cancelled_evs[0]["payload"]["stage"] == "copy_original_pre_promotion_intent"

    dest_files = [p for p in paths["dst"].rglob("*") if p.is_file() and not p.name.endswith(".lock")]
    assert dest_files == []
    assert list(paths["dst"].rglob("*.partial")) == []
    assert list(paths["work"].rglob("*.partial")) == []

    terminals = [e for e in events if e.state in ("completed", "failed", "cancelled")]
    assert len(terminals) == 1
    assert terminals[0].state == "cancelled"


def test_copy_original_cancellation_after_promotion_intent_does_not_interrupt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = _prepare_copy_original_item(tmp_path)
    tok = SimpleCancellationToken()
    events: list[ProgressEvent] = []
    real_append = EncodeJournal.append
    real_sha = encode_mod.compute_full_sha256

    def _cancel_after_durable_intent(self: EncodeJournal, *args: Any, **kwargs: Any) -> Any:
        result = real_append(self, *args, **kwargs)
        if kwargs.get("event_type") == "promotion_intent":
            tok.cancel("cancelled_after_copy_original_intent")
        return result

    monkeypatch.setattr(encode_mod.EncodeJournal, "append", _cancel_after_durable_intent)

    res = execute_encode(
        plan_path=paths["plan"],
        source_root=paths["src"],
        work_root=paths["work"],
        dest_root=paths["dst"],
        catalog_path=paths["cat"],
        journal_dir=paths["jdir"],
        progress_callback=events.append,
        cancellation_token=tok,
        operation_id="op-copy-orig-post",
    )
    assert res.ok is True
    assert res.exit_code != ExitCode.INTERRUPTED
    assert res.exit_code == ExitCode.OK
    assert res.summary["copied_original"] == 1

    dest_file = paths["dst"] / "protected.avif"
    assert dest_file.is_file()
    assert real_sha(dest_file) == paths["expected_sha"]
    assert list(paths["dst"].rglob("*.partial")) == []

    jevs = _read_journal_events(paths["jdir"])
    etypes = [e["event_type"] for e in jevs]
    assert "promotion_intent" in etypes
    assert "completed" in etypes
    assert "cancelled" not in etypes

    terminals = [e for e in events if e.state in ("completed", "failed", "cancelled")]
    assert len(terminals) == 1
    assert terminals[0].state == "completed"
