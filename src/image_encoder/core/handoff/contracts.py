"""Handoff contracts, canonical request fingerprint, and path-confinement guards (ADR-009)."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

HANDOFF_SCHEMA_VERSION = "1.0"
PLUGIN_ID = "image-encoder"
CORE_COMPATIBILITY_RANGE = ">=0.1.0,<1.0.0"
HOST_COMPATIBILITY_RANGE = ">=0.6.0,<2.0.0"

HandoffState = Literal[
    "pending",
    "dispatched",
    "accepted",
    "processing",
    "returned",
    "verified",
    "stale",
    "failed",
    "cancelled",
]

VALID_HANDOFF_TRANSITIONS: dict[HandoffState, frozenset[HandoffState]] = {
    "pending": frozenset({"dispatched", "cancelled", "stale", "failed"}),
    "dispatched": frozenset({"accepted", "processing", "returned", "stale", "failed", "cancelled"}),
    "accepted": frozenset({"processing", "returned", "stale", "failed", "cancelled"}),
    "processing": frozenset({"returned", "stale", "failed", "cancelled"}),
    "returned": frozenset({"verified", "stale", "failed"}),
    "verified": frozenset(),
    "stale": frozenset(),
    "failed": frozenset(),
    "cancelled": frozenset(),
}

UNSUPPORTED_V1_OPS: frozenset[str] = frozenset({"crop", "geometric_crop"})


class HandoffError(ValueError):
    """Raised on invalid handoff schema, illegal transition, or unsupported operation."""


class HandoffConflictError(ValueError):
    """Raised on divergent request fingerprint, mismatched source hash, or stale/overwrite conflict."""


class HandoffSecurityError(ValueError):
    """Raised on path traversal, symlink/junction escape, or return outside allowed root."""


def validate_transition(current: HandoffState, target: HandoffState) -> None:
    """Enforce the ADR-009 handoff state machine."""
    if current == target:
        return
    allowed = VALID_HANDOFF_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise HandoffError(
            f"Illegal handoff state transition {current!r} -> {target!r} "
            f"(allowed: {sorted(allowed)})"
        )


def compute_request_fingerprint(
    *,
    image_encoder_asset_id: str,
    source_blob_sha256: str,
    source_derivation_id: str | None,
    requested_ops: list[str],
    recipe: dict[str, Any] | None,
) -> str:
    """Return canonical SHA-256 fingerprint of a handoff request."""
    canonical = json.dumps(
        {
            "image_encoder_asset_id": image_encoder_asset_id,
            "source_blob_sha256": source_blob_sha256.lower(),
            "source_derivation_id": source_derivation_id,
            "requested_ops": list(requested_ops),
            "recipe": recipe,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def ensure_confined_path(root: Path, candidate: Path) -> Path:
    """Validate that ``candidate`` stays inside ``root`` and is not a symlink/junction escape."""
    if not candidate.exists() and candidate.is_symlink():
        raise HandoffSecurityError(f"Symlink path not permitted: {candidate}")
    # Reject explicit symlinks on Windows/POSIX.
    if candidate.is_symlink():
        raise HandoffSecurityError(f"Symlink path not permitted: {candidate}")
    # Reject Windows NTFS junctions/reparse points when exposed by os.stat/lstat.
    if os.name == "nt" and candidate.exists():
        st = os.lstat(candidate)
        file_attrs = getattr(st, "st_file_attributes", 0)
        reparse_flag = 0x0400  # FILE_ATTRIBUTE_REPARSE_POINT
        if file_attrs & reparse_flag:
            raise HandoffSecurityError(f"Reparse point/junction not permitted: {candidate}")

    resolved_root = root.resolve()
    resolved_cand = candidate.resolve()
    if resolved_cand != resolved_root and resolved_root not in resolved_cand.parents:
        raise HandoffSecurityError(
            f"Path escapes authorized root: {candidate} (root={root})"
        )
    return resolved_cand


@dataclass
class HandoffReturn:
    """Optional return fields emitted by image-rotation or its host adapter."""

    edit_session_id: str | None = None
    source_blob_sha256_echo: str | None = None
    image_rotation_asset_id: str | None = None
    result_blob_sha256: str | None = None
    result_rel_path: str | None = None
    tool: str = "image-rotation"
    tool_version: str | None = None
    operations_applied: list[str] = field(default_factory=list)
    lossless: bool | None = None
    fallback_reason: str | None = None
    error: str | None = None
    returned_at: str | None = None


@dataclass
class HandoffManifest:
    """Durable, forward-compatible ``handoff.json`` (schema 1.0) for a single exclusive request."""

    schema_version: str
    request_id: str
    request_fingerprint: str
    image_encoder_asset_id: str
    source_blob_sha256: str
    source_rel_path: str
    requested_ops: list[str]
    state: HandoffState
    created_at: str
    updated_at: str
    image_rotation_asset_id: str | None = None
    source_derivation_id: str | None = None
    edit_session_id: str | None = None
    recipe: dict[str, Any] | None = None
    hints: dict[str, Any] = field(default_factory=dict)
    result_derivation_id: str | None = None
    gate_evaluation_id: str | None = None
    gate_integrity_verdict: str | None = None
    return_info: HandoffReturn = field(default_factory=HandoffReturn)
    extra_fields: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialize preserving any unknown forward-compatible fields."""
        base: dict[str, Any] = dict(self.extra_fields)
        base.update(
            {
                "schema_version": self.schema_version,
                "request_id": self.request_id,
                "request_fingerprint": self.request_fingerprint,
                "image_encoder_asset_id": self.image_encoder_asset_id,
                "image_rotation_asset_id": self.image_rotation_asset_id,
                "source_blob_sha256": self.source_blob_sha256,
                "source_derivation_id": self.source_derivation_id,
                "source_rel_path": self.source_rel_path,
                "edit_session_id": self.edit_session_id,
                "requested_ops": list(self.requested_ops),
                "recipe": self.recipe,
                "hints": dict(self.hints),
                "state": self.state,
                "result_derivation_id": self.result_derivation_id,
                "gate_evaluation_id": self.gate_evaluation_id,
                "gate_integrity_verdict": self.gate_integrity_verdict,
                "return": asdict(self.return_info),
                "created_at": self.created_at,
                "updated_at": self.updated_at,
            }
        )
        return base

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> HandoffManifest:
        known = {
            "schema_version",
            "request_id",
            "request_fingerprint",
            "image_encoder_asset_id",
            "image_rotation_asset_id",
            "source_blob_sha256",
            "source_derivation_id",
            "source_rel_path",
            "edit_session_id",
            "requested_ops",
            "recipe",
            "hints",
            "state",
            "result_derivation_id",
            "gate_evaluation_id",
            "gate_integrity_verdict",
            "return",
            "created_at",
            "updated_at",
        }
        extras = {k: v for k, v in data.items() if k not in known}
        ret_raw = data.get("return") or {}
        ret = HandoffReturn(
            edit_session_id=ret_raw.get("edit_session_id"),
            source_blob_sha256_echo=ret_raw.get("source_blob_sha256_echo"),
            image_rotation_asset_id=ret_raw.get("image_rotation_asset_id"),
            result_blob_sha256=ret_raw.get("result_blob_sha256"),
            result_rel_path=ret_raw.get("result_rel_path"),
            tool=str(ret_raw.get("tool") or "image-rotation"),
            tool_version=ret_raw.get("tool_version"),
            operations_applied=list(ret_raw.get("operations_applied") or []),
            lossless=ret_raw.get("lossless"),
            fallback_reason=ret_raw.get("fallback_reason"),
            error=ret_raw.get("error"),
            returned_at=ret_raw.get("returned_at"),
        )
        return cls(
            schema_version=str(data["schema_version"]),
            request_id=str(data["request_id"]),
            request_fingerprint=str(data["request_fingerprint"]),
            image_encoder_asset_id=str(data["image_encoder_asset_id"]),
            image_rotation_asset_id=data.get("image_rotation_asset_id"),
            source_blob_sha256=str(data["source_blob_sha256"]),
            source_derivation_id=data.get("source_derivation_id"),
            source_rel_path=str(data["source_rel_path"]),
            edit_session_id=data.get("edit_session_id"),
            requested_ops=list(data.get("requested_ops") or []),
            recipe=data.get("recipe"),
            hints=dict(data.get("hints") or {}),
            state=data["state"],
            result_derivation_id=data.get("result_derivation_id"),
            gate_evaluation_id=data.get("gate_evaluation_id"),
            gate_integrity_verdict=data.get("gate_integrity_verdict"),
            return_info=ret,
            created_at=str(data["created_at"]),
            updated_at=str(data["updated_at"]),
            extra_fields=extras,
        )


def write_manifest_atomic(manifest_path: Path, manifest: HandoffManifest) -> Path:
    """Persist ``handoff.json`` atomically with flush + fsync."""
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = manifest_path.with_name(f"{manifest_path.name}.partial")
    payload = (json.dumps(manifest.to_dict(), indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode(
        "utf-8"
    )
    with tmp.open("wb") as fh:
        fh.write(payload)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, manifest_path)
    return manifest_path


def read_manifest(manifest_path: Path) -> HandoffManifest:
    """Read and validate a ``handoff.json`` manifest preserving unknown fields."""
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HandoffError(f"Invalid handoff manifest {manifest_path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise HandoffError(f"Handoff manifest must be a JSON object: {manifest_path}")
    if raw.get("schema_version") != HANDOFF_SCHEMA_VERSION:
        raise HandoffError(f"Unsupported handoff schema_version: {raw.get('schema_version')!r}")
    return HandoffManifest.from_dict(raw)
