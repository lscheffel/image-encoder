"""Phase 5B tests (Rev. 2) for FfmpegPerceptualMetricProvider, diagnostics, and encode E2E."""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

import pytest

from image_encoder.adapters.exiftool_applier import ExifToolMetadataApplier
from image_encoder.adapters.ffmpeg_encoder import FfmpegEncoderAdapter
from image_encoder.adapters.ffmpeg_perceptual import (
    PSNR_LOSSLESS_CAP_DB,
    FfmpegPerceptualMetricProvider,
    build_filter_graph,
)
from image_encoder.application.encode import execute_encode, plan_encode
from image_encoder.application.quality_gate import evaluate_from_cli_request
from image_encoder.core.identity import compute_file_hashes, generate_uuidv7
from image_encoder.core.models import AssetComponentRecord, AssetRecord, BlobRecord
from image_encoder.core.quality_gate.providers.composite import CompositeMediaInspector
from image_encoder.core.quality_gate.providers.decoder import FFmpegDecodeInspector
from image_encoder.core.quality_gate.providers.exiftool import ExifToolInspector
from image_encoder.core.quality_gate.providers.ffprobe import FFprobeInspector
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository


def _seed_pair(cat: Path, orig: Path, cand: Path) -> tuple[str, str, str]:
    oh = compute_file_hashes(orig)
    ch = compute_file_hashes(cand)
    aid = generate_uuidv7()
    now = "2026-12-20T00:00:00+00:00"
    with CatalogDatabase(cat) as db:
        repo = LedgerRepository(db)
        repo.upsert_blob(
            BlobRecord(
                content_sha256=oh.content_sha256,
                size_bytes=oh.size_bytes,
                partial_sha256=oh.partial_sha256,
                format="png",
                created_at=now,
            )
        )
        repo.upsert_blob(
            BlobRecord(
                content_sha256=ch.content_sha256,
                size_bytes=ch.size_bytes,
                partial_sha256=ch.partial_sha256,
                format="avif",
                created_at=now,
            )
        )
        repo.upsert_asset(AssetRecord(asset_id=aid, kind="still", created_at=now, updated_at=now))
        repo.add_asset_component(
            AssetComponentRecord(asset_id=aid, content_sha256=oh.content_sha256, role="primary")
        )
    return aid, oh.content_sha256, ch.content_sha256


def test_filter_graph_order_and_explicit_color_normalization() -> None:
    xpsnr_g = build_filter_graph(filter_expr="xpsnr", orig_in_range="pc", cand_in_range="tv")
    assert xpsnr_g.endswith(";[ref][dist]xpsnr")
    assert "in_range=pc:out_range=pc:out_color_matrix=bt709" in xpsnr_g
    assert "in_range=tv:out_range=pc:out_color_matrix=bt709" in xpsnr_g
    assert "format=yuv444p" in xpsnr_g

    ssim_g = build_filter_graph(filter_expr="ssim", orig_in_range="pc", cand_in_range="pc")
    assert ssim_g.endswith(";[dist][ref]ssim")

    psnr_g = build_filter_graph(filter_expr="psnr", orig_in_range="pc", cand_in_range="tv")
    assert psnr_g.endswith(";[dist][ref]psnr")


def test_perceptual_provider_missing_ffmpeg_or_ffprobe(tmp_path: Path) -> None:
    no_ff = FfmpegPerceptualMetricProvider(ffmpeg_executable="/nonexistent/ffmpeg")
    assert no_ff.detect() is None
    assert no_ff.compare(tmp_path / "a.png", tmp_path / "b.avif") == {}
    assert "ffmpeg_executable_not_found" in no_ff.last_diagnostics.warnings

    if shutil.which("ffmpeg"):
        no_fp = FfmpegPerceptualMetricProvider(ffprobe_executable="/nonexistent/ffprobe")
        assert no_fp.detect() is None
        assert no_fp.compare(tmp_path / "a.png", tmp_path / "b.avif") == {}
        assert "ffprobe_executable_not_found" in no_fp.last_diagnostics.warnings


