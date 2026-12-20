"""Versioned SQLite schema migrations implementing the ADR-003 Ledger DDL."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class Migration:
    """Single immutable schema migration step."""

    version: int
    name: str
    apply: Callable[[sqlite3.Connection], None]
    requires_foreign_keys_off: bool = False


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _migration_001_initial_ledger(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS blobs (
            content_sha256  TEXT PRIMARY KEY,
            size_bytes      INTEGER NOT NULL CHECK (size_bytes >= 0),
            partial_sha256  TEXT NOT NULL,
            format          TEXT NOT NULL,
            width           INTEGER,
            height          INTEGER,
            bit_depth       INTEGER,
            is_hdr          INTEGER NOT NULL DEFAULT 0 CHECK (is_hdr IN (0, 1)),
            icc_name        TEXT,
            is_motion_photo INTEGER NOT NULL DEFAULT 0 CHECK (is_motion_photo IN (0, 1)),
            is_animated     INTEGER NOT NULL DEFAULT 0 CHECK (is_animated IN (0, 1)),
            created_at      TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_blobs_size_partial
            ON blobs (size_bytes, partial_sha256);

        CREATE TABLE IF NOT EXISTS assets (
            asset_id         TEXT PRIMARY KEY,
            kind             TEXT NOT NULL CHECK (
                kind IN ('still', 'live_photo', 'motion_photo', 'animated', 'video', 'other')
            ),
            ingest_status    TEXT NOT NULL CHECK (
                ingest_status IN ('discovered', 'staging', 'staged', 'failed_transient', 'corrupt')
            ),
            dedup_status     TEXT NOT NULL CHECK (
                dedup_status IN (
                    'unique', 'exact_dup', 'sibling_dup',
                    'near_dup_pending', 'reviewed_keep', 'reviewed_drop'
                )
            ),
            edit_status      TEXT NOT NULL CHECK (
                edit_status IN ('none', 'queued_handoff', 'in_edit', 'edited_returned')
            ),
            encode_status    TEXT NOT NULL CHECK (
                encode_status IN ('pending', 'skipped_smart', 'skipped_protected', 'encoded', 'failed')
            ),
            gate_status      TEXT NOT NULL CHECK (
                gate_status IN ('pending', 'approved', 'gate_rejected', 'copied_original')
            ),
            retention_status TEXT NOT NULL CHECK (
                retention_status IN (
                    'active_local', 'archived_shard', 'verified_for_purge', 'purged_local'
                )
            ),
            created_at       TEXT NOT NULL,
            updated_at       TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS asset_components (
            asset_id        TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE RESTRICT,
            content_sha256  TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            role            TEXT NOT NULL CHECK (role IN ('primary', 'live_video', 'sidecar')),
            PRIMARY KEY (asset_id, content_sha256, role)
        );

        CREATE INDEX IF NOT EXISTS idx_asset_components_blob
            ON asset_components (content_sha256);

        CREATE TABLE IF NOT EXISTS derivations (
            derivation_id      TEXT PRIMARY KEY,
            asset_id           TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE RESTRICT,
            parent_blob_sha256 TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            child_blob_sha256  TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            kind               TEXT NOT NULL CHECK (kind IN ('edited', 'optimized')),
            tool               TEXT NOT NULL,
            tool_version       TEXT,
            recipe_json        TEXT NOT NULL,
            fallback_reason    TEXT,
            gate_result_json   TEXT NOT NULL,
            created_at         TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_derivations_asset
            ON derivations (asset_id);
        CREATE INDEX IF NOT EXISTS idx_derivations_parent
            ON derivations (parent_blob_sha256);

        CREATE TABLE IF NOT EXISTS locations (
            location_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            content_sha256  TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            volume_guid     TEXT NOT NULL,
            relative_path   TEXT NOT NULL,
            mount_alias     TEXT,
            mtime_ns        INTEGER NOT NULL,
            last_seen_at    TEXT NOT NULL,
            link_state      TEXT NOT NULL CHECK (link_state IN ('active', 'missing', 'moved', 'purged')),
            UNIQUE (volume_guid, relative_path)
        );

        CREATE INDEX IF NOT EXISTS idx_locations_blob
            ON locations (content_sha256);
        CREATE INDEX IF NOT EXISTS idx_locations_state
            ON locations (link_state);

        CREATE TABLE IF NOT EXISTS archive_shards (
            shard_filename  TEXT PRIMARY KEY,
            shard_sha256    TEXT NOT NULL,
            size_bytes      INTEGER NOT NULL CHECK (size_bytes >= 0),
            entry_count     INTEGER NOT NULL CHECK (entry_count >= 0),
            destination     TEXT NOT NULL,
            uploaded_at     TEXT,
            verified_at     TEXT
        );

        CREATE TABLE IF NOT EXISTS archive_entries (
            shard_filename  TEXT NOT NULL REFERENCES archive_shards(shard_filename) ON DELETE RESTRICT,
            asset_id        TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE RESTRICT,
            content_sha256  TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            entry_path      TEXT NOT NULL,
            PRIMARY KEY (shard_filename, entry_path)
        );

        CREATE INDEX IF NOT EXISTS idx_archive_entries_asset
            ON archive_entries (asset_id);
        CREATE INDEX IF NOT EXISTS idx_archive_entries_blob
            ON archive_entries (content_sha256);
        """
    )


