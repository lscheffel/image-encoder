"""Quality Gate Application Services (ADR-008, ADR-007).

Exposes:
- ``evaluate``: evaluates a transformation, persists durably to journal BEFORE SQLite.
- ``project_evaluation``: explicitly projects a specific ``evaluation_id`` to ``assets.gate_status``.
- ``reconcile_journal``: replays active unsealed journal segments into SQLite idempotently.
- ``history``: lists immutable evaluation history.
- ``list_profiles``: lists built-in immutable profiles with canonical SHA-256 fingerprints.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from image_encoder.adapters.ffmpeg_perceptual import FfmpegPerceptualMetricProvider
from image_encoder.application.contracts import (
    DEFAULT_PAGE_LIMIT,
    CommandResult,
    ExitCode,
    InvalidCursorError,
    PageEnvelope,
    compute_query_fingerprint,
    decode_keyset_cursor,
    encode_keyset_cursor,
    error_result,
    normalize_page_limit,
)
from image_encoder.core.identity import generate_uuidv7
from image_encoder.core.quality_gate.aggregation import map_verdict_to_asset_gate_status
from image_encoder.core.quality_gate.contracts import (
    MediaInspector,
    PerceptualMetricProvider,
    ProfileOrEvaluationContractError,
    ProjectionContext,
    ProjectionError,
    ProjectionResult,
    QualityGateRequest,
)
from image_encoder.core.quality_gate.evaluator import evaluate_transformation
from image_encoder.core.quality_gate.journal import (
    EvaluationJournal,
    JournalIntegrityError,
    evaluation_to_payload,
    projection_to_payload,
)
from image_encoder.core.quality_gate.profiles import get_profile, list_builtin_profiles
from image_encoder.core.quality_gate.providers.composite import CompositeMediaInspector
from image_encoder.core.quality_gate.providers.decoder import FFmpegDecodeInspector
from image_encoder.core.quality_gate.providers.exiftool import ExifToolInspector
from image_encoder.core.quality_gate.providers.ffprobe import FFprobeInspector
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository, ManifestIntegrityError


def build_default_composite_inspector(*, stay_open: bool = False) -> CompositeMediaInspector:
    """Compose the default concrete media inspection providers (zero runtime deps)."""
    return CompositeMediaInspector(
        [
            ExifToolInspector(stay_open=stay_open),
            FFprobeInspector(),
            FFmpegDecodeInspector(),
        ]
    )


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def list_profiles() -> CommandResult:
    """List immutable declarative Quality Gate profiles with canonical fingerprints."""
    profiles = list_builtin_profiles()
    return CommandResult(
        command="gate.profiles",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"profiles_count": len(profiles)},
        data={
            "profiles": [
                {
                    **p.to_canonical_dict(),
                    "profile_fingerprint_sha256": p.fingerprint_sha256(),
                }
                for p in profiles
            ]
        },
    )


def evaluate(
    *,
    catalog_path: Path,
    journal_dir: Path,
    request: QualityGateRequest,
    inspector: MediaInspector | None = None,
    perceptual_provider: PerceptualMetricProvider | None = None,
    evaluation_id: str | None = None,
    dry_run: bool = False,
) -> CommandResult:
    """Evaluate a transformation and persist durably (journal -> SQLite) without projecting."""
    try:
        profile = get_profile(request.profile_id, request.profile_version)
        rec = evaluate_transformation(
            request,
            profile=profile,
            inspector=inspector,
            perceptual_provider=perceptual_provider,
            evaluation_id=evaluation_id,
        )
    except ProfileOrEvaluationContractError as exc:
        return error_result(
            "gate.evaluate",
            exit_code=ExitCode.INVALID_USAGE,
            code="contract_error",
            message=str(exc),
            dry_run=dry_run,
        )

    payload = evaluation_to_payload(rec)
    if not dry_run:
        if not catalog_path.is_file():
            return error_result(
                "gate.evaluate",
                exit_code=ExitCode.ENVIRONMENT_ERROR,
                code="catalog_not_found",
                message=f"Catalog file does not exist: {catalog_path}",
            )
        try:
            journal = EvaluationJournal(journal_dir)
            # 1. Durable write + fsync BEFORE projecting into SQLite.
            journal.append_event(
                event_id=rec.evaluation_id,
                event_type="gate_evaluation",
                payload=payload,
            )
            # 2. Project into SQLite with strict equality check.
            with CatalogDatabase(catalog_path) as db:
                LedgerRepository(db).record_gate_evaluation(payload)
        except (JournalIntegrityError, ManifestIntegrityError) as exc:
            return error_result(
                "gate.evaluate",
                exit_code=ExitCode.INTEGRITY_ERROR,
                code="integrity_error",
                message=str(exc),
            )
        except OSError as exc:
            return error_result(
                "gate.evaluate",
                exit_code=ExitCode.ENVIRONMENT_ERROR,
                code="io_error",
                message=str(exc),
            )

    # Ajuste A: passed -> ok=true, exit 0; rejected / review_required -> ok=true, exit 1 (no errors[])
    exit_code = ExitCode.OK if rec.integrity_verdict == "passed" else ExitCode.PARTIAL_OR_CONFLICT
    return CommandResult(
        command="gate.evaluate",
        ok=True,
        exit_code=exit_code,
        dry_run=dry_run,
        summary={
            "evaluation_id": rec.evaluation_id,
            "integrity_verdict": rec.integrity_verdict,
            "efficiency_verdict": rec.efficiency_verdict,
            "original_validity": rec.original_validity,
        },
        data=payload,
        warnings=list(rec.warnings),
        errors=[],
    )


def project_evaluation(
    *,
    catalog_path: Path,
    journal_dir: Path,
    evaluation_id: str,
    context: ProjectionContext,
) -> CommandResult:
    """Explicitly project a specific ``evaluation_id`` onto ``assets.gate_status`` (Ajuste B)."""
    if not catalog_path.is_file():
        return error_result(
            "gate.project",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )
    if not context.authorized_by.strip():
        return error_result(
            "gate.project",
            exit_code=ExitCode.INVALID_USAGE,
            code="missing_authorization",
            message="authorized_by must be non-empty for explicit projection.",
        )

    try:
        with CatalogDatabase(catalog_path) as db:
            repo = LedgerRepository(db)
            ev = repo.get_gate_evaluation(evaluation_id)
            if ev is None:
                raise ProjectionError(f"Unknown evaluation_id: {evaluation_id}")
            if ev["candidate_blob_sha256"] != context.active_candidate_blob_sha256:
                raise ProjectionError(
                    "Evaluation candidate_blob_sha256 does not match active_candidate_blob_sha256."
                )
            if (
                ev["profile_id"] != context.applicable_profile_id
                or ev["profile_version"] != context.applicable_profile_version
            ):
                raise ProjectionError(
                    "Evaluation profile does not match applicable profile in projection_context."
                )
            projected = map_verdict_to_asset_gate_status(ev["integrity_verdict"])
            now = _utc_now()
            result = ProjectionResult(
                event_id=generate_uuidv7(),
                evaluation_id=evaluation_id,
                asset_id=str(ev["asset_id"]),
                projected_gate_status=projected,
                authorized_by=context.authorized_by,
                projected_at=now,
            )
            # Durable journal write BEFORE SQLite projection.
            journal = EvaluationJournal(journal_dir)
            journal.append_event(
                event_id=result.event_id,
                event_type="gate_projection",
                payload=projection_to_payload(result),
            )
            repo.apply_gate_projection(
                asset_id=result.asset_id,
                projected_gate_status=result.projected_gate_status,
                updated_at=now,
            )
    except ProjectionError as exc:
        return error_result(
            "gate.project",
            exit_code=ExitCode.INVALID_USAGE,
            code="projection_error",
            message=str(exc),
        )
    except (JournalIntegrityError, ManifestIntegrityError) as exc:
        return error_result(
            "gate.project",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="integrity_error",
            message=str(exc),
        )

    return CommandResult(
        command="gate.project",
        ok=True,
        exit_code=ExitCode.OK,
        summary={
            "evaluation_id": result.evaluation_id,
            "asset_id": result.asset_id,
            "projected_gate_status": result.projected_gate_status,
        },
        data=projection_to_payload(result),
    )


def reconcile_journal(*, catalog_path: Path, journal_dir: Path) -> CommandResult:
    """Replay active unsealed journal segments (evaluations + projections) into SQLite."""
    if not catalog_path.is_file():
        return error_result(
            "gate.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )
    try:
        read_res = EvaluationJournal(journal_dir).read_all(quarantine_trailing_truncation=True)
        evals_applied = 0
        projs_applied = 0
        with CatalogDatabase(catalog_path) as db:
            repo = LedgerRepository(db)
            for rec in read_res.records:
                if rec.event_type == "gate_evaluation":
                    if repo.record_gate_evaluation(rec.payload):
                        evals_applied += 1
                elif rec.event_type == "gate_projection":
                    repo.apply_gate_projection(
                        asset_id=str(rec.payload["asset_id"]),
                        projected_gate_status=str(rec.payload["projected_gate_status"]),
                        updated_at=str(rec.payload["projected_at"]),
                    )
                    projs_applied += 1
    except (JournalIntegrityError, ManifestIntegrityError) as exc:
        return error_result(
            "gate.reconcile",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="journal_integrity_error",
            message=str(exc),
        )

    return CommandResult(
        command="gate.reconcile",
        ok=True,
        exit_code=ExitCode.OK,
        summary={
            "evaluations_applied": evals_applied,
            "projections_applied": projs_applied,
            "quarantined_segments": len(read_res.quarantined_segments),
        },
        data={"quarantined_segments": read_res.quarantined_segments},
    )


def history(*, catalog_path: Path, asset_id: str | None = None) -> CommandResult:
    """List immutable historical evaluations from the Ledger."""
    if not catalog_path.is_file():
        return error_result(
            "gate.history",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )
    with CatalogDatabase(catalog_path) as db:
        rows: list[dict[str, Any]] = LedgerRepository(db).list_gate_evaluations(asset_id=asset_id)
    return CommandResult(
        command="gate.history",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"evaluations_count": len(rows)},
        data={"evaluations": rows},
    )


def evaluate_from_cli_request(
    *,
    catalog_path: Path,
    journal_dir: Path,
    asset_id: str,
    original_blob_sha256: str,
    candidate_blob_sha256: str,
    profile_id: str,
    profile_version: str = "1.0",
    derivation_id: str | None = None,
    original_bytes: int | None = None,
    candidate_bytes: int | None = None,
    original_path: Path | None = None,
    candidate_path: Path | None = None,
    inspect: bool = False,
    stay_open: bool = False,
    perceptual: bool = False,
    dry_run: bool = False,
) -> CommandResult:
    """CLI-friendly adapter constructing ``QualityGateRequest`` without leaking core types to CLI."""
    if perceptual and (original_path is None or candidate_path is None):
        return error_result(
            "gate.evaluate",
            exit_code=ExitCode.INVALID_USAGE,
            code="perceptual_requires_paths",
            message="--perceptual requires both --original-path and --candidate-path.",
            dry_run=dry_run,
        )

    req = QualityGateRequest(
        asset_id=asset_id,
        original_blob_sha256=original_blob_sha256,
        candidate_blob_sha256=candidate_blob_sha256,
        profile_id=profile_id,
        profile_version=profile_version,
        derivation_id=derivation_id,
        original_bytes=original_bytes,
        candidate_bytes=candidate_bytes,
        original_path=original_path,
        candidate_path=candidate_path,
    )
    perceptual_provider = FfmpegPerceptualMetricProvider() if perceptual else None
    if not inspect:
        res = evaluate(
            catalog_path=catalog_path,
            journal_dir=journal_dir,
            request=req,
            perceptual_provider=perceptual_provider,
            dry_run=dry_run,
        )
        if perceptual_provider is not None:
            _attach_perceptual_diagnostics(res, perceptual_provider)
        return res

    inspector = build_default_composite_inspector(stay_open=stay_open)
    try:
        res = evaluate(
            catalog_path=catalog_path,
            journal_dir=journal_dir,
            request=req,
            inspector=inspector,
            perceptual_provider=perceptual_provider,
            dry_run=dry_run,
        )
        if inspector.last_conflicts:
            res.warnings.append(f"provider_conflicts:{sorted(inspector.last_conflicts.keys())}")
            res.data["inspection_conflicts"] = inspector.last_conflicts
        if inspector.last_errors:
            res.warnings.extend(f"provider_error:{e}" for e in inspector.last_errors)
            res.data["inspection_errors"] = inspector.last_errors
        if inspector.last_provenance:
            res.data["inspection_provenance"] = inspector.last_provenance
        if perceptual_provider is not None:
            _attach_perceptual_diagnostics(res, perceptual_provider)
        return res
    finally:
        inspector.close()


def _attach_perceptual_diagnostics(
    res: CommandResult,
    provider: FfmpegPerceptualMetricProvider,
) -> None:
    diag = provider.last_diagnostics
    if diag.warnings:
        res.warnings.extend(f"perceptual:{w}" for w in diag.warnings)
    if diag.rejection_reasons:
        res.warnings.extend(f"perceptual_rejected:{r}" for r in diag.rejection_reasons)
    icc_status = diag.icc_comparison.get("status")
    if icc_status and icc_status not in ("equal", "both_absent"):
        res.warnings.append(f"perceptual_icc:{icc_status}")
    if diag.unavailable_metrics:
        res.warnings.append(f"perceptual_unavailable:{','.join(diag.unavailable_metrics)}")
    res.data["perceptual_diagnostics"] = {
        "measurement_domain": diag.measurement_domain,
        "color_normalization": diag.color_normalization,
        "input_domain": diag.input_domain,
        "applied_transforms": diag.applied_transforms,
        "icc_comparison": diag.icc_comparison,
        "rejection_reasons": diag.rejection_reasons,
        "available_filters": diag.available_filters,
        "unavailable_metrics": diag.unavailable_metrics,
        "warnings": diag.warnings,
        "psnr_capped": diag.psnr_capped,
        "xpsnr_capped": diag.xpsnr_capped,
        "ffmpeg_version": diag.ffmpeg_version,
        "ffmpeg_sha256": diag.ffmpeg_sha256,
        "ffprobe_version": diag.ffprobe_version,
        "ffprobe_sha256": diag.ffprobe_sha256,
        "exiftool_version": diag.exiftool_version,
        "exiftool_sha256": diag.exiftool_sha256,
    }


def list_review_queue(
    *,
    catalog_path: Path,
    profile_id: str | None = None,
    reason: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: str | None = None,
) -> CommandResult:
    """Read-only keyset-paginated listing of ``review_required`` gate evaluations (GUI-2)."""
    cmd = "gate.review_queue"
    try:
        page_limit = normalize_page_limit(limit)
    except ValueError as exc:
        return error_result(cmd, exit_code=ExitCode.INVALID_USAGE, code="invalid_limit", message=str(exc))

    filters: dict[str, Any] = {
        "profile_id": profile_id,
        "reason": reason,
        "integrity_verdict": "review_required",
        "order": "evaluated_at_desc,evaluation_id_desc",
    }
    qfp = compute_query_fingerprint(cmd, filters)
    anchor: tuple[str, str] | None = None
    if cursor is not None:
        try:
            anchor = decode_keyset_cursor(cursor, expected_query_fingerprint=qfp)
        except InvalidCursorError as exc:
            return error_result(
                cmd,
                exit_code=ExitCode.INVALID_USAGE,
                code="invalid_cursor",
                message=str(exc),
            )

    if not catalog_path.is_file():
        return error_result(
            cmd,
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    where: list[str] = ["integrity_verdict = 'review_required'"]
    params: list[Any] = []
    if profile_id is not None:
        where.append("profile_id = ?")
        params.append(profile_id)
    if reason is not None:
        where.append("reason_codes_json LIKE ?")
        params.append(f'%"{reason}"%')

    count_sql = "SELECT COUNT(*) FROM gate_evaluations WHERE " + " AND ".join(where)
    count_params = list(params)

    if anchor is not None:
        where.append("(evaluated_at < ? OR (evaluated_at = ? AND evaluation_id < ?))")
        params.extend([anchor[0], anchor[0], anchor[1]])

    sql = (
        "SELECT evaluation_id, asset_id, derivation_id, profile_id, profile_version, "
        "integrity_verdict, efficiency_verdict, original_validity, reason_codes_json, "
        "warnings_json, evaluated_at FROM gate_evaluations WHERE "
        + " AND ".join(where)
        + " ORDER BY evaluated_at DESC, evaluation_id DESC LIMIT ?"
    )
    params.append(page_limit + 1)

    snapshot_ts = _utc_now().replace("+00:00", "Z")
    with CatalogDatabase(catalog_path) as db:
        conn = db.connection
        total_estimate = int(conn.execute(count_sql, count_params).fetchone()[0])
        rows = conn.execute(sql, params).fetchall()

    has_more = len(rows) > page_limit
    page_rows = rows[:page_limit]
    items = [
        {
            "evaluation_id": str(r[0]),
            "asset_id": str(r[1]),
            "derivation_id": str(r[2]) if r[2] is not None else None,
            "profile_id": str(r[3]),
            "profile_version": str(r[4]),
            "integrity_verdict": str(r[5]),
            "efficiency_verdict": str(r[6]),
            "original_validity": str(r[7]),
            "reason_codes": json.loads(str(r[8])),
            "warnings": json.loads(str(r[9])),
            "evaluated_at": str(r[10]),
            "assurance_scope": "structural_only",
            "parameters_calibrated": False,
        }
        for r in page_rows
    ]
    next_cursor = (
        encode_keyset_cursor(
            query_fingerprint_sha256=qfp,
            sort_key=items[-1]["evaluated_at"],
            item_id=items[-1]["evaluation_id"],
        )
        if has_more and items
        else None
    )
    page = PageEnvelope(
        items=items,
        next_cursor=next_cursor,
        total_estimate=total_estimate,
        snapshot_ts=snapshot_ts,
        query_fingerprint_sha256=qfp,
    )
    return CommandResult(
        command=cmd,
        ok=True,
        exit_code=ExitCode.OK,
        summary={"returned": len(items), "total_estimate": total_estimate, "has_more": has_more},
        data=asdict(page),
    )
