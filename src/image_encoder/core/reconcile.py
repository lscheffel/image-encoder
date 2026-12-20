"""Location reconciliation without inventing human intent (P3B-04)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from image_encoder.core.identity import compute_file_hashes
from image_encoder.core.models import LocationRecord, ReconcileClassification
from image_encoder.core.volume import VOLUME_MARKER_FILENAME, resolve_volume_identity
from image_encoder.persistence.database import CatalogDatabase
from image_encoder.persistence.repositories import LedgerRepository


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class ReconcileEvent:
    """Single auditable observation recorded during a reconciliation scan."""

    classification: ReconcileClassification
    volume_guid: str
    relative_path: str
    content_sha256: str
    related_path: str | None = None


@dataclass
class ReconcileReport:
    """Summary of reconciling a storage root against the Ledger."""

    volume_guid: str
    scan_complete: bool
    unchanged: int = 0
    additional_copies: int = 0
    probable_moves: int = 0
    new_volume_locations: int = 0
    missing_confirmed: int = 0
    unknown_incomplete_scan: int = 0
    events: list[ReconcileEvent] = field(default_factory=list)


def reconcile_root(
    db: CatalogDatabase,
    root_dir: Path,
    *,
    volume_id: str | None = None,
    scan_complete: bool = True,
) -> ReconcileReport:
    """Reconcile observed files under ``root_dir`` against persisted ``locations``.

    Rules (P3B-04):
    - ``partial_sha256`` only filters candidates; full ``content_sha256`` confirms identity.
    - Same Blob with both old and new paths present -> ``additional_copy``.
    - Same Blob on a different volume -> ``new_volume_location``.
    - Old path absent + new path present on same volume (ONLY when ``scan_complete=True``)
      -> ``probable_move`` (never asserts user intent).
    - If ``scan_complete=False``, no active location is ever marked ``missing``.
    """
    resolved = root_dir.resolve()
    vol = resolve_volume_identity(resolved, explicit_volume_id=volume_id)
    repo = LedgerRepository(db)
    report = ReconcileReport(volume_guid=vol.volume_id, scan_complete=scan_complete)
    now = _utc_now()

    observed_files = sorted(
        p
        for p in resolved.rglob("*")
        if p.is_file()
        and not p.name.endswith(".partial")
        and p.name != VOLUME_MARKER_FILENAME
    )
    observed_rel_paths = {p.relative_to(resolved).as_posix() for p in observed_files}

    # Fetch currently active locations on this volume.
    rows = db.connection.execute(
        "SELECT * FROM locations WHERE volume_guid = ? AND link_state = 'active'",
        (vol.volume_id,),
    ).fetchall()
    active_by_path: dict[str, tuple[str, int]] = {
        str(r["relative_path"]): (str(r["content_sha256"]), int(r["location_id"]))
        for r in rows
    }

    # Paths that disappeared during this scan window (eligible only if scan_complete=True).
    disappeared_paths: dict[str, list[tuple[str, int]]] = {}
    if scan_complete:
        for old_path, (old_sha, loc_id) in active_by_path.items():
            if old_path not in observed_rel_paths:
                disappeared_paths.setdefault(old_sha, []).append((old_path, loc_id))
    else:
        for old_path, (old_sha, _loc_id) in active_by_path.items():
            if old_path not in observed_rel_paths:
                report.unknown_incomplete_scan += 1
                report.events.append(
                    ReconcileEvent(
                        classification="unknown_incomplete_scan",
                        volume_guid=vol.volume_id,
                        relative_path=old_path,
                        content_sha256=old_sha,
                    )
                )

    for fpath in observed_files:
        rel_path = fpath.relative_to(resolved).as_posix()
        st = fpath.stat()
        hashes = compute_file_hashes(fpath)

        # Ensure candidate check uses partial_sha256 only as filter before confirming full SHA-256.
        _candidates = repo.find_blobs_by_partial(hashes.size_bytes, hashes.partial_sha256)
        existing_blob = repo.get_blob(hashes.content_sha256)

        if existing_blob is None:
            continue

        # Already active at this exact (volume_guid, relative_path) with matching SHA-256.
        if rel_path in active_by_path and active_by_path[rel_path][0] == hashes.content_sha256:
            repo.upsert_location(
                LocationRecord(
                    content_sha256=hashes.content_sha256,
                    volume_guid=vol.volume_id,
                    relative_path=rel_path,
                    mount_alias=vol.mount_alias,
                    mtime_ns=st.st_mtime_ns,
                    last_seen_at=now,
                    link_state="active",
                )
            )
            report.unchanged += 1
            continue

        all_locs = repo.list_locations_for_blob(hashes.content_sha256)
        same_vol_disappeared = disappeared_paths.get(hashes.content_sha256, [])
        same_vol_still_active = [
            loc
            for loc in all_locs
            if loc.volume_guid == vol.volume_id
            and loc.link_state == "active"
            and loc.relative_path in observed_rel_paths
        ]
        other_vol_locs = [loc for loc in all_locs if loc.volume_guid != vol.volume_id]

        repo.upsert_location(
            LocationRecord(
                content_sha256=hashes.content_sha256,
                volume_guid=vol.volume_id,
                relative_path=rel_path,
                mount_alias=vol.mount_alias,
                mtime_ns=st.st_mtime_ns,
                last_seen_at=now,
                link_state="active",
            )
        )

        if scan_complete and same_vol_disappeared:
            old_path, old_loc_id = same_vol_disappeared.pop(0)
            with db.connection:
                db.connection.execute(
                    "UPDATE locations SET link_state = 'moved', last_seen_at = ? WHERE location_id = ?",
                    (now, old_loc_id),
                )
            report.probable_moves += 1
            report.events.append(
                ReconcileEvent(
                    classification="probable_move",
                    volume_guid=vol.volume_id,
                    relative_path=rel_path,
                    content_sha256=hashes.content_sha256,
                    related_path=old_path,
                )
            )
        elif same_vol_still_active:
            report.additional_copies += 1
            report.events.append(
                ReconcileEvent(
                    classification="additional_copy",
                    volume_guid=vol.volume_id,
                    relative_path=rel_path,
                    content_sha256=hashes.content_sha256,
                    related_path=same_vol_still_active[0].relative_path,
                )
            )
        elif other_vol_locs:
            report.new_volume_locations += 1
            report.events.append(
                ReconcileEvent(
                    classification="new_volume_location",
                    volume_guid=vol.volume_id,
                    relative_path=rel_path,
                    content_sha256=hashes.content_sha256,
                    related_path=other_vol_locs[0].relative_path,
                )
            )

    # Any disappeared paths left unmatched after a complete scan are marked missing.
    if scan_complete:
        for old_sha, remaining in disappeared_paths.items():
            for old_path, old_loc_id in remaining:
                with db.connection:
                    db.connection.execute(
                        "UPDATE locations SET link_state = 'missing', last_seen_at = ? WHERE location_id = ?",
                        (now, old_loc_id),
                    )
                report.missing_confirmed += 1
                report.events.append(
                    ReconcileEvent(
                        classification="missing_confirmed",
                        volume_guid=vol.volume_id,
                        relative_path=old_path,
                        content_sha256=old_sha,
                    )
                )

    return report
