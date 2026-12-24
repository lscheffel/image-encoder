"""In-memory JobRegistry with atomic PromotionGuard, bounded SSE buffer, and safe shutdown."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from image_encoder.api.path_guard import RootLease
from image_encoder.application.contracts import (
    CommandResult,
    ProgressCallback,
    ProgressEvent,
    ProgressState,
    PromotionGuard,
    SimpleCancellationToken,
)
from image_encoder.core.identity import generate_uuidv7

JobState = Literal["queued", "running", "completed", "failed", "cancelled"]
TERMINAL_STATES: frozenset[str] = frozenset({"completed", "failed", "cancelled"})

OPERATION_CAPABILITIES: dict[str, dict[str, Any]] = {
    "encode": {"cancellable": True, "progress_granularity": "per_item"},
    "scan": {"cancellable": False, "progress_granularity": "terminal_only"},
    "ingest": {"cancellable": False, "progress_granularity": "terminal_only"},
    "dedup": {"cancellable": False, "progress_granularity": "terminal_only"},
    "archive": {"cancellable": False, "progress_granularity": "terminal_only"},
}


def get_operation_capabilities(kind: str) -> dict[str, Any]:
    return dict(
        OPERATION_CAPABILITIES.get(
            kind, {"cancellable": False, "progress_granularity": "terminal_only"}
        )
    )


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class SequencedProgressEvent:
    """Bounded-buffer SSE event wrapper carrying a monotonically increasing sequence number."""

    seq: int
    event: ProgressEvent


class JobPromotionGuard:
    """Atomic coordination between a JobRecord's cancellation state and durable promotion."""

    def __init__(self, job: JobRecord) -> None:
        self._job = job

    def try_enter_promotion(self) -> bool:
        with self._job.promo_lock:
            if self._job.cancellation_token.is_cancelled():
                return False
            self._job.promotion_active.set()
            return True

    def enter_promotion_recovery(self) -> None:
        with self._job.promo_lock:
            self._job.promotion_active.set()

    def exit_promotion(self) -> None:
        with self._job.promo_lock:
            self._job.promotion_active.clear()


@dataclass
class JobRecord:
    """Tracked in-memory operation record."""

    operation_id: str
    kind: str
    cancellable: bool = False
    progress_granularity: str = "terminal_only"
    state: JobState = "queued"
    created_at: str = field(default_factory=_utc_now_iso)
    started_at: str | None = None
    finished_at: str | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    cancellation_token: SimpleCancellationToken = field(default_factory=SimpleCancellationToken)
    promo_lock: threading.Lock = field(default_factory=threading.Lock)
    promotion_active: threading.Event = field(default_factory=threading.Event)
    done_event: threading.Event = field(default_factory=threading.Event)
    condition: threading.Condition = field(default_factory=threading.Condition)
    events: deque[SequencedProgressEvent] = field(default_factory=deque)
    next_seq: int = 1
    terminal_emitted: bool = False
    truncated_before_seq: int = 0
    _thread: threading.Thread | None = field(default=None, repr=False)
    root_lease: RootLease | None = field(default=None, repr=False)

    def try_request_cancel(self, reason: str) -> str:
        """Atomically request cancellation against promotion entry.

        Returns one of: ``'terminal'``, ``'unsupported'``, ``'promotion_active'``, ``'accepted'``.
        """
        with self.promo_lock:
            if self.state in TERMINAL_STATES:
                return "terminal"
            if not self.cancellable:
                return "unsupported"
            if self.promotion_active.is_set():
                return "promotion_active"
            self.cancellation_token.cancel(reason)
            return "accepted"

    def to_status_dict(self) -> dict[str, Any]:
        return {
            "operation_id": self.operation_id,
            "kind": self.kind,
            "cancellable": self.cancellable,
            "progress_granularity": self.progress_granularity,
            "state": self.state,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "cancellation_requested": self.cancellation_token.is_cancelled(),
            "promotion_active": self.promotion_active.is_set(),
            "result": self.result,
            "error": self.error,
        }


JobRunner = Callable[[str, ProgressCallback, SimpleCancellationToken, PromotionGuard], CommandResult]


class JobRegistryShuttingDownError(RuntimeError):
    """Raised when attempting to submit a new job after shutdown has started."""


