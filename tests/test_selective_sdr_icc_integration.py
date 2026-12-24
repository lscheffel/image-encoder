"""End-to-end tests for selective SDR ICC routing in application/encode.py (BILAT-069)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from image_encoder.adapters.avifenc_encoder import AvifencEncoderAdapter, compute_icc_sha256
from image_encoder.adapters.ffmpeg_encoder import SourceColorInfo
from image_encoder.application.doctor import run_doctor
from image_encoder.application.encode import execute_encode, plan_encode
from image_encoder.core.encoder.contracts import MetadataPolicy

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


def _make_source_crop(corpus_src: Path, dest: Path, *, copy_icc: bool = True) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(corpus_src), "-vf", "crop=64:64:0:0", str(dest)],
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
                str(corpus_src),
                "-ICC_Profile:All",
                str(dest),
            ],
            check=True,
            shell=False,
        )
    return dest


def _run_batch(
    tmp_path: Path,
    src_dir: Path,
    *,
    avifenc_adapter: AvifencEncoderAdapter | None = None,
    metadata_policy: MetadataPolicy | None = None,
):
    dst_dir = tmp_path / "dest"
    work_dir = tmp_path / "work"
    plan_path = tmp_path / "plan.json"
    cat_path = tmp_path / "catalog.sqlite"
    jdir = tmp_path / "journal"
    plan_res = plan_encode(
        source_root=src_dir,
        dest_root=dst_dir,
        plan_path=plan_path,
        profile_id="sdr_default",
        uncalibrated_perceptual_opt_in=True,
        metadata_policy=metadata_policy or MetadataPolicy(),
    )
    assert plan_res.ok, plan_res.error
    exec_res = execute_encode(
        plan_path=plan_path,
        source_root=src_dir,
        work_root=work_dir,
        dest_root=dst_dir,
        catalog_path=cat_path,
        journal_dir=jdir,
        avifenc_adapter=avifenc_adapter,
        timeout_seconds=60.0,
    )
    return exec_res, dst_dir, work_dir


@pytest.mark.parametrize(
    "label,corpus_src",
    [
        ("srgb", SRGB_SRC),
        ("display_p3_sdr", DISPLAY_P3_SRC),
        ("adobe_rgb", ADOBE_RGB_SRC),
    ],
)
def test_e2e_icc_sdr_routes_to_avifenc_and_records_provenance(
    tmp_path: Path, label: str, corpus_src: Path
) -> None:
    _require_tools("avifenc", "ffmpeg", "ffprobe", "exiftool")
    if not corpus_src.is_file():
        pytest.skip(f"Corpus fixture missing: {corpus_src}")

    src_dir = tmp_path / "src"
    src_file = _make_source_crop(corpus_src, src_dir / f"{label}.jpg", copy_icc=True)
    src_sha, ok = compute_icc_sha256(src_file)
    assert ok and src_sha is not None

    exec_res, dst_dir, _ = _run_batch(tmp_path, src_dir)
    assert exec_res.ok
    items = exec_res.data["items"]
    assert len(items) == 1
    item = items[0]
    assert item["encoder_id"] == "avifenc"
    assert item["quality_parameter_name"] == "qcolor_provisional"
    assert item["source_icc_sha256"] == src_sha
    assert item["output_icc_sha256"] == src_sha
    assert "source_color_matrix" in item
    assert "source_color_range" in item
    if item["outcome"] == "optimized":
        out_avif = dst_dir / f"{label}.avif"
        assert out_avif.is_file()
        out_sha, out_ok = compute_icc_sha256(out_avif)
        assert out_ok and out_sha == src_sha


def test_e2e_no_icc_source_stays_on_ffmpeg(tmp_path: Path) -> None:
    _require_tools("ffmpeg", "ffprobe", "exiftool")
    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    src = src_dir / "no_icc.png"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=64x64:rate=1",
            "-frames:v",
            "1",
            str(src),
        ],
        check=True,
        shell=False,
    )
    exec_res, _, _ = _run_batch(tmp_path, src_dir)
    assert exec_res.ok
    items = exec_res.data["items"]
    assert len(items) == 1
    assert items[0]["encoder_id"] == "ffmpeg"
    assert items[0]["quality_parameter_name"] == "crf"
    assert items[0]["source_icc_sha256"] is None


def test_e2e_missing_avifenc_fails_closed_for_icc_source(tmp_path: Path) -> None:
    _require_tools("ffmpeg", "ffprobe", "exiftool")
    if not DISPLAY_P3_SRC.is_file():
        pytest.skip("Display P3 fixture missing.")

    src_dir = tmp_path / "src"
    _make_source_crop(DISPLAY_P3_SRC, src_dir / "p3.jpg", copy_icc=True)
    missing_av = AvifencEncoderAdapter(executable=str(tmp_path / "no-such-avifenc"))

    exec_res, dst_dir, _ = _run_batch(tmp_path, src_dir, avifenc_adapter=missing_av)
    assert exec_res.summary["failed"] == 1
    assert exec_res.data["items"][0]["error"] == "avifenc_unavailable_for_icc_preservation"
    assert not (dst_dir / "p3.avif").exists()


def test_e2e_hdr_source_never_routed_to_avifenc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _require_tools("ffmpeg", "ffprobe", "exiftool")
    if not DISPLAY_P3_SRC.is_file():
        pytest.skip("Display P3 fixture missing.")

    src_dir = tmp_path / "src"
    _make_source_crop(DISPLAY_P3_SRC, src_dir / "fake_hdr.jpg", copy_icc=True)

    monkeypatch.setattr(
        "image_encoder.application.encode._probe_source_color_for_routing",
        lambda _p: SourceColorInfo(
            pix_fmt="yuv420p10le",
            color_space="bt2020nc",
            color_primaries="bt2020",
            color_transfer="smpte2084",
            color_range="pc",
        ),
    )
    exec_res, dst_dir, _ = _run_batch(tmp_path, src_dir)
    assert exec_res.summary["failed"] == 1
    assert exec_res.data["items"][0]["error"] == "hdr_source_not_supported_for_avifenc_route"
    assert not (dst_dir / "fake_hdr.avif").exists()


def test_e2e_doctor_reports_integrated_after_wiring() -> None:
    _require_tools("avifenc", "exiftool")
    doc = run_doctor()
    assert doc.data is not None
    feat = doc.data["feature_availability"]["avif_icc_preservation"]
    assert feat["adapter_available"] is True
    assert feat["workflow_integrated"] is True
    assert feat["available"] is True
