"""Pure Core contracts, profiles, fingerprints, FSM, and No-Worse-Off policy (ADR-010).

Invariants:
- Zero subprocesses, executable paths, or third-party dependencies in Core.
- ``assurance_scope`` is always ``"structural_only"`` until perceptual metrics are calibrated.
- ``uncalibrated_perceptual_opt_in`` is an explicit boolean included in ``plan_fingerprint_sha256``.
"""

from __future__ import annotations

import hashlib
import json
import os
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

PLAN_SCHEMA_VERSION = "1.0"
CANONICAL_VERSION = "jcs-subset-v1"
ENCODE_JOURNAL_SCHEMA_VERSION = "1.0"

EncodeOpState = Literal[
    "planned",
    "encoding",
    "staging",
    "metadata_applied",
    "inspecting",
    "evaluating",
    "promoting",
    "completed",
    "failed",
    "cancelled",
    "interrupted",
]

EncodeOutcome = Literal[
    "optimized",
    "copied_original",
    "gate_rejected",
    "review_required",
]

PerceptualVerdict = Literal["not_evaluated", "uncalibrated"]
EfficiencyVerdict = Literal["beneficial", "neutral", "worse"]
AssuranceScope = Literal["structural_only"]
PromotionMode = Literal["same_volume", "cross_volume", "copy_original"]

VALID_ENCODE_TRANSITIONS: dict[EncodeOpState, frozenset[EncodeOpState]] = {
    "planned": frozenset({"encoding", "promoting", "cancelled"}),
    "encoding": frozenset({"staging", "failed", "cancelled", "interrupted"}),
    "staging": frozenset({"metadata_applied", "failed", "cancelled", "interrupted"}),
    "metadata_applied": frozenset({"inspecting", "failed", "cancelled", "interrupted"}),
    "inspecting": frozenset({"evaluating", "failed", "cancelled", "interrupted"}),
    "evaluating": frozenset({"promoting", "completed", "failed", "cancelled", "interrupted"}),
    "promoting": frozenset({"completed", "failed", "interrupted"}),
    "failed": frozenset({"planned"}),
    "interrupted": frozenset({"planned"}),
    "completed": frozenset(),
    "cancelled": frozenset(),
}

WINDOWS_RESERVED_BASENAMES: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
FORBIDDEN_WIN_CHARS: frozenset[str] = frozenset('<>:"|?*')


class EncodeError(ValueError):
    """Base error for declarative encode contract violations."""


class EncodeIntegrityError(EncodeError):
    """Raised on journal corruption, fingerprint divergence, or source change."""


class EncodeSecurityError(EncodeError):
    """Raised on unsafe paths, traversal, reserved Windows names, or reparse points."""


class EncodeLockError(EncodeError):
    """Raised when a destination lock is actively held by another process."""


class EncodeCancelledError(EncodeError):
    """Raised when cancellation is requested before the promotion critical section."""


def validate_transition(
    current: EncodeOpState,
    target: EncodeOpState,
    *,
    has_promotion_intent: bool = False,
) -> None:
    """Enforce the ADR-010 FSM and non-cancellable promotion critical section."""
    if target == "cancelled" and has_promotion_intent:
        raise EncodeError(
            "Cancellation refused: durable promotion_intent has started the critical section."
        )
    if current == target:
        return
    allowed = VALID_ENCODE_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise EncodeError(
            f"Illegal encode state transition {current!r} -> {target!r} "
            f"(allowed: {sorted(allowed)})"
        )


def normalize_rel_path(raw: str) -> str:
    """Normalize a relative path to POSIX separators and Unicode NFC."""
    return unicodedata.normalize("NFC", raw.replace("\\", "/").strip("/"))


def validate_safe_rel_path(raw: str) -> str:
    """Validate and normalize a relative path for both POSIX and Windows NTFS."""
    if not raw or "\x00" in raw:
        raise EncodeSecurityError(f"Empty or null-containing path rejected: {raw!r}")
    norm = normalize_rel_path(raw)
    if norm.startswith("/") or (len(norm) >= 2 and norm[1] == ":"):
        raise EncodeSecurityError(f"Absolute path not permitted: {raw!r}")
    parts = norm.split("/")
    for part in parts:
        if not part or part in (".", ".."):
            raise EncodeSecurityError(f"Unsafe path segment {part!r} in {raw!r}")
        if part[-1] in (".", " "):
            raise EncodeSecurityError(f"Windows-incompatible trailing dot/space in {part!r}")
        if any(ord(ch) < 0x20 or ch in FORBIDDEN_WIN_CHARS for ch in part):
            raise EncodeSecurityError(f"Forbidden character in path segment {part!r}")
        stem = part.split(".", 1)[0].upper()
        if stem in WINDOWS_RESERVED_BASENAMES:
            raise EncodeSecurityError(f"Windows reserved filename rejected: {part!r}")
    return norm


