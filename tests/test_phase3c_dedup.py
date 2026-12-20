"""Phase 3C acceptance tests: non-destructive L1/L2/L3 deduplication evidence."""

from __future__ import annotations

from pathlib import Path

from image_encoder.core.dedup import (
    AssetDedupMetadata,
    DedupEngine,
    PerceptualHashResult,
    detect_optional_pillow_adapter,
    hamming_distance,
)
from image_encoder.core.identity import generate_uuidv7
from image_encoder.core.models import (
    AssetComponentRecord,
    AssetKind,
    AssetRecord,
    BlobRecord,
    LocationRecord,
)
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository

NOW = "2026-12-20T02:00:00+00:00"


def _add_asset(
    repo: LedgerRepository,
    *,
    sha: str,
    fmt: str,
    size: int = 1_000_000,
    width: int = 4032,
    height: int = 3024,
    icc_name: str | None = None,
    kind: AssetKind = "still",
    asset_id: str | None = None,
    locations: list[tuple[str, str]] | None = None,
) -> str:
    aid = asset_id or generate_uuidv7()
    repo.upsert_blob(
        BlobRecord(
            content_sha256=sha,
            size_bytes=size,
            partial_sha256=f"p{sha[1:]}",
            format=fmt,
            width=width,
            height=height,
            icc_name=icc_name,
            created_at=NOW,
        )
    )
    repo.upsert_asset(
        AssetRecord(asset_id=aid, kind=kind, created_at=NOW, updated_at=NOW)
    )
    repo.add_asset_component(
        AssetComponentRecord(asset_id=aid, content_sha256=sha, role="primary")
    )
    for vol_id, rel_path in locations or []:
        repo.upsert_location(
            LocationRecord(
                content_sha256=sha,
                volume_guid=vol_id,
                relative_path=rel_path,
                mtime_ns=1700000000,
                last_seen_at=NOW,
            )
        )
    return aid


def test_l1_same_jpeg_three_folders_and_different_names(tmp_path: Path) -> None:
    sha = "a" * 64
    with CatalogDatabase(tmp_path / "catalog.db") as db:
        repo = LedgerRepository(db)
        dedup = DedupEngine(db)
        assert db.schema_version() >= 3

        a1 = _add_asset(
            repo, sha=sha, fmt="jpg", locations=[("vol-g", "Viagem/IMG_1234.jpg")]
        )
        a2 = _add_asset(
            repo, sha=sha, fmt="jpg", locations=[("vol-e", "Fotos/IMG_1234.jpg")]
        )
        a3 = _add_asset(
            repo, sha=sha, fmt="jpg", locations=[("vol-e", "Backup/foto_ferias.jpg")]
        )

        # Single Blob, 3 Locations, 3 Assets preserved (no auto-merge: P3C-01)
        assert db.connection.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == 1
        assert len(repo.list_locations_for_blob(sha)) == 3
        assert db.connection.execute("SELECT COUNT(*) FROM assets").fetchone()[0] == 3

        count = dedup.run_l1_exact()
        assert count == 3  # (a1,a2), (a1,a3), (a2,a3)
        cands = dedup.list_candidates(level="L1_exact")
        assert len(cands) == 3
        assert all(c.decision == "pending_review" for c in cands)
        assert all(c.signals["same_sha256"] is True for c in cands)
        assert all(c.signals["location_count"] == 3 for c in cands)
        assert {a1, a2, a3} == {c.asset_a for c in cands} | {c.asset_b for c in cands}


def test_l2_heic_jpeg_same_capture_and_same_basename_different_photos(tmp_path: Path) -> None:
    with CatalogDatabase(tmp_path / "catalog.db") as db:
        repo = LedgerRepository(db)
        dedup = DedupEngine(db)

        # Same capture in HEIC (Display P3) and JPEG (sRGB, EXIF rotated)
        heic_id = _add_asset(repo, sha="1" * 64, fmt="heic", width=4032, height=3024, icc_name="Display P3")
        jpg_id = _add_asset(repo, sha="2" * 64, fmt="jpg", width=3024, height=4032, icc_name="sRGB")
        dedup.upsert_asset_metadata(
            AssetDedupMetadata(
                asset_id=heic_id,
                basename_norm="img_1234",
                capture_time_iso="2026-12-20T10:00:00+00:00",
                camera_model="iPhone 15 Pro",
                exif_orientation=6,
            )
        )
        dedup.upsert_asset_metadata(
            AssetDedupMetadata(
                asset_id=jpg_id,
                basename_norm="img_1234",
                capture_time_iso="2026-12-20T10:00:01+00:00",
                camera_model="iPhone 15 Pro",
                exif_orientation=1,
            )
        )

        # Same basename, DIFFERENT photos (different dimensions + far-apart timestamp)
        other_png = _add_asset(repo, sha="3" * 64, fmt="png", width=1080, height=1920)
        dedup.upsert_asset_metadata(
            AssetDedupMetadata(
                asset_id=other_png,
                basename_norm="img_1234",
                capture_time_iso="2025-01-01T10:00:00+00:00",
            )
        )

        count = dedup.run_l2_cross_format(max_time_delta_s=2.0)
        assert count == 1
        cand = dedup.list_candidates(level="L2_cross_format")[0]
        assert {cand.asset_a, cand.asset_b} == {heic_id, jpg_id}
        assert cand.signals["same_sha256"] is False
        assert cand.signals["basename_match"] is True
        assert cand.signals["dimensions_match"] is True  # rotated W/H accepted
        assert cand.signals["icc_match"] is False  # Display P3 vs sRGB surfaced honestly
        assert cand.signals["capture_time_delta_s"] == 1.0
        assert cand.signals["device_match"] is True
        assert cand.decision == "pending_review"


