"""Deduplication L1/L2/L3 Application Services (ADR-007)."""

from __future__ import annotations

from pathlib import Path

from image_encoder.application.contracts import CommandResult, ExitCode, error_result
from image_encoder.core.dedup import DedupEngine
from image_encoder.persistence.database import CatalogDatabase


def run_dedup_exact(*, catalog_path: Path, dry_run: bool = False) -> CommandResult:
    """Execute or simulate non-destructive L1 exact SHA-256 deduplication evidence scan."""
    if not catalog_path.is_file():
        return error_result(
            "dedup.exact",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
            dry_run=dry_run,
        )
    if dry_run:
        with CatalogDatabase(catalog_path) as db:
            dup_groups = int(
                db.connection.execute(
                    """
                    SELECT COUNT(*) FROM (
                        SELECT content_sha256 FROM asset_components
                        WHERE role = 'primary'
                        GROUP BY content_sha256 HAVING COUNT(*) > 1
                    )
                    """
                ).fetchone()[0]
            )
        return CommandResult(
            command="dedup.exact",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary={"duplicate_blob_groups_planned": dup_groups},
        )

    with CatalogDatabase(catalog_path) as db:
        engine = DedupEngine(db)
        incomplete = engine.flag_incomplete_live_photos()
        count = engine.run_l1_exact()
    return CommandResult(
        command="dedup.exact",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"l1_exact_candidates": count, "incomplete_live_photos": len(incomplete)},
    )


def run_dedup_cross_format(
    *,
    catalog_path: Path,
    max_time_delta_s: float = 2.0,
    dry_run: bool = False,
) -> CommandResult:
    """Execute or simulate non-destructive L2 cross-format sibling candidate scan."""
    if max_time_delta_s < 0:
        return error_result(
            "dedup.cross-format",
            exit_code=ExitCode.INVALID_USAGE,
            code="invalid_threshold",
            message="max_time_delta_s must be >= 0.",
            dry_run=dry_run,
        )
    if not catalog_path.is_file():
        return error_result(
            "dedup.cross-format",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
            dry_run=dry_run,
        )
    if dry_run:
        return CommandResult(
            command="dedup.cross-format",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary={"max_time_delta_s": max_time_delta_s},
        )

    with CatalogDatabase(catalog_path) as db:
        count = DedupEngine(db).run_l2_cross_format(max_time_delta_s=max_time_delta_s)
    return CommandResult(
        command="dedup.cross-format",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"l2_cross_format_candidates": count, "max_time_delta_s": max_time_delta_s},
    )


def run_dedup_perceptual(
    *,
    catalog_path: Path,
    algorithm: str,
    algorithm_version: str,
    max_hamming_distance: int,
    dry_run: bool = False,
) -> CommandResult:
    """Execute or simulate L3 pairwise perceptual similarity scan using explicit threshold."""
    if max_hamming_distance < 0:
        return error_result(
            "dedup.perceptual",
            exit_code=ExitCode.INVALID_USAGE,
            code="invalid_threshold",
            message="max_hamming_distance must be >= 0.",
            dry_run=dry_run,
        )
    if not catalog_path.is_file():
        return error_result(
            "dedup.perceptual",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
            dry_run=dry_run,
        )
    if dry_run:
        with CatalogDatabase(catalog_path) as db:
            hashes_count = int(
                db.connection.execute(
                    """
                    SELECT COUNT(*) FROM asset_perceptual_hashes
                    WHERE algorithm = ? AND algorithm_version = ?
                    """,
                    (algorithm, algorithm_version),
                ).fetchone()[0]
            )
        return CommandResult(
            command="dedup.perceptual",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary={
                "available_hashes": hashes_count,
                "max_hamming_distance": max_hamming_distance,
            },
        )

    with CatalogDatabase(catalog_path) as db:
        engine = DedupEngine(db)
        count = engine.run_l3_perceptual(
            algorithm=algorithm,
            algorithm_version=algorithm_version,
            max_hamming_distance=max_hamming_distance,
        )
        clusters = engine.build_pairwise_clusters(level="L3_perceptual")

    return CommandResult(
        command="dedup.perceptual",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"l3_perceptual_candidates": count, "clusters": len(clusters)},
        data={
            "clusters": [
                {
                    "asset_ids": list(c.asset_ids),
                    "edges": [
                        {"asset_a": a, "asset_b": b, "hamming_distance": d}
                        for a, b, d in c.edges
                    ],
                    "is_complete_clique": c.is_complete_clique,
                }
                for c in clusters
            ]
        },
    )
