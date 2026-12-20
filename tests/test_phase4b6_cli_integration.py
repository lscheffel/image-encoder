"""Phase 4B.6 tests: CLI --inspect/--stay-open integration, provider conflicts, and real media."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from image_encoder.cli.main import main
from image_encoder.core.identity import compute_full_sha256, generate_uuidv7
from image_encoder.core.models import AssetComponentRecord, AssetRecord, BlobRecord
from image_encoder.core.quality_gate.contracts import MediaInspectionFact, QualityGateRequest
from image_encoder.core.quality_gate.evaluator import evaluate_transformation
from image_encoder.core.quality_gate.providers.base import ProviderExecutionError
from image_encoder.core.quality_gate.providers.composite import CompositeMediaInspector
from image_encoder.core.quality_gate.providers.exiftool import ExifToolInspector
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository

NOW = "2026-12-20T02:55:00+00:00"


class _StaticInspector:
    def __init__(self, name: str, fact: MediaInspectionFact) -> None:
        self._name = name
        self._fact = fact

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return "1.0"

    def inspect(self, path: Path) -> MediaInspectionFact:
        _ = path
        return self._fact


class _FailingInspector:
    @property
    def name(self) -> str:
        return "failing_provider"

    @property
    def version(self) -> str:
        return "1.0"

    def inspect(self, path: Path) -> MediaInspectionFact:
        _ = path
        raise ProviderExecutionError("simulated provider crash")


def test_doctor_exposes_inspection_providers(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["doctor", "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert code == 0 and payload["ok"] is True
    providers = payload["data"]["inspection_providers"]
    ids = {p["provider_id"] for p in providers}
    assert ids == {"exiftool_inspector", "ffprobe_inspector", "ffmpeg_decode_inspector"}
    for p in providers:
        assert p["availability"] in ("available", "unavailable")
        assert isinstance(p["supported_properties"], list)
        assert isinstance(p["unsupported_properties"], list)


def test_composite_conflict_yields_unknown_without_silent_precedence(tmp_path: Path) -> None:
    dummy = tmp_path / "img.jpg"
    dummy.write_bytes(b"BYTES")

    f1 = MediaInspectionFact(
        inspector_name="prov_a",
        inspector_version="1.0",
        supported_properties=frozenset({"decode_ok", "width", "height"}),
        decode_ok=True,
        width=4032,
        height=3024,
    )
    f2 = MediaInspectionFact(
        inspector_name="prov_b",
        inspector_version="1.0",
        supported_properties=frozenset({"width", "height"}),
        width=3024,  # conflicts with prov_a!
        height=3024,
    )
    comp = CompositeMediaInspector(
        [_FailingInspector(), _StaticInspector("a", f1), _StaticInspector("b", f2)]
    )
    merged = comp.inspect(dummy)

    # Conflicting 'width' MUST be omitted from supported_properties (becomes unknown -> review_required)
    assert "width" not in merged.supported_properties
    assert "width" in comp.last_conflicts
    # Non-conflicting facts from surviving providers MUST be preserved
    assert merged.decode_ok is True
    assert merged.height == 3024
    assert "decode_ok" in comp.last_provenance
    assert len(comp.last_errors) == 1

    res = evaluate_transformation(
        QualityGateRequest(
            generate_uuidv7(), "a" * 64, "b" * 64, "sdr_default", "1.0",
            original_path=dummy, candidate_path=dummy,
        ),
        inspector=comp,
    )
    assert res.integrity_verdict == "review_required"


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe") and shutil.which("exiftool")),
    reason="Real ffmpeg/ffprobe/exiftool not installed in this environment.",
)
def test_cli_gate_evaluate_inspect_end_to_end_real_binaries(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ffmpeg = shutil.which("ffmpeg")
    exiftool = shutil.which("exiftool")
    assert ffmpeg and exiftool

    media_dir = tmp_path / "férias_ç ação"
    media_dir.mkdir(parents=True, exist_ok=True)
    jpg_ok = media_dir / "valid_sdr.jpg"
    jpg_bad = media_dir / "corrupt.jpg"

    subprocess.run(
        [ffmpeg, "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=1",
         "-frames:v", "1", str(jpg_ok)],
        check=True,
    )
    subprocess.run(
        [exiftool, "-overwrite_original", "-q", "-DateTimeOriginal=2026:12:20 02:55:00", str(jpg_ok)],
        check=True,
    )
    jpg_bad.write_bytes(jpg_ok.read_bytes()[:180] + b"\x00\xffBAD")

    orig_sha = compute_full_sha256(jpg_ok)
    bad_sha = compute_full_sha256(jpg_bad)
    db_path = tmp_path / "catalog.db"
    journal_dir = tmp_path / "journal"

    with CatalogDatabase(db_path) as db:
        repo = LedgerRepository(db)
        aid = generate_uuidv7()
        repo.upsert_blob(BlobRecord(orig_sha, jpg_ok.stat().st_size, "1" * 64, "jpg", created_at=NOW))
        repo.upsert_blob(BlobRecord(bad_sha, jpg_bad.stat().st_size, "2" * 64, "jpg", created_at=NOW))
        repo.upsert_asset(AssetRecord(asset_id=aid, kind="still", created_at=NOW, updated_at=NOW))
        repo.add_asset_component(AssetComponentRecord(aid, orig_sha, "primary"))

    # 1. Valid JPEG SDR via CLI --inspect --stay-open -> passed (ok=true, exit=0)
    code_ok = main(
        [
            "gate", "evaluate",
            "--catalog", str(db_path),
            "--journal-dir", str(journal_dir),
            "--asset-id", aid,
            "--original-sha256", orig_sha,
            "--candidate-sha256", orig_sha,
            "--original-path", str(jpg_ok),
            "--candidate-path", str(jpg_ok),
            "--profile", "sdr_default",
            "--inspect", "--stay-open",
            "--format", "json",
        ]
    )
    out_ok = json.loads(capsys.readouterr().out)
    assert code_ok == 0 and out_ok["ok"] is True
    assert out_ok["summary"]["integrity_verdict"] == "passed"
    assert "inspection_provenance" in out_ok["data"]

    # 2. Corrupted JPEG via CLI --inspect -> rejected (ok=true, exit=1, errors=[])
    code_bad = main(
        [
            "gate", "evaluate",
            "--catalog", str(db_path),
            "--journal-dir", str(journal_dir),
            "--asset-id", aid,
            "--original-sha256", orig_sha,
            "--candidate-sha256", bad_sha,
            "--original-path", str(jpg_ok),
            "--candidate-path", str(jpg_bad),
            "--profile", "sdr_default",
            "--inspect",
            "--format", "json",
        ]
    )
    out_bad = json.loads(capsys.readouterr().out)
    assert code_bad == 1 and out_bad["ok"] is True and out_bad["errors"] == []
    assert out_bad["summary"]["integrity_verdict"] == "rejected"
    assert "decode_failed_candidate" in out_bad["data"]["reason_codes"]

    # 3. Original file untouched & history consistent (2 evaluations)
    assert compute_full_sha256(jpg_ok) == orig_sha
    code_h = main(["gate", "history", "--catalog", str(db_path), "--asset-id", aid, "--format", "json"])
    out_h = json.loads(capsys.readouterr().out)
    assert code_h == 0 and out_h["summary"]["evaluations_count"] == 2

    # 4. ExifTool -stay_open restart recovery & exploratory timing (5 calls each)
    t0 = time.perf_counter()
    one_shot = ExifToolInspector(executable=exiftool, stay_open=False)
    for _ in range(5):
        assert one_shot.inspect(jpg_ok).has_exif_datetime_original is True
    one_shot_s = time.perf_counter() - t0

    t1 = time.perf_counter()
    stay = ExifToolInspector(executable=exiftool, stay_open=True)
    try:
        for i in range(5):
            assert stay.inspect(jpg_ok).has_exif_datetime_original is True
            if i == 2:
                stay.close()  # force restart mid-sequence
    finally:
        stay.close()
    stay_s = time.perf_counter() - t1
    print(f"\n[bench] exiftool 5x: one_shot={one_shot_s:.3f}s stay_open_with_restart={stay_s:.3f}s")
