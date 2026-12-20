"""Ledger repository and sealed JSONL manifest export/reconstruction (ADR-003, P3-02)."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from image_encoder.core.models import (
    ArchiveEntryRecord,
    ArchiveShardRecord,
    AssetComponentRecord,
    AssetRecord,
    BlobRecord,
    DerivationRecord,
    LocationRecord,
)
from image_encoder.persistence.database import CatalogDatabase

MANIFEST_SCHEMA_VERSION = "1.1"
SUPPORTED_MANIFEST_SCHEMAS = ("1.0", "1.1")


class ManifestIntegrityError(ValueError):
    """Raised when a sealed manifest fails SHA-256 verification or schema checks."""


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _write_atomic_with_checksum(manifest_path: Path, lines: list[str]) -> tuple[Path, Path, str]:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_manifest = manifest_path.with_name(f"{manifest_path.name}.partial")
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    tmp_manifest.write_bytes(payload)
    tmp_manifest.replace(manifest_path)

    digest = hashlib.sha256(payload).hexdigest()
    checksum_path = manifest_path.with_name(f"{manifest_path.name}.sha256")
    tmp_checksum = checksum_path.with_name(f"{checksum_path.name}.partial")
    tmp_checksum.write_text(f"{digest}  {manifest_path.name}\n", encoding="utf-8")
    tmp_checksum.replace(checksum_path)
    return manifest_path, checksum_path, digest


def verify_manifest_checksum(manifest_path: Path, checksum_path: Path | None = None) -> str:
    """Verify a manifest file against its ``.sha256`` sidecar and return the digest."""
    cpath = checksum_path or manifest_path.with_name(f"{manifest_path.name}.sha256")
    if not manifest_path.is_file():
        raise ManifestIntegrityError(f"Manifest file not found: {manifest_path}")
    if not cpath.is_file():
        raise ManifestIntegrityError(f"Checksum sidecar not found: {cpath}")

    expected_line = cpath.read_text(encoding="utf-8").strip()
    if not expected_line:
        raise ManifestIntegrityError(f"Empty checksum sidecar: {cpath}")
    expected = expected_line.split()[0].lower()
    actual = _sha256_file(manifest_path).lower()
    if actual != expected:
        raise ManifestIntegrityError(
            f"Checksum mismatch for {manifest_path.name}: expected {expected}, got {actual}"
        )
    return actual


class LedgerRepository:
    """Transactional CRUD and manifest sealing/rebuilding over ``CatalogDatabase``."""

    def __init__(self, db: CatalogDatabase) -> None:
        self._db = db

    @property
    def _conn(self) -> sqlite3.Connection:
        return self._db.connection

    # ---- Blobs ----------------------------------------------------------------------------

    def upsert_blob(self, blob: BlobRecord) -> None:
        """Insert a Blob idempotently (immutable; ignores duplicate content_sha256)."""
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO blobs (
                    content_sha256, size_bytes, partial_sha256, format,
                    width, height, bit_depth, is_hdr, icc_name,
                    is_motion_photo, is_animated, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(content_sha256) DO NOTHING
                """,
                (
                    blob.content_sha256,
                    blob.size_bytes,
                    blob.partial_sha256,
                    blob.format,
                    blob.width,
                    blob.height,
                    blob.bit_depth,
                    int(blob.is_hdr),
                    blob.icc_name,
                    int(blob.is_motion_photo),
                    int(blob.is_animated),
                    blob.created_at,
                ),
            )

    def get_blob(self, content_sha256: str) -> BlobRecord | None:
        row = self._conn.execute(
            "SELECT * FROM blobs WHERE content_sha256 = ?", (content_sha256,)
        ).fetchone()
        return _row_to_blob(row) if row else None

    def find_blobs_by_partial(self, size_bytes: int, partial_sha256: str) -> list[BlobRecord]:
        """Return candidate Blobs matching size + partial_sha256 (must verify full SHA-256)."""
        rows = self._conn.execute(
            "SELECT * FROM blobs WHERE size_bytes = ? AND partial_sha256 = ?",
            (size_bytes, partial_sha256),
        ).fetchall()
        return [_row_to_blob(r) for r in rows]

    # ---- Assets & Components --------------------------------------------------------------

    def upsert_asset(self, asset: AssetRecord) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO assets (
                    asset_id, kind, ingest_status, dedup_status, edit_status,
                    encode_status, gate_status, retention_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(asset_id) DO UPDATE SET
                    kind = excluded.kind,
                    ingest_status = excluded.ingest_status,
                    dedup_status = excluded.dedup_status,
                    edit_status = excluded.edit_status,
                    encode_status = excluded.encode_status,
                    gate_status = excluded.gate_status,
                    retention_status = excluded.retention_status,
                    updated_at = excluded.updated_at
                """,
                (
                    asset.asset_id,
                    asset.kind,
                    asset.ingest_status,
                    asset.dedup_status,
                    asset.edit_status,
                    asset.encode_status,
                    asset.gate_status,
                    asset.retention_status,
                    asset.created_at,
                    asset.updated_at,
                ),
            )

    def get_asset(self, asset_id: str) -> AssetRecord | None:
        row = self._conn.execute("SELECT * FROM assets WHERE asset_id = ?", (asset_id,)).fetchone()
        return _row_to_asset(row) if row else None

    def add_asset_component(self, component: AssetComponentRecord) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO asset_components (asset_id, content_sha256, role)
                VALUES (?, ?, ?)
                ON CONFLICT(asset_id, content_sha256, role) DO NOTHING
                """,
                (component.asset_id, component.content_sha256, component.role),
            )

    def list_asset_components(self, asset_id: str) -> list[AssetComponentRecord]:
        rows = self._conn.execute(
            "SELECT * FROM asset_components WHERE asset_id = ? ORDER BY role, content_sha256",
            (asset_id,),
        ).fetchall()
        return [
            AssetComponentRecord(
                asset_id=str(r["asset_id"]),
                content_sha256=str(r["content_sha256"]),
                role=r["role"],
            )
            for r in rows
        ]

    # ---- Derivations ----------------------------------------------------------------------

    def add_derivation(self, derivation: DerivationRecord) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO derivations (
                    derivation_id, asset_id, parent_blob_sha256, child_blob_sha256,
                    kind, tool, tool_version, recipe_json, fallback_reason,
                    gate_result_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(derivation_id) DO NOTHING
                """,
                (
                    derivation.derivation_id,
                    derivation.asset_id,
                    derivation.parent_blob_sha256,
                    derivation.child_blob_sha256,
                    derivation.kind,
                    derivation.tool,
                    derivation.tool_version,
                    derivation.recipe_json,
                    derivation.fallback_reason,
                    derivation.gate_result_json,
                    derivation.created_at,
                ),
            )

    def list_derivations_for_asset(self, asset_id: str) -> list[DerivationRecord]:
        rows = self._conn.execute(
            "SELECT * FROM derivations WHERE asset_id = ? ORDER BY created_at, derivation_id",
            (asset_id,),
        ).fetchall()
        return [_row_to_derivation(r) for r in rows]

    # ---- Locations ------------------------------------------------------------------------

    def upsert_location(self, location: LocationRecord) -> int:
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO locations (
                    content_sha256, volume_guid, relative_path, mount_alias,
                    mtime_ns, last_seen_at, link_state
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(volume_guid, relative_path) DO UPDATE SET
                    content_sha256 = excluded.content_sha256,
                    mount_alias = excluded.mount_alias,
                    mtime_ns = excluded.mtime_ns,
                    last_seen_at = excluded.last_seen_at,
                    link_state = excluded.link_state
                RETURNING location_id
                """,
                (
                    location.content_sha256,
                    location.volume_guid,
                    location.relative_path,
                    location.mount_alias,
                    location.mtime_ns,
                    location.last_seen_at,
                    location.link_state,
                ),
            )
            row = cur.fetchone()
            return int(row[0])

    def list_locations_for_blob(self, content_sha256: str) -> list[LocationRecord]:
        rows = self._conn.execute(
            """
            SELECT * FROM locations WHERE content_sha256 = ?
            ORDER BY volume_guid, relative_path
            """,
            (content_sha256,),
        ).fetchall()
        return [_row_to_location(r) for r in rows]

    # ---- Archive Shards & Entries ---------------------------------------------------------

    def upsert_archive_shard(self, shard: ArchiveShardRecord) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO archive_shards (
                    shard_filename, shard_sha256, size_bytes, entry_count,
                    destination, uploaded_at, verified_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(shard_filename) DO UPDATE SET
                    shard_sha256 = excluded.shard_sha256,
                    size_bytes = excluded.size_bytes,
                    entry_count = excluded.entry_count,
                    destination = excluded.destination,
                    uploaded_at = excluded.uploaded_at,
                    verified_at = excluded.verified_at
                """,
                (
                    shard.shard_filename,
                    shard.shard_sha256,
                    shard.size_bytes,
                    shard.entry_count,
                    shard.destination,
                    shard.uploaded_at,
                    shard.verified_at,
                ),
            )

    def add_archive_entry(self, entry: ArchiveEntryRecord) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO archive_entries (shard_filename, asset_id, content_sha256, entry_path)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(shard_filename, entry_path) DO NOTHING
                """,
                (entry.shard_filename, entry.asset_id, entry.content_sha256, entry.entry_path),
            )

    def list_archive_entries_for_asset(self, asset_id: str) -> list[ArchiveEntryRecord]:
        rows = self._conn.execute(
            "SELECT * FROM archive_entries WHERE asset_id = ? ORDER BY shard_filename, entry_path",
            (asset_id,),
        ).fetchall()
        return [
            ArchiveEntryRecord(
                shard_filename=str(r["shard_filename"]),
                asset_id=str(r["asset_id"]),
                content_sha256=str(r["content_sha256"]),
                entry_path=str(r["entry_path"]),
            )
            for r in rows
        ]

    # ---- Gate Evaluations & Projections (ADR-008) -----------------------------------------

    def record_gate_evaluation(self, rec_payload: dict[str, Any]) -> bool:
        """Persist a ``gate_evaluation`` checking exact equality on conflict (never silent).

        Returns True if newly inserted, False if identical record already existed.
        Raises ``ManifestIntegrityError`` if ``evaluation_id`` already exists with different content.
        """
        eval_id = str(rec_payload["evaluation_id"])
        adapters_json = json.dumps(rec_payload["adapters_used"], sort_keys=True, ensure_ascii=False)
        hard_gates_json = json.dumps(rec_payload["hard_gates"], sort_keys=True, ensure_ascii=False)
        soft_metrics_json = json.dumps(rec_payload["soft_metrics"], sort_keys=True, ensure_ascii=False)
        reason_codes_json = json.dumps(rec_payload["reason_codes"], sort_keys=True, ensure_ascii=False)
        warnings_json = json.dumps(rec_payload.get("warnings", []), sort_keys=True, ensure_ascii=False)

        existing = self._conn.execute(
            "SELECT * FROM gate_evaluations WHERE evaluation_id = ?", (eval_id,)
        ).fetchone()
        if existing is not None:
            same = (
                str(existing["asset_id"]) == str(rec_payload["asset_id"])
                and existing["derivation_id"] == rec_payload.get("derivation_id")
                and str(existing["original_blob_sha256"]) == str(rec_payload["original_blob_sha256"])
                and str(existing["candidate_blob_sha256"]) == str(rec_payload["candidate_blob_sha256"])
                and str(existing["profile_id"]) == str(rec_payload["profile_id"])
                and str(existing["profile_version"]) == str(rec_payload["profile_version"])
                and str(existing["profile_fingerprint_sha256"])
                == str(rec_payload["profile_fingerprint_sha256"])
                and str(existing["rules_version"]) == str(rec_payload["rules_version"])
                and str(existing["original_validity"]) == str(rec_payload["original_validity"])
                and str(existing["adapters_json"]) == adapters_json
                and str(existing["hard_gates_json"]) == hard_gates_json
                and str(existing["soft_metrics_json"]) == soft_metrics_json
                and str(existing["integrity_verdict"]) == str(rec_payload["integrity_verdict"])
                and str(existing["efficiency_verdict"]) == str(rec_payload["efficiency_verdict"])
                and str(existing["reason_codes_json"]) == reason_codes_json
                and str(existing["warnings_json"]) == warnings_json
                and str(existing["evaluated_at"]) == str(rec_payload["evaluated_at"])
            )
            if not same:
                raise ManifestIntegrityError(
                    f"Divergent content for existing evaluation_id={eval_id}"
                )
            return False

        with self._conn:
            self._conn.execute(
                """
                INSERT INTO gate_evaluations (
                    evaluation_id, asset_id, derivation_id,
                    original_blob_sha256, candidate_blob_sha256,
                    profile_id, profile_version, profile_fingerprint_sha256,
                    rules_version, original_validity,
                    adapters_json, hard_gates_json, soft_metrics_json,
                    integrity_verdict, efficiency_verdict,
                    reason_codes_json, warnings_json, evaluated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    str(rec_payload["asset_id"]),
                    rec_payload.get("derivation_id"),
                    str(rec_payload["original_blob_sha256"]),
                    str(rec_payload["candidate_blob_sha256"]),
                    str(rec_payload["profile_id"]),
                    str(rec_payload["profile_version"]),
                    str(rec_payload["profile_fingerprint_sha256"]),
                    str(rec_payload["rules_version"]),
                    str(rec_payload["original_validity"]),
                    adapters_json,
                    hard_gates_json,
                    soft_metrics_json,
                    str(rec_payload["integrity_verdict"]),
                    str(rec_payload["efficiency_verdict"]),
                    reason_codes_json,
                    warnings_json,
                    str(rec_payload["evaluated_at"]),
                ),
            )
        return True

    def get_gate_evaluation(self, evaluation_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM gate_evaluations WHERE evaluation_id = ?", (evaluation_id,)
        ).fetchone()
        return _row_to_gate_eval_dict(row) if row is not None else None

    def list_gate_evaluations(self, *, asset_id: str | None = None) -> list[dict[str, Any]]:
        if asset_id is not None:
            rows = self._conn.execute(
                "SELECT * FROM gate_evaluations WHERE asset_id = ? ORDER BY evaluated_at, evaluation_id",
                (asset_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM gate_evaluations ORDER BY evaluated_at, evaluation_id"
            ).fetchall()
        return [_row_to_gate_eval_dict(r) for r in rows]

    def apply_gate_projection(
        self,
        *,
        asset_id: str,
        projected_gate_status: str,
        updated_at: str,
    ) -> None:
        """Apply an authorized Quality Gate projection (never ``copied_original``)."""
        if projected_gate_status not in ("approved", "gate_rejected", "review_required"):
            raise ValueError(f"Invalid Quality Gate projection status: {projected_gate_status!r}")
        with self._conn:
            cur = self._conn.execute(
                "UPDATE assets SET gate_status = ?, updated_at = ? WHERE asset_id = ?",
                (projected_gate_status, updated_at, asset_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Unknown asset_id for projection: {asset_id}")

    # ---- Sealed Manifests (P3-02, ADR-008 1.1) --------------------------------------------

    def export_vault_manifest(self, manifest_path: Path) -> tuple[Path, Path, str]:
        """Seal a complete, self-contained ``vault-manifest.jsonl`` with ``.sha256`` sidecar."""
        lines: list[str] = [
            json.dumps(
                {"record_type": "header", "schema": MANIFEST_SCHEMA_VERSION, "kind": "vault-manifest"},
                ensure_ascii=False,
                sort_keys=True,
            )
        ]

        for row in self._conn.execute("SELECT * FROM blobs ORDER BY content_sha256").fetchall():
            rec = _row_to_blob(row)
            lines.append(_jsonl_line("blob", rec.__dict__))

        for row in self._conn.execute("SELECT * FROM assets ORDER BY asset_id").fetchall():
            rec_a = _row_to_asset(row)
            lines.append(_jsonl_line("asset", rec_a.__dict__))

        for row in self._conn.execute(
            "SELECT * FROM asset_components ORDER BY asset_id, role, content_sha256"
        ).fetchall():
            lines.append(_jsonl_line("asset_component", dict(row)))

        for row in self._conn.execute(
            "SELECT * FROM derivations ORDER BY created_at, derivation_id"
        ).fetchall():
            lines.append(_jsonl_line("derivation", dict(row)))

        for row in self._conn.execute(
            "SELECT content_sha256, volume_guid, relative_path, mount_alias, mtime_ns, "
            "last_seen_at, link_state FROM locations ORDER BY volume_guid, relative_path"
        ).fetchall():
            lines.append(_jsonl_line("location", dict(row)))

        for row in self._conn.execute(
            "SELECT * FROM gate_evaluations ORDER BY evaluated_at, evaluation_id"
        ).fetchall():
            lines.append(_jsonl_line("gate_evaluation", _row_to_gate_eval_dict(row)))

        return _write_atomic_with_checksum(manifest_path, lines)

    def export_archive_manifest(self, manifest_path: Path) -> tuple[Path, Path, str]:
        """Seal an immutable ``archive-manifest.jsonl`` with ``.sha256`` sidecar."""
        lines: list[str] = [
            json.dumps(
                {"record_type": "header", "schema": MANIFEST_SCHEMA_VERSION, "kind": "archive-manifest"},
                ensure_ascii=False,
                sort_keys=True,
            )
        ]

        for row in self._conn.execute(
            "SELECT * FROM archive_shards ORDER BY shard_filename"
        ).fetchall():
            lines.append(_jsonl_line("archive_shard", dict(row)))

        for row in self._conn.execute(
            "SELECT * FROM archive_entries ORDER BY shard_filename, entry_path"
        ).fetchall():
            lines.append(_jsonl_line("archive_entry", dict(row)))

        return _write_atomic_with_checksum(manifest_path, lines)

    def rebuild_from_manifests(
        self,
        vault_manifest_path: Path,
        archive_manifest_path: Path | None = None,
    ) -> dict[str, int]:
        """Verify checksums and rebuild the SQLite Ledger from sealed JSONL manifests."""
        verify_manifest_checksum(vault_manifest_path)
        if archive_manifest_path is not None:
            verify_manifest_checksum(archive_manifest_path)

        counts: dict[str, int] = {
            "blobs": 0,
            "assets": 0,
            "asset_components": 0,
            "derivations": 0,
            "locations": 0,
            "gate_evaluations": 0,
            "gate_projections": 0,
            "archive_shards": 0,
            "archive_entries": 0,
        }

        for item in _read_jsonl(vault_manifest_path):
            rtype = item.get("record_type")
            data = item.get("data")
            if rtype == "header":
                if item.get("schema") not in SUPPORTED_MANIFEST_SCHEMAS:
                    raise ManifestIntegrityError(f"Unsupported manifest schema: {item.get('schema')!r}")
                continue
            if not isinstance(data, dict):
                raise ManifestIntegrityError(f"Invalid manifest record payload: {item!r}")

            if rtype == "blob":
                self.upsert_blob(BlobRecord(**data))
                counts["blobs"] += 1
            elif rtype == "asset":
                self.upsert_asset(AssetRecord(**data))
                counts["assets"] += 1
            elif rtype == "asset_component":
                self.add_asset_component(AssetComponentRecord(**data))
                counts["asset_components"] += 1
            elif rtype == "derivation":
                self.add_derivation(DerivationRecord(**data))
                counts["derivations"] += 1
            elif rtype == "location":
                self.upsert_location(LocationRecord(**data))
                counts["locations"] += 1
            elif rtype == "gate_evaluation":
                self.record_gate_evaluation(data)
                counts["gate_evaluations"] += 1
            elif rtype == "gate_projection":
                self.apply_gate_projection(
                    asset_id=str(data["asset_id"]),
                    projected_gate_status=str(data["projected_gate_status"]),
                    updated_at=str(data["projected_at"]),
                )
                counts["gate_projections"] += 1

        if archive_manifest_path is not None:
            for item in _read_jsonl(archive_manifest_path):
                rtype = item.get("record_type")
                data = item.get("data")
                if rtype == "header":
                    if item.get("schema") != MANIFEST_SCHEMA_VERSION:
                        raise ManifestIntegrityError(f"Unsupported manifest schema: {item.get('schema')!r}")
                    continue
                if not isinstance(data, dict):
                    raise ManifestIntegrityError(f"Invalid archive manifest record payload: {item!r}")
                if rtype == "archive_shard":
                    self.upsert_archive_shard(ArchiveShardRecord(**data))
                    counts["archive_shards"] += 1
                elif rtype == "archive_entry":
                    self.add_archive_entry(ArchiveEntryRecord(**data))
                    counts["archive_entries"] += 1

        return counts


def _jsonl_line(record_type: str, data: dict[str, Any]) -> str:
    return json.dumps({"record_type": record_type, "data": data}, ensure_ascii=False, sort_keys=True)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            stripped = raw.strip()
            if not stripped:
                continue
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ManifestIntegrityError(f"Invalid JSONL at {path.name}:{line_no}: {exc}") from exc
            if not isinstance(parsed, dict):
                raise ManifestIntegrityError(f"Expected JSON object at {path.name}:{line_no}")
            records.append(parsed)
    return records


def _row_to_blob(row: sqlite3.Row) -> BlobRecord:
    return BlobRecord(
        content_sha256=str(row["content_sha256"]),
        size_bytes=int(row["size_bytes"]),
        partial_sha256=str(row["partial_sha256"]),
        format=str(row["format"]),
        width=int(row["width"]) if row["width"] is not None else None,
        height=int(row["height"]) if row["height"] is not None else None,
        bit_depth=int(row["bit_depth"]) if row["bit_depth"] is not None else None,
        is_hdr=bool(row["is_hdr"]),
        icc_name=str(row["icc_name"]) if row["icc_name"] is not None else None,
        is_motion_photo=bool(row["is_motion_photo"]),
        is_animated=bool(row["is_animated"]),
        created_at=str(row["created_at"]),
    )


def _row_to_asset(row: sqlite3.Row) -> AssetRecord:
    return AssetRecord(
        asset_id=str(row["asset_id"]),
        kind=row["kind"],
        ingest_status=row["ingest_status"],
        dedup_status=row["dedup_status"],
        edit_status=row["edit_status"],
        encode_status=row["encode_status"],
        gate_status=row["gate_status"],
        retention_status=row["retention_status"],
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _row_to_derivation(row: sqlite3.Row) -> DerivationRecord:
    return DerivationRecord(
        derivation_id=str(row["derivation_id"]),
        asset_id=str(row["asset_id"]),
        parent_blob_sha256=str(row["parent_blob_sha256"]),
        child_blob_sha256=str(row["child_blob_sha256"]),
        kind=row["kind"],
        tool=str(row["tool"]),
        tool_version=str(row["tool_version"]) if row["tool_version"] is not None else None,
        recipe_json=str(row["recipe_json"]),
        fallback_reason=str(row["fallback_reason"]) if row["fallback_reason"] is not None else None,
        gate_result_json=str(row["gate_result_json"]),
        created_at=str(row["created_at"]),
    )


def _row_to_location(row: sqlite3.Row) -> LocationRecord:
    return LocationRecord(
        location_id=int(row["location_id"]),
        content_sha256=str(row["content_sha256"]),
        volume_guid=str(row["volume_guid"]),
        relative_path=str(row["relative_path"]),
        mount_alias=str(row["mount_alias"]) if row["mount_alias"] is not None else None,
        mtime_ns=int(row["mtime_ns"]),
        last_seen_at=str(row["last_seen_at"]),
        link_state=row["link_state"],
    )


def _row_to_gate_eval_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "evaluation_id": str(row["evaluation_id"]),
        "asset_id": str(row["asset_id"]),
        "derivation_id": str(row["derivation_id"]) if row["derivation_id"] is not None else None,
        "original_blob_sha256": str(row["original_blob_sha256"]),
        "candidate_blob_sha256": str(row["candidate_blob_sha256"]),
        "profile_id": str(row["profile_id"]),
        "profile_version": str(row["profile_version"]),
        "profile_fingerprint_sha256": str(row["profile_fingerprint_sha256"]),
        "rules_version": str(row["rules_version"]),
        "original_validity": str(row["original_validity"]),
        "adapters_used": json.loads(str(row["adapters_json"])),
        "hard_gates": json.loads(str(row["hard_gates_json"])),
        "soft_metrics": json.loads(str(row["soft_metrics_json"])),
        "integrity_verdict": str(row["integrity_verdict"]),
        "efficiency_verdict": str(row["efficiency_verdict"]),
        "reason_codes": json.loads(str(row["reason_codes_json"])),
        "warnings": json.loads(str(row["warnings_json"])),
        "evaluated_at": str(row["evaluated_at"]),
    }
