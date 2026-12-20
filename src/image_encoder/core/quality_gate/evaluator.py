"""Encoder-agnostic pure Quality Gate evaluator (ADR-008)."""

from __future__ import annotations

from datetime import UTC, datetime

from image_encoder.core.identity import generate_uuidv7
from image_encoder.core.quality_gate.aggregation import aggregate_efficiency, aggregate_integrity
from image_encoder.core.quality_gate.contracts import (
    HARD_GATE_RULES,
    RULES_VERSION,
    AdapterInfo,
    GateEvaluationRecord,
    MediaInspectionFact,
    MediaInspector,
    PerceptualMetricProvider,
    QualityGateRequest,
    SoftMetrics,
)
from image_encoder.core.quality_gate.profiles import EvaluationProfile, get_profile
from image_encoder.core.quality_gate.rules import assess_original_validity, evaluate_rule


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _compute_soft_metrics(
    orig_bytes: int | None,
    cand_bytes: int | None,
    cand_fact: MediaInspectionFact | None,
    perceptual: dict[str, float] | None,
) -> SoftMetrics:
    savings_bytes: int | None = None
    savings_pct: float | None = None
    if orig_bytes is not None and cand_bytes is not None:
        savings_bytes = orig_bytes - cand_bytes
        if orig_bytes > 0:
            savings_pct = round((savings_bytes / orig_bytes) * 100.0, 2)

    bpp: float | None = None
    if (
        cand_bytes is not None
        and cand_fact is not None
        and cand_fact.width
        and cand_fact.height
    ):
        pixels = cand_fact.width * cand_fact.height
        if pixels > 0:
            bpp = round((cand_bytes * 8) / pixels, 4)

    return SoftMetrics(
        original_bytes=orig_bytes,
        candidate_bytes=cand_bytes,
        savings_bytes=savings_bytes,
        savings_pct=savings_pct,
        bpp=bpp,
        perceptual=perceptual,
    )


def evaluate_transformation(
    request: QualityGateRequest,
    *,
    profile: EvaluationProfile | None = None,
    inspector: MediaInspector | None = None,
    perceptual_provider: PerceptualMetricProvider | None = None,
    evaluation_id: str | None = None,
) -> GateEvaluationRecord:
    """Evaluate a media transformation without modifying any file or Ledger projection."""
    prof = profile or get_profile(request.profile_id, request.profile_version)
    adapters: list[AdapterInfo] = []

    orig_fact = request.original_fact
    cand_fact = request.candidate_fact
    if inspector is not None:
        adapters.append(AdapterInfo(name=inspector.name, version=inspector.version, role="inspector"))
        if orig_fact is None and request.original_path is not None:
            orig_fact = inspector.inspect(request.original_path)
        if cand_fact is None and request.candidate_path is not None:
            cand_fact = inspector.inspect(request.candidate_path)
    elif orig_fact is not None or cand_fact is not None:
        ref = orig_fact or cand_fact
        assert ref is not None
        adapters.append(
            AdapterInfo(name=ref.inspector_name, version=ref.inspector_version, role="inspector")
        )

    perceptual: dict[str, float] | None = None
    perceptual_warnings: list[str] = []
    if (
        perceptual_provider is not None
        and request.original_path is not None
        and request.candidate_path is not None
    ):
        adapters.append(
            AdapterInfo(
                name=perceptual_provider.name,
                version=perceptual_provider.version,
                role="perceptual",
            )
        )
        perceptual = perceptual_provider.compare(request.original_path, request.candidate_path)
        diag = getattr(perceptual_provider, "last_diagnostics", None)
        to_tokens = getattr(diag, "to_warning_tokens", None)
        if callable(to_tokens):
            perceptual_warnings.extend(str(tok) for tok in to_tokens())
            ff_sha = getattr(diag, "ffmpeg_sha256", None)
            fp_sha = getattr(diag, "ffprobe_sha256", None)
            if ff_sha:
                perceptual_warnings.append(f"perceptual_ffmpeg_sha256:{ff_sha[:16]}")
            if fp_sha:
                perceptual_warnings.append(f"perceptual_ffprobe_sha256:{fp_sha[:16]}")

    orig_validity = assess_original_validity(orig_fact)
    hard_gates = [
        evaluate_rule(rule, prof.rules[rule], orig_fact, cand_fact)
        for rule in HARD_GATE_RULES
    ]
    integrity_verdict, reason_codes, warnings = aggregate_integrity(hard_gates, orig_validity)
    warnings = [*warnings, *perceptual_warnings]

    orig_bytes = request.original_bytes if request.original_bytes is not None else (
        orig_fact.size_bytes if orig_fact is not None else None
    )
    cand_bytes = request.candidate_bytes if request.candidate_bytes is not None else (
        cand_fact.size_bytes if cand_fact is not None else None
    )
    soft = _compute_soft_metrics(orig_bytes, cand_bytes, cand_fact, perceptual)
    efficiency_verdict = aggregate_efficiency(
        soft,
        integrity_verdict,
        min_savings_pct=prof.min_savings_pct,
    )

    return GateEvaluationRecord(
        evaluation_id=evaluation_id or generate_uuidv7(),
        asset_id=request.asset_id,
        derivation_id=request.derivation_id,
        original_blob_sha256=request.original_blob_sha256,
        candidate_blob_sha256=request.candidate_blob_sha256,
        profile_id=prof.profile_id,
        profile_version=prof.profile_version,
        profile_fingerprint_sha256=prof.fingerprint_sha256(),
        rules_version=RULES_VERSION,
        original_validity=orig_validity,
        adapters_used=adapters,
        hard_gates=hard_gates,
        soft_metrics=soft,
        integrity_verdict=integrity_verdict,
        efficiency_verdict=efficiency_verdict,
        reason_codes=reason_codes,
        warnings=warnings,
        evaluated_at=_utc_now(),
    )
