"""Phase 5B tests for FfmpegPerceptualMetricProvider and SDR calibration integration."""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path

import pytest

from image_encoder.adapters.ffmpeg_perceptual import (
    PSNR_LOSSLESS_CAP_DB,
    FfmpegPerceptualMetricProvider,
)
from image_encoder.application.encode import plan_encode
from image_encoder.application.quality_gate import evaluate_from_cli_request
from image_encoder.core.identity import compute_file_hashes, generate_uuidv7
from image_encoder.core.models import AssetComponentRecord, AssetRecord, BlobRecord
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


def test_perceptual_provider_missing_executable_and_paths(tmp_path: Path) -> None:
    prov = FfmpegPerceptualMetricProvider(ffmpeg_executable="/nonexistent/ffmpeg")
    assert prov.detect() is None
    assert prov.compare(tmp_path / "a.png", tmp_path / "b.avif") == {}
    assert "ffmpeg_executable_not_found" in prov.last_diagnostics.warnings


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
def test_real_perceptual_metrics_and_alignment_guards(tmp_path: Path) -> None:
    orig = tmp_path / "orig.png"
    cand = tmp_path / "cand.avif"
    small = tmp_path / "small.png"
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
    orig_bytes = orig.read_bytes()

    prov = FfmpegPerceptualMetricProvider()
    ident = prov.detect()
    assert ident is not None
    assert ident.executable_sha256 is not None
    metrics = prov.compare(orig, cand)
    assert "ssim_all" in metrics and 0.0 < metrics["ssim_all"] <= 1.0
    assert "psnr_avg_db" in metrics and math.isfinite(metrics["psnr_avg_db"])
    if prov.detect_filters().get("xpsnr"):
        assert "xpsnr_avg_db" in metrics and math.isfinite(metrics["xpsnr_avg_db"])
    else:
        assert "xpsnr" in prov.last_diagnostics.unavailable_metrics

    # Exact self-comparison caps lossless inf cleanly
    self_metrics = prov.compare(orig, orig)
    assert self_metrics["psnr_avg_db"] == PSNR_LOSSLESS_CAP_DB
    assert prov.last_diagnostics.exact_match_psnr_capped is True

    # Dimension mismatch rejected without automatic resize
    mismatch = prov.compare(orig, small)
    assert mismatch == {}
    assert "dimension_mismatch" in prov.last_diagnostics.warnings

    # Original file remains untouched
    assert orig.read_bytes() == orig_bytes


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="Real ffmpeg and ffprobe required for gate/encode integration",
)
def test_gate_and_encode_plan_perceptual_integration(tmp_path: Path) -> None:
    src = tmp_path / "in"
    dst = tmp_path / "out"
    src.mkdir()
    orig = src / "p.png"
    cand = tmp_path / "p.avif"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "rgbtestsrc=size=128x96:rate=1",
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
            "25",
            "-cpu-used",
            "6",
            "-pix_fmt",
            "yuv444p",
            str(cand),
        ],
        check=True,
        shell=False,
    )

    cat = tmp_path / "cat.db"
    jdir = tmp_path / "journal"
    aid, osha, csha = _seed_pair(cat, orig, cand)

    r_without = evaluate_from_cli_request(
        catalog_path=cat,
        journal_dir=jdir,
        asset_id=aid,
        original_blob_sha256=osha,
        candidate_blob_sha256=csha,
        profile_id="sdr_default",
        original_path=orig,
        candidate_path=cand,
        perceptual=False,
    )
    r_with = evaluate_from_cli_request(
        catalog_path=cat,
        journal_dir=jdir,
        asset_id=aid,
        original_blob_sha256=osha,
        candidate_blob_sha256=csha,
        profile_id="sdr_default",
        original_path=orig,
        candidate_path=cand,
        perceptual=True,
    )
    # Hard Gates & structural verdict MUST remain identical with or without --perceptual
    assert r_without.summary["integrity_verdict"] == r_with.summary["integrity_verdict"]
    assert r_with.data["soft_metrics"]["perceptual"] is not None
    assert "ssim_all" in r_with.data["soft_metrics"]["perceptual"]
    assert any(a["role"] == "perceptual" for a in r_with.data["adapters_used"])

    # encode plan --perceptual-metrics changes plan fingerprint and pins provider
    p_no = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=tmp_path / "p1.json",
        perceptual_metrics_enabled=False,
        dry_run=True,
    )
    p_yes = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=tmp_path / "p2.json",
        perceptual_metrics_enabled=True,
        dry_run=True,
    )
    assert p_no.ok is True and p_yes.ok is True
    assert p_no.summary["plan_fingerprint_sha256"] != p_yes.summary["plan_fingerprint_sha256"]
    assert p_yes.summary["assurance_scope"] == "structural_only"
    assert p_yes.data["perceptual_provider"]["tool_id"] == "ffmpeg_perceptual"
