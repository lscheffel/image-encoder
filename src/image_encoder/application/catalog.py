"""Catalog scan, status, and reconcile Application Services (ADR-007)."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from image_encoder.application.contracts import (
    DEFAULT_PAGE_LIMIT,
    CommandResult,
    ExitCode,
    InvalidCursorError,
    PageEnvelope,
    compute_query_fingerprint,
    decode_keyset_cursor,
    encode_keyset_cursor,
    error_result,
    normalize_page_limit,
)
from image_encoder.core.reconcile import reconcile_root
from image_encoder.core.volume import (
    VOLUME_MARKER_FILENAME,
    UnresolvedVolumeIdentityError,
    resolve_volume_identity,
)
from image_encoder.persistence.database import CatalogDatabase


def scan_root(
    *,
    catalog_path: Path,
    root_dir: Path,
    volume_id: str | None = None,
    dry_run: bool = False,
) -> CommandResult:
    """Read-only inventory of files and volume identity under ``root_dir``."""
    _ = catalog_path  # Kept for uniform contract; scan never mutates catalog.
    try:
        vol = resolve_volume_identity(root_dir, explicit_volume_id=volume_id)
    except UnresolvedVolumeIdentityError as exc:
        return error_result(
            "catalog.scan",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="unresolved_volume_identity",
            message=str(exc),
            dry_run=dry_run,
        )

    resolved = root_dir.resolve()
    files = sorted(
        p
        for p in resolved.rglob("*")
        if p.is_file() and not p.name.endswith(".partial") and p.name != VOLUME_MARKER_FILENAME
    )
    total_bytes = sum(p.stat().st_size for p in files)
    by_ext: dict[str, int] = {}
    for p in files:
        ext = p.suffix.lower().lstrip(".") or "(none)"
        by_ext[ext] = by_ext.get(ext, 0) + 1

    return CommandResult(
        command="catalog.scan",
        ok=True,
        exit_code=ExitCode.OK,
        dry_run=dry_run,
        summary={"files_found": len(files), "total_bytes": total_bytes},
        data={
            "volume_id": vol.volume_id,
            "provider_kind": vol.provider_kind,
            "is_persistent": vol.is_persistent,
            "by_extension": by_ext,
        },
    )


def catalog_status(*, catalog_path: Path) -> CommandResult:
    """Return read-only summary counts across the operational SQLite Ledger."""
    if not catalog_path.is_file():
        return error_result(
            "catalog.status",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    with CatalogDatabase(catalog_path) as db:
        conn = db.connection
        counts: dict[str, Any] = {
            "blobs": int(conn.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]),
            "assets": int(conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]),
            "derivations": int(conn.execute("SELECT COUNT(*) FROM derivations").fetchone()[0]),
            "locations_active": int(
                conn.execute("SELECT COUNT(*) FROM locations WHERE link_state = 'active'").fetchone()[0]
            ),
            "locations_missing": int(
                conn.execute("SELECT COUNT(*) FROM locations WHERE link_state = 'missing'").fetchone()[0]
            ),
            "locations_moved": int(
                conn.execute("SELECT COUNT(*) FROM locations WHERE link_state = 'moved'").fetchone()[0]
            ),
            "ingest_completed": int(
                conn.execute(
                    "SELECT COUNT(*) FROM ingest_operations WHERE state = 'completed'"
                ).fetchone()[0]
            ),
            "ingest_pending_or_failed": int(
                conn.execute(
                    "SELECT COUNT(*) FROM ingest_operations WHERE state != 'completed'"
                ).fetchone()[0]
            ),
            "dedup_candidates_pending": int(
                conn.execute(
                    "SELECT COUNT(*) FROM dedup_candidates WHERE decision = 'pending_review'"
                ).fetchone()[0]
            ),
            "archive_shards": int(
                conn.execute("SELECT COUNT(*) FROM archive_shards").fetchone()[0]
            ),
        }
        schema_ver = db.schema_version()

    return CommandResult(
        command="catalog.status",
        ok=True,
        exit_code=ExitCode.OK,
        summary=counts,
        data={"catalog_path": str(catalog_path), "schema_version": schema_ver},
    )


def reconcile_catalog_root(
    *,
    catalog_path: Path,
    root_dir: Path,
    volume_id: str | None = None,
    scan_complete: bool = True,
    dry_run: bool = False,
) -> CommandResult:
    """Reconcile observed files under ``root_dir`` against persisted ``locations``."""
    try:
        vol = resolve_volume_identity(root_dir, explicit_volume_id=volume_id)
    except UnresolvedVolumeIdentityError as exc:
        return error_result(
            "catalog.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="unresolved_volume_identity",
            message=str(exc),
            dry_run=dry_run,
        )

    if dry_run:
        resolved = root_dir.resolve()
        observed = [
            p
            for p in resolved.rglob("*")
            if p.is_file() and not p.name.endswith(".partial") and p.name != VOLUME_MARKER_FILENAME
        ]
        return CommandResult(
            command="catalog.reconcile",
            ok=True,
            exit_code=ExitCode.OK,
            dry_run=True,
            summary={"observed_files": len(observed), "scan_complete": scan_complete},
            data={"volume_id": vol.volume_id, "root_dir": str(resolved)},
        )

    if not catalog_path.is_file():
        return error_result(
            "catalog.reconcile",
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    with CatalogDatabase(catalog_path) as db:
        report = reconcile_root(
            db,
            root_dir,
            volume_id=vol.volume_id,
            scan_complete=scan_complete,
        )

    return CommandResult(
        command="catalog.reconcile",
        ok=True,
        exit_code=ExitCode.OK,
        dry_run=False,
        summary={
            "unchanged": report.unchanged,
            "additional_copies": report.additional_copies,
            "probable_moves": report.probable_moves,
            "new_volume_locations": report.new_volume_locations,
            "missing_confirmed": report.missing_confirmed,
            "unknown_incomplete_scan": report.unknown_incomplete_scan,
        },
        data={
            "volume_id": report.volume_guid,
            "scan_complete": report.scan_complete,
            "events": [
                {
                    "classification": e.classification,
                    "volume_guid": e.volume_guid,
                    "relative_path": e.relative_path,
                    "content_sha256": e.content_sha256,
                    "related_path": e.related_path,
                }
                for e in report.events
            ],
        },
    )


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def list_assets(
    *,
    catalog_path: Path,
    query: str | None = None,
    kind: str | None = None,
    ingest_status: str | None = None,
    dedup_status: str | None = None,
    encode_status: str | None = None,
    gate_status: str | None = None,
    retention_status: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: str | None = None,
) -> CommandResult:
    """Read-only keyset-paginated listing of catalog assets (``per_page_read_snapshot``)."""
    cmd = "catalog.assets"
    try:
        page_limit = normalize_page_limit(limit)
    except ValueError as exc:
        return error_result(cmd, exit_code=ExitCode.INVALID_USAGE, code="invalid_limit", message=str(exc))

    filters: dict[str, Any] = {
        "query": query,
        "kind": kind,
        "ingest_status": ingest_status,
        "dedup_status": dedup_status,
        "encode_status": encode_status,
        "gate_status": gate_status,
        "retention_status": retention_status,
        "order": "created_at_desc,asset_id_desc",
    }
    qfp = compute_query_fingerprint(cmd, filters)
    anchor: tuple[str, str] | None = None
    if cursor is not None:
        try:
            anchor = decode_keyset_cursor(cursor, expected_query_fingerprint=qfp)
        except InvalidCursorError as exc:
            return error_result(
                cmd,
                exit_code=ExitCode.INVALID_USAGE,
                code="invalid_cursor",
                message=str(exc),
            )

    if not catalog_path.is_file():
        return error_result(
            cmd,
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    where: list[str] = []
    params: list[Any] = []
    if query:
        where.append("asset_id LIKE ?")
        params.append(f"%{query}%")
    for col, val in (
        ("kind", kind),
        ("ingest_status", ingest_status),
        ("dedup_status", dedup_status),
        ("encode_status", encode_status),
        ("gate_status", gate_status),
        ("retention_status", retention_status),
    ):
        if val is not None:
            where.append(f"{col} = ?")
            params.append(val)

    count_sql = "SELECT COUNT(*) FROM assets"
    count_params = list(params)
    if where:
        count_sql += " WHERE " + " AND ".join(where)

    if anchor is not None:
        where.append("(created_at < ? OR (created_at = ? AND asset_id < ?))")
        params.extend([anchor[0], anchor[0], anchor[1]])

    sql = (
        "SELECT asset_id, kind, ingest_status, dedup_status, edit_status, encode_status, "
        "gate_status, retention_status, created_at, updated_at FROM assets"
    )
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC, asset_id DESC LIMIT ?"
    params.append(page_limit + 1)

    snapshot_ts = _utc_now_iso()
    with CatalogDatabase(catalog_path) as db:
        conn = db.connection
        total_estimate = int(conn.execute(count_sql, count_params).fetchone()[0])
        rows = conn.execute(sql, params).fetchall()

    has_more = len(rows) > page_limit
    page_rows = rows[:page_limit]
    items = [
        {
            "asset_id": str(r[0]),
            "kind": str(r[1]),
            "ingest_status": str(r[2]),
            "dedup_status": str(r[3]),
            "edit_status": str(r[4]),
            "encode_status": str(r[5]),
            "gate_status": str(r[6]),
            "retention_status": str(r[7]),
            "created_at": str(r[8]),
            "updated_at": str(r[9]),
        }
        for r in page_rows
    ]
    next_cursor = (
        encode_keyset_cursor(
            query_fingerprint_sha256=qfp,
            sort_key=items[-1]["created_at"],
            item_id=items[-1]["asset_id"],
        )
        if has_more and items
        else None
    )
    page = PageEnvelope(
        items=items,
        next_cursor=next_cursor,
        total_estimate=total_estimate,
        snapshot_ts=snapshot_ts,
        query_fingerprint_sha256=qfp,
    )
    return CommandResult(
        command=cmd,
        ok=True,
        exit_code=ExitCode.OK,
        summary={"returned": len(items), "total_estimate": total_estimate, "has_more": has_more},
        data=asdict(page),
    )


def list_derivations(
    *,
    catalog_path: Path,
    asset_id: str | None = None,
    kind: str | None = None,
    tool: str | None = None,
    limit: int = DEFAULT_PAGE_LIMIT,
    cursor: str | None = None,
) -> CommandResult:
    """Read-only keyset-paginated listing of DAG derivations (``per_page_read_snapshot``)."""
    cmd = "catalog.derivations"
    try:
        page_limit = normalize_page_limit(limit)
    except ValueError as exc:
        return error_result(cmd, exit_code=ExitCode.INVALID_USAGE, code="invalid_limit", message=str(exc))

    filters: dict[str, Any] = {
        "asset_id": asset_id,
        "kind": kind,
        "tool": tool,
        "order": "created_at_desc,derivation_id_desc",
    }
    qfp = compute_query_fingerprint(cmd, filters)
    anchor: tuple[str, str] | None = None
    if cursor is not None:
        try:
            anchor = decode_keyset_cursor(cursor, expected_query_fingerprint=qfp)
        except InvalidCursorError as exc:
            return error_result(
                cmd,
                exit_code=ExitCode.INVALID_USAGE,
                code="invalid_cursor",
                message=str(exc),
            )

    if not catalog_path.is_file():
        return error_result(
            cmd,
            exit_code=ExitCode.ENVIRONMENT_ERROR,
            code="catalog_not_found",
            message=f"Catalog file does not exist: {catalog_path}",
        )

    where: list[str] = []
    params: list[Any] = []
    for col, val in (("asset_id", asset_id), ("kind", kind), ("tool", tool)):
        if val is not None:
            where.append(f"{col} = ?")
            params.append(val)

    count_sql = "SELECT COUNT(*) FROM derivations"
    count_params = list(params)
    if where:
        count_sql += " WHERE " + " AND ".join(where)

    if anchor is not None:
        where.append("(created_at < ? OR (created_at = ? AND derivation_id < ?))")
        params.extend([anchor[0], anchor[0], anchor[1]])

    sql = (
        "SELECT derivation_id, asset_id, parent_blob_sha256, child_blob_sha256, kind, "
        "tool, tool_version, fallback_reason, created_at FROM derivations"
    )
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC, derivation_id DESC LIMIT ?"
    params.append(page_limit + 1)

    snapshot_ts = _utc_now_iso()
    with CatalogDatabase(catalog_path) as db:
        conn = db.connection
        total_estimate = int(conn.execute(count_sql, count_params).fetchone()[0])
        rows = conn.execute(sql, params).fetchall()

    has_more = len(rows) > page_limit
    page_rows = rows[:page_limit]
    items = [
        {
            "derivation_id": str(r[0]),
            "asset_id": str(r[1]),
            "parent_blob_sha256": str(r[2]),
            "child_blob_sha256": str(r[3]),
            "kind": str(r[4]),
            "tool": str(r[5]),
            "tool_version": str(r[6]) if r[6] is not None else None,
            "fallback_reason": str(r[7]) if r[7] is not None else None,
            "created_at": str(r[8]),
        }
        for r in page_rows
    ]
    next_cursor = (
        encode_keyset_cursor(
            query_fingerprint_sha256=qfp,
            sort_key=str(items[-1]["created_at"]),
            item_id=str(items[-1]["derivation_id"]),
        )
        if has_more and items
        else None
    )
    page = PageEnvelope(
        items=items,
        next_cursor=next_cursor,
        total_estimate=total_estimate,
        snapshot_ts=snapshot_ts,
        query_fingerprint_sha256=qfp,
    )
    return CommandResult(
        command=cmd,
        ok=True,
        exit_code=ExitCode.OK,
        summary={"returned": len(items), "total_estimate": total_estimate, "has_more": has_more},
        data=asdict(page),
    )
