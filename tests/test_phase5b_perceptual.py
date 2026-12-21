"""Phase 5B tests (Rev. 2 + Rev. 3) for color-domain validation, ICC checks, and encode E2E."""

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
    StreamProbeInfo,
    build_filter_graph,
)
from image_encoder.application.encode import execute_encode, plan_encode
from image_encoder.application.quality_gate import (
    evaluate as evaluate_gate,
)
from image_encoder.application.quality_gate import (
    evaluate_from_cli_request,
)
from image_encoder.core.identity import compute_file_hashes, generate_uuidv7
from image_encoder.core.models import AssetComponentRecord, AssetRecord, BlobRecord
from image_encoder.core.quality_gate.contracts import QualityGateRequest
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


def _make_png(path: Path, size: str = "160x120", lavfi: str = "testsrc2") -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"{lavfi}=size={size}:rate=1",
            "-frames:v",
            "1",
            str(path),
        ],
        check=True,
        shell=False,
    )


def _make_tagged_avif(
    src: Path,
    dest: Path,
    *,
    matrix: str = "bt709",
    colorspace_flag: str | None = None,
    color_range: str = "tv",
    pix_fmt: str = "yuv420p",
    crf: int = 28,
) -> None:
    cs_flag = colorspace_flag or ("bt470bg" if matrix == "bt601" else matrix)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-vf",
            f"scale=out_color_matrix={matrix}:out_range={color_range}:flags=accurate_rnd+full_chroma_int",
            "-c:v",
            "libaom-av1",
            "-still-picture",
            "1",
            "-crf",
            str(crf),
            "-cpu-used",
            "6",
            "-pix_fmt",
            pix_fmt,
            "-colorspace",
            cs_flag,
            "-color_range",
            color_range,
            str(dest),
        ],
        check=True,
        shell=False,
    )


def test_filter_graph_order_and_explicit_color_matrix() -> None:
    xpsnr_g = build_filter_graph(
        filter_expr="xpsnr",
        orig_in_range="pc",
        cand_in_range="tv",
        orig_in_color_matrix="bt601",
        cand_in_color_matrix="bt709",
    )
    assert xpsnr_g.endswith(";[ref][dist]xpsnr")
    assert "in_color_matrix=bt601:in_range=pc:out_range=pc:out_color_matrix=bt709" in xpsnr_g
    assert "in_color_matrix=bt709:in_range=tv:out_range=pc:out_color_matrix=bt709" in xpsnr_g
    assert "format=yuv444p" in xpsnr_g

    ssim_g = build_filter_graph(filter_expr="ssim", orig_in_range="pc", cand_in_range="pc")
    assert ssim_g.endswith(";[dist][ref]ssim")
    assert "in_color_matrix=" not in ssim_g

    psnr_g = build_filter_graph(
        filter_expr="psnr",
        orig_in_range="pc",
        cand_in_range="tv",
        cand_in_color_matrix="bt601",
    )
    assert psnr_g.endswith(";[dist][ref]psnr")
    assert "in_color_matrix=bt601:in_range=tv:out_range=pc:out_color_matrix=bt709" in psnr_g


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


