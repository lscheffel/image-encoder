"""Tests for the corpus-aware SDR calibration harness (scripts/eval_corpus_sdr.py)."""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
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


def _make_mini_corpus(tmp_path: Path) -> Path:
    corpus = tmp_path / "mini_corpus"
    man = corpus / "manifests"
    img_dir = corpus / "calibration" / "sdr"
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
    with (man / "files.csv").open("w", newline="\n", encoding="utf-8") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=[
                "id",
                "rel_path",
                "origin_class",
                "test_eligibility",
                "sha256",
                "size_bytes",
                "ffprobe_pix_fmt",
                "icc_sha256",
            ],
            lineterminator="\n",
        )
        w.writeheader()
        w.writerow(
            {
                "id": "SYN-0001",
                "rel_path": "calibration/sdr/sample_01.png",
                "origin_class": "CAMERA_ORIGINAL",
                "test_eligibility": "AUTOMATED_TEST_ELIGIBLE",
                "sha256": sha,
                "size_bytes": str(img.stat().st_size),
                "ffprobe_pix_fmt": "rgb24",
                "icc_sha256": "",
            }
        )
    with (man / "licenses.csv").open("w", newline="\n", encoding="utf-8") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["id", "license_spdx", "distribution_status"],
            lineterminator="\n",
        )
        w.writeheader()
        w.writerow(
            {
                "id": "SYN-0001",
                "license_spdx": "CC0-1.0",
                "distribution_status": "DISTRIBUTABLE",
            }
        )
    return corpus


def test_manifest_ingestion_and_hash_mismatch(tmp_path: Path) -> None:
    _require_tools("ffmpeg")
    corpus = _make_mini_corpus(tmp_path)
    rows = harness.load_and_verify_corpus_selection(corpus_root=corpus, origin_class="CAMERA_ORIGINAL")
    assert len(rows) == 1
    assert rows[0]["id"] == "SYN-0001"

    # Corrupt file to verify SHA-256 check fails closed.
    img = corpus / "calibration" / "sdr" / "sample_01.png"
    img.write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        harness.load_and_verify_corpus_selection(corpus_root=corpus, origin_class="CAMERA_ORIGINAL")


def test_run_persists_artifact_recovers_metrics_and_protects_overwrite(tmp_path: Path) -> None:
    _require_tools("ffmpeg", "ffprobe", "exiftool")
    corpus = _make_mini_corpus(tmp_path)
    art_dir = tmp_path / "artifacts"
    rep_path = tmp_path / "report.json"

    rep: dict[str, Any] = harness.run_harness(
        corpus_root=corpus,
        artifact_dir=art_dir,
        report_path=rep_path,
        origin_class="CAMERA_ORIGINAL",
        perceptual_timeout_s=30.0,
        encode_timeout_s=60.0,
    )
    assert rep_path.is_file()
    item = rep["items"][0]
    assert item["encoder_id"] == "ffmpeg"
    assert item["artifact_path"] is not None
    assert Path(item["artifact_path"]).is_file()
    assert item["artifact_sha256"] == _sha256(Path(item["artifact_path"]))
    assert rep["invariants"]["parameters_calibrated"] is False

    # Overwrite protection
    with pytest.raises(FileExistsError):
        harness.run_harness(
            corpus_root=corpus,
            artifact_dir=art_dir,
            report_path=rep_path,
            origin_class="CAMERA_ORIGINAL",
        )

    # Metric-only recovery without re-encoding
    rec_path = tmp_path / "recovered.json"
    rec = harness.recover_metrics_only(
        source_report_path=rep_path,
        output_report_path=rec_path,
        perceptual_timeout_s=60.0,
    )
    assert rec["re_encoded"] is False
    assert rec["results"][0]["status"] == "RECOVERED"
    assert rec["results"][0]["recovered_metrics"].get("ssim_all") is not None
    assert json.loads(rec_path.read_text(encoding="utf-8"))["source_report_sha256"] == _sha256(rep_path)

    # Overwrite protection on recovery report
    with pytest.raises(FileExistsError):
        harness.recover_metrics_only(source_report_path=rep_path, output_report_path=rec_path)
