"""Application Services for declarative batch encoding and No-Worse-Off (ADR-010)."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from image_encoder.adapters.avifenc_encoder import (
    AvifencEncoderAdapter,
    _crf_to_qcolor,
    compute_icc_sha256,
    extract_icc_bytes,
    validate_icc_profile_bytes,
)
from image_encoder.adapters.exiftool_applier import ExifToolMetadataApplier
from image_encoder.adapters.ffmpeg_encoder import FfmpegEncoderAdapter, SourceColorInfo
from image_encoder.adapters.ffmpeg_perceptual import (
    HDR_COLOR_SPACES,
    HDR_TRANSFER_OR_PRIMARIES,
    FfmpegPerceptualMetricProvider,
)
from image_encoder.application.contracts import (
    CancellationToken,
    CommandResult,
    ExitCode,
    ProgressCallback,
    ProgressEvent,
    PromotionGuard,
    error_result,
    safe_emit_progress,
)
from image_encoder.application.quality_gate import evaluate as qg_evaluate
from image_encoder.core.archiver import UnsupportedAtomicPromoteError
from image_encoder.core.encoder.contracts import (
    BUILTIN_ENCODE_PROFILES,
    CANONICAL_VERSION,
    PLAN_SCHEMA_VERSION,
    EncodeError,
    EncodeIntegrityError,
    EncodeLockError,
    EncodePlan,
    EncodePlanItem,
    EncodeProfile,
    EncoderAdapter,
    EncodeSecurityError,
    MetadataApplier,
    MetadataPolicy,
    PromotionIntent,
    PromotionMode,
    ToolIdentity,
    evaluate_no_worse_off,
    normalize_rel_path,
    read_plan,
    resolve_collisions,
    validate_safe_rel_path,
    write_plan_atomic,
)
from image_encoder.core.encoder.journal import EncodeJournal
from image_encoder.core.encoder.lock import EncodeDestinationLock
from image_encoder.core.identity import compute_file_hashes, compute_full_sha256, generate_uuidv7
from image_encoder.core.models import (
    AssetComponentRecord,
    AssetRecord,
    BlobRecord,
    DerivationRecord,
    LocationRecord,
)
from image_encoder.core.quality_gate.contracts import MediaInspector, QualityGateRequest
from image_encoder.core.quality_gate.profiles import get_profile as get_gate_profile
from image_encoder.core.transfer import copy_defensively
from image_encoder.core.volume import resolve_volume_identity
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository

ELIGIBLE_ENCODE_EXTS: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp"})
PROTECTED_COPY_EXTS: frozenset[str] = frozenset(
    {".avif", ".webp", ".heic", ".heif", ".gif", ".apng"}
)


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _fsync_parent_dir(path: Path) -> None:
    """Persist directory entry on POSIX; no-op on Windows (stdlib limitation documented)."""
    if os.name == "nt":
        return
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        dir_fd = os.open(str(path.parent), flags)
    except OSError:
        return
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def _promote_atomic_no_overwrite(staged: Path, dest: Path) -> None:
    """Atomic no-overwrite promotion inside the destination volume."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(os, "link"):
        try:
            os.link(str(staged), str(dest))
        except FileExistsError:
            raise
        except OSError:
            if os.name != "nt":
                raise UnsupportedAtomicPromoteError(
                    f"Atomic no-overwrite promote unavailable for {dest}."
                ) from None
            os.rename(str(staged), str(dest))
            return
        else:
            _fsync_parent_dir(dest)
            staged.unlink(missing_ok=True)
            return
    if os.name == "nt":
        os.rename(str(staged), str(dest))
        return
    raise UnsupportedAtomicPromoteError(f"Atomic no-overwrite promote unavailable for {dest}.")


def _build_args_template(adapter: EncoderAdapter, profile: EncodeProfile) -> tuple[str, ...]:
    builder = getattr(adapter, "build_args_template", None)
    if callable(builder):
        return tuple(str(x) for x in builder(profile))
    return (profile.output_format, profile.pix_fmt, str(profile.crf), str(profile.cpu_used))


def _default_encoder_adapter(executable: str | Path | None = None) -> FfmpegEncoderAdapter:
    return FfmpegEncoderAdapter(executable=executable)


def _default_metadata_applier(executable: str | Path | None = None) -> ExifToolMetadataApplier:
    return ExifToolMetadataApplier(executable=executable)


def _verify_tool_match(label: str, expected: ToolIdentity | None, actual: ToolIdentity | None) -> None:
    if expected is None:
        return
    if actual is None:
        raise EncodeIntegrityError(f"Required tool {label!r} ({expected.binary_name}) not found.")
    if actual.version != expected.version:
        raise EncodeIntegrityError(
            f"Tool version mismatch for {label!r}: plan={expected.version!r}, "
            f"runtime={actual.version!r}. Silent fallback prohibited."
        )
    if expected.executable_sha256 and actual.executable_sha256 != expected.executable_sha256:
        raise EncodeIntegrityError(
            f"Executable SHA-256 mismatch for {label!r}: binary changed since plan creation."
        )


