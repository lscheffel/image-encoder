"""TD-004 tests for explicit AVIF color tagging and EvaluationJournal rollover."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from image_encoder.adapters.ffmpeg_encoder import (
    FfmpegEncoderAdapter,
    SourceColorInfo,
    build_color_args,
)
from image_encoder.adapters.ffmpeg_perceptual import FfmpegPerceptualMetricProvider
from image_encoder.core.encoder.contracts import BUILTIN_ENCODE_PROFILES
from image_encoder.core.quality_gate.contracts import GateEvaluationRecord, SoftMetrics
from image_encoder.core.quality_gate.journal import (
    DEFAULT_MAX_SEGMENT_BYTES,
    EvaluationJournal,
    evaluation_to_payload,
)


def test_build_color_args_unit_cases() -> None:
    # 1. Missing ffprobe info -> emit nothing
    assert build_color_args(None) == ([], [])

    # 2. HDR / BT.2020 -> emit nothing (never emit SDR bt709 tags on HDR)
    hdr = SourceColorInfo(
        pix_fmt="yuv420p10le",
        color_space="bt2020nc",
        color_primaries="bt2020",
        color_transfer="smpte2084",
        color_range="tv",
    )
    assert build_color_args(hdr) == ([], [])

    # 3. Untagged non-RGB YCbCr -> emit nothing (never fabricate matrix)
    untagged_yuv = SourceColorInfo(pix_fmt="yuv420p", color_space=None, color_range="tv")
    assert build_color_args(untagged_yuv) == ([], [])

    # 4. Explicit SDR YCbCr -> preserve exact source tags
    sdr_601 = SourceColorInfo(
        pix_fmt="yuvj420p",
        color_space="bt470bg",
        color_primaries="smpte170m",
        color_transfer="bt709",
        color_range="pc",
    )
    vf, out = build_color_args(sdr_601)
    assert vf == []
    assert out == [
        "-colorspace",
        "bt470bg",
        "-color_primaries",
        "smpte170m",
        "-color_trc",
        "bt709",
        "-color_range",
        "pc",
    ]

    # 5. RGB / GBR SDR (with or without explicit gbr tag) -> explicit bt709/tv
    for rgb in (
        SourceColorInfo(pix_fmt="rgba", color_space="gbr", color_range="pc"),
        SourceColorInfo(pix_fmt="rgb24", color_space=None, color_range="pc"),
    ):
        vf_r, out_r = build_color_args(rgb)
        assert "-vf" in vf_r and "out_color_matrix=bt709" in vf_r[1]
        assert out_r == ["-colorspace", "bt709", "-color_range", "tv"]


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not shutil.which("exiftool"),
    reason="Real ffmpeg/ffprobe/exiftool required for TD-004 output inspection test",
)
def test_real_avif_encode_emits_color_tags_and_passes_perceptual_provider(tmp_path: Path) -> None:
    orig_png = tmp_path / "orig.png"
    cand_avif = tmp_path / "cand.avif"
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
            str(orig_png),
        ],
        check=True,
        shell=False,
    )
    orig_bytes = orig_png.read_bytes()

    enc = FfmpegEncoderAdapter()
    prof = BUILTIN_ENCODE_PROFILES["sdr_default"]
    enc_res = enc.encode(
        source_path=orig_png,
        dest_partial_path=cand_avif,
        profile=prof,
        timeout_seconds=60.0,
    )
    assert enc_res.exit_code == 0 and enc_res.output_bytes > 0

    # Independent verification via ffprobe
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=pix_fmt,color_space,color_range",
            "-of",
            "json",
            str(cand_avif),
        ],
        capture_output=True,
        text=True,
        check=True,
        shell=False,
    )
    stream = json.loads(probe.stdout)["streams"][0]
    assert stream.get("color_space") == "bt709"
    assert stream.get("color_range") == "tv"

    # End-to-end compatibility with strict fail-closed perceptual provider
    perc = FfmpegPerceptualMetricProvider()
    metrics = perc.compare(orig_png, cand_avif)
    assert "ssim_all" in metrics and 0.0 < metrics["ssim_all"] <= 1.0
    assert "psnr_avg_db" in metrics
    assert perc.last_diagnostics.rejection_reasons == []
    assert orig_png.read_bytes() == orig_bytes


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not shutil.which("exiftool"),
    reason="Real ffmpeg/ffprobe/exiftool required for real YCbCr SDR TD-004 test",
)
def test_real_ycbcr_sdr_avif_encode_preserves_color_tags(tmp_path: Path) -> None:
    """Real YCbCr SDR input (explicit bt709/tv) preserves tags in AVIF output and passes compare()."""
    orig_ycbcr = tmp_path / "orig_bt709.avif"
    cand_avif = tmp_path / "cand_from_ycbcr.avif"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=128x96:rate=1",
            "-vf",
            "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
            "-colorspace",
            "bt709",
            "-color_range",
            "tv",
            "-c:v",
            "libaom-av1",
            "-crf",
            "20",
            "-cpu-used",
            "6",
            "-still-picture",
            "1",
            "-frames:v",
            "1",
            str(orig_ycbcr),
        ],
        check=True,
        shell=False,
    )
    orig_bytes = orig_ycbcr.read_bytes()

    enc = FfmpegEncoderAdapter()
    prof = BUILTIN_ENCODE_PROFILES["sdr_default"]
    enc_res = enc.encode(
        source_path=orig_ycbcr,
        dest_partial_path=cand_avif,
        profile=prof,
        timeout_seconds=60.0,
    )
    assert enc_res.exit_code == 0 and enc_res.output_bytes > 0

    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=pix_fmt,color_space,color_range",
            "-of",
            "json",
            str(cand_avif),
        ],
        capture_output=True,
        text=True,
        check=True,
        shell=False,
    )
    stream = json.loads(probe.stdout)["streams"][0]
    assert stream.get("color_space") == "bt709"
    assert stream.get("color_range") == "tv"

    perc = FfmpegPerceptualMetricProvider()
    metrics = perc.compare(orig_ycbcr, cand_avif)
    assert "ssim_all" in metrics and 0.0 < metrics["ssim_all"] <= 1.0
    assert "psnr_avg_db" in metrics
    assert perc.last_diagnostics.rejection_reasons == []
    assert orig_ycbcr.read_bytes() == orig_bytes


def test_evaluation_journal_segment_rollover(tmp_path: Path) -> None:
    """Verify EvaluationJournal rollover (DEFAULT_MAX_SEGMENT_BYTES = 16 MiB) preserves all entries."""
    assert DEFAULT_MAX_SEGMENT_BYTES == 16 * 1024 * 1024
    jdir = tmp_path / "eval_journal"
    journal = EvaluationJournal(jdir, max_segment_bytes=200)

    ids = []
    for i in range(4):
        eid = f"01950f8a-7b3c-7000-8000-00000000000{i}"
        ids.append(eid)
        rec = GateEvaluationRecord(
            evaluation_id=eid,
            asset_id=f"asset-{i}",
            derivation_id=None,
            original_blob_sha256="a" * 64,
            candidate_blob_sha256="b" * 64,
            profile_id="sdr_default",
            profile_version="1.0",
            profile_fingerprint_sha256="c" * 64,
            rules_version="1.0",
            original_validity="valid",
            integrity_verdict="passed",
            efficiency_verdict="beneficial",
            hard_gates=[],
            soft_metrics=SoftMetrics(
                original_bytes=1000,
                candidate_bytes=500,
                savings_bytes=500,
                savings_pct=50.0,
            ),
            adapters_used=[],
            reason_codes=[],
            warnings=[],
            evaluated_at=f"2026-12-21T00:00:0{i}+00:00",
        )
        journal.append_event(
            event_type="gate_evaluation",
            event_id=eid,
            payload=evaluation_to_payload(rec),
        )

    segments = sorted(jdir.glob("evaluations-*.jsonl"))
    assert len(segments) >= 2, f"Expected rollover across multiple segments, got {segments}"
    replayed = journal.read_all()
    eval_ids = [
        r.payload["evaluation_id"] for r in replayed.records if r.event_type == "gate_evaluation"
    ]
    assert eval_ids == ids