def test_color_domain_fail_closed_controlled_metadata(tmp_path: Path) -> None:
    """Validate controlled matrix, primaries, transfer, range, and HDR fail-closed rules."""
    prov = FfmpegPerceptualMetricProvider()
    base = StreamProbeInfo(
        width=160,
        height=120,
        pix_fmt="yuv420p",
        color_range="tv",
        color_space="bt709",
        color_primaries="bt709",
        color_transfer="bt709",
        nb_read_frames=1,
    )

    cases: list[tuple[str, StreamProbeInfo, StreamProbeInfo, str]] = [
        (
            "unknown_matrix_one_side",
            base,
            StreamProbeInfo(
                width=160,
                height=120,
                pix_fmt="yuv420p",
                color_range="tv",
                color_space="ycgco",
                color_primaries="bt709",
                color_transfer="bt709",
                nb_read_frames=1,
            ),
            "unknown_color_space:",
        ),
        (
            "incompatible_primaries",
            base,
            StreamProbeInfo(
                width=160,
                height=120,
                pix_fmt="yuv420p",
                color_range="tv",
                color_space="bt709",
                color_primaries="smpte170m",
                color_transfer="bt709",
                nb_read_frames=1,
            ),
            "incompatible_color_primaries:",
        ),
        (
            "incompatible_transfer",
            base,
            StreamProbeInfo(
                width=160,
                height=120,
                pix_fmt="yuv420p",
                color_range="tv",
                color_space="bt709",
                color_primaries="bt709",
                color_transfer="iec61966-2-1",
                nb_read_frames=1,
            ),
            "incompatible_color_transfer:",
        ),
        (
            "missing_color_space_one_side",
            base,
            StreamProbeInfo(
                width=160,
                height=120,
                pix_fmt="yuv420p",
                color_range="tv",
                color_space=None,
                color_primaries="bt709",
                color_transfer="bt709",
                nb_read_frames=1,
            ),
            "missing_color_space_one_side:",
        ),
        (
            "missing_primaries_one_side",
            base,
            StreamProbeInfo(
                width=160,
                height=120,
                pix_fmt="yuv420p",
                color_range="tv",
                color_space="bt709",
                color_primaries=None,
                color_transfer="bt709",
                nb_read_frames=1,
            ),
            "missing_color_primaries_one_side:",
        ),
        (
            "missing_transfer_one_side",
            base,
            StreamProbeInfo(
                width=160,
                height=120,
                pix_fmt="yuv420p",
                color_range="tv",
                color_space="bt709",
                color_primaries="bt709",
                color_transfer=None,
                nb_read_frames=1,
            ),
            "missing_color_transfer_one_side:",
        ),
        (
            "missing_range_one_side",
            base,
            StreamProbeInfo(
                width=160,
                height=120,
                pix_fmt="yuv420p",
                color_range=None,
                color_space="bt709",
                color_primaries="bt709",
                color_transfer="bt709",
                nb_read_frames=1,
            ),
            "missing_color_range_one_side:",
        ),
        (
            "hdr_bt2020_matrix",
            base,
            StreamProbeInfo(
                width=160,
                height=120,
                pix_fmt="yuv420p10le",
                color_range="tv",
                color_space="bt2020nc",
                color_primaries="bt2020",
                color_transfer="smpte2084",
                nb_read_frames=1,
            ),
            "unsupported_hdr_color_space:",
        ),
    ]

    orig_dummy = tmp_path / "orig.png"
    cand_dummy = tmp_path / "cand.avif"
    orig_dummy.write_bytes(b"orig")
    cand_dummy.write_bytes(b"cand")

    for _label, orig_info, cand_info, expected_prefix in cases:
        prov_case = FfmpegPerceptualMetricProvider()
        # Inject controlled stream metadata without altering files on disk.
        def _fake_probe(
            p: Path,
            _o: StreamProbeInfo = orig_info,
            _c: StreamProbeInfo = cand_info,
        ) -> StreamProbeInfo:
            return _o if p == orig_dummy else _c

        prov_case._probe_stream = _fake_probe  # type: ignore[method-assign]
        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            pytest.skip("ffmpeg/ffprobe required")
        assert prov_case.compare(orig_dummy, cand_dummy) == {}
        assert any(r.startswith(expected_prefix) for r in prov_case.last_diagnostics.rejection_reasons)
        assert prov_case.last_diagnostics.unavailable_metrics == ["ssim", "psnr", "xpsnr"]
        assert orig_dummy.read_bytes() == b"orig"
        assert cand_dummy.read_bytes() == b"cand"

    _ = prov


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="Real ffmpeg and ffprobe required for perceptual metric tests",
)
def test_real_perceptual_matrix_bt601_vs_bt709_and_caps(tmp_path: Path) -> None:
    orig = tmp_path / "orig.png"
    cand_709 = tmp_path / "cand_bt709.avif"
    cand_601 = tmp_path / "cand_bt601.avif"
    small = tmp_path / "small.png"
    anim_gif = tmp_path / "anim.gif"

    _make_png(orig, "160x120", "testsrc2")
    _make_tagged_avif(orig, cand_709, matrix="bt709", color_range="tv")
    _make_tagged_avif(orig, cand_601, matrix="bt601", color_range="tv")
    _make_png(small, "80x60", "testsrc2")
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

    # Tagged bt709 AVIF evaluated cleanly with explicit transforms recorded
    m709 = prov.compare(orig, cand_709)
    assert "ssim_all" in m709 and 0.0 < m709["ssim_all"] <= 1.0
    assert "psnr_avg_db" in m709 and math.isfinite(m709["psnr_avg_db"])
    assert any("in_color_matrix=bt709" in t for t in prov.last_diagnostics.applied_transforms)
    assert prov.last_diagnostics.input_domain["candidate"]["resolved_in_color_matrix"] == "bt709"

    # Same image tagged bt601 passes explicit in_color_matrix=bt601 in scale filter
    m601 = prov.compare(orig, cand_601)
    assert "ssim_all" in m601 and 0.0 < m601["ssim_all"] <= 1.0
    assert any("in_color_matrix=bt601" in t for t in prov.last_diagnostics.applied_transforms)
    assert prov.last_diagnostics.input_domain["candidate"]["resolved_in_color_matrix"] == "bt601"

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

    # Original preserved byte-for-byte
    assert orig.read_bytes() == orig_bytes


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not shutil.which("exiftool"),
    reason="Real ffmpeg/ffprobe/exiftool required for ICC validation tests",
)
def test_icc_profile_equal_mismatch_and_one_side_absent(tmp_path: Path) -> None:
    orig = tmp_path / "orig.png"
    cand_same = tmp_path / "cand_same.avif"
    cand_diff = tmp_path / "cand_diff.avif"
    cand_no_icc = tmp_path / "cand_no_icc.avif"
    icc_a = tmp_path / "a.icc"
    icc_b = tmp_path / "b.icc"

    _make_png(orig, "128x96", "rgbtestsrc")
    _make_tagged_avif(orig, cand_same, matrix="bt709")
    _make_tagged_avif(orig, cand_diff, matrix="bt709")
    _make_tagged_avif(orig, cand_no_icc, matrix="bt709")

    # Minimal stub ICC byte payloads for ExifTool SHA-256 comparison tests.
    payload_a = b"\x00\x00\x00\x20" + b"ADBE" + b"A" * 24
    payload_b = b"\x00\x00\x00\x20" + b"ADBE" + b"B" * 24
    icc_a.write_bytes(payload_a)
    icc_b.write_bytes(payload_b)

    orig_bytes = orig.read_bytes()
    prov = FfmpegPerceptualMetricProvider()

    # Simulated ICC probe outcomes (mocks _probe_icc_sha256; does NOT exercise binary extraction).
    # Real ExifTool binary extraction is tested in test_real_exiftool_icc_extraction_roundtrip.
    def _mock_icc(
        mapping: dict[Path, tuple[str | None, bool]],
    ) -> None:
        prov._probe_icc_sha256 = lambda _exe, p: mapping[p]  # type: ignore[method-assign]

    sha_a = "a" * 64
    sha_b = "b" * 64

    # 1. Both ICC equal -> accepted
    _mock_icc({orig: (sha_a, True), cand_same: (sha_a, True)})
    m_eq = prov.compare(orig, cand_same)
    assert "ssim_all" in m_eq
    assert prov.last_diagnostics.icc_comparison["status"] == "equal"

    # 2. ICC different -> fail-closed
    _mock_icc({orig: (sha_a, True), cand_diff: (sha_b, True)})
    assert prov.compare(orig, cand_diff) == {}
    assert prov.last_diagnostics.icc_comparison["status"] == "mismatch"
    assert "icc_profile_mismatch" in prov.last_diagnostics.rejection_reasons

    # 3. ICC present only on original -> fail-closed
    _mock_icc({orig: (sha_a, True), cand_no_icc: (None, True)})
    assert prov.compare(orig, cand_no_icc) == {}
    assert prov.last_diagnostics.icc_comparison["status"] == "present_only_original"
    assert "icc_present_only_original" in prov.last_diagnostics.rejection_reasons

    # 4. ICC present only on candidate -> fail-closed
    _mock_icc({orig: (None, True), cand_same: (sha_a, True)})
    assert prov.compare(orig, cand_same) == {}
    assert prov.last_diagnostics.icc_comparison["status"] == "present_only_candidate"
    assert "icc_present_only_candidate" in prov.last_diagnostics.rejection_reasons

    # Original preserved byte-for-byte in every scenario
    assert orig.read_bytes() == orig_bytes


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"),
    reason="Real ffmpeg and ffprobe required for missing-ExifTool fail-closed test",
)
def test_missing_exiftool_rejects_perceptual_fail_closed_and_persists_warnings(tmp_path: Path) -> None:
    """Missing ExifTool must reject perceptual comparison fail-closed without failing Hard Gates."""
    orig = tmp_path / "orig.png"
    cand = tmp_path / "cand.avif"
    _make_png(orig, "128x96", "rgbtestsrc")
    _make_tagged_avif(orig, cand, matrix="bt709")
    orig_bytes = orig.read_bytes()

    prov = FfmpegPerceptualMetricProvider()
    prov._resolve_exiftool = lambda: None  # type: ignore[method-assign]
    assert prov.compare(orig, cand) == {}
    diag = prov.last_diagnostics
    assert diag.icc_comparison["status"] == "unavailable_exiftool"
    assert "icc_check_unavailable_exiftool" in diag.rejection_reasons
    assert "icc_check_unavailable_exiftool" in diag.warnings
    assert diag.unavailable_metrics == ["ssim", "psnr", "xpsnr"]
    assert orig.read_bytes() == orig_bytes

    # Verify warnings are persisted in GateEvaluationRecord.warnings while Hard Gates remain unaffected.
    if shutil.which("exiftool"):
        cat = tmp_path / "cat.db"
        jdir = tmp_path / "journal"
        aid, oh, ch = _seed_pair(cat, orig, cand)
        insp = CompositeMediaInspector([ExifToolInspector(), FFprobeInspector(), FFmpegDecodeInspector()])
        res = evaluate_gate(
            catalog_path=cat,
            journal_dir=jdir,
            request=QualityGateRequest(
                asset_id=aid,
                original_blob_sha256=oh,
                candidate_blob_sha256=ch,
                profile_id="sdr_default",
                profile_version="1.0",
                original_bytes=orig.stat().st_size,
                candidate_bytes=cand.stat().st_size,
                original_path=orig,
                candidate_path=cand,
            ),
            inspector=insp,
            perceptual_provider=prov,
        )
        assert res.ok is True
        # Hard Gates remain independent of perceptual/ExifTool unavailability.
        assert res.summary["integrity_verdict"] != "rejected" or all(
            "perceptual" not in str(g.get("reason_code") or "")
            and "unavailable_exiftool" not in str(g.get("reason_code") or "")
            for g in res.data.get("hard_gates", [])
        )
        assert "perceptual_icc:unavailable_exiftool" in res.warnings
        assert "perceptual_rejected:icc_check_unavailable_exiftool" in res.warnings
        assert "perceptual_unavailable:ssim,psnr,xpsnr" in res.warnings
        with CatalogDatabase(cat) as db:
            evals = LedgerRepository(db).list_gate_evaluations()
            assert len(evals) == 1
            ev_warnings = evals[0]["warnings"]
            assert "perceptual_icc:unavailable_exiftool" in ev_warnings
            assert "perceptual_rejected:icc_check_unavailable_exiftool" in ev_warnings
            assert "perceptual_unavailable:ssim,psnr,xpsnr" in ev_warnings
            assert evals[0]["soft_metrics"]["perceptual"] == {}