def test_gate_evaluate_perceptual_requires_both_paths(tmp_path: Path) -> None:
    res = evaluate_from_cli_request(
        catalog_path=tmp_path / "cat.db",
        journal_dir=tmp_path / "j",
        asset_id="a1",
        original_blob_sha256="a" * 64,
        candidate_blob_sha256="b" * 64,
        profile_id="sdr_default",
        perceptual=True,
        dry_run=True,
    )
    assert res.ok is False
    assert res.errors[0].code == "perceptual_requires_paths"


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="Real ffmpeg and ffprobe required for perceptual metric tests",
)
def test_real_perceptual_metrics_animated_reject_caps_and_ffprobe_pin(tmp_path: Path) -> None:
    orig = tmp_path / "orig.png"
    cand = tmp_path / "cand.avif"
    small = tmp_path / "small.png"
    anim_gif = tmp_path / "anim.gif"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x120:rate=1",
            "-frames:v",
            "1",
            str(orig),
        ],
        check=True,
        shell=False,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(orig),
            "-c:v",
            "libaom-av1",
            "-still-picture",
            "1",
            "-crf",
            "28",
            "-cpu-used",
            "6",
            "-pix_fmt",
            "yuv420p",
            str(cand),
        ],
        check=True,
        shell=False,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=80x60:rate=1",
            "-frames:v",
            "1",
            str(small),
        ],
        check=True,
        shell=False,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=80x60:rate=5:duration=1",
            str(anim_gif),
        ],
        check=True,
        shell=False,
    )
    orig_bytes = orig.read_bytes()

    prov = FfmpegPerceptualMetricProvider()
    ident = prov.detect()
    assert ident is not None
    assert ident.executable_sha256 is not None
    assert ident.capabilities.get("ffprobe_sha256") is not None
    assert ident.capabilities.get("ffprobe_version") is not None

    metrics = prov.compare(orig, cand)
    assert "ssim_all" in metrics and 0.0 < metrics["ssim_all"] <= 1.0
    assert "psnr_avg_db" in metrics and math.isfinite(metrics["psnr_avg_db"])
    if prov.detect_filters().get("xpsnr"):
        assert "xpsnr_min_db" in metrics and math.isfinite(metrics["xpsnr_min_db"])
        assert "xpsnr_plane_mean_db" in metrics
        assert metrics["xpsnr_min_db"] <= metrics["xpsnr_plane_mean_db"] + 1e-6
    else:
        assert "xpsnr" in prov.last_diagnostics.unavailable_metrics

    # Exact self-comparison marks independent lossless caps
    self_metrics = prov.compare(orig, orig)
    assert self_metrics["psnr_avg_db"] == PSNR_LOSSLESS_CAP_DB
    assert self_metrics.get("psnr_lossless_capped") == 1.0
    assert prov.last_diagnostics.psnr_capped is True
    if prov.detect_filters().get("xpsnr"):
        assert self_metrics.get("xpsnr_lossless_capped") == 1.0
        assert prov.last_diagnostics.xpsnr_capped is True

    # Dimension mismatch rejected without automatic resize
    assert prov.compare(orig, small) == {}
    assert "dimension_mismatch" in prov.last_diagnostics.warnings

    # Animated GIF rejected (never evaluated on frame 0 only)
    assert prov.compare(anim_gif, anim_gif) == {}
    assert any(w.startswith("non_static_media_rejected:") for w in prov.last_diagnostics.warnings)

    # Original file remains untouched
    assert orig.read_bytes() == orig_bytes


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not shutil.which("exiftool"),
    reason="Real ffmpeg/ffprobe/exiftool required for full encode run/resume perceptual E2E",
)
def test_real_encode_run_and_resume_persists_perceptual_diagnostics(tmp_path: Path) -> None:
    src = tmp_path / "in"
    work = tmp_path / "work"
    dst = tmp_path / "out"
    jdir = tmp_path / "journal"
    cat = tmp_path / "cat.db"
    pf = tmp_path / "encode-plan.json"
    src.mkdir()
    orig = src / "ui_test.png"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "rgbtestsrc=size=256x192:rate=1",
            "-frames:v",
            "1",
            str(orig),
        ],
        check=True,
        shell=False,
    )
    orig_bytes = orig.read_bytes()

    enc = FfmpegEncoderAdapter()
    meta = ExifToolMetadataApplier()
    perc = FfmpegPerceptualMetricProvider()
    insp = CompositeMediaInspector([ExifToolInspector(), FFprobeInspector(), FFmpegDecodeInspector()])

    p_res = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=pf,
        profile_id="sdr_default",
        uncalibrated_perceptual_opt_in=True,
        perceptual_metrics_enabled=True,
        encoder_adapter=enc,
        metadata_applier=meta,
        perceptual_provider=perc,
    )
    assert p_res.ok is True
    assert p_res.data["perceptual_provider"]["capabilities"]["ffprobe_sha256"]

    r_res = execute_encode(
        plan_path=pf,
        source_root=src,
        work_root=work,
        dest_root=dst,
        catalog_path=cat,
        journal_dir=jdir,
        encoder_adapter=enc,
        metadata_applier=meta,
        inspector=insp,
        perceptual_provider=perc,
        timeout_seconds=60.0,
    )
    assert r_res.ok is True
    assert r_res.summary["assurance_scope"] == "structural_only"
    assert orig.read_bytes() == orig_bytes

    # Verify diagnostics, adapter identity, and metrics are durably persisted in SQLite
    with CatalogDatabase(cat) as db:
        evals = LedgerRepository(db).list_gate_evaluations()
        assert len(evals) == 1
        ev = evals[0]
        assert ev["soft_metrics"]["perceptual"] is not None
        assert "ssim_all" in ev["soft_metrics"]["perceptual"]
        assert any(a["role"] == "perceptual" for a in ev["adapters_used"])
        warnings = ev["warnings"]
        assert any(w.startswith("perceptual_domain:yuv444p") for w in warnings)
        assert any(w.startswith("perceptual_ffmpeg_sha256:") for w in warnings)
        assert any(w.startswith("perceptual_ffprobe_sha256:") for w in warnings)

    # Idempotent resume validates pinned provider identity and skips completed item
    res2 = execute_encode(
        plan_path=pf,
        source_root=src,
        work_root=work,
        dest_root=dst,
        catalog_path=cat,
        journal_dir=jdir,
        encoder_adapter=enc,
        metadata_applier=meta,
        inspector=insp,
        perceptual_provider=perc,
        is_resume=True,
    )
    assert res2.ok is True
    assert res2.summary["skipped_completed"] == 1