class JobRegistry:
    """Thread-safe in-memory job registry with bounded progress buffer and promotion-safe shutdown."""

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

    def submit(
        self,
        kind: str,
        runner: JobRunner,
        *,
        operation_id: str | None = None,
        root_lease: RootLease | None = None,
    ) -> JobRecord:
        """Register and start a new in-memory job; guarantees exactly one terminal event.

        If ``root_lease`` is provided, ownership transfers atomically to ``JobRecord`` once
        inserted into ``self._jobs`` (before ``thread.start()``). On pre-registration failure
        (shutdown / duplicate ID), ownership remains with the caller. On ``thread.start()``
        failure, rollback terminalizes the job and releases ``root_lease`` without reacquiring
        the non-reentrant ``job.promo_lock``.
        """
        op_id = operation_id or generate_uuidv7()
        caps = get_operation_capabilities(kind)
        with self._lock:
            if self._shutting_down:
                raise JobRegistryShuttingDownError("Server is shutting down; new jobs are rejected.")
            if op_id in self._jobs:
                raise ValueError(f"Duplicate operation_id: {op_id}")
            job = JobRecord(
                operation_id=op_id,
                kind=kind,
                cancellable=bool(caps["cancellable"]),
                progress_granularity=str(caps["progress_granularity"]),
                root_lease=root_lease,
            )
            self._jobs[op_id] = job

        guard = JobPromotionGuard(job)

        def _emit(ev: ProgressEvent) -> None:
            self._append_event(job, ev)

        def _worker() -> None:
            with self._lock:
                job.state = "running"
                job.started_at = _utc_now_iso()
            final_state: JobState = "failed"
            term_state: ProgressState = "failed"
            try:
                cmd_res = runner(op_id, _emit, job.cancellation_token, guard)
                with self._lock, job.promo_lock:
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
                with self._lock, job.promo_lock:
                    job.state = "failed"
                    job.error = f"{type(exc).__name__}: {exc}"
                    job.finished_at = _utc_now_iso()
            finally:
                # Guarantee promotion_active is always cleared and root_lease released exactly once.
                guard.exit_promotion()
                if job.root_lease is not None:
                    job.root_lease.release()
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
        try:
            thread.start()
        except Exception as exc:
            # Step 1: hold self._lock + non-reentrant promo_lock; clear promotion_active directly.
            with self._lock, job.promo_lock:
                job.state = "failed"
                job.error = f"{type(exc).__name__}: {exc}"
                job.finished_at = _utc_now_iso()
                job.promotion_active.clear()
                job._thread = None
            # Step 2: outside both locks, release lease idempotently and emit terminal event.
            if job.root_lease is not None:
                job.root_lease.release()
            self._append_event(
                job,
                ProgressEvent(
                    command=kind,
                    message="Operation failed.",
                    operation_id=op_id,
                    stage=kind,
                    state="failed",
                    determinate=False,
                ),
            )
            job.done_event.set()
            with job.condition:
                job.condition.notify_all()
            raise
        return job

    def get(self, operation_id: str) -> JobRecord | None:
        with self._lock:
            return self._jobs.get(operation_id)

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [j.to_status_dict() for j in self._jobs.values()]

    def cancel(self, operation_id: str, *, reason: str | None = None) -> tuple[str, dict[str, Any]]:
        """Atomically request cancellation; returns ``(outcome, status_dict)``."""
        job = self.get(operation_id)
        if job is None:
            raise KeyError(operation_id)
        outcome = job.try_request_cancel(reason or "cancelled_via_api")
        return outcome, job.to_status_dict()

    def read_events_after(
        self, operation_id: str, last_seq: int
    ) -> tuple[list[SequencedProgressEvent], int, bool]:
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
        """Graceful shutdown: cancel cancellable work atomically, always wait for active promotions."""
        self.begin_shutdown()
        with self._lock:
            active = [j for j in self._jobs.values() if not j.done_event.is_set()]

        # Atomically request cancellation for every active job still outside promotion.
        for job in active:
            if job.cancellable:
                job.try_request_cancel("server_shutdown")

        # Bounded grace period for cancellable non-promotion jobs.
        for job in active:
            if job.cancellable and not job.promotion_active.is_set():
                job.done_event.wait(timeout=timeout_seconds)

        # Re-evaluate active jobs and wait WITHOUT timeout for any active promotion.
        for job in active:
            if not job.done_event.is_set() and job.promotion_active.is_set():
                job.done_event.wait()

        # Wait for all remaining active worker threads so shutdown leaves no orphan worker.
        for job in active:
            if job._thread is not None:
                job._thread.join()

        with self._lock:
            remaining = [j.operation_id for j in self._jobs.values() if not j.done_event.is_set()]
        return {
            "shutting_down": True,
            "active_remaining": remaining,
            "clean": len(remaining) == 0,
        }
