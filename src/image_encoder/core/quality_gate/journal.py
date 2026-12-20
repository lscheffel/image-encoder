"""Segmented append-only durable journal for Quality Gate evaluations & projections (ADR-008).

Invariants (Ajustes B & C):
- Canonical JSON (sort_keys=True, separators=(",", ":"), ensure_ascii=False, UTF-8).
- ``record_sha256`` is SHA-256 over the canonical record EXCLUDING ``record_sha256``.
- Trailing truncated line is quarantined, valid prefix preserved, segment closed
  (no further appends after corruption), and a new segment ``<seq+1>`` is opened.
- Mid-segment corruption raises ``ManifestIntegrityError`` immediately.
- Same ``event_id`` with identical content/checksum is idempotent; divergent content
  raises ``ManifestIntegrityError`` (never silently ignored).
- Note: ``record_sha256`` protects against accidental corruption, NOT malicious tampering.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from image_encoder.core.quality_gate.contracts import GateEvaluationRecord, ProjectionResult

JOURNAL_SCHEMA_VERSION = "1.0"
DEFAULT_MAX_SEGMENT_BYTES = 16 * 1024 * 1024  # 16 MiB
SEGMENT_RE = re.compile(r"^evaluations-(\d+)\.jsonl$")
EventType = Literal["gate_evaluation", "gate_projection"]


class JournalIntegrityError(ValueError):
    """Raised on mid-segment corruption or divergent content for an existing event_id."""


def canonical_json_bytes(obj: dict[str, Any]) -> bytes:
    """Serialize dict canonically as UTF-8 bytes."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def compute_record_sha256(record_without_checksum: dict[str, Any]) -> str:
    """Compute SHA-256 over canonical JSON excluding the ``record_sha256`` field."""
    clean = {k: v for k, v in record_without_checksum.items() if k != "record_sha256"}
    return hashlib.sha256(canonical_json_bytes(clean)).hexdigest()


@dataclass(frozen=True)
class JournalRecord:
    """Verified journal event loaded from a segment file."""

    event_id: str
    event_type: EventType
    segment_name: str
    segment_seq: int
    payload: dict[str, Any]
    record_sha256: str


@dataclass(frozen=True)
class JournalReadResult:
    """All valid events across segments plus any quarantined trailing fragment paths."""

    records: list[JournalRecord]
    quarantined_segments: list[str]
    next_seq: int


def evaluation_to_payload(rec: GateEvaluationRecord) -> dict[str, Any]:
    return asdict(rec)


def projection_to_payload(proj: ProjectionResult) -> dict[str, Any]:
    return asdict(proj)


