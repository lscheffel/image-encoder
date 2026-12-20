"""Immutable, versioned declarative Quality Gate profiles with canonical SHA-256 (Q3, R-01)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

from image_encoder.core.quality_gate.contracts import (
    HARD_GATE_RULES,
    ProfileOrEvaluationContractError,
    RequirementLevel,
)


@dataclass(frozen=True)
class EvaluationProfile:
    """Declarative, immutable policy mapping every Hard Gate rule to a requirement level.

    Perceptual thresholds, ΔE tolerances, and default ``min_savings_pct`` remain ``None``
    until empirically calibrated (ADR-001 FROZEN).
    """

    profile_id: str
    profile_version: str
    description: str
    rules: dict[str, RequirementLevel]
    min_savings_pct: float | None = None
    perceptual_thresholds: dict[str, float] | None = None

    def __post_init__(self) -> None:
        missing = set(HARD_GATE_RULES) - set(self.rules.keys())
        extra = set(self.rules.keys()) - set(HARD_GATE_RULES)
        if missing or extra:
            raise ProfileOrEvaluationContractError(
                f"Profile {self.profile_id}@{self.profile_version} rule mismatch: "
                f"missing={sorted(missing)}, extra={sorted(extra)}"
            )

    def to_canonical_dict(self) -> dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "profile_version": self.profile_version,
            "description": self.description,
            "rules": dict(sorted(self.rules.items())),
            "min_savings_pct": self.min_savings_pct,
            "perceptual_thresholds": self.perceptual_thresholds,
        }

    def fingerprint_sha256(self) -> str:
        """Return canonical SHA-256 digest of this exact profile definition (R-01)."""
        payload = json.dumps(
            self.to_canonical_dict(),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


BUILTIN_PROFILES: dict[tuple[str, str], EvaluationProfile] = {
    ("sdr_default", "1.0"): EvaluationProfile(
        profile_id="sdr_default",
        profile_version="1.0",
        description="Standard SDR photos: preserve integrity, geometry, orientation, and capture date.",
        rules={
            "decode_integrity": "required",
            "dimensions_and_aspect": "required",
            "effective_orientation": "required",
            "exif_datetime_original": "required",
            "gps_metadata": "optional",
            "bit_depth": "optional",
            "hdr_characteristics": "not_applicable",
            "color_profile_icc": "optional",
            "live_photo_components": "not_applicable",
            "motion_photo_video": "not_applicable",
            "multiframe_animation": "not_applicable",
        },
    ),
    ("hdr_strict", "1.0"): EvaluationProfile(
        profile_id="hdr_strict",
        profile_version="1.0",
        description="HDR/10-bit/Display P3 photos: strict color, bit-depth, HDR, EXIF, and GPS preservation.",
        rules={
            "decode_integrity": "required",
            "dimensions_and_aspect": "required",
            "effective_orientation": "required",
            "exif_datetime_original": "required",
            "gps_metadata": "required",
            "bit_depth": "required",
            "hdr_characteristics": "required",
            "color_profile_icc": "required",
            "live_photo_components": "optional",
            "motion_photo_video": "optional",
            "multiframe_animation": "not_applicable",
        },
    ),
    ("screenshot_ui", "1.0"): EvaluationProfile(
        profile_id="screenshot_ui",
        profile_version="1.0",
        description=(
            "Screenshots and UI captures: preserve decode, geometry, orientation, and crisp legibility."
        ),
        rules={
            "decode_integrity": "required",
            "dimensions_and_aspect": "required",
            "effective_orientation": "required",
            "exif_datetime_original": "optional",
            "gps_metadata": "not_applicable",
            "bit_depth": "optional",
            "hdr_characteristics": "not_applicable",
            "color_profile_icc": "optional",
            "live_photo_components": "not_applicable",
            "motion_photo_video": "not_applicable",
            "multiframe_animation": "not_applicable",
        },
    ),
    ("compound_protected", "1.0"): EvaluationProfile(
        profile_id="compound_protected",
        profile_version="1.0",
        description="Live Photos, Motion Photos, animated GIF/WebP, and multiframe HEIF: forbid flattening.",
        rules={
            "decode_integrity": "required",
            "dimensions_and_aspect": "required",
            "effective_orientation": "required",
            "exif_datetime_original": "required",
            "gps_metadata": "optional",
            "bit_depth": "optional",
            "hdr_characteristics": "optional",
            "color_profile_icc": "optional",
            "live_photo_components": "required",
            "motion_photo_video": "required",
            "multiframe_animation": "required",
        },
    ),
}


def get_profile(profile_id: str, profile_version: str = "1.0") -> EvaluationProfile:
    """Resolve an immutable built-in profile by ``(profile_id, profile_version)``."""
    key = (profile_id, profile_version)
    if key not in BUILTIN_PROFILES:
        raise ProfileOrEvaluationContractError(f"Unknown profile: {profile_id}@{profile_version}")
    return BUILTIN_PROFILES[key]


def list_builtin_profiles() -> list[EvaluationProfile]:
    """Return all built-in profiles in deterministic order."""
    return [BUILTIN_PROFILES[k] for k in sorted(BUILTIN_PROFILES)]
