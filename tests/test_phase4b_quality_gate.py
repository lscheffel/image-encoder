"""Phase 4B acceptance tests: Quality Gate core, v3->v4 migration, journal, projection, CLI."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from image_encoder.application.quality_gate import (
    evaluate,
    project_evaluation,
    reconcile_journal,
)
from image_encoder.cli.main import main
from image_encoder.core.identity import generate_uuidv7
from image_encoder.core.models import (
    AssetComponentRecord,
    AssetRecord,
    BlobRecord,
)
from image_encoder.core.quality_gate.aggregation import (
    aggregate_integrity,
    map_verdict_to_asset_gate_status,
)
from image_encoder.core.quality_gate.contracts import (
    HardGateResult,
    MediaInspectionFact,
    ProfileOrEvaluationContractError,
    ProjectionContext,
    QualityGateRequest,
)
from image_encoder.core.quality_gate.evaluator import evaluate_transformation
from image_encoder.core.quality_gate.journal import (
    EvaluationJournal,
    JournalIntegrityError,
)
from image_encoder.core.quality_gate.profiles import get_profile
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.migrations import MIGRATIONS, apply_migrations, get_schema_version
from image_encoder.persistence.repositories import LedgerRepository, ManifestIntegrityError

NOW = "2026-12-20T02:40:00+00:00"
ALL_PROPS = frozenset(
    {
        "decode_ok",
        "width",
        "height",
        "effective_orientation",
        "exif_orientation",
        "bit_depth",
        "is_hdr",
        "icc_profile_name",
        "has_exif_datetime_original",
        "has_gps",
        "frame_count",
        "is_animated",
        "is_motion_photo",
        "compound_components_present",
    }
)


def _fact(**overrides: object) -> MediaInspectionFact:
    defaults: dict[str, object] = {
        "inspector_name": "fake-test-inspector",
        "inspector_version": "0.1.0",
        "supported_properties": ALL_PROPS,
        "decode_ok": True,
        "width": 4032,
        "height": 3024,
        "effective_orientation": 1,
        "exif_orientation": 1,
        "bit_depth": 8,
        "is_hdr": False,
        "icc_profile_name": "sRGB",
        "has_exif_datetime_original": True,
        "has_gps": True,
        "frame_count": 1,
        "is_animated": False,
        "is_motion_photo": False,
        "compound_components_present": False,
    }
    defaults.update(overrides)
    return MediaInspectionFact(**defaults)  # type: ignore[arg-type]


def _seed_asset(repo: LedgerRepository, orig_sha: str, cand_sha: str) -> str:
    aid = generate_uuidv7()
    repo.upsert_blob(
        BlobRecord(orig_sha, 5_000_000, "1" * 64, "heic", created_at=NOW, is_hdr=True, bit_depth=10)
    )
    repo.upsert_blob(BlobRecord(cand_sha, 1_000_000, "2" * 64, "avif", created_at=NOW))
    repo.upsert_asset(AssetRecord(asset_id=aid, kind="still", created_at=NOW, updated_at=NOW))
    repo.add_asset_component(AssetComponentRecord(aid, orig_sha, "primary"))
    return aid


def test_12_mandatory_quality_gate_scenarios() -> None:
    aid = generate_uuidv7()
    orig_sha = "a" * 64
    cand_sha = "b" * 64

    # 1. Valid JPEG smaller than original -> passed + beneficial
    r1 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "sdr_default", "1.0",
            original_bytes=4_000_000, candidate_bytes=800_000,
            original_fact=_fact(), candidate_fact=_fact(),
        )
    )
    assert r1.integrity_verdict == "passed"
    assert r1.efficiency_verdict == "beneficial"
    assert r1.profile_fingerprint_sha256 == get_profile("sdr_default", "1.0").fingerprint_sha256()

    # 2. Valid derived LARGER than original -> passed + worse (NOT rejected for integrity!)
    r2 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "sdr_default", "1.0",
            original_bytes=500_000, candidate_bytes=700_000,
            original_fact=_fact(), candidate_fact=_fact(),
        )
    )
    assert r2.integrity_verdict == "passed"
    assert r2.efficiency_verdict == "worse"

    # 3. HEIC HDR with bit-depth / HDR loss -> rejected
    r3 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "hdr_strict", "1.0",
            original_fact=_fact(bit_depth=10, is_hdr=True, icc_profile_name="Display P3"),
            candidate_fact=_fact(bit_depth=8, is_hdr=False, icc_profile_name="Display P3"),
        )
    )
    assert r3.integrity_verdict == "rejected"
    assert "bit_depth_or_hdr_loss" in r3.reason_codes

    # 4. Display P3 lost -> sRGB -> rejected
    r4 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "hdr_strict", "1.0",
            original_fact=_fact(bit_depth=10, is_hdr=True, icc_profile_name="Display P3"),
            candidate_fact=_fact(bit_depth=10, is_hdr=True, icc_profile_name="sRGB"),
        )
    )
    assert r4.integrity_verdict == "rejected"
    assert "color_profile_loss" in r4.reason_codes

    # 5. Required GPS missing -> rejected
    r5 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "hdr_strict", "1.0",
            original_fact=_fact(has_gps=True),
            candidate_fact=_fact(has_gps=False),
        )
    )
    assert r5.integrity_verdict == "rejected"
    assert "required_metadata_missing_gps" in r5.reason_codes

    # 6. JPEG with EXIF Orientation normalized cleanly (semantic equivalence!) -> passed
    r6 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "sdr_default", "1.0",
            original_fact=_fact(width=4032, height=3024, exif_orientation=6, effective_orientation=6),
            candidate_fact=_fact(width=3024, height=4032, exif_orientation=1, effective_orientation=6),
        )
    )
    assert r6.integrity_verdict == "passed"

    # 7. Live Photo missing MOV component -> rejected
    r7 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "compound_protected", "1.0",
            original_fact=_fact(compound_components_present=True),
            candidate_fact=_fact(compound_components_present=False),
        )
    )
    assert r7.integrity_verdict == "rejected"
    assert "compound_component_missing" in r7.reason_codes

    # 8. Motion Photo flattened -> rejected
    r8 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "compound_protected", "1.0",
            original_fact=_fact(is_motion_photo=True),
            candidate_fact=_fact(is_motion_photo=False),
        )
    )
    assert r8.integrity_verdict == "rejected"
    assert "motion_photo_flattened" in r8.reason_codes

    # 9. Animated GIF/WebP flattened to 1 frame -> rejected
    r9 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "compound_protected", "1.0",
            original_fact=_fact(is_animated=True, frame_count=12),
            candidate_fact=_fact(is_animated=False, frame_count=1),
        )
    )
    assert r9.integrity_verdict == "rejected"
    assert "animation_flattened" in r9.reason_codes

    # 10. Unsupported property / missing adapter -> review_required (fail-closed)
    r10 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "hdr_strict", "1.0",
            original_fact=None, candidate_fact=None,
        )
    )
    assert r10.integrity_verdict == "review_required"
    assert "inspector_capability_missing" in r10.reason_codes

    # 11. Original corrupt -> rejected with decode_failed_original
    r11 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "sdr_default", "1.0",
            original_fact=_fact(decode_ok=False),
            candidate_fact=_fact(decode_ok=True),
        )
    )
    assert r11.integrity_verdict == "rejected"
    assert r11.original_validity == "corrupt"
    assert "decode_failed_original" in r11.reason_codes

    # 12. Re-evaluation with different profile yields distinct evaluation_id
    r12 = evaluate_transformation(
        QualityGateRequest(
            aid, orig_sha, cand_sha, "screenshot_ui", "1.0",
            original_fact=_fact(), candidate_fact=_fact(),
        )
    )
    assert r12.evaluation_id != r1.evaluation_id
    assert r12.profile_fingerprint_sha256 != r1.profile_fingerprint_sha256


def test_contradictory_gate_matrix_rejected() -> None:
    with pytest.raises(ProfileOrEvaluationContractError):
        aggregate_integrity(
            [HardGateResult("hdr_characteristics", "required", "not_applicable")],
            "valid",
        )
    with pytest.raises(ProfileOrEvaluationContractError):
        aggregate_integrity(
            [HardGateResult("hdr_characteristics", "not_applicable", "pass")],
            "valid",
        )
    # Never allow Gate to produce copied_original
    assert map_verdict_to_asset_gate_status("review_required") == "review_required"


def test_migration_v3_to_v4_with_all_six_dependent_tables_populated(tmp_path: Path) -> None:
    db_path = tmp_path / "v3_populated.db"
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    # Apply ONLY v1..v3 to build a real populated v3 database
    get_schema_version(conn)
    for mig in MIGRATIONS[:3]:
        with conn:
            mig.apply(conn)
            conn.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (mig.version, mig.name, NOW),
            )
    assert get_schema_version(conn) == 3

    a1, a2 = sorted([generate_uuidv7(), generate_uuidv7()])
    b1, b2 = "1" * 64, "2" * 64
    with conn:
        conn.execute(
            "INSERT INTO blobs (content_sha256, size_bytes, partial_sha256, format, created_at) "
            "VALUES (?, 100, ?, 'jpg', ?)", (b1, "p" * 64, NOW)
        )
        conn.execute(
            "INSERT INTO blobs (content_sha256, size_bytes, partial_sha256, format, created_at) "
            "VALUES (?, 200, ?, 'jpg', ?)", (b2, "q" * 64, NOW)
        )
        for aid in (a1, a2):
            conn.execute(
                "INSERT INTO assets (asset_id, kind, ingest_status, dedup_status, edit_status, "
                "encode_status, gate_status, retention_status, created_at, updated_at) "
                "VALUES (?, 'still', 'staged', 'unique', 'none', 'pending', 'pending', 'active_local', ?, ?)",
                (aid, NOW, NOW),
            )
        # Populate ALL 6 dependent tables referencing assets(asset_id)!
        conn.execute("INSERT INTO asset_components VALUES (?, ?, 'primary')", (a1, b1))
        conn.execute(
            "INSERT INTO derivations (derivation_id, asset_id, parent_blob_sha256, child_blob_sha256, "
            "kind, tool, recipe_json, gate_result_json, created_at) "
            "VALUES (?, ?, ?, ?, 'optimized', 't', '{}', '{}', ?)", (generate_uuidv7(), a1, b1, b2, NOW)
        )
        conn.execute(
            "INSERT INTO archive_shards (shard_filename, shard_sha256, size_bytes, entry_count, destination) "
            "VALUES ('s1.zip', ?, 100, 1, 'terabox')", ("f" * 64,)
        )
        conn.execute("INSERT INTO archive_entries VALUES ('s1.zip', ?, ?, 'blobs/1')", (a1, b1))
        conn.execute(
            "INSERT INTO ingest_operations (operation_id, source_volume_id, source_rel_path, state, "
            "content_sha256, asset_id, created_at, updated_at) "
            "VALUES (?, 'v1', 'a.jpg', 'completed', ?, ?, ?, ?)", (generate_uuidv7(), b1, a1, NOW, NOW)
        )
        conn.execute(
            "INSERT INTO asset_dedup_metadata (asset_id, basename_norm, updated_at) VALUES (?, 'a', ?)",
            (a1, NOW),
        )
        conn.execute(
            "INSERT INTO dedup_candidates (candidate_id, level, asset_a, asset_b, blob_a, blob_b, "
            "signals_json, algorithm_version, params_json, decision, created_at, updated_at) "
            "VALUES ('c1', 'L1_exact', ?, ?, ?, ?, '{}', 'v1', '{}', 'pending_review', ?, ?)",
            (a1, a2, b1, b2, NOW, NOW),
        )

    # Run real v3 -> v4 migration
    applied = apply_migrations(conn)
    assert applied == [4]
    assert get_schema_version(conn) == 4
    # foreign_keys MUST be restored to ON
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    # Verify all 6 dependent tables kept their data intact
    for table in (
        "asset_components",
        "derivations",
        "archive_entries",
        "ingest_operations",
        "asset_dedup_metadata",
        "dedup_candidates",
    ):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 1
    # Verify new 'review_required' value accepted by CHECK constraint
    with conn:
        conn.execute("UPDATE assets SET gate_status = 'review_required' WHERE asset_id = ?", (a1,))
    assert conn.execute("SELECT gate_status FROM assets WHERE asset_id = ?", (a1,)).fetchone()[0] == (
        "review_required"
    )
    conn.close()


def test_journal_truncation_mid_corruption_divergence_and_rebuild(tmp_path: Path) -> None:
    journal_dir = tmp_path / "journal"
    db_path = tmp_path / "catalog.db"
    rebuilt_path = tmp_path / "rebuilt.db"
    manifest_path = tmp_path / "sealed" / "vault-manifest.jsonl"

    orig_sha, cand_sha = "a" * 64, "b" * 64
    with CatalogDatabase(db_path) as db:
        repo = LedgerRepository(db)
        aid = _seed_asset(repo, orig_sha, cand_sha)

    # Evaluate twice with DIFFERENT profiles -> neither alters assets.gate_status automatically
    ev_hdr = evaluate(
        catalog_path=db_path,
        journal_dir=journal_dir,
        request=QualityGateRequest(
            aid, orig_sha, cand_sha, "hdr_strict", "1.0",
            original_fact=_fact(bit_depth=10, is_hdr=True, icc_profile_name="Display P3"),
            candidate_fact=_fact(bit_depth=8, is_hdr=False, icc_profile_name="Display P3"),
        ),
    )
    assert ev_hdr.ok is True and ev_hdr.exit_code == 1  # rejected, NOT errors[]
    assert ev_hdr.errors == []

    ev_sdr = evaluate(
        catalog_path=db_path,
        journal_dir=journal_dir,
        request=QualityGateRequest(
            aid, orig_sha, cand_sha, "sdr_default", "1.0",
            original_fact=_fact(), candidate_fact=_fact(),
        ),
    )
    assert ev_sdr.ok is True and ev_sdr.exit_code == 0

    with CatalogDatabase(db_path) as db:
        asset_row = LedgerRepository(db).get_asset(aid)
        assert asset_row is not None and asset_row.gate_status == "pending"  # NOT auto-projected!

    # Explicit projection of ev_hdr (NOT latest ev_sdr!)
    proj = project_evaluation(
        catalog_path=db_path,
        journal_dir=journal_dir,
        evaluation_id=ev_hdr.data["evaluation_id"],
        context=ProjectionContext(
            authorized_by="test-optimizer",
            active_candidate_blob_sha256=cand_sha,
            applicable_profile_id="hdr_strict",
            applicable_profile_version="1.0",
        ),
    )
    assert proj.ok is True
    with CatalogDatabase(db_path) as db:
        repo = LedgerRepository(db)
        asset_row2 = repo.get_asset(aid)
        assert asset_row2 is not None and asset_row2.gate_status == "gate_rejected"
        # Divergent content with same evaluation_id MUST raise ManifestIntegrityError
        bad_payload = dict(ev_hdr.data)
        bad_payload["integrity_verdict"] = "passed"
        with pytest.raises(ManifestIntegrityError):
            repo.record_gate_evaluation(bad_payload)
        repo.export_vault_manifest(manifest_path)

    # Simulate trailing truncated line in active segment -> quarantine + close + next seq
    seg1 = journal_dir / "evaluations-000001.jsonl"
    with seg1.open("ab") as fh:
        fh.write(b'{"broken_trailing_fragment')
    j = EvaluationJournal(journal_dir)
    read_res = j.read_all(quarantine_trailing_truncation=True)
    assert len(read_res.quarantined_segments) == 1
    assert read_res.next_seq == 2
    assert (journal_dir / "evaluations-000001.jsonl.closed").is_file()

    # Subsequent append MUST open segment 000002 (never write after quarantined fragment!)
    j.append_event(event_id=generate_uuidv7(), event_type="gate_evaluation", payload=ev_sdr.data)
    assert (journal_dir / "evaluations-000002.jsonl").is_file()

    # Rebuild brand new SQLite from sealed manifest 1.1 + active journal (evaluations + projections!)
    with CatalogDatabase(rebuilt_path) as rdb:
        counts = LedgerRepository(rdb).rebuild_from_manifests(manifest_path)
        assert counts["gate_evaluations"] == 2
    rec = reconcile_journal(catalog_path=rebuilt_path, journal_dir=journal_dir)
    assert rec.ok is True
    with CatalogDatabase(rebuilt_path) as rdb:
        rebuilt_asset = LedgerRepository(rdb).get_asset(aid)
        assert rebuilt_asset is not None and rebuilt_asset.gate_status == "gate_rejected"

    # Mid-segment corruption MUST raise JournalIntegrityError
    bad_dir = tmp_path / "bad_journal"
    bad_j = EvaluationJournal(bad_dir)
    bad_j.append_event(event_id="e1", event_type="gate_evaluation", payload={"x": 1})
    bad_j.append_event(event_id="e2", event_type="gate_evaluation", payload={"x": 2})
    bad_seg = bad_dir / "evaluations-000001.jsonl"
    lines = bad_seg.read_text(encoding="utf-8").splitlines(keepends=True)
    lines[0] = lines[0].replace('"x":1', '"x":9')
    bad_seg.write_text("".join(lines), encoding="utf-8")
    with pytest.raises(JournalIntegrityError):
        bad_j.read_all()


def test_cli_gate_profiles_evaluate_history(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db_path = tmp_path / "catalog.db"
    journal_dir = tmp_path / "journal"
    with CatalogDatabase(db_path) as db:
        aid = _seed_asset(LedgerRepository(db), "a" * 64, "b" * 64)

    code_p = main(["gate", "profiles", "--format", "json"])
    out_p = json.loads(capsys.readouterr().out)
    assert code_p == 0 and out_p["summary"]["profiles_count"] == 4

    # Without concrete inspector, CLI evaluate MUST return ok=true, exit=1 (review_required)
    code_e = main(
        [
            "gate", "evaluate",
            "--catalog", str(db_path),
            "--journal-dir", str(journal_dir),
            "--asset-id", aid,
            "--original-sha256", "a" * 64,
            "--candidate-sha256", "b" * 64,
            "--profile", "hdr_strict",
            "--format", "json",
        ]
    )
    out_e = json.loads(capsys.readouterr().out)
    assert code_e == 1
    assert out_e["ok"] is True
    assert out_e["errors"] == []
    assert out_e["summary"]["integrity_verdict"] == "review_required"
    assert "inspector_capability_missing" in out_e["data"]["reason_codes"]

    code_h = main(["gate", "history", "--catalog", str(db_path), "--asset-id", aid, "--format", "json"])
    out_h = json.loads(capsys.readouterr().out)
    assert code_h == 0 and out_h["summary"]["evaluations_count"] == 1