def canonical_json_bytes(obj: Any) -> bytes:
    """Encode an object deterministically under ``jcs-subset-v1``."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def sha256_canonical(obj: Any) -> str:
    """Return SHA-256 hex digest of the canonical JSON projection."""
    return hashlib.sha256(canonical_json_bytes(obj)).hexdigest()


@dataclass(frozen=True)
class EncoderCapabilities:
    """Declared runtime capabilities of a concrete encoder adapter."""

    output_formats: tuple[str, ...] = ("avif",)
    supports_alpha: bool = False
    supports_yuv444: bool = False
    supports_10bit: bool = False
    normalizes_exif_orientation: bool = False


@dataclass(frozen=True)
class ToolIdentity:
    """Pinned identity of an external tool recorded in ``encode-plan.json``."""

    tool_id: str
    binary_name: str
    version: str
    executable_sha256: str | None = None
    capabilities: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EncodeProfile:
    """Immutable declarative encoding profile bound to a Quality Gate profile."""

    profile_id: str
    profile_version: str
    gate_profile_id: str
    gate_profile_version: str
    output_format: str
    pix_fmt: str
    crf: int | None
    cpu_used: int | None
    min_savings_pct: str | None  # Decimal string or None (uncalibrated)
    parameters_calibrated: bool
    operational: bool
    lossy: bool = True

    def fingerprint(self) -> str:
        """Compute canonical SHA-256 fingerprint of this profile."""
        return sha256_canonical(asdict(self))


BUILTIN_ENCODE_PROFILES: dict[str, EncodeProfile] = {
    "sdr_default": EncodeProfile(
        profile_id="sdr_default",
        profile_version="1.0",
        gate_profile_id="sdr_default",
        gate_profile_version="1.0",
        output_format="avif",
        pix_fmt="yuv420p",
        crf=25,  # Provisional (~q60 legacy mapping); uncalibrated.
        cpu_used=6,
        min_savings_pct=None,
        parameters_calibrated=False,
        operational=True,
        lossy=True,
    ),
    "screenshot_ui": EncodeProfile(
        profile_id="screenshot_ui",
        profile_version="1.0",
        gate_profile_id="screenshot_ui",
        gate_profile_version="1.0",
        output_format="avif",
        pix_fmt="yuv444p",
        crf=20,  # Provisional; uncalibrated.
        cpu_used=6,
        min_savings_pct=None,
        parameters_calibrated=False,
        operational=True,
        lossy=True,
    ),
    "hdr_strict": EncodeProfile(
        profile_id="hdr_strict",
        profile_version="1.0",
        gate_profile_id="hdr_strict",
        gate_profile_version="1.0",
        output_format="avif",
        pix_fmt="yuv420p10le",
        crf=None,
        cpu_used=None,
        min_savings_pct=None,
        parameters_calibrated=False,
        operational=False,  # Fail-closed until real HEIC 10-bit HDR sample validation.
        lossy=True,
    ),
}


@dataclass(frozen=True)
class MetadataPolicy:
    """Declarative metadata preservation policy applied before final Gate evaluation."""

    copy_exif: bool = True
    copy_gps: bool = True
    copy_xmp: bool = True
    preserve_icc: bool = True


@dataclass(frozen=True)
class EncodePlanItem:
    """Single deterministic item inside ``encode-plan.json``."""

    item_key: str
    asset_id: str
    source_blob_sha256: str
    source_rel_path: str
    target_rel_path: str
    intended_action: Literal["encode", "copy_original"]
    skip_reason: str | None = None


@dataclass(frozen=True)
class EncodePlan:
    """Immutable declarative batch encoding plan (ADR-010 Rev. 4)."""

    plan_schema_version: str
    canonical_version: str
    plan_id: str
    created_at: str
    source_root_volume_id: str
    dest_root_volume_id: str
    encode_profile_id: str
    encode_profile_version: str
    encode_profile_fingerprint_sha256: str
    gate_profile_id: str
    gate_profile_version: str
    gate_profile_fingerprint_sha256: str
    uncalibrated_perceptual_opt_in: bool
    encoder: ToolIdentity
    metadata_tool: ToolIdentity | None
    gate_providers: tuple[ToolIdentity, ...]
    effective_args_template: tuple[str, ...]
    metadata_policy: MetadataPolicy
    collision_policy: str
    items: tuple[EncodePlanItem, ...]
    perceptual_metrics_enabled: bool = False
    perceptual_provider: ToolIdentity | None = None
    plan_fingerprint_sha256: str = ""

    def semantic_projection(self) -> dict[str, Any]:
        """Semantic projection excluding instance metadata (``plan_id``, ``created_at``)."""
        sorted_items = sorted(
            self.items,
            key=lambda it: (
                normalize_rel_path(it.source_rel_path).casefold(),
                it.asset_id,
                it.source_blob_sha256.lower(),
            ),
        )
        return {
            "plan_schema_version": self.plan_schema_version,
            "canonical_version": self.canonical_version,
            "source_root_volume_id": self.source_root_volume_id,
            "dest_root_volume_id": self.dest_root_volume_id,
            "encode_profile_id": self.encode_profile_id,
            "encode_profile_version": self.encode_profile_version,
            "encode_profile_fingerprint_sha256": self.encode_profile_fingerprint_sha256,
            "gate_profile_id": self.gate_profile_id,
            "gate_profile_version": self.gate_profile_version,
            "gate_profile_fingerprint_sha256": self.gate_profile_fingerprint_sha256,
            "uncalibrated_perceptual_opt_in": self.uncalibrated_perceptual_opt_in,
            "encoder": asdict(self.encoder),
            "metadata_tool": asdict(self.metadata_tool) if self.metadata_tool else None,
            "gate_providers": [asdict(p) for p in self.gate_providers],
            "effective_args_template": list(self.effective_args_template),
            "metadata_policy": asdict(self.metadata_policy),
            "collision_policy": self.collision_policy,
            "perceptual_metrics_enabled": self.perceptual_metrics_enabled,
            "perceptual_provider": (
                asdict(self.perceptual_provider) if self.perceptual_provider else None
            ),
            "items": [asdict(it) for it in sorted_items],
        }

    def compute_fingerprint(self) -> str:
        """Compute deterministic semantic fingerprint independent of instance metadata."""
        return sha256_canonical(self.semantic_projection())

    def to_dict(self) -> dict[str, Any]:
        fp = self.plan_fingerprint_sha256 or self.compute_fingerprint()
        data = self.semantic_projection()
        data["plan_id"] = self.plan_id
        data["created_at"] = self.created_at
        data["plan_fingerprint_sha256"] = fp
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EncodePlan:
        enc_raw = data["encoder"]
        meta_raw = data.get("metadata_tool")
        perc_raw = data.get("perceptual_provider")
        plan = cls(
            plan_schema_version=str(data["plan_schema_version"]),
            canonical_version=str(data["canonical_version"]),
            plan_id=str(data["plan_id"]),
            created_at=str(data["created_at"]),
            source_root_volume_id=str(data["source_root_volume_id"]),
            dest_root_volume_id=str(data["dest_root_volume_id"]),
            encode_profile_id=str(data["encode_profile_id"]),
            encode_profile_version=str(data["encode_profile_version"]),
            encode_profile_fingerprint_sha256=str(data["encode_profile_fingerprint_sha256"]),
            gate_profile_id=str(data["gate_profile_id"]),
            gate_profile_version=str(data["gate_profile_version"]),
            gate_profile_fingerprint_sha256=str(data["gate_profile_fingerprint_sha256"]),
            uncalibrated_perceptual_opt_in=bool(data["uncalibrated_perceptual_opt_in"]),
            encoder=ToolIdentity(**enc_raw),
            metadata_tool=ToolIdentity(**meta_raw) if meta_raw else None,
            gate_providers=tuple(ToolIdentity(**p) for p in data.get("gate_providers") or []),
            effective_args_template=tuple(str(x) for x in data.get("effective_args_template") or []),
            metadata_policy=MetadataPolicy(**(data.get("metadata_policy") or {})),
            collision_policy=str(data["collision_policy"]),
            items=tuple(EncodePlanItem(**it) for it in data.get("items") or []),
            perceptual_metrics_enabled=bool(data.get("perceptual_metrics_enabled", False)),
            perceptual_provider=ToolIdentity(**perc_raw) if perc_raw else None,
            plan_fingerprint_sha256=str(data.get("plan_fingerprint_sha256") or ""),
        )
        expected = plan.compute_fingerprint()
        if plan.plan_fingerprint_sha256 and plan.plan_fingerprint_sha256 != expected:
            raise EncodeIntegrityError(
                f"Plan fingerprint mismatch: stored={plan.plan_fingerprint_sha256}, "
                f"computed={expected}."
            )
        return plan


def write_plan_atomic(plan_path: Path, plan: EncodePlan) -> Path:
    """Persist ``encode-plan.json`` atomically with flush + fsync."""
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = plan_path.with_name(f"{plan_path.name}.partial")
    payload = (json.dumps(plan.to_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode(
        "utf-8"
    )
    with tmp.open("wb") as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, plan_path)
    return plan_path


def read_plan(plan_path: Path) -> EncodePlan:
    """Read and validate an ``encode-plan.json`` file."""
    try:
        raw = json.loads(plan_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EncodeIntegrityError(f"Invalid encode plan {plan_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise EncodeIntegrityError(f"Encode plan must be a JSON object: {plan_path}")
    return EncodePlan.from_dict(raw)


def resolve_collisions(
    entries: list[tuple[str, str, str, str]],
) -> dict[str, str]:
    """Resolve destination path collisions deterministically (NFC + casefold + asset_id).

    Each tuple is ``(source_rel_path, asset_id, source_blob_sha256, desired_target_rel_path)``.
    Returns mapping ``asset_id|source_blob_sha256 -> unique_target_rel_path``.
    """
    ordered = sorted(
        entries,
        key=lambda e: (normalize_rel_path(e[0]).casefold(), e[1], e[2].lower()),
    )
    used_keys: set[str] = set()
    resolved: dict[str, str] = {}
    for src_rel, asset_id, src_sha, desired_rel in ordered:
        safe_src = validate_safe_rel_path(src_rel)
        safe_target = validate_safe_rel_path(desired_rel)
        candidate = safe_target
        if candidate.casefold() in used_keys:
            src_ext = Path(safe_src).suffix.lstrip(".").lower() or "dup"
            parent = str(Path(safe_target).parent).replace("\\", "/")
            stem = Path(safe_target).stem
            ext = Path(safe_target).suffix
            base_name = f"{stem}_{src_ext}"
            prefix = "" if parent == "." else f"{parent}/"
            candidate = f"{prefix}{base_name}{ext}"
            counter = 2
            while candidate.casefold() in used_keys:
                candidate = f"{prefix}{base_name}_{counter}{ext}"
                counter += 1
        used_keys.add(candidate.casefold())
        resolved[f"{asset_id}|{src_sha.lower()}"] = candidate
    return resolved


@dataclass(frozen=True)
class EncodeDecision:
    """Final No-Worse-Off decision separating integrity, perceptual, and efficiency."""

    outcome: EncodeOutcome
    integrity_verdict: str
    perceptual_verdict: PerceptualVerdict
    efficiency_verdict: EfficiencyVerdict
    assurance_scope: AssuranceScope
    uncalibrated_perceptual_opt_in: bool
    savings_pct: float | None
    efficiency_basis: str
    reason_codes: tuple[str, ...] = ()


def evaluate_no_worse_off(
    *,
    integrity_verdict: str,
    original_validity: str,
    original_bytes: int,
    candidate_final_bytes: int,
    profile: EncodeProfile,
    uncalibrated_perceptual_opt_in: bool,
) -> EncodeDecision:
    """Apply the ADR-010 No-Worse-Off matrix with binding perceptual opt-in rules."""
    perceptual: PerceptualVerdict = (
        "uncalibrated" if (profile.lossy and not profile.parameters_calibrated) else "not_evaluated"
    )
    if original_bytes <= 0 or original_validity == "invalid":
        return EncodeDecision(
            outcome="review_required",
            integrity_verdict="review_required",
            perceptual_verdict=perceptual,
            efficiency_verdict="neutral",
            assurance_scope="structural_only",
            uncalibrated_perceptual_opt_in=uncalibrated_perceptual_opt_in,
            savings_pct=None,
            efficiency_basis="original_invalid",
            reason_codes=("original_invalid_or_empty",),
        )

    savings_pct = ((original_bytes - candidate_final_bytes) / original_bytes) * 100.0
    if candidate_final_bytes > original_bytes:
        efficiency: EfficiencyVerdict = "worse"
        basis = "negative_delta"
    elif profile.min_savings_pct is not None:
        threshold = float(profile.min_savings_pct)
        efficiency = "beneficial" if savings_pct >= threshold else "neutral"
        basis = f"calibrated_threshold_{profile.min_savings_pct}"
    elif savings_pct > 0.0:
        efficiency = "beneficial"
        basis = "provisional_positive_delta"
    else:
        efficiency = "neutral"
        basis = "zero_delta"

    if integrity_verdict == "rejected":
        return EncodeDecision(
            outcome="gate_rejected",
            integrity_verdict=integrity_verdict,
            perceptual_verdict=perceptual,
            efficiency_verdict=efficiency,
            assurance_scope="structural_only",
            uncalibrated_perceptual_opt_in=uncalibrated_perceptual_opt_in,
            savings_pct=savings_pct,
            efficiency_basis=basis,
            reason_codes=("hard_gate_failed",),
        )
    if integrity_verdict != "passed":
        return EncodeDecision(
            outcome="review_required",
            integrity_verdict=integrity_verdict,
            perceptual_verdict=perceptual,
            efficiency_verdict=efficiency,
            assurance_scope="structural_only",
            uncalibrated_perceptual_opt_in=uncalibrated_perceptual_opt_in,
            savings_pct=savings_pct,
            efficiency_basis=basis,
            reason_codes=("gate_inconclusive_or_unknown",),
        )

    if efficiency in ("neutral", "worse"):
        return EncodeDecision(
            outcome="copied_original",
            integrity_verdict="passed",
            perceptual_verdict=perceptual,
            efficiency_verdict=efficiency,
            assurance_scope="structural_only",
            uncalibrated_perceptual_opt_in=uncalibrated_perceptual_opt_in,
            savings_pct=savings_pct,
            efficiency_basis=basis,
            reason_codes=("insufficient_or_negative_savings",),
        )

    # Binding adjudication §3.1: lossy uncalibrated conversion requires explicit opt-in.
    if profile.lossy and not profile.parameters_calibrated and not uncalibrated_perceptual_opt_in:
        return EncodeDecision(
            outcome="review_required",
            integrity_verdict="passed",
            perceptual_verdict="uncalibrated",
            efficiency_verdict="beneficial",
            assurance_scope="structural_only",
            uncalibrated_perceptual_opt_in=False,
            savings_pct=savings_pct,
            efficiency_basis=basis,
            reason_codes=("uncalibrated_perceptual_opt_in_required",),
        )

    return EncodeDecision(
        outcome="optimized",
        integrity_verdict="passed",
        perceptual_verdict=perceptual,
        efficiency_verdict="beneficial",
        assurance_scope="structural_only",
        uncalibrated_perceptual_opt_in=uncalibrated_perceptual_opt_in,
        savings_pct=savings_pct,
        efficiency_basis=basis,
        reason_codes=(
            ("uncalibrated_perceptual_accepted",)
            if (profile.lossy and not profile.parameters_calibrated)
            else ()
        ),
    )


@dataclass(frozen=True)
class PromotionIntent:
    """Durable intent written BEFORE physical promotion (starts non-cancellable section)."""

    plan_id: str
    item_key: str
    outcome: EncodeOutcome
    expected_final_sha256: str
    candidate_source_path: str
    final_dest_path: str
    dest_temp_path: str | None
    source_volume_id: str
    dest_volume_id: str
    promotion_mode: PromotionMode


@dataclass(frozen=True)
class AdapterEncodeResult:
    """Raw output produced by a concrete ``EncoderAdapter``."""

    exit_code: int
    output_path: Path
    output_bytes: int
    stderr: str = ""
    timed_out: bool = False


class EncoderAdapter(Protocol):
    """Port implemented by concrete external encoder adapters outside Core."""

    def detect(self) -> ToolIdentity | None: ...

    def capabilities(self) -> EncoderCapabilities: ...

    def encode(
        self,
        *,
        source_path: Path,
        dest_partial_path: Path,
        profile: EncodeProfile,
        timeout_seconds: float,
    ) -> AdapterEncodeResult: ...


class MetadataApplier(Protocol):
    """Port implemented by metadata copying adapters outside Core."""

    def detect(self) -> ToolIdentity | None: ...

    def apply_metadata(
        self,
        *,
        source_path: Path,
        target_partial_path: Path,
        policy: MetadataPolicy,
        timeout_seconds: float,
    ) -> None: ...