def plan_encode(
    *,
    source_root: Path,
    dest_root: Path,
    plan_path: Path,
    profile_id: str = "sdr_default",
    uncalibrated_perceptual_opt_in: bool = False,
    perceptual_metrics_enabled: bool = False,
    encoder_adapter: EncoderAdapter | None = None,
    avifenc_adapter: AvifencEncoderAdapter | None = None,
    metadata_applier: MetadataApplier | None = None,
    metadata_policy: MetadataPolicy | None = None,
    perceptual_provider: FfmpegPerceptualMetricProvider | None = None,
    dry_run: bool = False,
) -> CommandResult:
    """Create a deterministic, immutable ``encode-plan.json`` (or stdout-only on ``dry_run``)."""
    profile = BUILTIN_ENCODE_PROFILES.get(profile_id)
    if profile is None:
        return error_result(
            "encode.plan",
            exit_code=ExitCode.INVALID_USAGE,
            code="unknown_profile",
            message=f"Unknown encode profile: {profile_id!r}.",
            dry_run=dry_run,
        )
    if not profile.operational:
        return error_result(
            "encode.plan",
            exit_code=ExitCode.INVALID_USAGE,
            code="profile_not_operational",
            message=f"Profile {profile_id!r} is fail-closed and not operational in v1.",
            dry_run=dry_run,
        )
    if not source_root.is_dir():
        return error_result(
            "encode.plan",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="source_root_not_found",
            message=f"Source root does not exist: {source_root}",
            dry_run=dry_run,
        )
    src_resolved = source_root.resolve()
    dst_resolved = dest_root.resolve()
    if dst_resolved == src_resolved or src_resolved in dst_resolved.parents:
        return error_result(
            "encode.plan",
            exit_code=ExitCode.INVALID_USAGE,
            code="dest_inside_source",
            message="Destination root cannot be equal to or inside source root.",
            dry_run=dry_run,
        )

    enc = encoder_adapter or _default_encoder_adapter()
    meta_app = metadata_applier or _default_metadata_applier()
    meta_pol = metadata_policy or MetadataPolicy()

    enc_id = enc.detect()
    if enc_id is None:
        return error_result(
            "encode.plan",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="encoder_not_found",
            message="No operational encoder binary found.",
            dry_run=dry_run,
        )
    meta_id = meta_app.detect()
    perc_id: ToolIdentity | None = None
    if perceptual_metrics_enabled:
        perc_tool = perceptual_provider or FfmpegPerceptualMetricProvider()
        perc_id = perc_tool.detect()
        if perc_id is None:
            return error_result(
                "encode.plan",
                exit_code=ExitCode.ENVIRONMENT_ERROR,
                code="perceptual_provider_not_found",
                message="Requested --perceptual-metrics but FFmpeg perceptual provider was not found.",
                dry_run=dry_run,
            )
    gate_profile = get_gate_profile(profile.gate_profile_id, profile.gate_profile_version)
    src_vol = resolve_volume_identity(src_resolved)
    dst_vol = resolve_volume_identity(dst_resolved) if dst_resolved.exists() else src_vol

    raw_files = sorted(p for p in src_resolved.rglob("*") if p.is_file())
    collision_inputs: list[tuple[str, str, str, str]] = []
    meta_by_key: dict[str, tuple[str, str, str, str, str | None]] = {}
    for fpath in raw_files:
        ext = fpath.suffix.lower()
        if ext not in ELIGIBLE_ENCODE_EXTS and ext not in PROTECTED_COPY_EXTS:
            continue
        rel = normalize_rel_path(str(fpath.relative_to(src_resolved)))
        try:
            safe_rel = validate_safe_rel_path(rel)
        except EncodeSecurityError as exc:
            return error_result(
                "encode.plan",
                exit_code=ExitCode.INTEGRITY_ERROR,
                code="unsafe_path",
                message=str(exc),
                dry_run=dry_run,
            )
        fsha = compute_full_sha256(fpath)
        asset_id = generate_uuidv7()
        if ext in ELIGIBLE_ENCODE_EXTS:
            desired_target = str(Path(safe_rel).with_suffix(f".{profile.output_format}")).replace("\\", "/")
            action = "encode"
            skip_reason: str | None = None
        else:
            desired_target = safe_rel
            action = "copy_original"
            skip_reason = "protected_or_already_compressed"
        collision_inputs.append((safe_rel, asset_id, fsha, desired_target))
        meta_by_key[f"{asset_id}|{fsha}"] = (safe_rel, asset_id, fsha, action, skip_reason)

    resolved_targets = resolve_collisions(collision_inputs)
    items: list[EncodePlanItem] = []
    for k, target_rel in resolved_targets.items():
        safe_rel, asset_id, fsha, action, skip_reason = meta_by_key[k]
        items.append(
            EncodePlanItem(
                item_key=f"{normalize_rel_path(safe_rel).casefold()}|{fsha}",
                asset_id=asset_id,
                source_blob_sha256=fsha,
                source_rel_path=safe_rel,
                target_rel_path=target_rel,
                intended_action=action,  # type: ignore[arg-type]
                skip_reason=skip_reason,
            )
        )

    plan = EncodePlan(
        plan_schema_version=PLAN_SCHEMA_VERSION,
        canonical_version=CANONICAL_VERSION,
        plan_id=generate_uuidv7(),
        created_at=_utc_now(),
        source_root_volume_id=src_vol.volume_id,
        dest_root_volume_id=dst_vol.volume_id,
        encode_profile_id=profile.profile_id,
        encode_profile_version=profile.profile_version,
        encode_profile_fingerprint_sha256=profile.fingerprint(),
        gate_profile_id=gate_profile.profile_id,
        gate_profile_version=gate_profile.profile_version,
        gate_profile_fingerprint_sha256=gate_profile.fingerprint_sha256(),
        uncalibrated_perceptual_opt_in=uncalibrated_perceptual_opt_in,
        encoder=enc_id,
        metadata_tool=meta_id,
        gate_providers=(),
        effective_args_template=_build_args_template(enc, profile),
        metadata_policy=meta_pol,
        collision_policy="suffix_ext_nfc_casefold",
        items=tuple(items),
        perceptual_metrics_enabled=perceptual_metrics_enabled,
        perceptual_provider=perc_id,
    )
    fp = plan.compute_fingerprint()
    plan = replace(plan, plan_fingerprint_sha256=fp)

    if not dry_run:
        write_plan_atomic(plan_path, plan)

    return CommandResult(
        command="encode.plan",
        ok=True,
        exit_code=ExitCode.OK,
        dry_run=dry_run,
        summary={
            "plan_id": plan.plan_id,
            "plan_fingerprint_sha256": fp,
            "items_total": len(plan.items),
            "encode_items": sum(1 for it in plan.items if it.intended_action == "encode"),
            "copy_items": sum(1 for it in plan.items if it.intended_action == "copy_original"),
            "uncalibrated_perceptual_opt_in": uncalibrated_perceptual_opt_in,
            "perceptual_metrics_enabled": perceptual_metrics_enabled,
            "assurance_scope": "structural_only",
        },
        data=plan.to_dict(),
    )


_KNOWN_SDR_MATRICES: frozenset[str] = frozenset(
    {"bt709", "bt470bg", "bt470m", "smpte170m", "fcc", "smpte240m"}
)
_KNOWN_SDR_PRIMARIES: frozenset[str] = frozenset(
    {"bt709", "bt470bg", "bt470m", "smpte170m", "smpte240m"}
)
_KNOWN_SDR_TRANSFERS: frozenset[str] = frozenset(
    {"bt709", "bt470bg", "bt470m", "smpte170m", "smpte240m", "iec61966-2-1", "gamma22", "gamma28"}
)
_RGB_LIKE_ROUTING_FMTS: frozenset[str] = frozenset(
    {"rgb24", "bgr24", "rgba", "bgra", "argb", "abgr", "rgb48le", "rgb48be", "pal8", "gray", "gray8"}
)
_MISSING_COLOR_TOKENS: frozenset[str] = frozenset({"", "unknown", "unspecified", "none"})


def _probe_source_color_for_routing(source_path: Path) -> SourceColorInfo | None:
    """Probe source stream color tags via FfmpegEncoderAdapter; return ``None`` on failure."""
    return FfmpegEncoderAdapter()._probe_source_color(source_path)  # noqa: SLF001


def _norm_routing_token(val: str | None) -> str | None:
    if val is None:
        return None
    tok = val.strip().lower()
    return None if tok in _MISSING_COLOR_TOKENS else tok


def _classify_source_color_for_routing(
    info: SourceColorInfo | None,
) -> Literal["sdr", "hdr", "unknown"]:
    """Classify source color interpretation strictly into ``sdr``, ``hdr``, or ``unknown``."""
    if info is None:
        return "unknown"
    cs = _norm_routing_token(info.color_space)
    cp = _norm_routing_token(info.color_primaries)
    ct = _norm_routing_token(info.color_transfer)
    pf = (info.pix_fmt or "").strip().lower()

    if cs in HDR_COLOR_SPACES or cp in HDR_TRANSFER_OR_PRIMARIES or ct in HDR_TRANSFER_OR_PRIMARIES:
        return "hdr"

    # Reject present primaries/transfer that are not known SDR tokens.
    if cp is not None and cp not in _KNOWN_SDR_PRIMARIES:
        return "unknown"
    if ct is not None and ct not in _KNOWN_SDR_TRANSFERS:
        return "unknown"

    if cs in _KNOWN_SDR_MATRICES:
        return "sdr"
    if cs in ("gbr", "rgb") or (cs is None and pf in _RGB_LIKE_ROUTING_FMTS):
        return "sdr"
    return "unknown"


def _record_ledger_outcome(
    *,
    catalog_path: Path,
    item: EncodePlanItem,
    final_path: Path,
    dest_root: Path,
    final_sha: str,
    final_size: int,
    dest_volume_id: str,
    outcome: str,
    plan: EncodePlan,
    gate_evaluation_id: str | None,
    provenance_extra: dict[str, Any] | None = None,
) -> None:
    now = _utc_now()
    with CatalogDatabase(catalog_path) as db:
        repo = LedgerRepository(db)
        src_blob = repo.get_blob(item.source_blob_sha256)
        if src_blob is None:
            repo.upsert_blob(
                BlobRecord(
                    content_sha256=item.source_blob_sha256,
                    size_bytes=final_size if outcome == "copied_original" else 0,
                    partial_sha256=item.source_blob_sha256[:16],
                    format=Path(item.source_rel_path).suffix.lstrip(".").lower() or "bin",
                    created_at=now,
                )
            )
        if repo.get_asset(item.asset_id) is None:
            repo.upsert_asset(
                AssetRecord(
                    asset_id=item.asset_id,
                    kind="still",
                    created_at=now,
                    updated_at=now,
                )
            )
            repo.add_asset_component(
                AssetComponentRecord(
                    asset_id=item.asset_id,
                    content_sha256=item.source_blob_sha256,
                    role="primary",
                )
            )

        if outcome == "optimized":
            hashes = compute_file_hashes(final_path)
            repo.upsert_blob(
                BlobRecord(
                    content_sha256=final_sha,
                    size_bytes=final_size,
                    partial_sha256=hashes.partial_sha256,
                    format=final_path.suffix.lstrip(".").lower() or "avif",
                    created_at=now,
                )
            )
            deriv_id = generate_uuidv7()
            existing_derivs = repo.list_derivations_for_asset(item.asset_id)
            if not any(
                d.parent_blob_sha256 == item.source_blob_sha256 and d.child_blob_sha256 == final_sha
                for d in existing_derivs
            ):
                prov = provenance_extra or {}
                recipe_payload: dict[str, Any] = {
                    "profile_id": plan.encode_profile_id,
                    "profile_version": plan.encode_profile_version,
                    "profile_fingerprint_sha256": plan.encode_profile_fingerprint_sha256,
                    "gate_profile_fingerprint_sha256": plan.gate_profile_fingerprint_sha256,
                    "uncalibrated_perceptual_opt_in": plan.uncalibrated_perceptual_opt_in,
                    "assurance_scope": "structural_only",
                    "gate_evaluation_id": gate_evaluation_id,
                    **prov,
                }
                repo.add_derivation(
                    DerivationRecord(
                        derivation_id=deriv_id,
                        asset_id=item.asset_id,
                        parent_blob_sha256=item.source_blob_sha256,
                        child_blob_sha256=final_sha,
                        kind="optimized",
                        tool=str(prov.get("encoder_id") or plan.encoder.tool_id),
                        tool_version=str(prov.get("encoder_version") or plan.encoder.version),
                        recipe_json=json.dumps(recipe_payload, sort_keys=True),
                        fallback_reason=None,
                        gate_result_json="{}",
                        created_at=now,
                    )
                )

        # Both optimized and copied_original record the physical Location without artificial Derivation.
        actual_rel = normalize_rel_path(str(final_path.relative_to(dest_root)))
        repo.upsert_location(
            LocationRecord(
                content_sha256=final_sha,
                volume_guid=dest_volume_id,
                relative_path=actual_rel,
                mtime_ns=final_path.stat().st_mtime_ns,
                last_seen_at=now,
                link_state="active",
            )
        )


