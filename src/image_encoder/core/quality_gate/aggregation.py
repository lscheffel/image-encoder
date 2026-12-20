"""Deterministic Hard Gate aggregation matrix and status projection helpers (ADR-008)."""

from __future__ import annotations

from typing import Literal

from image_encoder.core.quality_gate.contracts import (
    EfficiencyVerdict,
    HardGateResult,
    IntegrityVerdict,
    OriginalValidity,
    ProfileOrEvaluationContractError,
    SoftMetrics,
)


def validate_gate_result(result: HardGateResult) -> None:
    """Reject contradictory (requirement, status) pairs explicitly (Corr. C)."""
    req = result.requirement
    st = result.status
    if req in ("required", "optional") and st == "not_applicable":
        raise ProfileOrEvaluationContractError(
            f"Contradictory gate result for {result.rule}: requirement={req}, status={st}"
        )
    if req == "not_applicable" and st != "not_applicable":
        raise ProfileOrEvaluationContractError(
            f"Contradictory gate result for {result.rule}: requirement={req}, status={st}"
        )


def aggregate_integrity(
    hard_gates: list[HardGateResult],
    original_validity: OriginalValidity,
) -> tuple[IntegrityVerdict, list[str], list[str]]:
    """Aggregate Hard Gates and independent original validity into ``IntegrityVerdict``."""
    reason_codes: list[str] = []
    warnings: list[str] = []
    has_required_fail = False
    has_required_unknown = False

    if original_validity == "corrupt":
        has_required_fail = True
        reason_codes.append("decode_failed_original")
    elif original_validity == "uninspectable":
        has_required_unknown = True
        reason_codes.append("original_uninspectable")

    for res in hard_gates:
        validate_gate_result(res)
        if res.requirement == "not_applicable":
            continue
        if res.requirement == "required":
            if res.status == "fail":
                has_required_fail = True
                if res.reason_code:
                    reason_codes.append(res.reason_code)
            elif res.status == "unknown":
                has_required_unknown = True
                if res.reason_code:
                    reason_codes.append(res.reason_code)
        elif res.requirement == "optional" and res.status == "unknown":
            warnings.append(f"optional_unknown:{res.rule}")

    # Deduplicate preserving order
    dedup_reasons = list(dict.fromkeys(reason_codes))
    if has_required_fail:
        return "rejected", dedup_reasons, warnings
    if has_required_unknown:
        return "review_required", dedup_reasons, warnings
    return "passed", dedup_reasons, warnings


def aggregate_efficiency(
    soft_metrics: SoftMetrics,
    integrity_verdict: IntegrityVerdict,
    *,
    min_savings_pct: float | None = None,
) -> EfficiencyVerdict:
    """Compute efficiency verdict independently of integrity (Q5, Ajuste A)."""
    if integrity_verdict == "rejected":
        return "not_evaluated"
    if soft_metrics.original_bytes is None or soft_metrics.candidate_bytes is None:
        return "not_evaluated"
    if soft_metrics.candidate_bytes > soft_metrics.original_bytes:
        return "worse"
    if soft_metrics.candidate_bytes == soft_metrics.original_bytes:
        return "neutral"
    if (
        min_savings_pct is not None
        and soft_metrics.savings_pct is not None
        and soft_metrics.savings_pct < min_savings_pct
    ):
        return "neutral"
    return "beneficial"


def map_verdict_to_asset_gate_status(
    verdict: IntegrityVerdict,
) -> Literal["approved", "gate_rejected", "review_required"]:
    """Map Quality Gate verdict to ``assets.gate_status`` projection (never ``copied_original``)."""
    if verdict == "passed":
        return "approved"
    if verdict == "rejected":
        return "gate_rejected"
    return "review_required"