def _migration_002_ingest_operations(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS storage_roots (
            volume_id         TEXT PRIMARY KEY,
            provider_kind     TEXT NOT NULL CHECK (
                provider_kind IN ('local_volume', 'cloud_virtual', 'explicit_marker')
            ),
            mount_alias       TEXT,
            root_path         TEXT NOT NULL,
            resolution_method TEXT NOT NULL,
            is_persistent     INTEGER NOT NULL DEFAULT 1 CHECK (is_persistent IN (0, 1)),
            created_at        TEXT NOT NULL,
            last_seen_at      TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ingest_operations (
            operation_id          TEXT PRIMARY KEY,
            source_volume_id      TEXT NOT NULL,
            source_rel_path       TEXT NOT NULL,
            work_volume_id        TEXT,
            work_rel_path         TEXT,
            out_volume_id         TEXT,
            out_rel_path          TEXT,
            source_size_before    INTEGER,
            source_mtime_ns_before INTEGER,
            source_size_after     INTEGER,
            source_mtime_ns_after INTEGER,
            transferred_bytes     INTEGER,
            stream_sha256         TEXT,
            work_sha256           TEXT,
            out_sha256            TEXT,
            partial_sha256        TEXT,
            evidence_level        TEXT,
            state                 TEXT NOT NULL CHECK (
                state IN (
                    'pending', 'staging', 'staged', 'promoting', 'completed',
                    'failed_transient', 'failed_corrupt', 'source_changed', 'conflict'
                )
            ),
            content_sha256        TEXT REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            asset_id              TEXT REFERENCES assets(asset_id) ON DELETE RESTRICT,
            error_message         TEXT,
            created_at            TEXT NOT NULL,
            updated_at            TEXT NOT NULL,
            UNIQUE (source_volume_id, source_rel_path)
        );

        CREATE INDEX IF NOT EXISTS idx_ingest_ops_state
            ON ingest_operations (state);
        CREATE INDEX IF NOT EXISTS idx_ingest_ops_blob
            ON ingest_operations (content_sha256);
        """
    )


def _migration_003_deduplication_evidence(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS asset_dedup_metadata (
            asset_id             TEXT PRIMARY KEY REFERENCES assets(asset_id) ON DELETE RESTRICT,
            basename_norm        TEXT,
            capture_time_iso     TEXT,
            camera_model         TEXT,
            exif_orientation     INTEGER,
            decoded_pixel_sha256 TEXT,
            incomplete_reason    TEXT,
            updated_at           TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS asset_perceptual_hashes (
            content_sha256    TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            algorithm         TEXT NOT NULL,
            algorithm_version TEXT NOT NULL,
            hash_hex          TEXT NOT NULL,
            decode_method     TEXT NOT NULL,
            params_json       TEXT NOT NULL,
            created_at        TEXT NOT NULL,
            PRIMARY KEY (content_sha256, algorithm, algorithm_version)
        );

        CREATE TABLE IF NOT EXISTS dedup_candidates (
            candidate_id      TEXT PRIMARY KEY,
            level             TEXT NOT NULL CHECK (level IN ('L1_exact', 'L2_cross_format', 'L3_perceptual')),
            asset_a           TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE RESTRICT,
            asset_b           TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE RESTRICT,
            blob_a            TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            blob_b            TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            signals_json      TEXT NOT NULL,
            algorithm_version TEXT NOT NULL,
            params_json       TEXT NOT NULL,
            decision          TEXT NOT NULL CHECK (
                decision IN ('pending_review', 'confirmed_same', 'confirmed_distinct', 'keep_both')
            ),
            notes             TEXT,
            created_at        TEXT NOT NULL,
            updated_at        TEXT NOT NULL,
            CHECK (asset_a < asset_b)
        );

        CREATE INDEX IF NOT EXISTS idx_dedup_candidates_level
            ON dedup_candidates (level);
        CREATE INDEX IF NOT EXISTS idx_dedup_candidates_decision
            ON dedup_candidates (decision);
        """
    )


def _migration_004_quality_gate_evaluations(conn: sqlite3.Connection) -> None:
    """Rebuild ``assets`` to add ``review_required`` and create ``gate_evaluations`` (ADR-008).

    Called with ``PRAGMA foreign_keys = OFF`` OUTSIDE the transaction, inside ``BEGIN IMMEDIATE``.
    """
    conn.execute(
        """
        CREATE TABLE assets_new (
            asset_id         TEXT PRIMARY KEY,
            kind             TEXT NOT NULL CHECK (
                kind IN ('still', 'live_photo', 'motion_photo', 'animated', 'video', 'other')
            ),
            ingest_status    TEXT NOT NULL CHECK (
                ingest_status IN ('discovered', 'staging', 'staged', 'failed_transient', 'corrupt')
            ),
            dedup_status     TEXT NOT NULL CHECK (
                dedup_status IN (
                    'unique', 'exact_dup', 'sibling_dup',
                    'near_dup_pending', 'reviewed_keep', 'reviewed_drop'
                )
            ),
            edit_status      TEXT NOT NULL CHECK (
                edit_status IN ('none', 'queued_handoff', 'in_edit', 'edited_returned')
            ),
            encode_status    TEXT NOT NULL CHECK (
                encode_status IN ('pending', 'skipped_smart', 'skipped_protected', 'encoded', 'failed')
            ),
            gate_status      TEXT NOT NULL CHECK (
                gate_status IN ('pending', 'approved', 'gate_rejected', 'review_required', 'copied_original')
            ),
            retention_status TEXT NOT NULL CHECK (
                retention_status IN (
                    'active_local', 'archived_shard', 'verified_for_purge', 'purged_local'
                )
            ),
            created_at       TEXT NOT NULL,
            updated_at       TEXT NOT NULL
        )
        """
    )
    conn.execute("INSERT INTO assets_new SELECT * FROM assets")
    conn.execute("DROP TABLE assets")
    conn.execute("ALTER TABLE assets_new RENAME TO assets")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS gate_evaluations (
            evaluation_id              TEXT PRIMARY KEY,
            asset_id                   TEXT NOT NULL REFERENCES assets(asset_id) ON DELETE RESTRICT,
            derivation_id              TEXT REFERENCES derivations(derivation_id) ON DELETE RESTRICT,
            original_blob_sha256       TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            candidate_blob_sha256      TEXT NOT NULL REFERENCES blobs(content_sha256) ON DELETE RESTRICT,
            profile_id                 TEXT NOT NULL,
            profile_version            TEXT NOT NULL,
            profile_fingerprint_sha256 TEXT NOT NULL,
            rules_version              TEXT NOT NULL,
            original_validity          TEXT NOT NULL CHECK (
                original_validity IN ('valid', 'corrupt', 'uninspectable')
            ),
            adapters_json              TEXT NOT NULL,
            hard_gates_json            TEXT NOT NULL,
            soft_metrics_json          TEXT NOT NULL,
            integrity_verdict          TEXT NOT NULL CHECK (
                integrity_verdict IN ('passed', 'rejected', 'review_required')
            ),
            efficiency_verdict         TEXT NOT NULL CHECK (
                efficiency_verdict IN ('beneficial', 'neutral', 'worse', 'not_evaluated')
            ),
            reason_codes_json          TEXT NOT NULL,
            warnings_json              TEXT NOT NULL DEFAULT '[]',
            evaluated_at               TEXT NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_gate_evals_asset ON gate_evaluations (asset_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_gate_evals_pair "
        "ON gate_evaluations (original_blob_sha256, candidate_blob_sha256)"
    )


MIGRATIONS: tuple[Migration, ...] = (
    Migration(version=1, name="initial_ledger_adr_003", apply=_migration_001_initial_ledger),
    Migration(version=2, name="ingest_operations_and_storage_roots", apply=_migration_002_ingest_operations),
    Migration(version=3, name="deduplication_evidence_phase_3c", apply=_migration_003_deduplication_evidence),
    Migration(
        version=4,
        name="quality_gate_evaluations_adr_008",
        apply=_migration_004_quality_gate_evaluations,
        requires_foreign_keys_off=True,
    ),
)


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Return the highest applied schema migration version (0 if uninitialized)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version     INTEGER PRIMARY KEY,
            name        TEXT NOT NULL,
            applied_at  TEXT NOT NULL
        )
        """
    )
    row = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
    return int(row[0]) if row else 0


def apply_migrations(conn: sqlite3.Connection) -> list[int]:
    """Idempotently apply all pending migrations and return newly applied version numbers."""
    current = get_schema_version(conn)
    applied: list[int] = []

    for migration in MIGRATIONS:
        if migration.version <= current:
            continue
        if migration.requires_foreign_keys_off:
            # PRAGMA foreign_keys is a no-op inside a transaction in SQLite.
            conn.execute("PRAGMA foreign_keys = OFF")
            try:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    migration.apply(conn)
                    conn.execute(
                        "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                        (migration.version, migration.name, _utc_now_iso()),
                    )
                    fk_issues = conn.execute("PRAGMA foreign_key_check").fetchall()
                    if fk_issues:
                        raise sqlite3.IntegrityError(
                            f"Foreign key check failed after migration v{migration.version}: {fk_issues}"
                        )
                    conn.execute("COMMIT")
                except Exception:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                    raise
            finally:
                conn.execute("PRAGMA foreign_keys = ON")
        else:
            with conn:
                migration.apply(conn)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (migration.version, migration.name, _utc_now_iso()),
                )
        applied.append(migration.version)
    return applied
