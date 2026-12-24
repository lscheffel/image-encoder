"""In-memory JobRegistry with bounded SSE ring buffer and graceful shutdown (ADR-011 / W4, W7)."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from image_encoder.application.contracts import (
    CommandResult,
    ProgressCallback,
    ProgressEvent,
    ProgressState,
    SimpleCancellationToken,
)
from image_encoder.core.identity import generate_uuidv7

JobState = Literal["queued", "running", "completed", "failed", "cancelled"]
TERMINAL_STATES: frozenset[str] = frozenset({"completed", "failed", "cancelled"})


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class SequencedProgressEvent:
    """Bounded-buffer SSE event wrapper carrying a monotonically increasing sequence number."""

    seq: int
    event: ProgressEvent


@dataclass
class JobRecord:
    """Tracked in-memory operation record."""

    operation_id: str
    kind: str
    state: JobState = "queued"
    created_at: str = field(default_factory=_utc_now_iso)
    started_at: str | None = None
    finished_at: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    cancellation_token: SimpleCancellationToken = field(default_factory=SimpleCancellationToken)
    promotion_active: threading.Event = field(default_factory=threading.Event)
    done_event: threading.Event = field(default_factory=threading.Event)
    condition: threading.Condition = field(default_factory=threading.Condition)
    events: deque[SequencedProgressEvent] = field(default_factory=deque)
    next_seq: int = 1
    terminal_emitted: bool = False
    truncated_before_seq: int = 0
    _thread: threading.Thread | None = field(default=None, repr=False)

    def to_status_dict(self) -> dict[str, Any]:
        return {
            "operation_id": self.operation_id,
            "kind": self.kind,
            "state": self.state,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "cancellation_requested": self.cancellation_token.is_cancelled(),
            "promotion_active": self.promotion_active.is_set(),
            "result": self.result,
            "error": self.error,
        }


JobRunner = Callable[[str, ProgressCallback, SimpleCancellationToken, threading.Event], CommandResult]


class JobRegistryShuttingDownError(RuntimeError):
    """Raised when attempting to submit a new job after shutdown has started."""


class JobRegistry:
    """Thread-safe in-memory job registry with bounded progress buffer and safe shutdown."""

    def __init__(self, *, max_events_per_job: int = 500) -> None:
        if max_events_per_job < 2:
            raise ValueError("max_events_per_job must be >= 2.")
        self._lock = threading.RLock()
        self._jobs: dict[str, JobRecord] = {}
        self._max_events = max_events_per_job
        self._shutting_down = False

    @property
    def is_shutting_down(self) -> bool:
        with self._lock:
            return self._shutting_down

    def begin_shutdown(self) -> None:
        """Stop accepting new jobs immediately."""
        with self._lock:
            self._shutting_down = True

    def _append_event(self, job: JobRecord, event: ProgressEvent) -> None:
        is_term = event.state in TERMINAL_STATES
        with job.condition:
            if is_term and job.terminal_emitted:
                return
            if is_term:
                job.terminal_emitted = True
            seq = job.next_seq
            job.next_seq += 1
            if len(job.events) >= self._max_events:
                dropped = job.events.popleft()
                job.truncated_before_seq = max(job.truncated_before_seq, dropped.seq)
            job.events.append(SequencedProgressEvent(seq=seq, event=event))
            job.condition.notify_all()

    def submit(self, kind: str, runner: JobRunner, *, operation_id: str | None = None) -> JobRecord:
        """Register and start a new in-memory job; guarantees exactly one terminal event."""
        op_id = operation_id or generate_uuidv7()
        with self._lock:
            if self._shutting_down:
                raise JobRegistryShuttingDownError("Server is shutting down; new jobs are rejected.")
            if op_id in self._jobs:
                raise ValueError(f"Duplicate operation_id: {op_id}")
            job = JobRecord(operation_id=op_id, kind=kind)
            self._jobs[op_id] = job

        def _emit(ev: ProgressEvent) -> None:
            self._append_event(job, ev)

        def _worker() -> None:
            with self._lock:
                job.state = "running"
                job.started_at = _utc_now_iso()
            final_state: JobState = "failed"
            term_state: ProgressState = "failed"
            try:
                cmd_res = runner(op_id, _emit, job.cancellation_token, job.promotion_active)
                with self._lock:
                    job.result = cmd_res.to_dict()
                    if not cmd_res.ok and cmd_res.summary.get("cancellation_applied"):
                        final_state = "cancelled"
                        term_state = "cancelled"
                    elif cmd_res.ok:
                        final_state = "completed"
                        term_state = "completed"
                    else:
                        final_state = "failed"
                        term_state = "failed"
                        job.error = (
                            cmd_res.errors[0].message if cmd_res.errors else "operation_failed"
                        )
                    job.state = final_state
                    job.finished_at = _utc_now_iso()
            except Exception as exc:  # noqa: BLE001 — isolate worker crashes into failed terminal state
                final_state = "failed"
                term_state = "failed"
                with self._lock:
                    job.state = "failed"
                    job.error = f"{type(exc).__name__}: {exc}"
                    job.finished_at = _utc_now_iso()
            finally:
                # Guarantee exactly one terminal ProgressEvent even if runner emitted none.
                self._append_event(
                    job,
                    ProgressEvent(
                        command=kind,
                        message=f"Operation {final_state}.",
                        operation_id=op_id,
                        stage=kind,
                        state=term_state,
                        determinate=False,
                    ),
                )
                job.done_event.set()
                with job.condition:
                    job.condition.notify_all()

        thread = threading.Thread(target=_worker, name=f"ie-job-{op_id[:8]}", daemon=False)
        job._thread = thread
        thread.start()
        return job

    def get(self, operation_id: str) -> JobRecord | None:
        with self._lock:
            return self._jobs.get(operation_id)

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [j.to_status_dict() for j in self._jobs.values()]

    def cancel(self, operation_id: str, *, reason: str | None = None) -> dict[str, Any]:
        """Request cooperative cancellation; returns actual job state."""
        job = self.get(operation_id)
        if job is None:
            raise KeyError(operation_id)
        with self._lock:
            if job.state in TERMINAL_STATES:
                return job.to_status_dict()
            job.cancellation_token.cancel(reason or "cancelled_via_api")
            return job.to_status_dict()

    def read_events_after(
        self, operation_id: str, last_seq: int
    ) -> tuple[list[SequencedProgressEvent], int, bool]:
        """Return events with ``seq > last_seq``, truncation watermark, and terminal flag."""
        job = self.get(operation_id)
        if job is None:
            raise KeyError(operation_id)
        with job.condition:
            evs = [se for se in job.events if se.seq > last_seq]
            return evs, job.truncated_before_seq, job.done_event.is_set()

    def has_active_promotion(self) -> bool:
        with self._lock:
            return any(j.promotion_active.is_set() and not j.done_event.is_set() for j in self._jobs.values())

    def wait_for_shutdown(self, *, timeout_seconds: float = 10.0) -> dict[str, Any]:
        """Graceful shutdown: cancel non-promotion jobs, always wait for active promotions."""
        self.begin_shutdown()
        with self._lock:
            active = [j for j in self._jobs.values() if not j.done_event.is_set()]
        for job in active:
            if not job.promotion_active.is_set():
                job.cancellation_token.cancel("server_shutdown")

        # Bounded wait for non-promotion jobs.
        for job in active:
            if not job.promotion_active.is_set():
                job.done_event.wait(timeout=timeout_seconds)

        # Unbounded mandatory wait for any job currently in durable promotion critical section.
        for job in active:
            if job.promotion_active.is_set():
                job.done_event.wait()

        # Reap finished threads cleanly.
        for job in active:
            if job._thread is not None and job.done_event.is_set():
                job._thread.join(timeout=2.0)

        with self._lock:
            remaining = [j.operation_id for j in self._jobs.values() if not j.done_event.is_set()]
        return {
            "shutting_down": True,
            "active_remaining": remaining,
            "clean": len(remaining) == 0,
        }
