"""Contracts, DTOs, and optional adapter protocols for the Quality Gate (ADR-008)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

RULES_VERSION = "qg-rules-1.0"

RequirementLevel = Literal["required", "optional", "not_applicable"]
PropertyStatus = Literal["pass", "fail", "unknown", "not_applicable"]
IntegrityVerdict = Literal["passed", "rejected", "review_required"]
EfficiencyVerdict = Literal["beneficial", "neutral", "worse", "not_evaluated"]
OriginalValidity = Literal["valid", "corrupt", "uninspectable"]

HARD_GATE_RULES: tuple[str, ...] = (
    "decode_integrity",
    "dimensions_and_aspect",
    "effective_orientation",
    "exif_datetime_original",
    "gps_metadata",
    "bit_depth",
    "hdr_characteristics",
    "color_profile_icc",
    "live_photo_components",
    "motion_photo_video",
    "multiframe_animation",
)


class ProfileOrEvaluationContractError(ValueError):
    """Raised on contradictory (requirement, status) pairs or invalid profile definitions."""


class ProjectionError(ValueError):
    """Raised when an explicit projection request is unauthorized or references invalid state."""


@dataclass(frozen=True)
class AdapterInfo:
    """Identifies an inspection or perceptual adapter participating in an evaluation."""

    name: str
    version: str
    role: Literal["inspector", "perceptual"]


@dataclass(frozen=True)
class MediaInspectionFact:
    """Inspection facts returned by an optional ``MediaInspector`` adapter.

    Any property absent from ``supported_properties`` MUST be treated as ``unknown``
    by rule evaluators (never silently approved).
    """

    inspector_name: str
    inspector_version: str
    supported_properties: frozenset[str]
    decode_ok: bool | None = None
    format: str | None = None
    width: int | None = None
    height: int | None = None
    effective_orientation: int | None = None  # Visual orientation (1..8 normalized after pixel rotate)
    exif_orientation: int | None = None
    bit_depth: int | None = None
    is_hdr: bool | None = None
    color_space: str | None = None
    icc_profile_name: str | None = None
    has_exif_datetime_original: bool | None = None
    exif_datetime_original: str | None = None
    has_gps: bool | None = None
    gps_summary: str | None = None
    frame_count: int | None = None
    is_animated: bool | None = None
    is_motion_photo: bool | None = None
    compound_components_present: bool | None = None
    size_bytes: int | None = None


class MediaInspector(Protocol):
    """Optional read-only media inspection adapter (zero mandatory runtime deps)."""

    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...

    def inspect(self, path: Path) -> MediaInspectionFact: ...


class PerceptualMetricProvider(Protocol):
    """Optional complementary perceptual metric provider (never overrides Hard Gates)."""

    @property
    def name(self) -> str: ...

    @property
    def version(self) -> str: ...

    def compare(self, original_path: Path, candidate_path: Path) -> dict[str, float]: ...


@dataclass(frozen=True)
class HardGateResult:
    """Individual rule evaluation outcome (R-02: 4 explicit property states)."""

    rule: str
    requirement: RequirementLevel
    status: PropertyStatus
    reason_code: str | None = None
    detail: str | None = None


@dataclass(frozen=True)
class SoftMetrics:
    """Comparative efficiency telemetry decoupled from integrity verdict (R-04)."""

    original_bytes: int | None
    candidate_bytes: int | None
    savings_bytes: int | None
    savings_pct: float | None
    bpp: float | None = None
    perceptual: dict[str, float] | None = None


@dataclass(frozen=True)
class QualityGateRequest:
    """Encoder-agnostic evaluation request (QG-01)."""

    asset_id: str
    original_blob_sha256: str
    candidate_blob_sha256: str
    profile_id: str
    profile_version: str
    derivation_id: str | None = None
    original_bytes: int | None = None
    candidate_bytes: int | None = None
    original_fact: MediaInspectionFact | None = None
    candidate_fact: MediaInspectionFact | None = None
    original_path: Path | None = None
    candidate_path: Path | None = None
    external_evidence: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GateEvaluationRecord:
    """Immutable, reproducible evaluation record (QG-05, R-01)."""

    evaluation_id: str
    asset_id: str
    derivation_id: str | None
    original_blob_sha256: str
    candidate_blob_sha256: str
    profile_id: str
    profile_version: str
    profile_fingerprint_sha256: str
    rules_version: str
    original_validity: OriginalValidity
    adapters_used: list[AdapterInfo]
    hard_gates: list[HardGateResult]
    soft_metrics: SoftMetrics
    integrity_verdict: IntegrityVerdict
    efficiency_verdict: EfficiencyVerdict
    reason_codes: list[str]
    warnings: list[str]
    evaluated_at: str


@dataclass(frozen=True)
class ProjectionContext:
    """Explicit consumer context authorizing an ``assets.gate_status`` projection (Ajuste B)."""

    authorized_by: str
    active_candidate_blob_sha256: str
    applicable_profile_id: str
    applicable_profile_version: str


@dataclass(frozen=True)
class ProjectionResult:
    """Auditable outcome of ``project_evaluation(evaluation_id, projection_context)``."""

    event_id: str
    evaluation_id: str
    asset_id: str
    projected_gate_status: Literal["approved", "gate_rejected", "review_required"]
    authorized_by: str
    projected_at: str
