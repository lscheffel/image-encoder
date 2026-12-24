"""End-to-end tests for selective SDR ICC routing in application/encode.py (BILAT-069)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from image_encoder.adapters.avifenc_encoder import (
    AvifencEncoderAdapter,
    compute_icc_sha256,
    validate_icc_profile_bytes,
)
from image_encoder.adapters.ffmpeg_encoder import SourceColorInfo
from image_encoder.application.doctor import run_doctor
from image_encoder.application.encode import _classify_source_color_for_routing, execute_encode, plan_encode
from image_encoder.core.encoder.contracts import MetadataPolicy
from image_encoder.core.encoder.journal import EncodeJournal
from image_encoder.core.identity import compute_full_sha256, generate_uuidv7
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository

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
    assert "not_runtime_encode_probed" in feat["verification"]


# --- C1: ICC structural validation tests ---


def test_c1_icc_validation_rejects_malformed_and_truncated() -> None:
    ok_short, r_short = validate_icc_profile_bytes(b"short")
    assert not ok_short and "icc_header_or_tag_count_too_short" in r_short

    # 128..131-byte headers missing mandatory 4-byte tag count must be rejected.
    for length in (128, 129, 130, 131):
        hdr = bytearray(length)
        hdr[0:4] = length.to_bytes(4, "big")
        hdr[16:20] = b"RGB "
        hdr[36:40] = b"acsp"
        ok_len, r_len = validate_icc_profile_bytes(bytes(hdr))
        assert not ok_len and "icc_header_or_tag_count_too_short" in r_len

    # 132-byte minimum container with zero tags must be rejected.
    zero_tags = bytearray(132)
    zero_tags[0:4] = (132).to_bytes(4, "big")
    zero_tags[16:20] = b"RGB "
    zero_tags[36:40] = b"acsp"
    zero_tags[128:132] = (0).to_bytes(4, "big")
    ok_zero, r_zero = validate_icc_profile_bytes(bytes(zero_tags))
    assert not ok_zero and "icc_empty_tag_table" in r_zero

    # Bad magic signature.
    fake = bytearray(132)
    fake[0:4] = (132).to_bytes(4, "big")
    fake[16:20] = b"RGB "
    fake[36:40] = b"XXXX"
    ok_magic, r_magic = validate_icc_profile_bytes(bytes(fake))
    assert not ok_magic and "icc_missing_acsp_signature" in r_magic

    # Declared size > actual (truncated).
    fake[36:40] = b"acsp"
    fake[0:4] = (200).to_bytes(4, "big")
    ok_trunc, r_trunc = validate_icc_profile_bytes(bytes(fake))
    assert not ok_trunc and "icc_size_mismatch" in r_trunc

    # Tag offset overlapping header/tag table (table_end = 132 + 12 = 144).
    overlap = bytearray(148)
    overlap[0:4] = (148).to_bytes(4, "big")
    overlap[16:20] = b"RGB "
    overlap[36:40] = b"acsp"
    overlap[128:132] = (1).to_bytes(4, "big")
    overlap[132:136] = b"desc"
    overlap[136:140] = (100).to_bytes(4, "big")  # overlaps header
    overlap[140:144] = (8).to_bytes(4, "big")
    ok_ov, r_ov = validate_icc_profile_bytes(bytes(overlap))
    assert not ok_ov and "icc_tag_overlaps_header_or_table" in r_ov

    # Valid minimal profile with 1 tag pointing at valid non-overlapping data offset.
    valid = bytearray(152)
    valid[0:4] = (152).to_bytes(4, "big")
    valid[16:20] = b"RGB "
    valid[36:40] = b"acsp"
    valid[128:132] = (1).to_bytes(4, "big")
    valid[132:136] = b"desc"
    valid[136:140] = (144).to_bytes(4, "big")
    valid[140:144] = (8).to_bytes(4, "big")
    ok_val, r_val = validate_icc_profile_bytes(bytes(valid))
    assert ok_val and r_val == "ok"


def test_c1_e2e_malformed_icc_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _require_tools("ffmpeg", "ffprobe", "exiftool")
    if not DISPLAY_P3_SRC.is_file():
        pytest.skip("Display P3 fixture missing.")

    src_dir = tmp_path / "src"
    _make_source_crop(DISPLAY_P3_SRC, src_dir / "bad_icc.jpg", copy_icc=True)
    monkeypatch.setattr(
        "image_encoder.application.encode.extract_icc_bytes",
        lambda _p, **_kw: (b"not-a-valid-icc-profile", True),
    )
    exec_res, dst_dir, _ = _run_batch(tmp_path, src_dir)
    assert exec_res.summary["failed"] == 1
    assert exec_res.data["items"][0]["error"].startswith("invalid_source_icc:")
    assert not (dst_dir / "bad_icc.avif").exists()


# --- C2: Strict 3-state color classification tests ---


def test_c2_classify_source_color_matrix() -> None:
    assert _classify_source_color_for_routing(None) == "unknown"
    assert _classify_source_color_for_routing(SourceColorInfo()) == "unknown"
    assert (
        _classify_source_color_for_routing(
            SourceColorInfo(pix_fmt="yuvj420p", color_space=None, color_primaries=None, color_transfer=None)
        )
        == "unknown"
    )
    assert (
        _classify_source_color_for_routing(
            SourceColorInfo(pix_fmt="yuvj420p", color_space="bt470bg", color_range="pc")
        )
        == "sdr"
    )
    assert (
        _classify_source_color_for_routing(
            SourceColorInfo(pix_fmt="yuv420p10le", color_space="bt2020nc", color_transfer="smpte2084")
        )
        == "hdr"
    )
    assert (
        _classify_source_color_for_routing(
            SourceColorInfo(pix_fmt="yuvj420p", color_space="bt709", color_transfer="mystery_trc")
        )
        == "unknown"
    )


def test_c2_e2e_probe_failure_fails_closed_for_icc_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _require_tools("ffmpeg", "ffprobe", "exiftool")
    if not DISPLAY_P3_SRC.is_file():
        pytest.skip("Display P3 fixture missing.")

    src_dir = tmp_path / "src"
    _make_source_crop(DISPLAY_P3_SRC, src_dir / "unknown_color.jpg", copy_icc=True)
    monkeypatch.setattr(
        "image_encoder.application.encode._probe_source_color_for_routing",
        lambda _p: None,
    )
    exec_res, dst_dir, _ = _run_batch(tmp_path, src_dir)
    assert exec_res.summary["failed"] == 1
    assert exec_res.data["items"][0]["error"] == "unknown_color_interpretation_for_avifenc_route"
    assert not (dst_dir / "unknown_color.avif").exists()


# --- C3: Crash-recovery provenance tests ---


@pytest.mark.parametrize("with_provenance", [True, False])
def test_c3_crash_recovery_preserves_provenance_and_compat(
    tmp_path: Path, with_provenance: bool
) -> None:
    _require_tools("ffmpeg", "ffprobe", "exiftool")
    src_dir = tmp_path / "src"
    src_dir.mkdir(parents=True, exist_ok=True)
    src = src_dir / "img.png"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:s=32x32:r=1",
            "-frames:v",
            "1",
            str(src),
        ],
        check=True,
        shell=False,
    )
    dst_dir = tmp_path / "dest"
    dst_dir.mkdir(parents=True, exist_ok=True)
    work_dir = tmp_path / "work"
    plan_path = tmp_path / "plan.json"
    cat_path = tmp_path / "catalog.sqlite"
    jdir = tmp_path / "journal"

    plan_res = plan_encode(
        source_root=src_dir,
        dest_root=dst_dir,
        plan_path=plan_path,
        profile_id="sdr_default",
    )
    assert plan_res.ok
    plan_id = plan_res.data["plan_id"]
    item = plan_res.data["items"][0]
    promoted = dst_dir / item["target_rel_path"]
    promoted.write_bytes(b"simulated-promoted-avif-bytes")
    promoted_sha = compute_full_sha256(promoted)

    intent_payload: dict[str, object] = {
        "plan_id": plan_id,
        "item_key": item["item_key"],
        "outcome": "optimized",
        "expected_final_sha256": promoted_sha,
        "candidate_source_path": str(promoted),
        "final_dest_path": str(promoted),
        "dest_temp_path": None,
        "source_volume_id": "v1",
        "dest_volume_id": "v1",
        "promotion_mode": "same_volume",
    }
    if with_provenance:
        intent_payload["provenance"] = {
            "encoder_id": "avifenc",
            "encoder_version": "1.2.1",
            "source_icc_sha256": "aaa",
            "output_icc_sha256": "aaa",
            "effective_quality_parameter": 60,
            "quality_parameter_name": "qcolor_provisional",
        }

    journal = EncodeJournal(jdir, plan_id)
    journal.append(
        event_id=generate_uuidv7(),
        item_key=item["item_key"],
        event_type="promotion_intent",
        state="promoting",
        outcome="optimized",
        created_at="2026-12-23T00:00:00+00:00",
        payload=intent_payload,
    )

    res = execute_encode(
        plan_path=plan_path,
        source_root=src_dir,
        work_root=work_dir,
        dest_root=dst_dir,
        catalog_path=cat_path,
        journal_dir=jdir,
        is_resume=True,
    )
    assert res.ok
    assert res.summary["optimized"] == 1

    with CatalogDatabase(cat_path) as db:
        derivs = LedgerRepository(db).list_derivations_for_asset(item["asset_id"])
        assert len(derivs) == 1
        if with_provenance:
            assert derivs[0].tool == "avifenc"
            assert derivs[0].tool_version == "1.2.1"
            assert '"output_icc_sha256": "aaa"' in derivs[0].recipe_json
            assert '"quality_parameter_name": "qcolor_provisional"' in derivs[0].recipe_json
        else:
            assert derivs[0].tool == "ffmpeg"
