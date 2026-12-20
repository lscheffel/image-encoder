"""Handoff Application Services managing exclusive staging, provenance, and Quality Gate (ADR-009)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from image_encoder.application.contracts import CommandResult, ExitCode, error_result
from image_encoder.application.quality_gate import evaluate as qg_evaluate
from image_encoder.core.handoff.contracts import (
    HANDOFF_SCHEMA_VERSION,
    UNSUPPORTED_V1_OPS,
    HandoffConflictError,
    HandoffError,
    HandoffManifest,
    HandoffReturn,
    HandoffSecurityError,
    compute_request_fingerprint,
    ensure_confined_path,
    read_manifest,
    validate_transition,
    write_manifest_atomic,
)
from image_encoder.core.identity import compute_file_hashes, compute_full_sha256, generate_uuidv7
from image_encoder.core.models import BlobRecord, DerivationRecord
from image_encoder.core.quality_gate.contracts import MediaInspector, QualityGateRequest
from image_encoder.core.transfer import copy_defensively
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _request_dir(handoff_root: Path, request_id: str) -> Path:
    return handoff_root.resolve() / request_id


def _manifest_path(handoff_root: Path, request_id: str) -> Path:
    return _request_dir(handoff_root, request_id) / "handoff.json"


def create_handoff(
    *,
    handoff_root: Path,
    request_id: str | None,
    image_encoder_asset_id: str,
    source_path: Path,
    source_blob_sha256: str,
    requested_ops: list[str],
    source_derivation_id: str | None = None,
    edit_session_id: str | None = None,
    recipe: dict[str, Any] | None = None,
    hints: dict[str, Any] | None = None,
    dry_run: bool = False,
) -> CommandResult:
    """Create an exclusive handoff staging directory and ``handoff.json`` (never OVERWRITE)."""
    bad_ops = [op for op in requested_ops if op.lower() in UNSUPPORTED_V1_OPS]
    if bad_ops:
        return error_result(
            "handoff.create",
            exit_code=ExitCode.INVALID_USAGE,
            code="unsupported_operation",
            message=f"Operations out of v1 scope: {bad_ops}",
            dry_run=dry_run,
        )
    if not source_path.is_file():
        return error_result(
            "handoff.create",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="source_not_found",
            message=f"Source file not found: {source_path}",
            dry_run=dry_run,
        )

    rid = request_id or generate_uuidv7()
    req_sha = compute_request_fingerprint(
        image_encoder_asset_id=image_encoder_asset_id,
        source_blob_sha256=source_blob_sha256,
        source_derivation_id=source_derivation_id,
        requested_ops=requested_ops,
        recipe=recipe,
    )

    mpath = _manifest_path(handoff_root, rid)
    if mpath.is_file():
        existing = read_manifest(mpath)
        if existing.request_fingerprint != req_sha:
            return error_result(
                "handoff.create",
                exit_code=ExitCode.PARTIAL_OR_CONFLICT,
                code="request_fingerprint_conflict",
                message=f"Existing request_id={rid} has divergent fingerprint.",
                dry_run=dry_run,
            )
        return CommandResult(
            command="handoff.create",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=dry_run,
            summary={"request_id": rid, "state": existing.state, "reused_existing": True},
            data=existing.to_dict(),
        )

    actual_sha = compute_full_sha256(source_path)
    if actual_sha.lower() != source_blob_sha256.lower():
        return error_result(
            "handoff.create",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="source_hash_mismatch",
            message=f"Source SHA-256 ({actual_sha}) != expected ({source_blob_sha256}).",
            dry_run=dry_run,
        )

    if dry_run:
        return CommandResult(
            command="handoff.create",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary={"request_id": rid, "state": "pending"},
            data={"manifest_path": str(mpath), "request_fingerprint": req_sha},
        )

    req_dir = _request_dir(handoff_root, rid)
    staged_rel = f"in/{source_path.name}"
    staged_path = req_dir / staged_rel
    try:
        ensure_confined_path(handoff_root, req_dir)
        copy_defensively(source_path, staged_path, allow_existing_same_hash=True)
    except (HandoffSecurityError, OSError) as exc:
        return error_result(
            "handoff.create",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="staging_error",
            message=str(exc),
        )

    now = _utc_now()
    manifest = HandoffManifest(
        schema_version=HANDOFF_SCHEMA_VERSION,
        request_id=rid,
        request_fingerprint=req_sha,
        image_encoder_asset_id=image_encoder_asset_id,
        source_blob_sha256=source_blob_sha256.lower(),
        source_rel_path=staged_rel,
        source_derivation_id=source_derivation_id,
        edit_session_id=edit_session_id,
        requested_ops=list(requested_ops),
        recipe=recipe,
        hints=dict(hints or {}),
        state="pending",
        created_at=now,
        updated_at=now,
    )
    write_manifest_atomic(mpath, manifest)

    return CommandResult(
        command="handoff.create",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"request_id": rid, "state": "pending", "reused_existing": False},
        data=manifest.to_dict(),
    )


def dispatch_handoff(*, handoff_root: Path, request_id: str) -> CommandResult:
    """Transition a pending handoff to ``dispatched`` (never bypasses image-rotation auth)."""
    mpath = _manifest_path(handoff_root, request_id)
    if not mpath.is_file():
        return error_result(
            "handoff.dispatch",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="handoff_not_found",
            message=f"Handoff manifest not found: {mpath}",
        )
    manifest = read_manifest(mpath)
    if manifest.state == "dispatched":
        return CommandResult(
            command="handoff.dispatch",
            ok=True,
            exit_code=ExitCode.OK,
            summary={"request_id": request_id, "state": "dispatched", "reused_existing": True},
            data=manifest.to_dict(),
        )
    try:
        validate_transition(manifest.state, "dispatched")
    except HandoffError as exc:
        return error_result(
            "handoff.dispatch",
            exit_code=ExitCode.PARTIAL_OR_CONFLICT,
            code="illegal_transition",
            message=str(exc),
        )
    manifest.state = "dispatched"
    manifest.updated_at = _utc_now()
    write_manifest_atomic(mpath, manifest)
    return CommandResult(
        command="handoff.dispatch",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"request_id": request_id, "state": "dispatched"},
        data=manifest.to_dict(),
    )


def get_handoff_status(*, handoff_root: Path, request_id: str) -> CommandResult:
    """Read current handoff status and provenance fields."""
    mpath = _manifest_path(handoff_root, request_id)
    if not mpath.is_file():
        return error_result(
            "handoff.status",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="handoff_not_found",
            message=f"Handoff manifest not found: {mpath}",
        )
    manifest = read_manifest(mpath)
    return CommandResult(
        command="handoff.status",
        ok=True,
        exit_code=ExitCode.OK,
        summary={
            "request_id": manifest.request_id,
            "state": manifest.state,
            "gate_integrity_verdict": manifest.gate_integrity_verdict,
        },
        data=manifest.to_dict(),
    )


def cancel_handoff(*, handoff_root: Path, request_id: str, reason: str | None = None) -> CommandResult:
    """Cancel an active handoff request without deleting any files."""
    mpath = _manifest_path(handoff_root, request_id)
    if not mpath.is_file():
        return error_result(
            "handoff.cancel",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="handoff_not_found",
            message=f"Handoff manifest not found: {mpath}",
        )
    manifest = read_manifest(mpath)
    try:
        validate_transition(manifest.state, "cancelled")
    except HandoffError as exc:
        return error_result(
            "handoff.cancel",
            exit_code=ExitCode.PARTIAL_OR_CONFLICT,
            code="illegal_transition",
            message=str(exc),
        )
    manifest.state = "cancelled"
    manifest.return_info.error = reason or "cancelled_by_user"
    manifest.updated_at = _utc_now()
    write_manifest_atomic(mpath, manifest)
    return CommandResult(
        command="handoff.cancel",
        ok=True,
        exit_code=ExitCode.OK,
        summary={"request_id": request_id, "state": "cancelled"},
        data=manifest.to_dict(),
    )


def reconcile_handoff_return(
    *,
    catalog_path: Path,
    journal_dir: Path,
    handoff_root: Path,
    request_id: str,
    result_path: Path,
    profile_id: str = "sdr_default",
    profile_version: str = "1.0",
    source_blob_sha256_echo: str | None = None,
    expected_result_blob_sha256: str | None = None,
    image_rotation_asset_id: str | None = None,
    tool_version: str | None = None,
    operations_applied: list[str] | None = None,
    lossless: bool | None = None,
    fallback_reason: str | None = None,
    mark_stale: bool = False,
    inspector: MediaInspector | None = None,
) -> CommandResult:
    """Verify a returned edit, register new Blob + edited Derivation, and run Quality Gate."""
    req_dir = _request_dir(handoff_root, request_id)
    mpath = _manifest_path(handoff_root, request_id)
    if not mpath.is_file():
        return error_result(
            "handoff.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="handoff_not_found",
            message=f"Handoff manifest not found: {mpath}",
        )
    manifest = read_manifest(mpath)

    # Stale requests MUST never promote derivations.
    if mark_stale or manifest.state == "stale":
        if manifest.state != "stale":
            validate_transition(manifest.state, "stale")
            manifest.state = "stale"
            manifest.updated_at = _utc_now()
            write_manifest_atomic(mpath, manifest)
        return CommandResult(
            command="handoff.reconcile",
            ok=True,
            exit_code=ExitCode.OK,
            summary={"request_id": request_id, "state": "stale", "promoted": False},
            data=manifest.to_dict(),
        )

    if manifest.state in ("cancelled", "failed"):
        return error_result(
            "handoff.reconcile",
            exit_code=ExitCode.PARTIAL_OR_CONFLICT,
            code="illegal_transition",
            message=f"Cannot reconcile handoff in terminal state {manifest.state!r}.",
        )

    # Path confinement check: returned file must stay inside handoff request directory.
    try:
        confined_result = ensure_confined_path(req_dir, result_path)
    except HandoffSecurityError as exc:
        return error_result(
            "handoff.reconcile",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="security_path_violation",
            message=str(exc),
        )
    if not confined_result.is_file():
        return error_result(
            "handoff.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="result_not_found",
            message=f"Returned file not found: {confined_result}",
        )

    # Source echo mismatch check.
    if (
        source_blob_sha256_echo is not None
        and source_blob_sha256_echo.lower() != manifest.source_blob_sha256.lower()
    ):
        manifest.state = "failed"
        manifest.return_info.error = "source_blob_sha256_echo_mismatch"
        manifest.updated_at = _utc_now()
        write_manifest_atomic(mpath, manifest)
        return error_result(
            "handoff.reconcile",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="source_echo_mismatch",
            message="Returned source_blob_sha256_echo does not match handoff source.",
        )

    hashes = compute_file_hashes(confined_result)
    result_sha = hashes.content_sha256

    if (
        expected_result_blob_sha256 is not None
        and expected_result_blob_sha256.lower() != result_sha.lower()
    ):
        return error_result(
            "handoff.reconcile",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="result_hash_mismatch",
            message=f"Expected result SHA-256 {expected_result_blob_sha256}, got {result_sha}.",
        )

    # Idempotency check if already verified.
    if manifest.state == "verified":
        if manifest.return_info.result_blob_sha256 == result_sha:
            return CommandResult(
                command="handoff.reconcile",
                ok=True,
                exit_code=ExitCode.OK,
                summary={
                    "request_id": request_id,
                    "state": "verified",
                    "reused_existing": True,
                },
                data=manifest.to_dict(),
            )
        return error_result(
            "handoff.reconcile",
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="verified_result_conflict",
            message="Handoff already verified with a different result_blob_sha256.",
        )

    if not catalog_path.is_file():
        return error_result(
            "handoff.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    now = _utc_now()
    staged_src = req_dir / manifest.source_rel_path
    deriv_id = manifest.result_derivation_id or generate_uuidv7()
    ext = confined_result.suffix.lower().lstrip(".") or "unknown"

    with CatalogDatabase(catalog_path) as db:
        repo = LedgerRepository(db)
        repo.upsert_blob(
            BlobRecord(
                content_sha256=result_sha,
                size_bytes=hashes.size_bytes,
                partial_sha256=hashes.partial_sha256,
                format=ext,
                created_at=now,
            )
        )
        repo.add_derivation(
            DerivationRecord(
                derivation_id=deriv_id,
                asset_id=manifest.image_encoder_asset_id,
                parent_blob_sha256=manifest.source_blob_sha256,
                child_blob_sha256=result_sha,
                kind="edited",
                tool="image-rotation",
                tool_version=tool_version,
                recipe_json=json.dumps(manifest.recipe or {}, sort_keys=True, ensure_ascii=False),
                fallback_reason=fallback_reason,
                gate_result_json="{}",
                created_at=now,
            )
        )

    qg_req = QualityGateRequest(
        asset_id=manifest.image_encoder_asset_id,
        original_blob_sha256=manifest.source_blob_sha256,
        candidate_blob_sha256=result_sha,
        derivation_id=deriv_id,
        profile_id=profile_id,
        profile_version=profile_version,
        original_bytes=staged_src.stat().st_size if staged_src.is_file() else None,
        candidate_bytes=hashes.size_bytes,
        original_path=staged_src if staged_src.is_file() else None,
        candidate_path=confined_result,
        external_evidence={"fallback_reason": fallback_reason} if fallback_reason else {},
    )
    qg_res = qg_evaluate(
        catalog_path=catalog_path,
        journal_dir=journal_dir,
        request=qg_req,
        inspector=inspector,
    )

    try:
        if manifest.state in ("pending", "dispatched", "accepted", "processing"):
            validate_transition(manifest.state, "returned")
            manifest.state = "returned"
        validate_transition(manifest.state, "verified")
        manifest.state = "verified"
    except HandoffError as exc:
        return error_result(
            "handoff.reconcile",
            exit_code=ExitCode.PARTIAL_OR_CONFLICT,
            code="illegal_transition",
            message=str(exc),
        )

    manifest.image_rotation_asset_id = image_rotation_asset_id or manifest.image_rotation_asset_id
    manifest.result_derivation_id = deriv_id
    manifest.gate_evaluation_id = str(qg_res.summary.get("evaluation_id") or "")
    manifest.gate_integrity_verdict = str(qg_res.summary.get("integrity_verdict") or "")
    manifest.return_info = HandoffReturn(
        edit_session_id=manifest.edit_session_id,
        source_blob_sha256_echo=source_blob_sha256_echo or manifest.source_blob_sha256,
        image_rotation_asset_id=manifest.image_rotation_asset_id,
        result_blob_sha256=result_sha,
        result_rel_path=str(confined_result.relative_to(req_dir).as_posix()),
        tool="image-rotation",
        tool_version=tool_version,
        operations_applied=list(operations_applied or []),
        lossless=lossless,
        fallback_reason=fallback_reason,
        error=None,
        returned_at=now,
    )
    manifest.updated_at = now
    write_manifest_atomic(mpath, manifest)

    return CommandResult(
        command="handoff.reconcile",
        ok=True,
        exit_code=(
            ExitCode.OK
            if manifest.gate_integrity_verdict == "passed"
            else ExitCode.PARTIAL_OR_CONFLICT
        ),
        summary={
            "request_id": request_id,
            "state": manifest.state,
            "derivation_id": deriv_id,
            "result_blob_sha256": result_sha,
            "gate_integrity_verdict": manifest.gate_integrity_verdict,
        },
        data=manifest.to_dict(),
    )


_ = HandoffConflictError
