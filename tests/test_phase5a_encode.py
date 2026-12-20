"""Phase 5A tests for declarative batch encoding, journal chaining, and No-Worse-Off (ADR-010)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from image_encoder.adapters.exiftool_applier import ExifToolMetadataApplier
from image_encoder.adapters.ffmpeg_encoder import FfmpegEncoderAdapter
from image_encoder.application.encode import execute_encode, plan_encode
from image_encoder.core.encoder.contracts import (
    BUILTIN_ENCODE_PROFILES,
    CANONICAL_VERSION,
    PLAN_SCHEMA_VERSION,
    AdapterEncodeResult,
    EncodeError,
    EncodeIntegrityError,
    EncodeLockError,
    EncodePlan,
    EncodePlanItem,
    EncodeProfile,
    EncoderCapabilities,
    EncodeSecurityError,
    MetadataPolicy,
    ToolIdentity,
    evaluate_no_worse_off,
    read_plan,
    resolve_collisions,
    validate_safe_rel_path,
    validate_transition,
)
from image_encoder.core.encoder.journal import EncodeJournal
from image_encoder.core.encoder.lock import LOCK_FILENAME, EncodeDestinationLock
from image_encoder.core.quality_gate.contracts import MediaInspectionFact
from image_encoder.core.quality_gate.providers.composite import CompositeMediaInspector
from image_encoder.core.quality_gate.providers.decoder import FFmpegDecodeInspector
from image_encoder.core.quality_gate.providers.exiftool import ExifToolInspector
from image_encoder.core.quality_gate.providers.ffprobe import FFprobeInspector
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository


class _FakeEncoder:
    def __init__(
        self,
        *,
        version: str = "1.0.0",
        exe_sha: str = "a" * 64,
        out_bytes: bytes = b"small-avif",
        exit_code: int = 0,
        timed_out: bool = False,
    ) -> None:
        self._version = version
        self._exe_sha = exe_sha
        self._out_bytes = out_bytes
        self._exit_code = exit_code
        self._timed_out = timed_out

    def detect(self) -> ToolIdentity:
        return ToolIdentity(
            tool_id="fake_enc",
            binary_name="fake-enc",
            version=self._version,
            executable_sha256=self._exe_sha,
            capabilities={"output_formats": ["avif"]},
        )

    def capabilities(self) -> EncoderCapabilities:
        return EncoderCapabilities(output_formats=("avif",), supports_yuv444=True)

    def encode(
        self,
        *,
        source_path: Path,
        dest_partial_path: Path,
        profile: EncodeProfile,
        timeout_seconds: float,
    ) -> AdapterEncodeResult:
        _ = (source_path, profile, timeout_seconds)
        if self._exit_code != 0 or self._timed_out:
            return AdapterEncodeResult(
                exit_code=self._exit_code,
                output_path=dest_partial_path,
                output_bytes=0,
                stderr="simulated_failure",
                timed_out=self._timed_out,
            )
        dest_partial_path.parent.mkdir(parents=True, exist_ok=True)
        dest_partial_path.write_bytes(self._out_bytes)
        return AdapterEncodeResult(
            exit_code=0,
            output_path=dest_partial_path,
            output_bytes=len(self._out_bytes),
        )


class _FakeInspector:
    name = "fake_inspector"
    version = "1.0"

    def __init__(self, *, decode_ok: bool = True) -> None:
        self._decode_ok = decode_ok

    def inspect(self, path: Path) -> MediaInspectionFact:
        return MediaInspectionFact(
            inspector_name=self.name,
            inspector_version=self.version,
            supported_properties=frozenset(
                {
                    "decode_ok",
                    "width",
                    "height",
                    "effective_orientation",
                    "exif_orientation",
                    "has_exif_datetime_original",
                    "exif_datetime_original",
                    "has_gps",
                    "bit_depth",
                    "is_hdr",
                    "icc_profile_name",
                    "frame_count",
                    "is_animated",
                    "is_motion_photo",
                    "compound_components_present",
                }
            ),
            decode_ok=self._decode_ok,
            format=path.suffix.lstrip(".").lower() or "jpg",
            width=100,
            height=100,
            effective_orientation=1,
            exif_orientation=1,
            bit_depth=8,
            is_hdr=False,
            color_space="sRGB",
            icc_profile_name="sRGB",
            has_exif_datetime_original=False,
            has_gps=False,
            frame_count=1,
            is_animated=False,
            is_motion_photo=False,
            compound_components_present=False,
            size_bytes=path.stat().st_size if path.is_file() else None,
        )


def test_plan_fingerprint_excludes_instance_metadata_and_binds_opt_in() -> None:
    prof = BUILTIN_ENCODE_PROFILES["sdr_default"]
    item = EncodePlanItem(
        item_key="a.jpg|abc",
        asset_id="asset-1",
        source_blob_sha256="abc",
        source_rel_path="a.jpg",
        target_rel_path="a.avif",
        intended_action="encode",
    )
    base_kwargs = {
        "plan_schema_version": PLAN_SCHEMA_VERSION,
        "canonical_version": CANONICAL_VERSION,
        "source_root_volume_id": "vol-1",
        "dest_root_volume_id": "vol-1",
        "encode_profile_id": prof.profile_id,
        "encode_profile_version": prof.profile_version,
        "encode_profile_fingerprint_sha256": prof.fingerprint(),
        "gate_profile_id": "sdr_default",
        "gate_profile_version": "1.0",
        "gate_profile_fingerprint_sha256": "g" * 64,
        "encoder": ToolIdentity(tool_id="ffmpeg", binary_name="ffmpeg", version="6.0"),
        "metadata_tool": None,
        "gate_providers": (),
        "effective_args_template": ("-c:v", "libaom-av1"),
        "metadata_policy": MetadataPolicy(),
        "collision_policy": "suffix_ext_nfc_casefold",
        "items": (item,),
    }
    p1 = EncodePlan(
        plan_id="p1",
        created_at="2026-01-01T00:00:00Z",
        uncalibrated_perceptual_opt_in=False,
        **base_kwargs,
    )
    p2 = EncodePlan(
        plan_id="p2",
        created_at="2026-12-31T23:59:59Z",
        uncalibrated_perceptual_opt_in=False,
        **base_kwargs,
    )
    p3 = EncodePlan(
        plan_id="p1",
        created_at="2026-01-01T00:00:00Z",
        uncalibrated_perceptual_opt_in=True,
        **base_kwargs,
    )
    assert p1.compute_fingerprint() == p2.compute_fingerprint()
    assert p1.compute_fingerprint() != p3.compute_fingerprint()


def test_validate_safe_rel_path_and_deterministic_collisions() -> None:
    assert validate_safe_rel_path("férias/IMG 01.jpg") == "férias/IMG 01.jpg"
    for bad in ("../escape.jpg", "CON.jpg", "sub/NUL", "a/bad?.jpg", "a/trail. ", "a/dot."):
        with pytest.raises(EncodeSecurityError):
            validate_safe_rel_path(bad)

    resolved = resolve_collisions(
        [
            ("foto.png", "asset-2", "b" * 64, "foto.avif"),
            ("foto.jpg", "asset-1", "a" * 64, "foto.avif"),
        ]
    )
    assert len(set(resolved.values())) == 2
    assert resolved[f"asset-1|{'a' * 64}"] == "foto.avif"
    assert resolved[f"asset-2|{'b' * 64}"] == "foto_png.avif"


def test_no_worse_off_matrix_and_binding_perceptual_opt_in() -> None:
    prof = BUILTIN_ENCODE_PROFILES["sdr_default"]
    d_no_opt = evaluate_no_worse_off(
        integrity_verdict="passed",
        original_validity="valid",
        original_bytes=1000,
        candidate_final_bytes=500,
        profile=prof,
        uncalibrated_perceptual_opt_in=False,
    )
    assert d_no_opt.outcome == "review_required"
    assert d_no_opt.assurance_scope == "structural_only"
    assert d_no_opt.perceptual_verdict == "uncalibrated"

    d_opt = evaluate_no_worse_off(
        integrity_verdict="passed",
        original_validity="valid",
        original_bytes=1000,
        candidate_final_bytes=500,
        profile=prof,
        uncalibrated_perceptual_opt_in=True,
    )
    assert d_opt.outcome == "optimized"
    assert d_opt.assurance_scope == "structural_only"
    assert d_opt.uncalibrated_perceptual_opt_in is True

    d_worse = evaluate_no_worse_off(
        integrity_verdict="passed",
        original_validity="valid",
        original_bytes=1000,
        candidate_final_bytes=1200,
        profile=prof,
        uncalibrated_perceptual_opt_in=True,
    )
    assert d_worse.outcome == "copied_original"

    d_rej = evaluate_no_worse_off(
        integrity_verdict="rejected",
        original_validity="valid",
        original_bytes=1000,
        candidate_final_bytes=100,
        profile=prof,
        uncalibrated_perceptual_opt_in=True,
    )
    assert d_rej.outcome == "gate_rejected"


def test_fsm_blocks_cancel_after_promotion_intent() -> None:
    validate_transition("planned", "cancelled", has_promotion_intent=False)
    validate_transition("evaluating", "cancelled", has_promotion_intent=False)
    with pytest.raises(EncodeError, match="critical section"):
        validate_transition("promoting", "cancelled", has_promotion_intent=True)


def test_journal_hash_chain_idempotency_truncation_and_corruption(tmp_path: Path) -> None:
    j = EncodeJournal(tmp_path / "journal", "plan-1", max_segment_bytes=120)
    ev1 = j.append(
        event_id="ev-1",
        item_key="k1",
        event_type="state",
        state="encoding",
        created_at="2026-12-20T00:00:00Z",
    )
    ev2 = j.append(
        event_id="ev-2",
        item_key="k1",
        event_type="state",
        state="staging",
        created_at="2026-12-20T00:00:01Z",
    )
    assert ev2["prev_event_sha256"] == ev1["record_sha256"]

    # Idempotent identical duplicate
    dup = j.append(
        event_id="ev-1",
        item_key="k1",
        event_type="state",
        state="encoding",
        created_at="2026-12-20T00:00:00Z",
    )
    assert dup["event_id"] == "ev-1"

    # Divergent duplicate -> EncodeIntegrityError
    with pytest.raises(EncodeIntegrityError):
        j.append(
            event_id="ev-1",
            item_key="k1",
            event_type="state",
            state="failed",
            created_at="2026-12-20T00:00:00Z",
        )

    # Append truncated tail on last segment -> quarantined & recovered
    segs = sorted(j.directory.glob("encode-journal-*.jsonl"))
    assert len(segs) >= 2
    with segs[-1].open("ab") as fh:
        fh.write(b'{"broken_truncated')
    rep = j.replay(quarantine_truncated_tail=True)
    assert len(rep.quarantined_tails) == 1
    assert rep.items["k1"].state == "staging"

    # Middle corruption -> fail-closed
    first_seg = segs[0]
    first_seg.write_text('{"corrupt": true}\n', encoding="utf-8")
    with pytest.raises(EncodeIntegrityError):
        j.replay(quarantine_truncated_tail=True)


def test_atomic_lock_blocks_live_pid_and_reclaims_orphan(tmp_path: Path) -> None:
    dst = tmp_path / "out"
    dst.mkdir()
    with EncodeDestinationLock(dst, "p1"), pytest.raises(EncodeLockError):
        EncodeDestinationLock(dst, "p2").acquire()

    # Simulate dead PID orphan lock on same host
    lock_file = dst / LOCK_FILENAME
    import platform
    import socket

    lock_file.write_text(
        json.dumps(
            {
                "pid": 999999,
                "host_id": f"{socket.gethostname()}:{platform.system()}",
                "lock_nonce": "old-nonce",
                "plan_id": "p-old",
                "acquired_at": "2026-01-01T00:00:00Z",
            }
        ),
        encoding="utf-8",
    )
    with EncodeDestinationLock(dst, "p-new") as handle:
        assert handle.lock_nonce != "old-nonce"


def test_encode_pipeline_opt_in_copy_original_source_change_and_tool_mismatch(tmp_path: Path) -> None:
    src = tmp_path / "in"
    work = tmp_path / "work"
    dst = tmp_path / "out"
    jdir = tmp_path / "journal"
    cat = tmp_path / "catalog.db"
    plan_file = tmp_path / "encode-plan.json"
    src.mkdir()
    img = src / "photo 01.jpg"
    orig_bytes = b"ORIGINAL-IMAGE-BYTES-" * 100
    img.write_bytes(orig_bytes)

    # hdr_strict must be rejected as not operational
    hdr = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=plan_file,
        profile_id="hdr_strict",
        encoder_adapter=_FakeEncoder(),
        dry_run=True,
    )
    assert hdr.ok is False
    assert hdr.errors[0].code == "profile_not_operational"

    # dry-run writes nothing
    dry = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=plan_file,
        profile_id="sdr_default",
        uncalibrated_perceptual_opt_in=True,
        encoder_adapter=_FakeEncoder(),
        dry_run=True,
    )
    assert dry.ok is True
    assert not plan_file.exists()

    # Durable plan
    planned = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=plan_file,
        profile_id="sdr_default",
        uncalibrated_perceptual_opt_in=True,
        encoder_adapter=_FakeEncoder(),
        metadata_applier=None,
    )
    assert planned.ok is True
    assert plan_file.is_file()
    loaded = read_plan(plan_file)
    assert loaded.uncalibrated_perceptual_opt_in is True

    # Tool version mismatch blocks resume (zero silent fallback)
    mismatch = execute_encode(
        plan_path=plan_file,
        source_root=src,
        work_root=work,
        dest_root=dst,
        catalog_path=cat,
        journal_dir=jdir,
        encoder_adapter=_FakeEncoder(version="2.0.0"),
        inspector=_FakeInspector(),
        is_resume=True,
    )
    assert mismatch.ok is False
    assert mismatch.errors[0].code == "tool_mismatch"

    # Successful run -> optimized + original intact + Ledger Derivation
    run_res = execute_encode(
        plan_path=plan_file,
        source_root=src,
        work_root=work,
        dest_root=dst,
        catalog_path=cat,
        journal_dir=jdir,
        encoder_adapter=_FakeEncoder(out_bytes=b"small-avif"),
        inspector=_FakeInspector(decode_ok=True),
    )
    assert run_res.ok is True
    assert run_res.summary["optimized"] == 1
    assert run_res.summary["assurance_scope"] == "structural_only"
    assert (dst / "photo 01.avif").read_bytes() == b"small-avif"
    assert img.read_bytes() == orig_bytes

    with CatalogDatabase(cat) as db:
        repo = LedgerRepository(db)
        derivs = repo.list_derivations_for_asset(loaded.items[0].asset_id)
        assert len(derivs) == 1
        assert derivs[0].kind == "optimized"

    # Resume is idempotent (skips completed item)
    res2 = execute_encode(
        plan_path=plan_file,
        source_root=src,
        work_root=work,
        dest_root=dst,
        catalog_path=cat,
        journal_dir=jdir,
        encoder_adapter=_FakeEncoder(out_bytes=b"small-avif"),
        inspector=_FakeInspector(decode_ok=True),
        is_resume=True,
    )
    assert res2.ok is True
    assert res2.summary["skipped_completed"] == 1

    # Source change between plan and run -> source_changed
    src2 = tmp_path / "in2"
    src2.mkdir()
    img2 = src2 / "pic.png"
    img2.write_bytes(b"original-png")
    pf2 = tmp_path / "plan2.json"
    plan_encode(
        source_root=src2,
        dest_root=tmp_path / "dst2",
        plan_path=pf2,
        uncalibrated_perceptual_opt_in=True,
        encoder_adapter=_FakeEncoder(),
    )
    img2.write_bytes(b"mutated-png")
    chg = execute_encode(
        plan_path=pf2,
        source_root=src2,
        work_root=tmp_path / "work2",
        dest_root=tmp_path / "dst2",
        catalog_path=tmp_path / "cat2.db",
        journal_dir=tmp_path / "j2",
        encoder_adapter=_FakeEncoder(),
        inspector=_FakeInspector(),
    )
    assert chg.summary["source_changed"] == 1


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not shutil.which("exiftool"),
    reason="Real ffmpeg/ffprobe/exiftool required for real AVIF integration test",
)
def test_real_png_to_avif_with_ffmpeg_exiftool_and_quality_gate(tmp_path: Path) -> None:
    src = tmp_path / "in"
    work = tmp_path / "work"
    dst = tmp_path / "out"
    jdir = tmp_path / "journal"
    cat = tmp_path / "catalog.db"
    pf = tmp_path / "encode-plan.json"
    src.mkdir()
    png = src / "real_sample.png"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=128x96:rate=1",
            "-frames:v",
            "1",
            str(png),
        ],
        check=True,
        shell=False,
    )
    orig_bytes = png.read_bytes()

    enc = FfmpegEncoderAdapter()
    meta = ExifToolMetadataApplier()
    inspector = CompositeMediaInspector(
        [ExifToolInspector(), FFprobeInspector(), FFmpegDecodeInspector()]
    )

    p_res = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=pf,
        profile_id="sdr_default",
        uncalibrated_perceptual_opt_in=True,
        encoder_adapter=enc,
        metadata_applier=meta,
    )
    assert p_res.ok is True

    r_res = execute_encode(
        plan_path=pf,
        source_root=src,
        work_root=work,
        dest_root=dst,
        catalog_path=cat,
        journal_dir=jdir,
        encoder_adapter=enc,
        metadata_applier=meta,
        inspector=inspector,
        timeout_seconds=60.0,
    )
    assert r_res.ok is True
    assert png.read_bytes() == orig_bytes
    assert r_res.summary["failed"] == 0
    assert r_res.summary["assurance_scope"] == "structural_only"