def execute_encode(
    *,
    plan_path: Path,
    source_root: Path,
    work_root: Path,
    dest_root: Path,
    catalog_path: Path,
    journal_dir: Path,
    encoder_adapter: EncoderAdapter | None = None,
    avifenc_adapter: AvifencEncoderAdapter | None = None,
    metadata_applier: MetadataApplier | None = None,
    inspector: MediaInspector | None = None,
    perceptual_provider: FfmpegPerceptualMetricProvider | None = None,
    timeout_seconds: float = 120.0,
    is_resume: bool = False,
    progress_callback: ProgressCallback | None = None,
    cancellation_token: CancellationToken | None = None,
    promotion_guard: PromotionGuard | None = None,
    operation_id: str | None = None,
) -> CommandResult:
    """Execute or resume a validated ``encode-plan.json`` (ADR-010 Milestones 3–4)."""
    cmd_name = "encode.resume" if is_resume else "encode.run"
    try:
        plan = read_plan(plan_path)
    except EncodeIntegrityError as exc:
        return error_result(
            cmd_name,
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="invalid_plan",
            message=str(exc),
        )

    profile = BUILTIN_ENCODE_PROFILES.get(plan.encode_profile_id)
    if profile is None or not profile.operational:
        return error_result(
            cmd_name,
            exit_code=ExitCode.INVALID_USAGE,
            code="profile_not_operational",
            message=f"Profile {plan.encode_profile_id!r} is not operational.",
        )

    enc = encoder_adapter or _default_encoder_adapter()
    avifenc = avifenc_adapter or AvifencEncoderAdapter()
    meta_app = metadata_applier or _default_metadata_applier()
    perc_tool: FfmpegPerceptualMetricProvider | None = None
    if plan.perceptual_metrics_enabled:
        perc_tool = perceptual_provider or FfmpegPerceptualMetricProvider()
    try:
        _verify_tool_match("encoder", plan.encoder, enc.detect())
        if plan.metadata_tool is not None:
            _verify_tool_match("metadata_tool", plan.metadata_tool, meta_app.detect())
        if plan.perceptual_metrics_enabled and plan.perceptual_provider is not None:
            _verify_tool_match(
                "perceptual_provider",
                plan.perceptual_provider,
                perc_tool.detect() if perc_tool else None,
            )
    except EncodeIntegrityError as exc:
        return error_result(
            cmd_name,
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="tool_mismatch",
            message=str(exc),
        )

    dest_root.mkdir(parents=True, exist_ok=True)
    work_root.mkdir(parents=True, exist_ok=True)
    src_vol = resolve_volume_identity(source_root.resolve())
    dst_vol = resolve_volume_identity(dest_root.resolve())
    work_vol = resolve_volume_identity(work_root.resolve())
    same_volume = work_vol.volume_id == dst_vol.volume_id

    try:
        lock = EncodeDestinationLock(dest_root, plan.plan_id)
        with lock:
            journal = EncodeJournal(journal_dir, plan.plan_id)
            replay = journal.replay(quarantine_truncated_tail=True)

            counts: dict[str, int] = {
                "optimized": 0,
                "copied_original": 0,
                "gate_rejected": 0,
                "review_required": 0,
                "failed": 0,
                "skipped_completed": 0,
                "source_changed": 0,
            }
            item_reports: list[dict[str, Any]] = []

            total_items = len(plan.items)
            cancelled_requested = False
            cancel_reason: str | None = None
            safe_emit_progress(
                progress_callback,
                ProgressEvent(
                    command=cmd_name,
                    message=f"Starting encode batch ({total_items} item(s))",
                    operation_id=operation_id,
                    stage="encode",
                    state="started",
                    current=0,
                    total=total_items,
                    determinate=total_items > 0,
                ),
            )

            for idx, item in enumerate(plan.items, start=1):
                if cancellation_token is not None and cancellation_token.is_cancelled():
                    cancelled_requested = True
                    cancel_reason = cancellation_token.reason()
                    break
                safe_emit_progress(
                    progress_callback,
                    ProgressEvent(
                        command=cmd_name,
                        message=f"Processing {item.source_rel_path}",
                        operation_id=operation_id,
                        stage="encode",
                        state="running",
                        current=idx,
                        total=total_items,
                        determinate=total_items > 0,
                    ),
                )
                prior = replay.items.get(item.item_key)
                dest_path = dest_root / item.target_rel_path
                src_path = source_root / item.source_rel_path

                # Reconcile completed item against physical filesystem (never trust stale ledger).
                if prior and prior.state == "completed" and prior.outcome in ("optimized", "copied_original"):
                    if dest_path.is_file():
                        counts["skipped_completed"] += 1
                        continue
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="reconcile_missing_dest",
                        state="interrupted",
                        created_at=_utc_now(),
                        payload={"missing_path": str(dest_path)},
                    )
                    prior.state = "interrupted"

                if prior and prior.state == "completed":
                    counts["skipped_completed"] += 1
                    continue

                # Reconcile durable promotion_intent before re-encoding anything.
                if prior and prior.promotion_intent and not prior.promotion_confirmed:
                    intent = prior.promotion_intent
                    expected_sha = str(intent["expected_final_sha256"])
                    if promotion_guard is not None:
                        promotion_guard.enter_promotion_recovery()
                    try:
                        if dest_path.is_file():
                            actual_sha = compute_full_sha256(dest_path)
                            if actual_sha == expected_sha:
                                raw_prov = intent.get("provenance")
                                recovered_prov: dict[str, Any] = (
                                    dict(raw_prov) if isinstance(raw_prov, dict) else {}
                                )
                                journal.append(
                                    event_id=generate_uuidv7(),
                                    item_key=item.item_key,
                                    event_type="promotion_confirmed",
                                    state="promoting",
                                    outcome=intent["outcome"],
                                    created_at=_utc_now(),
                                    payload={"reconciled": True, "final_sha256": actual_sha},
                                )
                                _record_ledger_outcome(
                                    catalog_path=catalog_path,
                                    item=item,
                                    final_path=dest_path,
                                    dest_root=dest_root,
                                    final_sha=actual_sha,
                                    final_size=dest_path.stat().st_size,
                                    dest_volume_id=dst_vol.volume_id,
                                    outcome=str(intent["outcome"]),
                                    plan=plan,
                                    gate_evaluation_id=None,
                                    provenance_extra=recovered_prov or None,
                                )
                                journal.append(
                                    event_id=generate_uuidv7(),
                                    item_key=item.item_key,
                                    event_type="completed",
                                    state="completed",
                                    outcome=intent["outcome"],
                                    created_at=_utc_now(),
                                    payload={
                                        "reconciled": True,
                                        "final_sha256": actual_sha,
                                        **recovered_prov,
                                    },
                                )
                                counts[str(intent["outcome"])] += 1
                                continue
                            journal.append(
                                event_id=generate_uuidv7(),
                                item_key=item.item_key,
                                event_type="failed",
                                state="failed",
                                created_at=_utc_now(),
                                payload={"error": "destination_conflict"},
                            )
                            counts["failed"] += 1
                            continue
                    finally:
                        if promotion_guard is not None:
                            promotion_guard.exit_promotion()

                # Verify source integrity before reading/converting.
                if not src_path.is_file():
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="failed",
                        state="failed",
                        created_at=_utc_now(),
                        payload={"error": "source_missing"},
                    )
                    counts["failed"] += 1
                    continue

                pre_sha = compute_full_sha256(src_path)
                if pre_sha.lower() != item.source_blob_sha256.lower():
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="failed",
                        state="failed",
                        created_at=_utc_now(),
                        payload={"error": "source_changed", "actual_sha256": pre_sha},
                    )
                    counts["source_changed"] += 1
                    item_reports.append(
                        {"item_key": item.item_key, "state": "failed", "error": "source_changed"}
                    )
                    continue

                def _materialize_copy(
                    _src: Path = src_path,
                    _dest: Path = dest_path,
                    _expected: str = pre_sha,
                ) -> tuple[str, int]:
                    tmp_dest = _dest.with_name(f"{_dest.name}.{generate_uuidv7()}.partial")
                    copy_defensively(_src, tmp_dest, allow_existing_same_hash=True)
                    post_sha = compute_full_sha256(tmp_dest)
                    if post_sha.lower() != _expected.lower():
                        tmp_dest.unlink(missing_ok=True)
                        raise EncodeIntegrityError("source_changed during copy_original transfer.")
                    _promote_atomic_no_overwrite(tmp_dest, _dest)
                    return post_sha, _dest.stat().st_size

                if item.intended_action == "copy_original":
                    # Final atomic cooperative cancellation boundary before durable promotion_intent.
                    can_promote_copy = (
                        promotion_guard.try_enter_promotion()
                        if promotion_guard is not None
                        else not (cancellation_token is not None and cancellation_token.is_cancelled())
                    )
                    if not can_promote_copy:
                        cancelled_requested = True
                        cancel_reason = (
                            cancellation_token.reason() if cancellation_token is not None else None
                        )
                        journal.append(
                            event_id=generate_uuidv7(),
                            item_key=item.item_key,
                            event_type="cancelled",
                            state="cancelled",
                            created_at=_utc_now(),
                            payload={
                                "stage": "copy_original_pre_promotion_intent",
                                "reason": cancel_reason,
                            },
                        )
                        break

                    try:
                        intent_obj = PromotionIntent(
                            plan_id=plan.plan_id,
                            item_key=item.item_key,
                            outcome="copied_original",
                            expected_final_sha256=pre_sha,
                            candidate_source_path=str(src_path),
                            final_dest_path=str(dest_path),
                            dest_temp_path=None,
                            source_volume_id=src_vol.volume_id,
                            dest_volume_id=dst_vol.volume_id,
                            promotion_mode="copy_original",
                        )
                        journal.append(
                            event_id=generate_uuidv7(),
                            item_key=item.item_key,
                            event_type="promotion_intent",
                            state="promoting",
                            outcome="copied_original",
                            created_at=_utc_now(),
                            payload=asdict(intent_obj),
                        )
                        fsha, fsize = _materialize_copy()
                        journal.append(
                            event_id=generate_uuidv7(),
                            item_key=item.item_key,
                            event_type="promotion_confirmed",
                            state="promoting",
                            outcome="copied_original",
                            created_at=_utc_now(),
                            payload={"final_sha256": fsha},
                        )
                        _record_ledger_outcome(
                            catalog_path=catalog_path,
                            item=item,
                            final_path=dest_path,
                            dest_root=dest_root,
                            final_sha=fsha,
                            final_size=fsize,
                            dest_volume_id=dst_vol.volume_id,
                            outcome="copied_original",
                            plan=plan,
                            gate_evaluation_id=None,
                        )
                        journal.append(
                            event_id=generate_uuidv7(),
                            item_key=item.item_key,
                            event_type="completed",
                            state="completed",
                            outcome="copied_original",
                            created_at=_utc_now(),
                            payload={
                                "assurance_scope": "structural_only",
                                "uncalibrated_perceptual_opt_in": plan.uncalibrated_perceptual_opt_in,
                            },
                        )
                        counts["copied_original"] += 1
                        item_reports.append(
                            {
                                "item_key": item.item_key,
                                "state": "completed",
                                "outcome": "copied_original",
                                "assurance_scope": "structural_only",
                                "final_sha256": fsha,
                            }
                        )
                    finally:
                        if promotion_guard is not None:
                            promotion_guard.exit_promotion()
                    continue

                # Selective SDR ICC routing (C1 + C2):
                # - FFmpeg remains default for NO_ICC sources.
                # - HDR or unknown/incomplete color interpretation NEVER routes to avifenc.
                # - ICC bytes are structurally validated before avifenc routing.
                # - NO silent fallback to FFmpeg when ICC preservation is required.
                src_color_opt = _probe_source_color_for_routing(src_path)
                color_cls = _classify_source_color_for_routing(src_color_opt)
                src_color = src_color_opt if src_color_opt is not None else SourceColorInfo()
                src_icc_sha: str | None = None
                use_avifenc = False
                if (
                    plan.metadata_policy.preserve_icc
                    and profile.output_format == "avif"
                    and plan.encode_profile_id != "hdr_strict"
                ):
                    src_icc_bytes, icc_ok = extract_icc_bytes(src_path, timeout_seconds=15.0)
                    if not icc_ok:
                        journal.append(
                            event_id=generate_uuidv7(),
                            item_key=item.item_key,
                            event_type="failed",
                            state="failed",
                            created_at=_utc_now(),
                            payload={"error": "source_icc_unreadable"},
                        )
                        counts["failed"] += 1
                        item_reports.append(
                            {"item_key": item.item_key, "state": "failed", "error": "source_icc_unreadable"}
                        )
                        continue
                    if src_icc_bytes is not None:
                        icc_valid, icc_reason = validate_icc_profile_bytes(src_icc_bytes)
                        if not icc_valid:
                            err_tok = f"invalid_source_icc:{icc_reason}"
                            journal.append(
                                event_id=generate_uuidv7(),
                                item_key=item.item_key,
                                event_type="failed",
                                state="failed",
                                created_at=_utc_now(),
                                payload={"error": err_tok},
                            )
                            counts["failed"] += 1
                            item_reports.append(
                                {"item_key": item.item_key, "state": "failed", "error": err_tok}
                            )
                            continue
                        if color_cls == "hdr":
                            journal.append(
                                event_id=generate_uuidv7(),
                                item_key=item.item_key,
                                event_type="failed",
                                state="failed",
                                created_at=_utc_now(),
                                payload={"error": "hdr_source_not_supported_for_avifenc_route"},
                            )
                            counts["failed"] += 1
                            item_reports.append(
                                {
                                    "item_key": item.item_key,
                                    "state": "failed",
                                    "error": "hdr_source_not_supported_for_avifenc_route",
                                }
                            )
                            continue
                        if color_cls != "sdr":
                            journal.append(
                                event_id=generate_uuidv7(),
                                item_key=item.item_key,
                                event_type="failed",
                                state="failed",
                                created_at=_utc_now(),
                                payload={"error": "unknown_color_interpretation_for_avifenc_route"},
                            )
                            counts["failed"] += 1
                            item_reports.append(
                                {
                                    "item_key": item.item_key,
                                    "state": "failed",
                                    "error": "unknown_color_interpretation_for_avifenc_route",
                                }
                            )
                            continue
                        import hashlib as _hashlib

                        src_icc_sha = _hashlib.sha256(src_icc_bytes).hexdigest()
                        use_avifenc = True

                # Full encode pipeline: encode -> staging -> metadata -> inspect -> gate -> decide -> promote.
                staged_partial = work_root / f"{generate_uuidv7()}.partial.{profile.output_format}"
                journal.append(
                    event_id=generate_uuidv7(),
                    item_key=item.item_key,
                    event_type="state",
                    state="encoding",
                    created_at=_utc_now(),
                )
                provenance_extra: dict[str, Any] = {
                    "encoder_id": plan.encoder.tool_id,
                    "encoder_version": plan.encoder.version,
                    "source_icc_sha256": src_icc_sha,
                    "output_icc_sha256": None,
                    "source_color_primaries": src_color.color_primaries,
                    "source_color_transfer": src_color.color_transfer,
                    "source_color_matrix": src_color.color_space,
                    "source_color_range": src_color.color_range,
                    "effective_quality_parameter": profile.crf,
                    "quality_parameter_name": "crf",
                }
                if use_avifenc:
                    av_ident = avifenc.detect()
                    if av_ident is None:
                        staged_partial.unlink(missing_ok=True)
                        journal.append(
                            event_id=generate_uuidv7(),
                            item_key=item.item_key,
                            event_type="failed",
                            state="failed",
                            created_at=_utc_now(),
                            payload={"error": "avifenc_unavailable_for_icc_preservation"},
                        )
                        counts["failed"] += 1
                        item_reports.append(
                            {
                                "item_key": item.item_key,
                                "state": "failed",
                                "error": "avifenc_unavailable_for_icc_preservation",
                            }
                        )
                        continue
                    qcolor = _crf_to_qcolor(profile.crf)
                    provenance_extra.update(
                        {
                            "encoder_id": av_ident.tool_id,
                            "encoder_version": av_ident.version,
                            "effective_quality_parameter": qcolor,
                            "quality_parameter_name": "qcolor_provisional",
                        }
                    )
                    enc_res = avifenc.encode_with_icc(
                        source_path=src_path,
                        dest_partial_path=staged_partial,
                        profile=profile,
                        policy=plan.metadata_policy,
                        timeout_seconds=timeout_seconds,
                    )
                else:
                    enc_res = enc.encode(
                        source_path=src_path,
                        dest_partial_path=staged_partial,
                        profile=profile,
                        timeout_seconds=timeout_seconds,
                    )
                if enc_res.timed_out or enc_res.exit_code != 0 or enc_res.output_bytes <= 0:
                    staged_partial.unlink(missing_ok=True)
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="failed",
                        state="failed",
                        created_at=_utc_now(),
                        payload={"error": enc_res.stderr or "encode_failed", "timed_out": enc_res.timed_out},
                    )
                    counts["failed"] += 1
                    continue

                # Safe cooperative cancellation boundary after encode, before metadata/evaluation.
                if cancellation_token is not None and cancellation_token.is_cancelled():
                    staged_partial.unlink(missing_ok=True)
                    cancelled_requested = True
                    cancel_reason = cancellation_token.reason()
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="cancelled",
                        state="cancelled",
                        created_at=_utc_now(),
                        payload={"stage": "post_encode", "reason": cancel_reason},
                    )
                    break

                journal.append(
                    event_id=generate_uuidv7(),
                    item_key=item.item_key,
                    event_type="state",
                    state="staging",
                    created_at=_utc_now(),
                    payload={"staged_bytes": enc_res.output_bytes},
                )
                try:
                    if plan.metadata_tool is not None:
                        meta_pol_apply = (
                            replace(plan.metadata_policy, preserve_icc=False)
                            if use_avifenc
                            else plan.metadata_policy
                        )
                        meta_app.apply_metadata(
                            source_path=src_path,
                            target_partial_path=staged_partial,
                            policy=meta_pol_apply,
                            timeout_seconds=timeout_seconds,
                        )
                except RuntimeError as exc:
                    staged_partial.unlink(missing_ok=True)
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="failed",
                        state="failed",
                        created_at=_utc_now(),
                        payload={"error": str(exc)},
                    )
                    counts["failed"] += 1
                    continue

                if use_avifenc and src_icc_sha is not None:
                    out_icc_sha, out_icc_ok = compute_icc_sha256(staged_partial, timeout_seconds=15.0)
                    if not out_icc_ok or out_icc_sha != src_icc_sha:
                        staged_partial.unlink(missing_ok=True)
                        journal.append(
                            event_id=generate_uuidv7(),
                            item_key=item.item_key,
                            event_type="failed",
                            state="failed",
                            created_at=_utc_now(),
                            payload={
                                "error": "icc_verification_failed_post_metadata",
                                "source_icc_sha256": src_icc_sha,
                                "output_icc_sha256": out_icc_sha,
                            },
                        )
                        counts["failed"] += 1
                        item_reports.append(
                            {
                                "item_key": item.item_key,
                                "state": "failed",
                                "error": "icc_verification_failed_post_metadata",
                            }
                        )
                        continue
                    provenance_extra["output_icc_sha256"] = out_icc_sha

                journal.append(
                    event_id=generate_uuidv7(),
                    item_key=item.item_key,
                    event_type="state",
                    state="metadata_applied",
                    created_at=_utc_now(),
                )

                cand_sha = compute_full_sha256(staged_partial)
                cand_bytes = staged_partial.stat().st_size
                orig_bytes = src_path.stat().st_size

                # Ensure source blob/asset exists in Ledger before Gate evaluation.
                with CatalogDatabase(catalog_path) as db:
                    repo = LedgerRepository(db)
                    if repo.get_blob(pre_sha) is None:
                        sh = compute_file_hashes(src_path)
                        repo.upsert_blob(
                            BlobRecord(
                                content_sha256=pre_sha,
                                size_bytes=orig_bytes,
                                partial_sha256=sh.partial_sha256,
                                format=src_path.suffix.lstrip(".").lower() or "bin",
                                created_at=_utc_now(),
                            )
                        )
                    if repo.get_asset(item.asset_id) is None:
                        repo.upsert_asset(
                            AssetRecord(
                                asset_id=item.asset_id,
                                kind="still",
                                created_at=_utc_now(),
                                updated_at=_utc_now(),
                            )
                        )
                        repo.add_asset_component(
                            AssetComponentRecord(
                                asset_id=item.asset_id,
                                content_sha256=pre_sha,
                                role="primary",
                            )
                        )
                    if repo.get_blob(cand_sha) is None:
                        ch = compute_file_hashes(staged_partial)
                        repo.upsert_blob(
                            BlobRecord(
                                content_sha256=cand_sha,
                                size_bytes=cand_bytes,
                                partial_sha256=ch.partial_sha256,
                                format=staged_partial.suffix.lstrip(".").lower() or profile.output_format,
                                created_at=_utc_now(),
                            )
                        )

                qg_res = qg_evaluate(
                    catalog_path=catalog_path,
                    journal_dir=journal_dir,
                    request=QualityGateRequest(
                        asset_id=item.asset_id,
                        original_blob_sha256=pre_sha,
                        candidate_blob_sha256=cand_sha,
                        derivation_id=None,
                        profile_id=plan.gate_profile_id,
                        profile_version=plan.gate_profile_version,
                        original_bytes=orig_bytes,
                        candidate_bytes=cand_bytes,
                        original_path=src_path,
                        candidate_path=staged_partial,
                    ),
                    inspector=inspector,
                    perceptual_provider=perc_tool,
                )
                integrity_verdict = str(qg_res.summary.get("integrity_verdict") or "review_required")
                orig_validity = str(qg_res.data.get("original_validity") or "valid")
                gate_eval_id = str(qg_res.summary.get("evaluation_id") or "") or None

                decision = evaluate_no_worse_off(
                    integrity_verdict=integrity_verdict,
                    original_validity=orig_validity,
                    original_bytes=orig_bytes,
                    candidate_final_bytes=cand_bytes,
                    profile=profile,
                    uncalibrated_perceptual_opt_in=plan.uncalibrated_perceptual_opt_in,
                )

                # Re-verify source was not altered during encoding.
                post_src_sha = compute_full_sha256(src_path)
                if post_src_sha.lower() != pre_sha.lower():
                    staged_partial.unlink(missing_ok=True)
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="failed",
                        state="failed",
                        created_at=_utc_now(),
                        payload={"error": "source_changed"},
                    )
                    counts["source_changed"] += 1
                    continue

                if decision.outcome in ("gate_rejected", "review_required"):
                    staged_partial.unlink(missing_ok=True)
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="completed",
                        state="completed",
                        outcome=decision.outcome,
                        created_at=_utc_now(),
                        payload={
                            "integrity_verdict": decision.integrity_verdict,
                            "perceptual_verdict": decision.perceptual_verdict,
                            "efficiency_verdict": decision.efficiency_verdict,
                            "assurance_scope": decision.assurance_scope,
                            "uncalibrated_perceptual_opt_in": decision.uncalibrated_perceptual_opt_in,
                            "reason_codes": list(decision.reason_codes),
                            **provenance_extra,
                        },
                    )
                    counts[decision.outcome] += 1
                    item_reports.append(
                        {
                            "item_key": item.item_key,
                            "state": "completed",
                            "outcome": decision.outcome,
                            "assurance_scope": decision.assurance_scope,
                            "uncalibrated_perceptual_opt_in": decision.uncalibrated_perceptual_opt_in,
                            "reason_codes": list(decision.reason_codes),
                            **provenance_extra,
                        }
                    )
                    continue

                # Final atomic cooperative cancellation boundary before durable promotion_intent.
                can_promote = (
                    promotion_guard.try_enter_promotion()
                    if promotion_guard is not None
                    else not (cancellation_token is not None and cancellation_token.is_cancelled())
                )
                if not can_promote:
                    staged_partial.unlink(missing_ok=True)
                    cancelled_requested = True
                    cancel_reason = (
                        cancellation_token.reason() if cancellation_token is not None else None
                    )
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="cancelled",
                        state="cancelled",
                        created_at=_utc_now(),
                        payload={"stage": "pre_promotion_intent", "reason": cancel_reason},
                    )
                    break

                try:
                    if decision.outcome == "copied_original":
                        staged_partial.unlink(missing_ok=True)
                        dest_path = dest_root / item.source_rel_path
                        promo_mode: PromotionMode = "copy_original"
                        expected_final_sha = pre_sha
                    else:
                        promo_mode = "same_volume" if same_volume else "cross_volume"
                        expected_final_sha = cand_sha

                    intent_obj = PromotionIntent(
                        plan_id=plan.plan_id,
                        item_key=item.item_key,
                        outcome=decision.outcome,
                        expected_final_sha256=expected_final_sha,
                        candidate_source_path=str(
                            src_path if promo_mode == "copy_original" else staged_partial
                        ),
                        final_dest_path=str(dest_path),
                        dest_temp_path=None,
                        source_volume_id=work_vol.volume_id,
                        dest_volume_id=dst_vol.volume_id,
                        promotion_mode=promo_mode,
                    )
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="promotion_intent",
                        state="promoting",
                        outcome=decision.outcome,
                        created_at=_utc_now(),
                        payload={**asdict(intent_obj), "provenance": provenance_extra},
                    )

                    if promo_mode == "copy_original":
                        fsha, fsize = _materialize_copy(_dest=dest_path)
                    elif promo_mode == "same_volume":
                        _promote_atomic_no_overwrite(staged_partial, dest_path)
                        fsha = cand_sha
                        fsize = dest_path.stat().st_size
                    else:
                        tmp_out = dest_path.with_name(f"{dest_path.name}.{generate_uuidv7()}.partial")
                        copy_defensively(staged_partial, tmp_out, allow_existing_same_hash=True)
                        if compute_full_sha256(tmp_out) != cand_sha:
                            tmp_out.unlink(missing_ok=True)
                            raise EncodeIntegrityError("Cross-volume transfer SHA-256 mismatch.")
                        _promote_atomic_no_overwrite(tmp_out, dest_path)
                        staged_partial.unlink(missing_ok=True)
                        fsha = cand_sha
                        fsize = dest_path.stat().st_size

                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="promotion_confirmed",
                        state="promoting",
                        outcome=decision.outcome,
                        created_at=_utc_now(),
                        payload={"final_sha256": fsha},
                    )
                    _record_ledger_outcome(
                        catalog_path=catalog_path,
                        item=item,
                        final_path=dest_path,
                        dest_root=dest_root,
                        final_sha=fsha,
                        final_size=fsize,
                        dest_volume_id=dst_vol.volume_id,
                        outcome=decision.outcome,
                        plan=plan,
                        gate_evaluation_id=gate_eval_id,
                        provenance_extra=provenance_extra,
                    )
                    journal.append(
                        event_id=generate_uuidv7(),
                        item_key=item.item_key,
                        event_type="completed",
                        state="completed",
                        outcome=decision.outcome,
                        created_at=_utc_now(),
                        payload={
                            "assurance_scope": decision.assurance_scope,
                            "uncalibrated_perceptual_opt_in": decision.uncalibrated_perceptual_opt_in,
                            "savings_pct": decision.savings_pct,
                            "final_sha256": fsha,
                            **provenance_extra,
                        },
                    )
                    counts[decision.outcome] += 1
                    item_reports.append(
                        {
                            "item_key": item.item_key,
                            "state": "completed",
                            "outcome": decision.outcome,
                            "assurance_scope": decision.assurance_scope,
                            "uncalibrated_perceptual_opt_in": decision.uncalibrated_perceptual_opt_in,
                            "savings_pct": decision.savings_pct,
                            "final_sha256": fsha,
                            **provenance_extra,
                        }
                    )
                finally:
                    if promotion_guard is not None:
                        promotion_guard.exit_promotion()

        has_failures = counts["failed"] > 0 or counts["source_changed"] > 0
        promoted_any = counts["optimized"] > 0 or counts["copied_original"] > 0
        if cancelled_requested and not promoted_any:
            safe_emit_progress(
                progress_callback,
                ProgressEvent(
                    command=cmd_name,
                    message="Encode batch cancelled before promotion.",
                    operation_id=operation_id,
                    stage="encode",
                    state="cancelled",
                    current=len(item_reports),
                    total=total_items,
                    determinate=total_items > 0,
                ),
            )
            return CommandResult(
                command=cmd_name,
                ok=False,
                exit_code=ExitCode.INTERRUPTED,
                summary={
                    "plan_id": plan.plan_id,
                    "plan_fingerprint_sha256": plan.plan_fingerprint_sha256,
                    "assurance_scope": "structural_only",
                    "uncalibrated_perceptual_opt_in": plan.uncalibrated_perceptual_opt_in,
                    "cancelled": True,
                    "cancellation_requested": True,
                    "cancellation_applied": True,
                    "cancellation_deferred": False,
                    "reason": cancel_reason,
                    **counts,
                },
                data={"items": item_reports},
            )

        if cancelled_requested and promoted_any:
            remaining = total_items - (len(item_reports) + counts["skipped_completed"])
            safe_emit_progress(
                progress_callback,
                ProgressEvent(
                    command=cmd_name,
                    message="Cancellation deferred; completed promotion(s) preserved.",
                    operation_id=operation_id,
                    stage="encode",
                    state="completed",
                    current=len(item_reports) + counts["skipped_completed"],
                    total=total_items,
                    determinate=total_items > 0,
                ),
            )
            return CommandResult(
                command=cmd_name,
                ok=True,
                exit_code=ExitCode.PARTIAL_OR_CONFLICT if (has_failures or remaining > 0) else ExitCode.OK,
                summary={
                    "plan_id": plan.plan_id,
                    "plan_fingerprint_sha256": plan.plan_fingerprint_sha256,
                    "assurance_scope": "structural_only",
                    "uncalibrated_perceptual_opt_in": plan.uncalibrated_perceptual_opt_in,
                    "cancellation_requested": True,
                    "cancellation_deferred": True,
                    "cancellation_applied": False,
                    "reason": cancel_reason,
                    **counts,
                },
                data={"items": item_reports},
            )

        safe_emit_progress(
            progress_callback,
            ProgressEvent(
                command=cmd_name,
                message="Encode batch completed.",
                operation_id=operation_id,
                stage="encode",
                state="completed",
                current=total_items,
                total=total_items,
                determinate=total_items > 0,
            ),
        )
        return CommandResult(
            command=cmd_name,
            ok=True,
            exit_code=ExitCode.PARTIAL_OR_CONFLICT if has_failures else ExitCode.OK,
            summary={
                "plan_id": plan.plan_id,
                "plan_fingerprint_sha256": plan.plan_fingerprint_sha256,
                "assurance_scope": "structural_only",
                "uncalibrated_perceptual_opt_in": plan.uncalibrated_perceptual_opt_in,
                **counts,
            },
            data={"items": item_reports},
        )
    except EncodeLockError as exc:
        safe_emit_progress(
            progress_callback,
            ProgressEvent(
                command=cmd_name,
                message=str(exc),
                operation_id=operation_id,
                stage="encode",
                state="failed",
                determinate=False,
            ),
        )
        return error_result(
            cmd_name,
            exit_code=ExitCode.PARTIAL_OR_CONFLICT,
            code="lock_held",
            message=str(exc),
        )
    except (EncodeError, OSError) as exc:
        safe_emit_progress(
            progress_callback,
            ProgressEvent(
                command=cmd_name,
                message=str(exc),
                operation_id=operation_id,
                stage="encode",
                state="failed",
                determinate=False,
            ),
        )
        return error_result(
            cmd_name,
            exit_code=ExitCode.INTEGRITY_ERROR,
            code="encode_error",
            message=str(exc),
        )