_ICC_A98 = Path("/usr/share/color/icc/ghostscript/a98.icc")
_ICC_ESRGB = Path("/usr/share/color/icc/ghostscript/esrgb.icc")


@pytest.mark.skipif(
    not shutil.which("ffmpeg")
    or not shutil.which("ffprobe")
    or not shutil.which("exiftool")
    or not _ICC_A98.is_file()
    or not _ICC_ESRGB.is_file(),
    reason="Real ffmpeg/ffprobe/exiftool and system ICC profiles required",
)
def test_real_exiftool_icc_extraction_roundtrip(tmp_path: Path) -> None:
    """Validate real binary ICC extraction via exiftool -ICC_Profile -b without mocks."""
    import hashlib

    orig_a = tmp_path / "orig_a98.png"
    same_a = tmp_path / "same_a98.png"
    diff_b = tmp_path / "diff_esrgb.png"
    no_icc = tmp_path / "no_icc.png"
    for p in (orig_a, same_a, diff_b, no_icc):
        _make_png(p, "96x64", "rgbtestsrc")

    for target, icc in ((orig_a, _ICC_A98), (same_a, _ICC_A98), (diff_b, _ICC_ESRGB)):
        subprocess.run(
            ["exiftool", "-q", "-overwrite_original", f"-ICC_Profile<={icc}", str(target)],
            check=True,
            shell=False,
        )

    sha_a = hashlib.sha256(_ICC_A98.read_bytes()).hexdigest()
    sha_b = hashlib.sha256(_ICC_ESRGB.read_bytes()).hexdigest()
    orig_a_bytes = orig_a.read_bytes()

    prov = FfmpegPerceptualMetricProvider()

    # Equal embedded ICC -> succeeds with real SHA-256 hashes
    m_eq = prov.compare(orig_a, same_a)
    assert "ssim_all" in m_eq
    assert prov.last_diagnostics.icc_comparison == {
        "status": "equal",
        "original_sha256": sha_a,
        "candidate_sha256": sha_a,
    }

    # Different embedded ICC -> rejected fail-closed
    assert prov.compare(orig_a, diff_b) == {}
    assert prov.last_diagnostics.icc_comparison == {
        "status": "mismatch",
        "original_sha256": sha_a,
        "candidate_sha256": sha_b,
    }
    assert "icc_profile_mismatch" in prov.last_diagnostics.rejection_reasons

    # Present only on original -> rejected fail-closed
    assert prov.compare(orig_a, no_icc) == {}
    assert prov.last_diagnostics.icc_comparison == {
        "status": "present_only_original",
        "original_sha256": sha_a,
        "candidate_sha256": None,
    }
    assert "icc_present_only_original" in prov.last_diagnostics.rejection_reasons

    assert orig_a.read_bytes() == orig_a_bytes


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe") or not shutil.which("exiftool"),
    reason="Real ffmpeg/ffprobe/exiftool required for full encode run/resume perceptual E2E",
)
def test_real_encode_run_and_resume_persists_perceptual_diagnostics(tmp_path: Path) -> None:
    """When encoder emits untagged YUV, perceptual provider rejects fail-closed without failing Hard Gates."""
    src = tmp_path / "in"
    work = tmp_path / "work"
    dst = tmp_path / "out"
    jdir = tmp_path / "journal"
    cat = tmp_path / "cat.db"
    pf = tmp_path / "encode-plan.json"
    src.mkdir()
    orig = src / "ui_test.png"
    _make_png(orig, "256x192", "rgbtestsrc")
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
    # Hard Gates remain valid/ok even when perceptual comparison rejects fail-closed.
    assert r_res.ok is True
    assert r_res.summary["assurance_scope"] == "structural_only"
    assert orig.read_bytes() == orig_bytes

    with CatalogDatabase(cat) as db:
        evals = LedgerRepository(db).list_gate_evaluations()
        assert len(evals) == 1
        ev = evals[0]
        assert any(a["role"] == "perceptual" for a in ev["adapters_used"])
        warnings = ev["warnings"]
        assert any(w.startswith("perceptual_domain:yuv444p") for w in warnings)
        assert any(w.startswith("perceptual_ffmpeg_sha256:") for w in warnings)
        assert any(w.startswith("perceptual_ffprobe_sha256:") for w in warnings)
        # Either valid metrics were produced (tagged encoder) or fail-closed rejection was persisted.
        if ev["soft_metrics"]["perceptual"]:
            assert "ssim_all" in ev["soft_metrics"]["perceptual"]
        else:
            assert any(w.startswith("perceptual_unavailable:") for w in warnings)
            assert any(w.startswith("perceptual_rejected:") for w in warnings)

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
