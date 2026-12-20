"""Segmented append-only execution journal with continuous SHA-256 chaining (ADR-010)."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from image_encoder.core.encoder.contracts import (
    ENCODE_JOURNAL_SCHEMA_VERSION,
    EncodeIntegrityError,
    EncodeOpState,
    EncodeOutcome,
    canonical_json_bytes,
)

GENESIS_PREV_SHA256 = "0" * 64


def _segment_path(journal_dir: Path, seq_num: int) -> Path:
    return journal_dir / f"encode-journal-{seq_num:06d}.jsonl"


def _list_segments(journal_dir: Path) -> list[tuple[int, Path]]:
    if not journal_dir.is_dir():
        return []
    out: list[tuple[int, Path]] = []
    for p in sorted(journal_dir.glob("encode-journal-*.jsonl")):
        stem = p.stem
        try:
            num = int(stem.rsplit("-", 1)[1])
        except (IndexError, ValueError):
            continue
        out.append((num, p))
    out.sort(key=lambda item: item[0])
    return out


def _compute_record_sha256(rec_without_hash: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json_bytes(rec_without_hash)).hexdigest()


@dataclass
class ReplayedItemState:
    """Deterministic state reconstructed by replaying ``encode-journal-*.jsonl``."""

    item_key: str
    state: EncodeOpState = "planned"
    outcome: EncodeOutcome | None = None
    promotion_intent: dict[str, Any] | None = None
    promotion_confirmed: bool = False
    ledger_committed: bool = False
    last_error: str | None = None
    events_count: int = 0


@dataclass
class ReplayResult:
    """Summary of a full chained journal replay."""

    items: dict[str, ReplayedItemState] = field(default_factory=dict)
    events_by_id: dict[str, dict[str, Any]] = field(default_factory=dict)
    last_seq: int = 0
    last_record_sha256: str = GENESIS_PREV_SHA256
    quarantined_tails: list[Path] = field(default_factory=list)


class EncodeJournal:
    """Append-only execution journal with continuous hash chain across segments."""

    def __init__(self, journal_dir: Path, plan_id: str, *, max_segment_bytes: int = 4 * 1024 * 1024) -> None:
        self._dir = journal_dir / "encode" / plan_id
        self._plan_id = plan_id
        self._max_segment_bytes = max_segment_bytes
        self._dir.mkdir(parents=True, exist_ok=True)

    @property
    def directory(self) -> Path:
        return self._dir

    def replay(self, *, quarantine_truncated_tail: bool = True) -> ReplayResult:
        """Replay all segments verifying hash chaining, idempotency, and corruption rules."""
        result = ReplayResult()
        segments = _list_segments(self._dir)
        expected_prev = GENESIS_PREV_SHA256

        for seg_idx, (_seg_num, seg_path) in enumerate(segments):
            is_last_seg = seg_idx == len(segments) - 1
            raw_bytes = seg_path.read_bytes()
            lines = raw_bytes.splitlines(keepends=True)

            for line_idx, raw_line in enumerate(lines):
                is_last_line = is_last_seg and (line_idx == len(lines) - 1)
                stripped = raw_line.strip()
                if not stripped:
                    continue
                try:
                    rec = json.loads(stripped.decode("utf-8"))
                    if not isinstance(rec, dict):
                        raise ValueError("journal line is not a JSON object")
                except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
                    if is_last_line and quarantine_truncated_tail:
                        quarantine = seg_path.with_name(f"{seg_path.name}.truncated.quarantine")
                        quarantine.write_bytes(raw_line)
                        valid_prefix = b"".join(lines[:line_idx])
                        seg_path.write_bytes(valid_prefix)
                        result.quarantined_tails.append(quarantine)
                        # Open a new segment on next append so corrupted tail is never overwritten.
                        self._force_roll_segment()
                        break
                    raise EncodeIntegrityError(
                        f"Journal corruption in {seg_path} line {line_idx + 1}: {exc}"
                    ) from exc

                stored_sha = str(rec.get("record_sha256") or "")
                rec_no_hash = {k: v for k, v in rec.items() if k != "record_sha256"}
                computed_sha = _compute_record_sha256(rec_no_hash)
                if stored_sha != computed_sha:
                    raise EncodeIntegrityError(
                        f"Journal checksum mismatch in {seg_path} line {line_idx + 1}: "
                        f"stored={stored_sha}, computed={computed_sha}."
                    )

                event_id = str(rec["event_id"])
                if event_id in result.events_by_id:
                    if result.events_by_id[event_id]["record_sha256"] != stored_sha:
                        raise EncodeIntegrityError(
                            f"Divergent duplicate event_id={event_id!r} in journal."
                        )
                    continue

                if str(rec.get("prev_event_sha256") or "") != expected_prev:
                    raise EncodeIntegrityError(
                        f"Journal hash chain broken at event_id={event_id!r}: "
                        f"expected prev={expected_prev}, got {rec.get('prev_event_sha256')!r}."
                    )

                expected_prev = stored_sha
                result.events_by_id[event_id] = rec
                result.last_seq = max(result.last_seq, int(rec["seq"]))
                result.last_record_sha256 = stored_sha

                item_key = str(rec["item_key"])
                item_state = result.items.setdefault(item_key, ReplayedItemState(item_key=item_key))
                item_state.events_count += 1
                item_state.state = rec["state"]
                if rec.get("outcome") is not None:
                    item_state.outcome = rec["outcome"]
                event_type = str(rec.get("event_type") or "")
                if event_type == "promotion_intent":
                    item_state.promotion_intent = dict(rec.get("payload") or {})
                elif event_type == "promotion_confirmed":
                    item_state.promotion_confirmed = True
                elif event_type == "ledger_committed":
                    item_state.ledger_committed = True
                elif event_type in ("failed", "error"):
                    item_state.last_error = str((rec.get("payload") or {}).get("error") or "")

        return result

    def _force_roll_segment(self) -> Path:
        segments = _list_segments(self._dir)
        next_num = (segments[-1][0] + 1) if segments else 1
        path = _segment_path(self._dir, next_num)
        if not path.exists():
            path.write_bytes(b"")
        return path

    def append(
        self,
        *,
        event_id: str,
        item_key: str,
        event_type: str,
        state: EncodeOpState,
        created_at: str,
        outcome: EncodeOutcome | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append a single chained event with flush + fsync (idempotent by ``event_id``)."""
        replay = self.replay(quarantine_truncated_tail=True)
        rec_no_hash: dict[str, Any] = {
            "schema_version": ENCODE_JOURNAL_SCHEMA_VERSION,
            "event_id": event_id,
            "seq": replay.last_seq + 1,
            "plan_id": self._plan_id,
            "item_key": item_key,
            "event_type": event_type,
            "state": state,
            "outcome": outcome,
            "payload": dict(payload or {}),
            "created_at": created_at,
            "prev_event_sha256": replay.last_record_sha256,
        }
        record_sha = _compute_record_sha256(rec_no_hash)
        if event_id in replay.events_by_id:
            existing = replay.events_by_id[event_id]
            existing_no_hash = {k: v for k, v in existing.items() if k != "record_sha256"}
            existing_comparable = dict(existing_no_hash)
            rec_comparable = dict(rec_no_hash)
            # Ignore seq / prev_event_sha256 when checking semantic duplicate equality.
            for k in ("seq", "prev_event_sha256"):
                existing_comparable.pop(k, None)
                rec_comparable.pop(k, None)
            if _compute_record_sha256(existing_comparable) != _compute_record_sha256(rec_comparable):
                raise EncodeIntegrityError(
                    f"Divergent content for existing event_id={event_id!r}."
                )
            return existing

        full_rec = dict(rec_no_hash)
        full_rec["record_sha256"] = record_sha
        line = canonical_json_bytes(full_rec) + b"\n"

        segments = _list_segments(self._dir)
        if not segments:
            seg_path = _segment_path(self._dir, 1)
        else:
            last_num, last_path = segments[-1]
            if last_path.stat().st_size >= self._max_segment_bytes:
                seg_path = _segment_path(self._dir, last_num + 1)
            else:
                seg_path = last_path

        with seg_path.open("ab") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())
        return full_rec
