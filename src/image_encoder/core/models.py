"""Core domain models and orthogonal lifecycle state definitions (ADR-002)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

AssetKind = Literal["still", "live_photo", "motion_photo", "animated", "video", "other"]
ComponentRole = Literal["primary", "live_video", "sidecar"]
DerivationKind = Literal["edited", "optimized"]
LinkState = Literal["active", "missing", "moved", "purged"]

IngestStatus = Literal["discovered", "staging", "staged", "failed_transient", "corrupt"]
DedupStatus = Literal[
    "unique",
    "exact_dup",
    "sibling_dup",
    "near_dup_pending",
    "reviewed_keep",
    "reviewed_drop",
]
EditStatus = Literal["none", "queued_handoff", "in_edit", "edited_returned"]
EncodeStatus = Literal["pending", "skipped_smart", "skipped_protected", "encoded", "failed"]
GateStatus = Literal["pending", "approved", "gate_rejected", "copied_original"]
RetentionStatus = Literal["active_local", "archived_shard", "verified_for_purge", "purged_local"]
IngestOpState = Literal[
    "pending",
    "staging",
    "staged",
    "promoting",
    "completed",
    "failed_transient",
    "failed_corrupt",
    "source_changed",
    "conflict",
]
ReconcileClassification = Literal[
    "unchanged",
    "additional_copy",
    "probable_move",
    "new_volume_location",
    "missing_confirmed",
    "unknown_incomplete_scan",
]
DedupLevel = Literal["L1_exact", "L2_cross_format", "L3_perceptual"]
DedupDecision = Literal["pending_review", "confirmed_same", "confirmed_distinct", "keep_both"]


@dataclass(frozen=True)
class BlobRecord:
    """Immutable binary media object identified solely by full content_sha256."""

    content_sha256: str
    size_bytes: int
    partial_sha256: str  # Candidate-filter fingerprint only; never used as identity.
    format: str
    created_at: str
    width: int | None = None
    height: int | None = None
    bit_depth: int | None = None
    is_hdr: bool = False
    icc_name: str | None = None
    is_motion_photo: bool = False
    is_animated: bool = False


@dataclass(frozen=True)
class AssetRecord:
    """Logical media asset identified by an RFC 9562 UUIDv7 asset_id."""

    asset_id: str
    kind: AssetKind
    created_at: str
    updated_at: str
    ingest_status: IngestStatus = "discovered"
    dedup_status: DedupStatus = "unique"
    edit_status: EditStatus = "none"
    encode_status: EncodeStatus = "pending"
    gate_status: GateStatus = "pending"
    retention_status: RetentionStatus = "active_local"


@dataclass(frozen=True)
class AssetComponentRecord:
    """Links an immutable Blob to a logical Asset (e.g., HEIC + MOV Live Photo pair)."""

    asset_id: str
    content_sha256: str
    role: ComponentRole


@dataclass(frozen=True)
class DerivationRecord:
    """Directed provenance edge (parent_blob_sha256 -> child_blob_sha256) in the DAG."""

    derivation_id: str
    asset_id: str
    parent_blob_sha256: str
    child_blob_sha256: str
    kind: DerivationKind
    tool: str
    recipe_json: str
    gate_result_json: str
    created_at: str
    tool_version: str | None = None
    fallback_reason: str | None = None


@dataclass(frozen=True)
class LocationRecord:
    """Mutable observed location identified by (volume_guid, relative_path)."""

    content_sha256: str
    volume_guid: str
    relative_path: str
    mtime_ns: int
    last_seen_at: str
    link_state: LinkState = "active"
    mount_alias: str | None = None
    location_id: int | None = None


@dataclass(frozen=True)
class ArchiveShardRecord:
    """Immutable cold-archive shard receipt (e.g., ~300 MB ZIP stored on TeraBox)."""

    shard_filename: str
    shard_sha256: str
    size_bytes: int
    entry_count: int
    destination: str
    uploaded_at: str | None = None
    verified_at: str | None = None


@dataclass(frozen=True)
class ArchiveEntryRecord:
    """Maps an archived Asset/Blob directly to its entry path inside a shard."""

    shard_filename: str
    asset_id: str
    content_sha256: str
    entry_path: str
