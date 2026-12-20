"""Individual Hard Gate rule evaluators with semantic equivalence and fail-closed semantics."""

from __future__ import annotations

from image_encoder.core.quality_gate.contracts import (
    HardGateResult,
    MediaInspectionFact,
    OriginalValidity,
    RequirementLevel,
)


def _has(fact: MediaInspectionFact | None, prop: str) -> bool:
    return fact is not None and prop in fact.supported_properties


def assess_original_validity(orig: MediaInspectionFact | None) -> OriginalValidity:
    """Assess original media validity independently of the candidate (R-03)."""
    if orig is None or not _has(orig, "decode_ok") or orig.decode_ok is None:
        return "uninspectable"
    return "valid" if orig.decode_ok else "corrupt"


def evaluate_rule(
    rule: str,
    requirement: RequirementLevel,
    orig: MediaInspectionFact | None,
    cand: MediaInspectionFact | None,
) -> HardGateResult:
    """Evaluate a single Hard Gate rule without ever turning missing evidence into approval."""
    if requirement == "not_applicable":
        return HardGateResult(rule=rule, requirement=requirement, status="not_applicable")

    if rule == "decode_integrity":
        if not _has(cand, "decode_ok") or cand is None or cand.decode_ok is None:
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        if not cand.decode_ok:
            return HardGateResult(rule, requirement, "fail", "decode_failed_candidate")
        return HardGateResult(rule, requirement, "pass")

    if rule == "dimensions_and_aspect":
        if not (
            _has(orig, "width")
            and _has(orig, "height")
            and _has(cand, "width")
            and _has(cand, "height")
        ):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if None in (orig.width, orig.height, cand.width, cand.height):
            return HardGateResult(rule, requirement, "unknown", "dimensions_unavailable")
        assert orig.width is not None and orig.height is not None
        assert cand.width is not None and cand.height is not None
        same_dims = (orig.width == cand.width and orig.height == cand.height) or (
            orig.width == cand.height and orig.height == cand.width
        )
        if not same_dims:
            return HardGateResult(
                rule, requirement, "fail", "dimensions_mismatch",
                detail=f"{orig.width}x{orig.height} -> {cand.width}x{cand.height}",
            )
        return HardGateResult(rule, requirement, "pass")

    if rule == "effective_orientation":
        # Semantic equivalence (DEC-003): normalized pixels with exif_orientation removed/1 is valid.
        if not (_has(orig, "effective_orientation") and _has(cand, "effective_orientation")):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if orig.effective_orientation is None or cand.effective_orientation is None:
            return HardGateResult(rule, requirement, "unknown", "orientation_unavailable")
        if orig.effective_orientation != cand.effective_orientation:
            return HardGateResult(rule, requirement, "fail", "orientation_mismatch")
        return HardGateResult(rule, requirement, "pass")

    if rule == "exif_datetime_original":
        if not (_has(orig, "has_exif_datetime_original") and _has(cand, "has_exif_datetime_original")):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if orig.has_exif_datetime_original and not cand.has_exif_datetime_original:
            return HardGateResult(rule, requirement, "fail", "required_metadata_missing_datetime")
        return HardGateResult(rule, requirement, "pass")

    if rule == "gps_metadata":
        if not (_has(orig, "has_gps") and _has(cand, "has_gps")):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if orig.has_gps and not cand.has_gps:
            return HardGateResult(rule, requirement, "fail", "required_metadata_missing_gps")
        return HardGateResult(rule, requirement, "pass")

    if rule == "bit_depth":
        if not (_has(orig, "bit_depth") and _has(cand, "bit_depth")):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if orig.bit_depth is None or cand.bit_depth is None:
            return HardGateResult(rule, requirement, "unknown", "bit_depth_unavailable")
        if cand.bit_depth < orig.bit_depth:
            return HardGateResult(
                rule, requirement, "fail", "bit_depth_or_hdr_loss",
                detail=f"{orig.bit_depth}bit -> {cand.bit_depth}bit",
            )
        return HardGateResult(rule, requirement, "pass")

    if rule == "hdr_characteristics":
        if not (_has(orig, "is_hdr") and _has(cand, "is_hdr")):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if orig.is_hdr and not cand.is_hdr:
            return HardGateResult(rule, requirement, "fail", "bit_depth_or_hdr_loss")
        return HardGateResult(rule, requirement, "pass")

    if rule == "color_profile_icc":
        if not (_has(orig, "icc_profile_name") and _has(cand, "icc_profile_name")):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if orig.icc_profile_name and orig.icc_profile_name != cand.icc_profile_name:
            return HardGateResult(
                rule, requirement, "fail", "color_profile_loss",
                detail=f"{orig.icc_profile_name} -> {cand.icc_profile_name}",
            )
        return HardGateResult(rule, requirement, "pass")

    if rule == "live_photo_components":
        if not (_has(orig, "compound_components_present") and _has(cand, "compound_components_present")):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if orig.compound_components_present and not cand.compound_components_present:
            return HardGateResult(rule, requirement, "fail", "compound_component_missing")
        return HardGateResult(rule, requirement, "pass")

    if rule == "motion_photo_video":
        if not (_has(orig, "is_motion_photo") and _has(cand, "is_motion_photo")):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if orig.is_motion_photo and not cand.is_motion_photo:
            return HardGateResult(rule, requirement, "fail", "motion_photo_flattened")
        return HardGateResult(rule, requirement, "pass")

    if rule == "multiframe_animation":
        if not (
            _has(orig, "is_animated")
            and _has(orig, "frame_count")
            and _has(cand, "is_animated")
            and _has(cand, "frame_count")
        ):
            return HardGateResult(rule, requirement, "unknown", "inspector_capability_missing")
        assert orig is not None and cand is not None
        if orig.is_animated and (not cand.is_animated or (cand.frame_count or 0) <= 1):
            return HardGateResult(rule, requirement, "fail", "animation_flattened")
        return HardGateResult(rule, requirement, "pass")

    return HardGateResult(rule, requirement, "unknown", "unknown_rule")
