"""Three-level non-destructive deduplication evidence engine (Phase 3C).

Design invariants:
- P3C-01: Binary identity (L1 SHA-256), cross-format candidacy (L2), and visual
  similarity (L3 pHash) are distinct concepts. Dedup NEVER merges Assets or deletes
  Locations/provenance.
- P3C-02: Every candidate stores explainable ``signals_json``, ``algorithm_version``,
  and ``params_json`` for reproducibility.
- P3C-03: Dynamic/compound media (Live Photos, Motion Photos, animated GIF/WebP,
  multiframe HEIF) are protected; incomplete Live Photos are explicitly flagged.
- P3C-04: Core remains zero-dependency. Perceptual hashing is injected via the
  optional ``PerceptualHashAdapter`` protocol.
- P3C-05: Zero destructive filesystem actions. Output is strictly evidence in SQLite.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from image_encoder.core.models import DedupDecision, DedupLevel
from image_encoder.persistence.database import CatalogDatabase

L1_ALGO_VERSION = "l1-sha256-v1"
L2_ALGO_VERSION = "l2-cross-format-v1"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def canonical_pair(asset_x: str, asset_y: str) -> tuple[str, str]:
    """Return deterministically ordered ``(asset_a, asset_b)`` with ``asset_a < asset_b``."""
    if asset_x == asset_y:
        raise ValueError(f"Cannot create dedup candidate comparing an asset with itself: {asset_x}")
    return (asset_x, asset_y) if asset_x < asset_y else (asset_y, asset_x)


def make_candidate_id(level: DedupLevel, asset_a: str, asset_b: str, algorithm_version: str) -> str:
    """Return deterministic primary key so re-running dedup is idempotent."""
    raw = f"{level}|{asset_a}|{asset_b}|{algorithm_version}".encode()
    return hashlib.sha256(raw).hexdigest()


def hamming_distance(hex_a: str, hex_b: str) -> int:
    """Compute exact Hamming distance between two equal-length hex hash strings."""
    if len(hex_a) != len(hex_b):
        raise ValueError(f"Hash length mismatch: {len(hex_a)} != {len(hex_b)}")
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


@dataclass(frozen=True)
class PerceptualHashResult:
    """Output emitted by an optional perceptual hash adapter."""

    algorithm: str
    algorithm_version: str
    hash_hex: str
    decode_method: str
    params: dict[str, Any]


class PerceptualHashAdapter(Protocol):
    """Optional adapter protocol keeping visual libraries out of core runtime deps (P3C-04)."""

    @property
    def algorithm(self) -> str: ...

    @property
    def algorithm_version(self) -> str: ...

    def compute(self, path: Path) -> PerceptualHashResult: ...


@dataclass(frozen=True)
class AssetDedupMetadata:
    """Optional read-only metadata signals attached to an Asset for L2/L3 candidacy."""

    asset_id: str
    basename_norm: str | None = None
    capture_time_iso: str | None = None
    camera_model: str | None = None
    exif_orientation: int | None = None
    decoded_pixel_sha256: str | None = None
    incomplete_reason: str | None = None


@dataclass(frozen=True)
class DedupCandidateRecord:
    """Persisted pairwise deduplication candidate with explainable signals."""

    candidate_id: str
    level: DedupLevel
    asset_a: str
    asset_b: str
    blob_a: str
    blob_b: str
    signals: dict[str, Any]
    algorithm_version: str
    params: dict[str, Any]
    decision: DedupDecision
    notes: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class PairwiseClusterSummary:
    """Explicit pairwise cluster view avoiding false transitive equivalence."""

    asset_ids: tuple[str, ...]
    edges: tuple[tuple[str, str, int], ...]  # (asset_a, asset_b, hamming_distance)
    is_complete_clique: bool


@dataclass(frozen=True)
class DedupScanSummary:
    """Counts produced by a non-destructive deduplication scan."""

    l1_exact_candidates: int
    l2_cross_format_candidates: int
    l3_perceptual_candidates: int
    incomplete_live_photos: int


class DedupEngine:
    """Non-destructive L1/L2/L3 deduplication evidence collector backed by SQLite."""

    def __init__(self, db: CatalogDatabase) -> None:
        self._db = db

    @property
    def _conn(self) -> sqlite3.Connection:
        return self._db.connection

    def upsert_asset_metadata(self, meta: AssetDedupMetadata) -> None:
        """Persist optional metadata signals used to explain L2/L3 candidates."""
        now = _utc_now()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO asset_dedup_metadata (
                    asset_id, basename_norm, capture_time_iso, camera_model,
                    exif_orientation, decoded_pixel_sha256, incomplete_reason, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(asset_id) DO UPDATE SET
                    basename_norm = excluded.basename_norm,
                    capture_time_iso = excluded.capture_time_iso,
                    camera_model = excluded.camera_model,
                    exif_orientation = excluded.exif_orientation,
                    decoded_pixel_sha256 = excluded.decoded_pixel_sha256,
                    incomplete_reason = excluded.incomplete_reason,
                    updated_at = excluded.updated_at
                """,
                (
                    meta.asset_id,
                    meta.basename_norm.lower() if meta.basename_norm else None,
                    meta.capture_time_iso,
                    meta.camera_model,
                    meta.exif_orientation,
                    meta.decoded_pixel_sha256,
                    meta.incomplete_reason,
                    now,
                ),
            )

    def store_perceptual_hash(self, content_sha256: str, result: PerceptualHashResult) -> None:
        """Store a reproducible perceptual hash for a Blob (idempotent)."""
        now = _utc_now()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO asset_perceptual_hashes (
                    content_sha256, algorithm, algorithm_version,
                    hash_hex, decode_method, params_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(content_sha256, algorithm, algorithm_version) DO UPDATE SET
                    hash_hex = excluded.hash_hex,
                    decode_method = excluded.decode_method,
                    params_json = excluded.params_json
                """,
                (
                    content_sha256,
                    result.algorithm,
                    result.algorithm_version,
                    result.hash_hex.lower(),
                    result.decode_method,
                    json.dumps(result.params, sort_keys=True),
                    now,
                ),
            )

    def _upsert_candidate(
        self,
        *,
        level: DedupLevel,
        asset_x: str,
        asset_y: str,
        blob_x: str,
        blob_y: str,
        signals: dict[str, Any],
        algorithm_version: str,
        params: dict[str, Any],
    ) -> str:
        """Insert or refresh signals while NEVER overwriting a prior human ``decision``."""
        asset_a, asset_b = canonical_pair(asset_x, asset_y)
        blob_a, blob_b = (blob_x, blob_y) if asset_a == asset_x else (blob_y, blob_x)
        cid = make_candidate_id(level, asset_a, asset_b, algorithm_version)
        now = _utc_now()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO dedup_candidates (
                    candidate_id, level, asset_a, asset_b, blob_a, blob_b,
                    signals_json, algorithm_version, params_json,
                    decision, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_review', NULL, ?, ?)
                ON CONFLICT(candidate_id) DO UPDATE SET
                    blob_a = excluded.blob_a,
                    blob_b = excluded.blob_b,
                    signals_json = excluded.signals_json,
                    params_json = excluded.params_json,
                    updated_at = excluded.updated_at
                """,
                (
                    cid,
                    level,
                    asset_a,
                    asset_b,
                    blob_a,
                    blob_b,
                    json.dumps(signals, ensure_ascii=False, sort_keys=True),
                    algorithm_version,
                    json.dumps(params, ensure_ascii=False, sort_keys=True),
                    now,
                    now,
                ),
            )
        return cid

    def record_human_decision(
        self,
        candidate_id: str,
        decision: DedupDecision,
        *,
        notes: str | None = None,
    ) -> None:
        """Record an explicit human review decision without touching files or Assets."""
        now = _utc_now()
        with self._conn:
            cur = self._conn.execute(
                """
                UPDATE dedup_candidates
                SET decision = ?, notes = ?, updated_at = ?
                WHERE candidate_id = ?
                """,
                (decision, notes, now, candidate_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Unknown candidate_id: {candidate_id}")

    def list_candidates(
        self,
        *,
        level: DedupLevel | None = None,
        decision: DedupDecision | None = None,
    ) -> list[DedupCandidateRecord]:
        clauses: list[str] = []
        args: list[str] = []
        if level is not None:
            clauses.append("level = ?")
            args.append(level)
        if decision is not None:
            clauses.append("decision = ?")
            args.append(decision)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM dedup_candidates {where} ORDER BY level, asset_a, asset_b",
            args,
        ).fetchall()
        return [_row_to_candidate(r) for r in rows]

    def flag_incomplete_live_photos(self) -> list[str]:
        """Flag Live Photo Assets missing their companion ``live_video`` component (P3C-03)."""
        rows = self._conn.execute(
            """
            SELECT a.asset_id,
                   SUM(CASE WHEN c.role = 'live_video' THEN 1 ELSE 0 END) AS video_count
            FROM assets a
            LEFT JOIN asset_components c ON c.asset_id = a.asset_id
            WHERE a.kind = 'live_photo'
            GROUP BY a.asset_id
            HAVING video_count = 0
            """
        ).fetchall()
        flagged: list[str] = []
        now = _utc_now()
        with self._conn:
            for r in rows:
                aid = str(r["asset_id"])
                flagged.append(aid)
                self._conn.execute(
                    """
                    INSERT INTO asset_dedup_metadata (asset_id, incomplete_reason, updated_at)
                    VALUES (?, 'live_photo_missing_component', ?)
                    ON CONFLICT(asset_id) DO UPDATE SET
                        incomplete_reason = 'live_photo_missing_component',
                        updated_at = excluded.updated_at
                    """,
                    (aid, now),
                )
        return flagged

    def _load_primary_asset_views(self) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT
                a.asset_id,
                a.kind,
                b.content_sha256,
                b.format,
                b.width,
                b.height,
                b.icc_name,
                b.is_motion_photo,
                b.is_animated,
                m.basename_norm,
                m.capture_time_iso,
                m.camera_model,
                m.exif_orientation,
                m.decoded_pixel_sha256,
                m.incomplete_reason
            FROM assets a
            JOIN asset_components c
              ON c.asset_id = a.asset_id AND c.role = 'primary'
            JOIN blobs b
              ON b.content_sha256 = c.content_sha256
            LEFT JOIN asset_dedup_metadata m
              ON m.asset_id = a.asset_id
            ORDER BY a.asset_id
            """
        ).fetchall()
        return [dict(r) for r in rows]

    def run_l1_exact(self) -> int:
        """Detect distinct Assets sharing the exact same primary ``content_sha256``."""
        views = self._load_primary_asset_views()
        by_sha: dict[str, list[dict[str, Any]]] = {}
        for v in views:
            by_sha.setdefault(str(v["content_sha256"]), []).append(v)

        count = 0
        for sha, group in by_sha.items():
            if len(group) < 2:
                continue
            loc_rows = self._conn.execute(
                "SELECT volume_guid, relative_path, link_state FROM locations WHERE content_sha256 = ? "
                "ORDER BY volume_guid, relative_path",
                (sha,),
            ).fetchall()
            locations = [
                f"{r['volume_guid']}:{r['relative_path']}({r['link_state']})" for r in loc_rows
            ]
            for i in range(len(group)):
                for j in range(i + 1, len(group)):
                    va, vb = group[i], group[j]
                    self._upsert_candidate(
                        level="L1_exact",
                        asset_x=str(va["asset_id"]),
                        asset_y=str(vb["asset_id"]),
                        blob_x=sha,
                        blob_y=sha,
                        signals={
                            "same_sha256": True,
                            "content_sha256": sha,
                            "location_count": len(locations),
                            "locations": locations,
                            "dynamic_protected": bool(
                                va["kind"] in ("live_photo", "motion_photo", "animated")
                                or vb["kind"] in ("live_photo", "motion_photo", "animated")
                            ),
                        },
                        algorithm_version=L1_ALGO_VERSION,
                        params={},
                    )
                    count += 1
        return count

    def run_l2_cross_format(self, *, max_time_delta_s: float = 2.0) -> int:
        """Detect cross-format sibling candidates with explainable combined signals.

        Never treats basename or capture time alone as logical identity.
        """
        views = self._load_primary_asset_views()
        params = {"max_time_delta_s": max_time_delta_s}
        count = 0

        for i in range(len(views)):
            for j in range(i + 1, len(views)):
                va, vb = views[i], views[j]
                if va["content_sha256"] == vb["content_sha256"]:
                    continue
                if str(va["format"]).lower() == str(vb["format"]).lower():
                    continue

                base_a = va["basename_norm"]
                base_b = vb["basename_norm"]
                basename_match = bool(base_a and base_b and base_a == base_b)

                dims_match = bool(
                    va["width"] is not None
                    and vb["width"] is not None
                    and va["height"] is not None
                    and vb["height"] is not None
                    and (
                        (va["width"] == vb["width"] and va["height"] == vb["height"])
                        or (va["width"] == vb["height"] and va["height"] == vb["width"])
                    )
                )

                time_delta_s = _parse_time_delta_s(va["capture_time_iso"], vb["capture_time_iso"])
                time_close = time_delta_s is not None and time_delta_s <= max_time_delta_s

                pix_a = va["decoded_pixel_sha256"]
                pix_b = vb["decoded_pixel_sha256"]
                pixel_match = bool(pix_a and pix_b and pix_a == pix_b)

                device_match = bool(
                    va["camera_model"] and vb["camera_model"] and va["camera_model"] == vb["camera_model"]
                )
                icc_match = bool(va["icc_name"] and vb["icc_name"] and va["icc_name"] == vb["icc_name"])

                # Require genuine corroboration — never claim equivalence from basename alone if
                # dimensions or capture timestamps actively contradict each other.
                contradictory_dims = (
                    va["width"] is not None and vb["width"] is not None and not dims_match
                )
                contradictory_time = time_delta_s is not None and time_delta_s > max_time_delta_s
                if pixel_match or (time_close and dims_match) or (
                    basename_match and not contradictory_dims and not contradictory_time
                ):
                    self._upsert_candidate(
                        level="L2_cross_format",
                        asset_x=str(va["asset_id"]),
                        asset_y=str(vb["asset_id"]),
                        blob_x=str(va["content_sha256"]),
                        blob_y=str(vb["content_sha256"]),
                        signals={
                            "same_sha256": False,
                            "format_pair": sorted([str(va["format"]).lower(), str(vb["format"]).lower()]),
                            "basename_match": basename_match,
                            "dimensions_match": dims_match,
                            "capture_time_delta_s": time_delta_s,
                            "device_match": device_match,
                            "icc_match": icc_match,
                            "decoded_pixel_match": pixel_match,
                            "exif_orientations": [va["exif_orientation"], vb["exif_orientation"]],
                            "dynamic_protected": bool(
                                va["kind"] in ("live_photo", "motion_photo", "animated")
                                or vb["kind"] in ("live_photo", "motion_photo", "animated")
                                or va["is_motion_photo"]
                                or vb["is_motion_photo"]
                                or va["is_animated"]
                                or vb["is_animated"]
                            ),
                        },
                        algorithm_version=L2_ALGO_VERSION,
                        params=params,
                    )
                    count += 1
        return count

    def run_l3_perceptual(
        self,
        *,
        algorithm: str,
        algorithm_version: str,
        max_hamming_distance: int,
    ) -> int:
        """Emit pairwise L3 visual similarity candidates using an explicit caller threshold.

        Does NOT perform transitive connected-components chaining (A~B, B~C never implies A~C).
        """
        if max_hamming_distance < 0:
            raise ValueError("max_hamming_distance must be >= 0.")

        views = self._load_primary_asset_views()
        hash_rows = self._conn.execute(
            """
            SELECT content_sha256, hash_hex, decode_method, params_json
            FROM asset_perceptual_hashes
            WHERE algorithm = ? AND algorithm_version = ?
            """,
            (algorithm, algorithm_version),
        ).fetchall()
        hash_map = {str(r["content_sha256"]): r for r in hash_rows}

        params = {
            "algorithm": algorithm,
            "algorithm_version": algorithm_version,
            "max_hamming_distance": max_hamming_distance,
        }
        algo_ver_tag = f"l3-{algorithm}-{algorithm_version}"
        count = 0

        for i in range(len(views)):
            for j in range(i + 1, len(views)):
                va, vb = views[i], views[j]
                sha_a = str(va["content_sha256"])
                sha_b = str(vb["content_sha256"])
                if sha_a == sha_b:
                    continue
                ha = hash_map.get(sha_a)
                hb = hash_map.get(sha_b)
                if ha is None or hb is None:
                    continue
                dist = hamming_distance(str(ha["hash_hex"]), str(hb["hash_hex"]))
                if dist <= max_hamming_distance:
                    time_delta_s = _parse_time_delta_s(va["capture_time_iso"], vb["capture_time_iso"])
                    dims_match = bool(
                        va["width"] is not None
                        and vb["width"] is not None
                        and va["height"] is not None
                        and vb["height"] is not None
                        and va["width"] == vb["width"]
                        and va["height"] == vb["height"]
                    )
                    self._upsert_candidate(
                        level="L3_perceptual",
                        asset_x=str(va["asset_id"]),
                        asset_y=str(vb["asset_id"]),
                        blob_x=sha_a,
                        blob_y=sha_b,
                        signals={
                            "perceptual_distance": dist,
                            "algorithm": algorithm,
                            "decode_method": str(ha["decode_method"]),
                            "dimensions_match": dims_match,
                            "capture_time_delta_s": time_delta_s,
                            "icc_match": bool(
                                va["icc_name"] and vb["icc_name"] and va["icc_name"] == vb["icc_name"]
                            ),
                            "dynamic_protected": bool(
                                va["kind"] in ("live_photo", "motion_photo", "animated")
                                or vb["kind"] in ("live_photo", "motion_photo", "animated")
                                or va["is_motion_photo"]
                                or vb["is_motion_photo"]
                                or va["is_animated"]
                                or vb["is_animated"]
                            ),
                        },
                        algorithm_version=algo_ver_tag,
                        params=params,
                    )
                    count += 1
        return count

    def build_pairwise_clusters(self, *, level: DedupLevel = "L3_perceptual") -> list[PairwiseClusterSummary]:
        """Group L3 candidates for review while explicitly flagging non-clique chains."""
        cands = self.list_candidates(level=level)
        if not cands:
            return []

        adj: dict[str, set[str]] = {}
        edge_dist: dict[tuple[str, str], int] = {}
        for c in cands:
            adj.setdefault(c.asset_a, set()).add(c.asset_b)
            adj.setdefault(c.asset_b, set()).add(c.asset_a)
            dist = int(c.signals.get("perceptual_distance", 0))
            edge_dist[(c.asset_a, c.asset_b)] = dist

        visited: set[str] = set()
        clusters: list[PairwiseClusterSummary] = []
        for node in sorted(adj):
            if node in visited:
                continue
            stack = [node]
            comp: set[str] = set()
            while stack:
                cur = stack.pop()
                if cur in comp:
                    continue
                comp.add(cur)
                stack.extend(adj[cur] - comp)
            visited |= comp
            ordered = tuple(sorted(comp))
            edges = tuple(
                (a, b, edge_dist[(a, b)])
                for (a, b) in sorted(edge_dist)
                if a in comp and b in comp
            )
            n = len(ordered)
            expected_clique_edges = n * (n - 1) // 2
            clusters.append(
                PairwiseClusterSummary(
                    asset_ids=ordered,
                    edges=edges,
                    is_complete_clique=(len(edges) == expected_clique_edges),
                )
            )
        return clusters

    def run_all(
        self,
        *,
        max_time_delta_s: float = 2.0,
        perceptual_algorithm: str | None = None,
        perceptual_algorithm_version: str | None = None,
        max_hamming_distance: int | None = None,
    ) -> DedupScanSummary:
        """Run L1, L2, optional L3, and Live Photo completeness checks without modifying files."""
        incomplete = self.flag_incomplete_live_photos()
        l1 = self.run_l1_exact()
        l2 = self.run_l2_cross_format(max_time_delta_s=max_time_delta_s)
        l3 = 0
        if (
            perceptual_algorithm is not None
            and perceptual_algorithm_version is not None
            and max_hamming_distance is not None
        ):
            l3 = self.run_l3_perceptual(
                algorithm=perceptual_algorithm,
                algorithm_version=perceptual_algorithm_version,
                max_hamming_distance=max_hamming_distance,
            )
        return DedupScanSummary(
            l1_exact_candidates=l1,
            l2_cross_format_candidates=l2,
            l3_perceptual_candidates=l3,
            incomplete_live_photos=len(incomplete),
        )


def detect_optional_pillow_adapter() -> str | None:
    """Return available optional perceptual-hash backend name, or None if not installed."""
    import importlib.util

    if importlib.util.find_spec("PIL") is not None and importlib.util.find_spec("imagehash") is not None:
        return "pillow+imagehash"
    return None


def _parse_time_delta_s(iso_a: str | None, iso_b: str | None) -> float | None:
    if not iso_a or not iso_b:
        return None
    try:
        dt_a = datetime.fromisoformat(iso_a)
        dt_b = datetime.fromisoformat(iso_b)
    except ValueError:
        return None
    return round(abs((dt_a - dt_b).total_seconds()), 3)


def _row_to_candidate(row: sqlite3.Row) -> DedupCandidateRecord:
    return DedupCandidateRecord(
        candidate_id=str(row["candidate_id"]),
        level=row["level"],
        asset_a=str(row["asset_a"]),
        asset_b=str(row["asset_b"]),
        blob_a=str(row["blob_a"]),
        blob_b=str(row["blob_b"]),
        signals=json.loads(str(row["signals_json"])),
        algorithm_version=str(row["algorithm_version"]),
        params=json.loads(str(row["params_json"])),
        decision=row["decision"],
        notes=str(row["notes"]) if row["notes"] is not None else None,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )
