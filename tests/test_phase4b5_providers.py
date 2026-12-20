"""Phase 4B.5 tests: concrete media inspection providers (real binaries + failure modes)."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from image_encoder.core.identity import generate_uuidv7
from image_encoder.core.quality_gate.contracts import QualityGateRequest
from image_encoder.core.quality_gate.evaluator import evaluate_transformation
from image_encoder.core.quality_gate.providers.base import (
    ProviderExecutionError,
    run_bounded_subprocess,
)
from image_encoder.core.quality_gate.providers.composite import CompositeMediaInspector
from image_encoder.core.quality_gate.providers.decoder import FFmpegDecodeInspector
from image_encoder.core.quality_gate.providers.exiftool import ExifToolInspector
from image_encoder.core.quality_gate.providers.ffprobe import FFprobeInspector


def _find_tool(name: str) -> str | None:
    return shutil.which(name)


def test_unavailable_tools_fail_closed_to_review_required(tmp_path: Path) -> None:
    dummy = tmp_path / "photo.jpg"
    dummy.write_bytes(b"NOT-A-REAL-JPEG")

    exif = ExifToolInspector(executable="")
    probe = FFprobeInspector(executable="")
    dec = FFmpegDecodeInspector(executable="")

    assert exif.capabilities().availability == "unavailable"
    assert probe.capabilities().availability == "unavailable"
    assert dec.capabilities().availability == "unavailable"
    assert exif.inspect(dummy).supported_properties == frozenset()
    assert probe.inspect(dummy).supported_properties == frozenset()
    assert dec.inspect(dummy).supported_properties == frozenset()

    comp = CompositeMediaInspector([exif, probe, dec])
    res = evaluate_transformation(
        QualityGateRequest(
            asset_id=generate_uuidv7(),
            original_blob_sha256="a" * 64,
            candidate_blob_sha256="b" * 64,
            profile_id="sdr_default",
            profile_version="1.0",
            original_path=dummy,
            candidate_path=dummy,
        ),
        inspector=comp,
    )
    assert res.integrity_verdict == "review_required"
    assert "inspector_capability_missing" in res.reason_codes


def test_subprocess_timeout_and_output_bound() -> None:
    with pytest.raises(ProviderExecutionError, match="timed out"):
        run_bounded_subprocess(
            [sys.executable, "-c", "import time; time.sleep(5)"],
            timeout_s=0.2,
        )
    with pytest.raises(ProviderExecutionError, match="stdout exceeded"):
        run_bounded_subprocess(
            [sys.executable, "-c", "print('A' * 5000)"],
            max_output_bytes=100,
        )
    with pytest.raises(ProviderExecutionError, match="Failed to execute"):
        run_bounded_subprocess(["definitely-missing-binary-xyz-12345"])


@pytest.mark.skipif(
    not (_find_tool("ffmpeg") and _find_tool("ffprobe") and _find_tool("exiftool")),
    reason="Real ffmpeg/ffprobe/exiftool not installed in this environment.",
)
def test_real_binaries_end_to_end_on_generated_media(tmp_path: Path) -> None:
    ffmpeg = _find_tool("ffmpeg")
    ffprobe = _find_tool("ffprobe")
    exiftool = _find_tool("exiftool")
    assert ffmpeg and ffprobe and exiftool

    # Unicode path with spaces
    media_dir = tmp_path / "férias_ç ação"
    media_dir.mkdir(parents=True, exist_ok=True)
    jpg_sdr = media_dir / "sdr.jpg"
    jpg_gps = media_dir / "gps_orient.jpg"
    jpg_corrupt = media_dir / "corrupt.jpg"
    png_ui = media_dir / "screenshot.png"
    mov_live = media_dir / "live_video.mov"

    # Generate real JPEG, PNG, and MOV via ffmpeg
    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=1",
         "-frames:v", "1", str(jpg_sdr)],
        check=True,
    )
    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=1",
         "-frames:v", "1", str(jpg_gps)],
        check=True,
    )
    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=1",
         "-frames:v", "1", str(png_ui)],
        check=True,
    )
    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=5",
         "-t", "0.6", "-c:v", "mpeg4", str(mov_live)],
        check=True,
    )
    # Write corrupted JPEG (valid header + garbage truncation)
    jpg_corrupt.write_bytes(jpg_sdr.read_bytes()[:200] + b"\x00\xff\x00\x00BAD")

    # Tag GPS, DateTimeOriginal, and Orientation=6 onto jpg_gps via ExifTool
    subprocess.run(
        [
            exiftool, "-overwrite_original", "-q",
            "-DateTimeOriginal=2026:12:20 02:50:00",
            "-GPSLatitude=23.5505", "-GPSLatitudeRef=S",
            "-GPSLongitude=46.6333", "-GPSLongitudeRef=W",
            "-Orientation#=6",
            str(jpg_gps),
        ],
        check=True,
    )
    subprocess.run(
        [
            exiftool, "-overwrite_original", "-q",
            "-DateTimeOriginal=2026:12:20 02:50:00",
            str(jpg_sdr),
        ],
        check=True,
    )

    exif_single = ExifToolInspector(executable=exiftool, stay_open=False)
    exif_stay = ExifToolInspector(executable=exiftool, stay_open=True)
    probe = FFprobeInspector(executable=ffprobe)
    decoder = FFmpegDecodeInspector(executable=ffmpeg)

    try:
        # Capability checks
        assert exif_single.capabilities().availability == "available"
        assert probe.capabilities().availability == "available"
        assert decoder.capabilities().availability == "available"
        assert "decode_ok" not in exif_single.capabilities().supported_properties
        assert "has_gps" not in probe.capabilities().supported_properties
        assert "has_gps" not in decoder.capabilities().supported_properties

        # ExifTool single vs -stay_open on Unicode path with GPS + Orientation=6
        f_single = exif_single.inspect(jpg_gps)
        f_stay = exif_stay.inspect(jpg_gps)
        assert f_single.has_gps is True
        assert f_single.exif_orientation == 6
        assert f_single.has_exif_datetime_original is True
        assert f_stay.has_gps is True
        assert f_stay.exif_orientation == 6

        # FFprobe on MOV live video clip
        f_mov = probe.inspect(mov_live)
        assert f_mov.width == 160 and f_mov.height == 120
        assert f_mov.frame_count is not None and f_mov.frame_count >= 2

        # FFmpegDecodeInspector detects corrupted JPEG
        assert decoder.inspect(jpg_sdr).decode_ok is True
        assert decoder.inspect(png_ui).decode_ok is True
        assert decoder.inspect(jpg_corrupt).decode_ok is False

        # Composite end-to-end inside evaluate_transformation()
        comp = CompositeMediaInspector([exif_stay, probe, decoder])

        # Valid SDR JPEG -> passed
        res_ok = evaluate_transformation(
            QualityGateRequest(
                generate_uuidv7(), "a" * 64, "b" * 64, "sdr_default", "1.0",
                original_path=jpg_sdr, candidate_path=jpg_sdr,
            ),
            inspector=comp,
        )
        assert res_ok.integrity_verdict == "passed"

        # Corrupted candidate -> rejected
        res_bad = evaluate_transformation(
            QualityGateRequest(
                generate_uuidv7(), "a" * 64, "c" * 64, "sdr_default", "1.0",
                original_path=jpg_sdr, candidate_path=jpg_corrupt,
            ),
            inspector=comp,
        )
        assert res_bad.integrity_verdict == "rejected"
        assert "decode_failed_candidate" in res_bad.reason_codes

        # hdr_strict on JPEG missing real ICC/HDR evidence MUST fail closed (NOT passed!)
        res_hdr = evaluate_transformation(
            QualityGateRequest(
                generate_uuidv7(), "a" * 64, "d" * 64, "hdr_strict", "1.0",
                original_path=jpg_gps, candidate_path=jpg_sdr,
            ),
            inspector=comp,
        )
        assert res_hdr.integrity_verdict in ("rejected", "review_required")
    finally:
        exif_stay.close()