class EvaluationJournal:
    """Manages durable append-only ``evaluations-<seq>.jsonl`` segments independent of SQLite."""

    def __init__(
        self,
        journal_dir: Path,
        *,
        max_segment_bytes: int = DEFAULT_MAX_SEGMENT_BYTES,
    ) -> None:
        self._dir = Path(journal_dir)
        self._max_segment_bytes = max_segment_bytes

    @property
    def journal_dir(self) -> Path:
        return self._dir

    def _list_segments(self) -> list[tuple[int, Path]]:
        if not self._dir.is_dir():
            return []
        found: list[tuple[int, Path]] = []
        for p in self._dir.iterdir():
            if not p.is_file():
                continue
            m = SEGMENT_RE.match(p.name)
            if m:
                found.append((int(m.group(1)), p))
        return sorted(found, key=lambda pair: pair[0])

    def _closed_marker(self, seg_path: Path) -> Path:
        return seg_path.with_name(f"{seg_path.name}.closed")

    def _quarantine_path(self, seg_path: Path) -> Path:
        return seg_path.with_name(f"{seg_path.name}.trailing.quarantine")

    def _segment_path(self, seq: int) -> Path:
        return self._dir / f"evaluations-{seq:06d}.jsonl"

    def _select_active_segment(self) -> tuple[int, Path]:
        self._dir.mkdir(parents=True, exist_ok=True)
        segments = self._list_segments()
        if not segments:
            return 1, self._segment_path(1)
        last_seq, last_path = segments[-1]
        if self._closed_marker(last_path).exists():
            return last_seq + 1, self._segment_path(last_seq + 1)
        if last_path.stat().st_size >= self._max_segment_bytes:
            return last_seq + 1, self._segment_path(last_seq + 1)
        return last_seq, last_path

    def append_event(
        self,
        *,
        event_id: str,
        event_type: EventType,
        payload: dict[str, Any],
    ) -> JournalRecord:
        """Append a single canonical event durably (flush + fsync) to the active segment."""
        seq, seg_path = self._select_active_segment()
        base: dict[str, Any] = {
            "schema": JOURNAL_SCHEMA_VERSION,
            "event_id": event_id,
            "event_type": event_type,
            "segment_seq": seq,
            "segment_name": seg_path.name,
            "payload": payload,
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        digest = compute_record_sha256(base)
        base["record_sha256"] = digest
        line = canonical_json_bytes(base) + b"\n"

        with seg_path.open("ab") as fh:
            fh.write(line)
            fh.flush()
            os.fsync(fh.fileno())

        return JournalRecord(
            event_id=event_id,
            event_type=event_type,
            segment_name=seg_path.name,
            segment_seq=seq,
            payload=payload,
            record_sha256=digest,
        )

    def read_all(self, *, quarantine_trailing_truncation: bool = True) -> JournalReadResult:
        """Read and verify all segment files, isolating trailing truncation and failing mid-file."""
        segments = self._list_segments()
        if not segments:
            return JournalReadResult(records=[], quarantined_segments=[], next_seq=1)

        seen: dict[str, JournalRecord] = {}
        ordered: list[JournalRecord] = []
        quarantined: list[str] = []

        for seq, seg_path in segments:
            raw_bytes = seg_path.read_bytes()
            if not raw_bytes:
                continue
            raw_lines = raw_bytes.splitlines(keepends=True)
            valid_prefix_len = 0
            truncated_tail: bytes | None = None

            for idx, raw_line in enumerate(raw_lines):
                is_last = idx == len(raw_lines) - 1
                stripped = raw_line.rstrip(b"\r\n")
                if not stripped:
                    valid_prefix_len += len(raw_line)
                    continue

                if not raw_line.endswith(b"\n"):
                    if is_last:
                        truncated_tail = raw_line
                        break
                    raise JournalIntegrityError(
                        f"Mid-segment missing newline in {seg_path.name} line {idx + 1}"
                    )

                try:
                    parsed = json.loads(stripped.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    if is_last:
                        truncated_tail = raw_line
                        break
                    raise JournalIntegrityError(
                        f"Corrupted record in {seg_path.name} line {idx + 1}: {exc}"
                    ) from exc

                if not isinstance(parsed, dict) or "record_sha256" not in parsed:
                    if is_last:
                        truncated_tail = raw_line
                        break
                    raise JournalIntegrityError(
                        f"Invalid record schema in {seg_path.name} line {idx + 1}"
                    )

                expected_sha = str(parsed["record_sha256"])
                actual_sha = compute_record_sha256(parsed)
                if actual_sha != expected_sha:
                    if is_last:
                        truncated_tail = raw_line
                        break
                    raise JournalIntegrityError(
                        f"Checksum mismatch in {seg_path.name} line {idx + 1}: "
                        f"expected {expected_sha}, got {actual_sha}"
                    )

                rec = JournalRecord(
                    event_id=str(parsed["event_id"]),
                    event_type=parsed["event_type"],
                    segment_name=str(parsed.get("segment_name", seg_path.name)),
                    segment_seq=int(parsed.get("segment_seq", seq)),
                    payload=dict(parsed["payload"]),
                    record_sha256=actual_sha,
                )
                prev = seen.get(rec.event_id)
                if prev is not None:
                    if prev.record_sha256 != rec.record_sha256 or prev.payload != rec.payload:
                        raise JournalIntegrityError(
                            f"Divergent content for existing event_id={rec.event_id}"
                        )
                else:
                    seen[rec.event_id] = rec
                    ordered.append(rec)

                valid_prefix_len += len(raw_line)

            if truncated_tail is not None:
                quarantined.append(seg_path.name)
                if quarantine_trailing_truncation:
                    qpath = self._quarantine_path(seg_path)
                    qpath.write_bytes(truncated_tail)
                    # Close segment so future appends NEVER follow a quarantined fragment.
                    with seg_path.open("r+b") as fh:
                        fh.truncate(valid_prefix_len)
                        fh.flush()
                        os.fsync(fh.fileno())
                    self._closed_marker(seg_path).write_text(
                        "trailing_truncation_quarantined\n", encoding="utf-8"
                    )

        next_seq = segments[-1][0] + 1
        return JournalReadResult(records=ordered, quarantined_segments=quarantined, next_seq=next_seq)
