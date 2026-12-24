"""Stable DTOs, exit codes, and JSON envelope contract for Application Services (ADR-007 / GUI-2)."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Literal, Protocol

ENVELOPE_SCHEMA_VERSION = "1.0"
DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 200
KEYSET_CURSOR_VERSION = 1

ProgressState = Literal["started", "running", "completed", "failed", "cancelled"]


class ExitCode(IntEnum):
    """Deterministic exit codes shared across CLI and future API adapters (ADR-007)."""

    OK = 0
    PARTIAL_OR_CONFLICT = 1
    INVALID_USAGE = 2
    INTEGRITY_ERROR = 3
    ENVIRONMENT_ERROR = 4
    INTERRUPTED = 130


@dataclass(frozen=True)
class CommandError:
    """Structured operational error attached to ``CommandResult.errors``."""

    code: str
    message: str


@dataclass(frozen=True)
class ProgressEvent:
    """Non-data progress event emitted to stderr (CLI) or SSE stream (loopback API)."""

    command: str
    message: str
    current: int | None = None
    total: int | None = None
    operation_id: str | None = None
    stage: str = "general"
    state: ProgressState = "running"
    determinate: bool = False
    warnings_count: int = 0

    def __post_init__(self) -> None:
        # Enforce honesty rule: determinate=True only when both current and positive total exist.
        if self.determinate and (self.current is None or self.total is None or self.total <= 0):
            object.__setattr__(self, "determinate", False)


ProgressCallback = Callable[[ProgressEvent], None]


def safe_emit_progress(callback: ProgressCallback | None, event: ProgressEvent) -> None:
    """Invoke ``callback`` without letting consumer errors abort operational work."""
    if callback is None:
        return
    try:
        callback(event)
    except Exception:
        return


class CancellationToken(Protocol):
    """Cooperative cancellation signal checked between work units and FSM stages."""

    def is_cancelled(self) -> bool: ...

    def reason(self) -> str | None: ...


class PromotionGuard(Protocol):
    """Atomic coordination boundary between cooperative cancellation and durable promotion."""

    def try_enter_promotion(self) -> bool: ...

    def enter_promotion_recovery(self) -> None: ...

    def exit_promotion(self) -> None: ...


class SimpleCancellationToken:
    """Thread-safe cooperative cancellation token (zero external dependencies)."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._reason: str | None = None

    def cancel(self, reason: str | None = None) -> None:
        with self._lock:
            if not self._event.is_set():
                self._reason = reason
                self._event.set()

    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def reason(self) -> str | None:
        with self._lock:
            return self._reason


class InvalidCursorError(ValueError):
    """Raised when an opaque keyset pagination cursor is malformed or mismatched."""


@dataclass(frozen=True)
class PageEnvelope:
    """Canonical read-only keyset pagination envelope (APPLICATION-CONTRACTS-GUI §3)."""

    items: list[dict[str, Any]]
    next_cursor: str | None
    total_estimate: int | None
    snapshot_ts: str
    consistency: Literal["per_page_read_snapshot"] = "per_page_read_snapshot"
    query_fingerprint_sha256: str = ""
    assurance_scope: Literal["structural_only"] = "structural_only"


def normalize_page_limit(limit: int) -> int:
    """Validate page size within ``[1, MAX_PAGE_LIMIT]``."""
    if limit < 1 or limit > MAX_PAGE_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_PAGE_LIMIT}, got {limit}.")
    return limit


def compute_query_fingerprint(namespace: str, filters: dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 fingerprint for pagination query parameters."""
    canonical = json.dumps(
        {"namespace": namespace, "filters": filters},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def encode_keyset_cursor(*, query_fingerprint_sha256: str, sort_key: str, item_id: str) -> str:
    """Encode an opaque URL-safe Base64 keyset cursor."""
    payload = json.dumps(
        {
            "v": KEYSET_CURSOR_VERSION,
            "q": query_fingerprint_sha256,
            "k": sort_key,
            "id": item_id,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def decode_keyset_cursor(cursor: str, *, expected_query_fingerprint: str) -> tuple[str, str]:
    """Decode and strictly validate an opaque keyset cursor against query fingerprint."""
    if not cursor or not isinstance(cursor, str):
        raise InvalidCursorError("Cursor must be a non-empty string.")
    padding = "=" * (-len(cursor) % 4)
    try:
        raw = base64.urlsafe_b64decode((cursor + padding).encode("ascii"))
        parsed = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidCursorError(f"Malformed pagination cursor: {exc}") from exc
    if not isinstance(parsed, dict):
        raise InvalidCursorError("Pagination cursor payload must be a JSON object.")
    if parsed.get("v") != KEYSET_CURSOR_VERSION:
        raise InvalidCursorError(f"Unsupported pagination cursor version: {parsed.get('v')!r}.")
    if parsed.get("q") != expected_query_fingerprint:
        raise InvalidCursorError("Pagination cursor does not match current query filters/ordering.")
    sort_key = parsed.get("k")
    item_id = parsed.get("id")
    if not isinstance(sort_key, str) or not isinstance(item_id, str) or not item_id:
        raise InvalidCursorError("Pagination cursor is missing valid sort key or tie-breaker id.")
    return sort_key, item_id


@dataclass(frozen=True)
class CommandResult:
    """Canonical serializable response envelope returned by every Application Service."""

    command: str
    ok: bool
    exit_code: ExitCode
    dry_run: bool = False
    summary: dict[str, Any] = field(default_factory=dict)
    data: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[CommandError] = field(default_factory=list)
    schema_version: str = ENVELOPE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        """Serialize into the canonical ADR-007 JSON envelope."""
        return {
            "schema_version": self.schema_version,
            "command": self.command,
            "ok": self.ok,
            "exit_code": int(self.exit_code),
            "dry_run": self.dry_run,
            "summary": self.summary,
            "data": self.data,
            "warnings": self.warnings,
            "errors": [{"code": e.code, "message": e.message} for e in self.errors],
        }


def error_result(
    command: str,
    *,
    exit_code: ExitCode,
    code: str,
    message: str,
    dry_run: bool = False,
) -> CommandResult:
    """Construct a structured failure ``CommandResult``."""
    return CommandResult(
        command=command,
        ok=False,
        exit_code=exit_code,
        dry_run=dry_run,
        errors=[CommandError(code=code, message=message)],
    )