def test_l3_burst_pairwise_no_false_transitivity_and_idempotency(tmp_path: Path) -> None:
    with CatalogDatabase(tmp_path / "catalog.db") as db:
        repo = LedgerRepository(db)
        dedup = DedupEngine(db)

        # Construct chain A ~ B (dist=2), B ~ C (dist=2), A !~ C (dist=4 > max=2)
        a_sha, b_sha, c_sha = "a" * 64, "b" * 64, "c" * 64
        _add_asset(repo, sha=a_sha, fmt="jpg")
        _add_asset(repo, sha=b_sha, fmt="jpg")
        _add_asset(repo, sha=c_sha, fmt="jpg")

        # 0x0000 -> 0x0003 (2 bits) -> 0x000f (2 bits); 0x0000 vs 0x000f is 4 bits
        assert hamming_distance("0000", "0003") == 2
        assert hamming_distance("0003", "000f") == 2
        assert hamming_distance("0000", "000f") == 4

        for sha, hx in ((a_sha, "0000"), (b_sha, "0003"), (c_sha, "000f")):
            dedup.store_perceptual_hash(
                sha,
                PerceptualHashResult(
                    algorithm="phash",
                    algorithm_version="1.0",
                    hash_hex=hx,
                    decode_method="test_fixture",
                    params={"hash_size": 4},
                ),
            )

        summary1 = dedup.run_all(
            perceptual_algorithm="phash",
            perceptual_algorithm_version="1.0",
            max_hamming_distance=2,
        )
        assert summary1.l3_perceptual_candidates == 2

        clusters = dedup.build_pairwise_clusters(level="L3_perceptual")
        assert len(clusters) == 1
        # Must explicitly reveal that A-B-C is a chain, NOT a complete clique!
        assert clusters[0].is_complete_clique is False
        assert len(clusters[0].edges) == 2

        # Human decides one pair is distinct; re-running MUST preserve that decision!
        first_cand = dedup.list_candidates(level="L3_perceptual")[0]
        dedup.record_human_decision(first_cand.candidate_id, "confirmed_distinct", notes="different blink")

        summary2 = dedup.run_all(
            perceptual_algorithm="phash",
            perceptual_algorithm_version="1.0",
            max_hamming_distance=2,
        )
        assert summary2.l3_perceptual_candidates == 2
        after = dedup.list_candidates(level="L3_perceptual")
        assert len(after) == 2  # idempotent: zero duplicates
        preserved = {c.candidate_id: c.decision for c in after}
        assert preserved[first_cand.candidate_id] == "confirmed_distinct"


def test_live_photo_missing_component_flagged_and_preserved(tmp_path: Path) -> None:
    with CatalogDatabase(tmp_path / "catalog.db") as db:
        repo = LedgerRepository(db)
        dedup = DedupEngine(db)

        incomplete_lp = _add_asset(repo, sha="e" * 64, fmt="heic", kind="live_photo")
        complete_lp = _add_asset(repo, sha="f" * 64, fmt="heic", kind="live_photo")
        repo.upsert_blob(
            BlobRecord(
                content_sha256="9" * 64,
                size_bytes=2_000_000,
                partial_sha256="8" * 64,
                format="mov",
                created_at=NOW,
            )
        )
        repo.add_asset_component(
            AssetComponentRecord(asset_id=complete_lp, content_sha256="9" * 64, role="live_video")
        )

        flagged = dedup.flag_incomplete_live_photos()
        assert flagged == [incomplete_lp]
        row = db.connection.execute(
            "SELECT incomplete_reason FROM asset_dedup_metadata WHERE asset_id = ?",
            (incomplete_lp,),
        ).fetchone()
        assert row is not None
        assert row["incomplete_reason"] == "live_photo_missing_component"

        # Original asset kind preserved
        assert repo.get_asset(incomplete_lp) is not None
        assert repo.get_asset(incomplete_lp).kind == "live_photo"  # type: ignore[union-attr]


def test_optional_perceptual_backend_keeps_core_zero_dep() -> None:
    # Either None or a backend name string — never crashes core import.
    backend = detect_optional_pillow_adapter()
    assert backend is None or isinstance(backend, str)
