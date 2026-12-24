"""Regression tests for AVIF ICC preservation via optional libavif/avifenc (ADR-010)."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path

import pytest

from image_encoder.adapters.avifenc_encoder import (
    AvifencEncoderAdapter,
    compute_icc_sha256,
    extract_icc_bytes,
)
from image_encoder.adapters.exiftool_applier import ExifToolMetadataApplier
from image_encoder.adapters.ffmpeg_perceptual import FfmpegPerceptualMetricProvider
from image_encoder.application.doctor import run_doctor
from image_encoder.core.encoder.contracts import BUILTIN_ENCODE_PROFILES, MetadataPolicy

CORPUS_ROOT = Path.home() / "corpora" / "image-encoder-corpus"
DISPLAY_P3_SRC = (
    CORPUS_ROOT
    / "calibration/sdr/wikimedia-cc0/sdr_01_20241207_123129_Little_Free_Library_96_Atlas_Ave.jpg"
)
SRGB_SRC = CORPUS_ROOT / "calibration/sdr/wikimedia-cc0/sdr_16_20230128-robin.jpg"
ADOBE_RGB_SRC = (
    CORPUS_ROOT / "calibration/sdr/wikimedia-cc-by-2.0/sdr_04_1984_Land_Rover_Defender.jpg"
)


def _require_tools(*names: str) -> None:
    missing = [n for n in names if shutil.which(n) is None]
    if missing:
        pytest.skip(f"Required external tools missing: {missing}")


def _make_cropped_jpeg_with_metadata(
    src_icc_jpeg: Path,
    dest: Path,
    *,
    copy_icc: bool = True,
    with_exif_gps_xmp: bool = False,
) -> Path:
    """Create a tiny 64x64 JPEG preserving ICC (and optional EXIF/GPS/XMP) for fast tests."""
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(src_icc_jpeg), "-vf", "crop=64:64:0:0", str(dest)],
        check=True,
        shell=False,
    )
    if copy_icc:
        subprocess.run(
            [
                "exiftool",
                "-q",
                "-overwrite_original",
                "-tagsFromFile",
                str(src_icc_jpeg),
                "-ICC_Profile:All",
                str(dest),
            ],
            check=True,
            shell=False,
        )
    if with_exif_gps_xmp:
        subprocess.run(
            [
                "exiftool",
                "-q",
                "-overwrite_original",
                "-DateTimeOriginal=2025:01:02 03:04:05",
                "-GPSLatitude=37.7749",
                "-GPSLatitudeRef=N",
                "-GPSLongitude=122.4194",
                "-GPSLongitudeRef=W",
                "-XMP-dc:Title=ICC Regression Test",
                str(dest),
            ],
            check=True,
            shell=False,
        )
    return dest


def test_avifenc_detect_and_doctor_surface() -> None:
    _require_tools("avifenc", "exiftool")
    adapter = AvifencEncoderAdapter()
    ident = adapter.detect()
    assert ident is not None
    assert ident.tool_id == "avifenc"
    assert ident.capabilities.get("preserves_icc") is True
    assert ident.executable_sha256 is not None

    doc = run_doctor()
    assert doc.data is not None
    assert "avif_icc_preservation" in doc.data["feature_availability"]
    feat = doc.data["feature_availability"]["avif_icc_preservation"]
    assert feat["adapter_available"] is True
    assert feat["workflow_integrated"] is False
    assert feat["available"] is False


def test_avifenc_missing_binary_fails_closed(tmp_path: Path) -> None:
    src = tmp_path / "dummy.jpg"
    src.write_bytes(b"not-used")
    out = tmp_path / "out.avif"
    adapter = AvifencEncoderAdapter(executable=str(tmp_path / "nonexistent-avifenc"))
    res = adapter.encode_with_icc(
        source_path=src,
        dest_partial_path=out,
        profile=BUILTIN_ENCODE_PROFILES["sdr_default"],
        policy=MetadataPolicy(preserve_icc=True),
        timeout_seconds=10.0,
    )
    assert res.exit_code == 127
    assert not out.exists()


@pytest.mark.parametrize(
    "label,corpus_src",
    [
        ("srgb", SRGB_SRC),
        ("display_p3_sdr", DISPLAY_P3_SRC),
        ("adobe_rgb", ADOBE_RGB_SRC),
    ],
)
def test_avif_icc_roundtrip_exact_sha256(tmp_path: Path, label: str, corpus_src: Path) -> None:
    _require_tools("avifenc", "ffmpeg", "ffprobe", "exiftool")
    if not corpus_src.is_file():
        pytest.skip(f"Corpus fixture not present: {corpus_src}")

    src = _make_cropped_jpeg_with_metadata(corpus_src, tmp_path / f"{label}.jpg", copy_icc=True)
    src_sha, src_ok = compute_icc_sha256(src)
    assert src_ok and src_sha is not None

    out = tmp_path / f"{label}.avif"
    adapter = AvifencEncoderAdapter()
    res = adapter.encode_with_icc(
        source_path=src,
        dest_partial_path=out,
        profile=BUILTIN_ENCODE_PROFILES["sdr_default"],
        policy=MetadataPolicy(preserve_icc=True),
        timeout_seconds=30.0,
    )
    assert res.exit_code == 0, res.stderr
    assert out.is_file() and res.output_bytes > 0

    out_sha, out_ok = compute_icc_sha256(out)
    assert out_ok and out_sha == src_sha


def test_avif_no_icc_source_succeeds(tmp_path: Path) -> None:
    _require_tools("avifenc", "ffmpeg", "exiftool")
    src = tmp_path / "no_icc.png"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=64x64:r=1",
            "-frames:v",
            "1",
            str(src),
        ],
        check=True,
        shell=False,
    )
    src_bytes, ok = extract_icc_bytes(src)
    assert ok and src_bytes is None

    out = tmp_path / "no_icc.avif"
    res = AvifencEncoderAdapter().encode_with_icc(
        source_path=src,
        dest_partial_path=out,
        profile=BUILTIN_ENCODE_PROFILES["sdr_default"],
        policy=MetadataPolicy(preserve_icc=True),
        timeout_seconds=30.0,
    )
    assert res.exit_code == 0, res.stderr
    out_bytes, out_ok = extract_icc_bytes(out)
    assert out_ok and out_bytes is None


def test_corrupted_or_missing_output_icc_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _require_tools("avifenc", "ffmpeg", "exiftool")
    if not DISPLAY_P3_SRC.is_file():
        pytest.skip("Display P3 corpus fixture not present.")

    src = _make_cropped_jpeg_with_metadata(DISPLAY_P3_SRC, tmp_path / "src.jpg", copy_icc=True)
    out = tmp_path / "out.avif"

    # Simulate mismatched/corrupted ICC on post-write verification
    real_compute = compute_icc_sha256
    calls = {"n": 0}

    def fake_compute(path: Path, **kwargs: object) -> tuple[str | None, bool]:
        calls["n"] += 1
        if calls["n"] >= 1 and path == out:
            return hashlib.sha256(b"corrupted-icc").hexdigest(), True
        return real_compute(path, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("image_encoder.adapters.avifenc_encoder.compute_icc_sha256", fake_compute)
    res = AvifencEncoderAdapter().encode_with_icc(
        source_path=src,
        dest_partial_path=out,
        profile=BUILTIN_ENCODE_PROFILES["sdr_default"],
        policy=MetadataPolicy(preserve_icc=True),
        timeout_seconds=30.0,
    )
    assert res.exit_code != 0
    assert "ICC verification failed" in res.stderr
    assert not out.exists()


def test_perceptual_compare_succeeds_after_avif_icc_preservation(tmp_path: Path) -> None:
    _require_tools("avifenc", "ffmpeg", "ffprobe", "exiftool")
    if not DISPLAY_P3_SRC.is_file():
        pytest.skip("Display P3 corpus fixture not present.")

    src = _make_cropped_jpeg_with_metadata(DISPLAY_P3_SRC, tmp_path / "src.jpg", copy_icc=True)
    out = tmp_path / "out.avif"
    res = AvifencEncoderAdapter().encode_with_icc(
        source_path=src,
        dest_partial_path=out,
        profile=BUILTIN_ENCODE_PROFILES["sdr_default"],
        policy=MetadataPolicy(preserve_icc=True),
        timeout_seconds=30.0,
    )
    assert res.exit_code == 0, res.stderr

    prov = FfmpegPerceptualMetricProvider()
    metrics = prov.compare(src, out)
    assert "icc_present_only_original" not in prov.last_diagnostics.rejection_reasons
    assert prov.last_diagnostics.icc_comparison.get("status") == "equal"
    assert metrics.get("ssim_all") is not None


def test_exiftool_applier_fails_closed_on_silent_avif_icc_drop(tmp_path: Path) -> None:
    _require_tools("ffmpeg", "exiftool")
    if not DISPLAY_P3_SRC.is_file():
        pytest.skip("Display P3 corpus fixture not present.")

    src = _make_cropped_jpeg_with_metadata(DISPLAY_P3_SRC, tmp_path / "src.jpg", copy_icc=True)
    avif = tmp_path / "bare.avif"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-c:v",
            "libaom-av1",
            "-still-picture",
            "1",
            "-crf",
            "30",
            "-cpu-used",
            "8",
            "-pix_fmt",
            "yuv420p",
            str(avif),
        ],
        check=True,
        shell=False,
    )

    applier = ExifToolMetadataApplier()
    ident = applier.detect()
    assert ident is not None
    assert ident.capabilities.get("preserves_icc_avif") is False

    with pytest.raises(RuntimeError, match="ExifTool did not preserve ICC profile in AVIF output"):
        applier.apply_metadata(
            source_path=src,
            target_partial_path=avif,
            policy=MetadataPolicy(preserve_icc=True),
            timeout_seconds=30.0,
        )


def test_unrelated_exif_gps_xmp_preserved_with_icc(tmp_path: Path) -> None:
    _require_tools("avifenc", "ffmpeg", "exiftool")
    if not DISPLAY_P3_SRC.is_file():
        pytest.skip("Display P3 corpus fixture not present.")

    src = _make_cropped_jpeg_with_metadata(
        DISPLAY_P3_SRC,
        tmp_path / "src_meta.jpg",
        copy_icc=True,
        with_exif_gps_xmp=True,
    )
    out = tmp_path / "out_meta.avif"
    res = AvifencEncoderAdapter().encode_with_icc(
        source_path=src,
        dest_partial_path=out,
        profile=BUILTIN_ENCODE_PROFILES["sdr_default"],
        policy=MetadataPolicy(copy_exif=True, copy_gps=True, copy_xmp=True, preserve_icc=True),
        timeout_seconds=30.0,
    )
    assert res.exit_code == 0, res.stderr

    # Verify ICC exact match + EXIF/GPS/XMP present in output AVIF
    src_sha, _ = compute_icc_sha256(src)
    out_sha, out_ok = compute_icc_sha256(out)
    assert out_ok and out_sha == src_sha

    meta = subprocess.check_output(
        [
            "exiftool",
            "-j",
            "-G1",
            "-DateTimeOriginal",
            "-GPSLatitude",
            "-XMP-dc:Title",
            str(out),
        ],
        text=True,
        shell=False,
    )
    assert "2025:01:02 03:04:05" in meta
    assert "ICC Regression Test" in meta
