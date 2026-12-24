"""Tests for the hardened corpus-aware SDR calibration harness (scripts/eval_corpus_sdr.py)."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "eval_corpus_sdr.py"
_SPEC = importlib.util.spec_from_file_location("eval_corpus_sdr", _SCRIPT_PATH)
assert _SPEC is not None and _SPEC.loader is not None
harness = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(harness)


def _require_tools(*names: str) -> None:
    missing = [n for n in names if shutil.which(n) is None]
    if missing:
        pytest.skip(f"Required tools missing: {missing}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="\n", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _make_mini_corpus(
    tmp_path: Path,
    *,
    origin_class: str = "SYNTHETIC_CONFORMANCE",
    test_eligibility: str = "AUTOMATED_TEST_ELIGIBLE",
    license_spdx: str = "CC0-1.0",
    distribution_status: str = "DISTRIBUTABLE",
    rel_path: str = "conformance/synthetic/sample_01.png",
    extra_file_rows: list[dict[str, str]] | None = None,
    extra_lic_rows: list[dict[str, str]] | None = None,
    omit_lic: bool = False,
) -> Path:
    corpus = tmp_path / "mini_corpus"
    man = corpus / "manifests"
    img_dir = corpus / "conformance" / "synthetic"
    man.mkdir(parents=True)
    img_dir.mkdir(parents=True)
    img = img_dir / "sample_01.png"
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
            str(img),
        ],
        check=True,
        shell=False,
    )
    sha = _sha256(img)
    frows = [
        {
            "id": "SYN-0001",
            "rel_path": rel_path,
            "origin_class": origin_class,
            "test_eligibility": test_eligibility,
            "sha256": sha,
            "size_bytes": str(img.stat().st_size),
            "ffprobe_pix_fmt": "rgb24",
            "icc_sha256": "",
        }
    ]
    if extra_file_rows:
        frows.extend(extra_file_rows)
    _write_csv(
        man / "files.csv",
        [
            "id",
            "rel_path",
            "origin_class",
            "test_eligibility",
            "sha256",
            "size_bytes",
            "ffprobe_pix_fmt",
            "icc_sha256",
        ],
        frows,
    )

    lrows: list[dict[str, str]] = []
    if not omit_lic:
        lrows.append(
            {
                "id": "SYN-0001",
                "license_spdx": license_spdx,
                "distribution_status": distribution_status,
            }
        )
    if extra_lic_rows:
        lrows.extend(extra_lic_rows)
    _write_csv(
        man / "licenses.csv",
        ["id", "license_spdx", "distribution_status"],
        lrows,
    )
    return corpus


# --- C1: Eligibility, license, and manifest ID consistency ---


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({"test_eligibility": ""}, "test_eligibility"),
        ({"test_eligibility": "EXCLUDED_QUARANTINED"}, "test_eligibility"),
        ({"test_eligibility": "READ_ONLY_INSPECTION_ONLY"}, "test_eligibility"),
        ({"license_spdx": "NOASSERTION"}, "license_spdx"),
        ({"license_spdx": ""}, "license_spdx"),
        ({"distribution_status": "QUARANTINED"}, "distribution_status"),
        ({"distribution_status": "LOCAL_ONLY"}, "distribution_status"),
        ({"distribution_status": "UNKNOWN"}, "distribution_status"),
        ({"omit_lic": True}, "Missing license record"),
    ],
)
def test_c1_eligibility_and_license_fail_closed(
    tmp_path: Path, kwargs: dict[str, Any], match: str
) -> None:
    _require_tools("ffmpeg")
    corpus = _make_mini_corpus(tmp_path, **kwargs)
    with pytest.raises(ValueError, match=match):
        harness.load_and_verify_corpus_selection(
            corpus_root=corpus,
            origin_class="SYNTHETIC_CONFORMANCE",
        )


def test_c1_duplicate_ids_rejected(tmp_path: Path) -> None:
    _require_tools("ffmpeg")
    dup_row = {
        "id": "SYN-0001",
        "rel_path": "conformance/synthetic/sample_01.png",
        "origin_class": "SYNTHETIC_CONFORMANCE",
        "test_eligibility": "AUTOMATED_TEST_ELIGIBLE",
        "sha256": "0" * 64,
        "size_bytes": "1",
        "ffprobe_pix_fmt": "rgb24",
        "icc_sha256": "",
    }
    corpus = _make_mini_corpus(tmp_path, extra_file_rows=[dup_row])
    with pytest.raises(ValueError, match="Duplicate asset IDs in files.csv"):
        harness.load_and_verify_corpus_selection(
            corpus_root=corpus,
            origin_class="SYNTHETIC_CONFORMANCE",
        )


# --- C4: Path confinement ---


@pytest.mark.parametrize(
    "bad_rel_path",
    [
        "../outside.png",
        "conformance/synthetic/../../outside.png",
        "/etc/passwd",
    ],
)
def test_c4_path_traversal_and_absolute_rejected(tmp_path: Path, bad_rel_path: str) -> None:
    _require_tools("ffmpeg")
    corpus = _make_mini_corpus(tmp_path, rel_path=bad_rel_path)
    with pytest.raises(ValueError, match="rejected|escapes"):
        harness.load_and_verify_corpus_selection(
            corpus_root=corpus,
            origin_class="SYNTHETIC_CONFORMANCE",
        )


def test_c4_symlink_escape_rejected(tmp_path: Path) -> None:
    _require_tools("ffmpeg")
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"not-inside-corpus")
    corpus = _make_mini_corpus(tmp_path, rel_path="conformance/synthetic/link.png")
    os.symlink(outside, corpus / "conformance" / "synthetic" / "link.png")
    with pytest.raises(ValueError, match="escapes corpus_root"):
        harness.load_and_verify_corpus_selection(
            corpus_root=corpus,
            origin_class="SYNTHETIC_CONFORMANCE",
        )


# --- C5 & C6: Selection integrity & synthetic classification ---


def test_c5_c6_selection_integrity_and_synthetic_isolation(tmp_path: Path) -> None:
    _require_tools("ffmpeg")
    corpus = _make_mini_corpus(tmp_path, origin_class="SYNTHETIC_CONFORMANCE")

    # C6: synthetic fixture must NOT enter default CAMERA_ORIGINAL selection.
    with pytest.raises(ValueError, match="No eligible corpus samples"):
        harness.load_and_verify_corpus_selection(corpus_root=corpus)

    with pytest.raises(ValueError, match="expected 'CAMERA_ORIGINAL'"):
        harness.load_and_verify_corpus_selection(corpus_root=corpus, sample_ids=["SYN-0001"])

    # C5: partially missing and duplicate sample_ids rejected.
    with pytest.raises(ValueError, match="not found in files.csv"):
        harness.load_and_verify_corpus_selection(
            corpus_root=corpus,
            origin_class="SYNTHETIC_CONFORMANCE",
            sample_ids=["SYN-0001", "MISSING-9999"],
        )
    with pytest.raises(ValueError, match="Duplicate IDs"):
        harness.load_and_verify_corpus_selection(
            corpus_root=corpus,
            origin_class="SYNTHETIC_CONFORMANCE",
            sample_ids=["SYN-0001", "SYN-0001"],
        )

    # Valid explicit synthetic selection works.
    rows = harness.load_and_verify_corpus_selection(
        corpus_root=corpus,
        origin_class="SYNTHETIC_CONFORMANCE",
        sample_ids=["SYN-0001"],
    )
    assert [r["id"] for r in rows] == ["SYN-0001"]

    # Corrupt file fails closed on SHA-256 mismatch.
    img = corpus / "conformance" / "synthetic" / "sample_01.png"
    img.write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        harness.load_and_verify_corpus_selection(
            corpus_root=corpus,
            origin_class="SYNTHETIC_CONFORMANCE",
        )


# --- C2 & C3: Artifact isolation, original/artifact integrity, atomic report ---


def test_c2_c3_end_to_end_isolation_and_recovery_integrity(tmp_path: Path) -> None:
    _require_tools("ffmpeg", "ffprobe", "exiftool")
    corpus = _make_mini_corpus(tmp_path, origin_class="SYNTHETIC_CONFORMANCE")
    art_dir = tmp_path / "run_01_artifacts"
    rep_path = tmp_path / "run_01_report.json"

    rep: dict[str, Any] = harness.run_harness(
        corpus_root=corpus,
        artifact_dir=art_dir,
        report_path=rep_path,
        origin_class="SYNTHETIC_CONFORMANCE",
        perceptual_timeout_s=30.0,
        encode_timeout_s=60.0,
    )
    assert rep_path.is_file()
    assert rep["execution_id"].startswith("m1a3a-")
    assert rep["provenance"]["execution_id"] == rep["execution_id"]
    assert rep["selected_ids"] == ["SYN-0001"]
    assert rep["selected_count"] == 1
    assert rep["report_sha256"] == _sha256(rep_path)

    persisted = json.loads(rep_path.read_text(encoding="utf-8"))
    assert persisted["execution_id"] == rep["execution_id"]
    assert "report_sha256" not in persisted

    item = rep["items"][0]
    assert item["execution_status"] == "COMPLETED"
    assert item["metrics_status"] == "PRESENT"
    assert item["encoder_id"] == "ffmpeg"
    assert item["artifact_path"] is not None
    art_path = Path(item["artifact_path"])
    assert art_path.is_file()
    orig_art_sha = _sha256(art_path)
    assert item["artifact_sha256"] == orig_art_sha
    assert rep["invariants"]["parameters_calibrated"] is False

    # C2: snapshot journal/catalog hashes and verify second run cannot reuse artifact_dir.
    cat_sha = _sha256(art_dir / "catalog.sqlite")
    plan_sha = _sha256(art_dir / "encode-plan.json")
    rep_path_2 = tmp_path / "run_02_report.json"
    with pytest.raises(FileExistsError, match="non-empty execution artifact directory"):
        harness.run_harness(
            corpus_root=corpus,
            artifact_dir=art_dir,
            report_path=rep_path_2,
            origin_class="SYNTHETIC_CONFORMANCE",
        )
    assert _sha256(art_path) == orig_art_sha
    assert _sha256(art_dir / "catalog.sqlite") == cat_sha
    assert _sha256(art_dir / "encode-plan.json") == plan_sha

    # C3: valid metric-only recovery succeeds without re-encoding.
    rec_path = tmp_path / "recovered.json"
    rec = harness.recover_metrics_only(
        source_report_path=rep_path,
        output_report_path=rec_path,
        perceptual_timeout_s=60.0,
    )
    assert rec["re_encoded"] is False
    assert rec["results"][0]["status"] == "RECOVERED"
    assert rec["results"][0]["source_sha256_verified"] is True
    assert rec["results"][0]["artifact_sha256_verified"] is True
    assert rec["results"][0]["recovered_metrics"].get("ssim_all") is not None
    assert rec["report_sha256"] == _sha256(rec_path)

    # C3: missing source_sha256 rejected.
    bad_src_rep = tmp_path / "bad_missing_src_sha.json"
    data = json.loads(rep_path.read_text(encoding="utf-8"))
    data["items"][0]["source_sha256"] = ""
    bad_src_rep.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Missing source_sha256"):
        harness.recover_metrics_only(
            source_report_path=bad_src_rep,
            output_report_path=tmp_path / "out_bad_src.json",
        )

    # C3: missing artifact_sha256 rejected.
    bad_art_rep = tmp_path / "bad_missing_art_sha.json"
    data2 = json.loads(rep_path.read_text(encoding="utf-8"))
    data2["items"][0]["artifact_sha256"] = ""
    bad_art_rep.write_text(json.dumps(data2), encoding="utf-8")
    with pytest.raises(ValueError, match="Missing artifact_sha256"):
        harness.recover_metrics_only(
            source_report_path=bad_art_rep,
            output_report_path=tmp_path / "out_bad_art.json",
        )

    # C3: modified artifact rejected.
    art_backup = art_path.read_bytes()
    art_path.write_bytes(b"tampered-avif")
    with pytest.raises(ValueError, match="artifact SHA-256 mismatch"):
        harness.recover_metrics_only(
            source_report_path=rep_path,
            output_report_path=tmp_path / "out_tampered_art.json",
        )
    art_path.write_bytes(art_backup)

    # C3: modified original rejected.
    src_path = Path(item["source_path"])
    src_backup = src_path.read_bytes()
    src_path.write_bytes(b"tampered-source")
    with pytest.raises(ValueError, match="source SHA-256 mismatch"):
        harness.recover_metrics_only(
            source_report_path=rep_path,
            output_report_path=tmp_path / "out_tampered_src.json",
        )
    src_path.write_bytes(src_backup)


# --- R1 & R2 (M1-A.3a-R2): Report path collision guards ---


@pytest.mark.parametrize("overwrite", [False, True])
def test_r1_recovery_same_source_and_output_rejected(tmp_path: Path, overwrite: bool) -> None:
    src_rep = tmp_path / "report.json"
    src_rep.write_text('{"items": []}\n', encoding="utf-8")
    orig_sha = _sha256(src_rep)

    with pytest.raises(ValueError, match="same location"):
        harness.recover_metrics_only(
            source_report_path=src_rep,
            output_report_path=src_rep,
            overwrite=overwrite,
        )
    assert _sha256(src_rep) == orig_sha

    # Symlink parent pointing to the same report must also be rejected.
    link_dir = tmp_path / "alias_dir"
    os.symlink(tmp_path, link_dir)
    with pytest.raises(ValueError, match="same location"):
        harness.recover_metrics_only(
            source_report_path=src_rep,
            output_report_path=link_dir / "report.json",
            overwrite=overwrite,
        )
    assert _sha256(src_rep) == orig_sha


@pytest.mark.parametrize(
    "rel_report",
    [
        "catalog.sqlite",
        "encode-plan.json",
        "journal/run.json",
        "inputs/report.json",
        "work/report.json",
        "encoded/report.json",
    ],
)
def test_r2_run_report_inside_artifact_dir_rejected(tmp_path: Path, rel_report: str) -> None:
    _require_tools("ffmpeg")
    corpus = _make_mini_corpus(tmp_path, origin_class="SYNTHETIC_CONFORMANCE")
    art_dir = tmp_path / "artifacts"
    art_dir.mkdir()
    sentinel = art_dir / "catalog.sqlite"
    sentinel.write_bytes(b"existing-sentinel")
    sentinel_sha = _sha256(sentinel)

    with pytest.raises(ValueError, match="collides with reserved execution artifact namespace"):
        harness.run_harness(
            corpus_root=corpus,
            artifact_dir=art_dir,
            report_path=art_dir / rel_report,
            origin_class="SYNTHETIC_CONFORMANCE",
        )
    assert _sha256(sentinel) == sentinel_sha

    # Symlink parent pointing into artifact_dir must also be rejected.
    alias = tmp_path / "art_alias"
    os.symlink(art_dir, alias)
    with pytest.raises(ValueError, match="collides with reserved execution artifact namespace"):
        harness.run_harness(
            corpus_root=corpus,
            artifact_dir=art_dir,
            report_path=alias / rel_report,
            origin_class="SYNTHETIC_CONFORMANCE",
        )
    assert _sha256(sentinel) == sentinel_sha

