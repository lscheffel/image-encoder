"""Atomic destination lock resistant to PID reuse (ADR-010 §5.1)."""

from __future__ import annotations

import json
import os
import platform
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from image_encoder.core.encoder.contracts import EncodeLockError
from image_encoder.core.identity import generate_uuidv7

LOCK_FILENAME = ".encode.lock"


def _local_host_id() -> str:
    return f"{socket.gethostname()}:{platform.system()}"


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = getattr(ctypes, "windll", None)
        if kernel32 is None:
            return False
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        kernel32.kernel32.CloseHandle(handle)
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


@dataclass(frozen=True)
class LockHandle:
    path: Path
    lock_nonce: str
    pid: int
    host_id: str


class EncodeDestinationLock:
    """Exclusive ``O_CREAT | O_EXCL`` destination directory lock."""

    def __init__(self, dest_root: Path, plan_id: str) -> None:
        self._path = dest_root / LOCK_FILENAME
        self._plan_id = plan_id
        self._handle: LockHandle | None = None

    def acquire(self) -> LockHandle:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        host_id = _local_host_id()
        nonce = generate_uuidv7()
        pid = os.getpid()
        payload = json.dumps(
            {
                "pid": pid,
                "process_start_time": None,
                "host_id": host_id,
                "lock_nonce": nonce,
                "plan_id": self._plan_id,
                "acquired_at": datetime.now(UTC).isoformat(),
            },
            sort_keys=True,
        ).encode("utf-8")

        for _attempt in range(2):
            try:
                fd = os.open(str(self._path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                try:
                    os.write(fd, payload)
                    os.fsync(fd)
                finally:
                    os.close(fd)
                self._handle = LockHandle(path=self._path, lock_nonce=nonce, pid=pid, host_id=host_id)
                return self._handle
            except FileExistsError:
                self._try_reclaim_orphan(host_id)
        raise EncodeLockError(f"Could not acquire exclusive destination lock: {self._path}")

    def _try_reclaim_orphan(self, local_host_id: str) -> None:
        try:
            existing = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise EncodeLockError(f"Unreadable existing lock {self._path}: {exc}") from exc
        lock_host = str(existing.get("host_id") or "")
        lock_pid = int(existing.get("pid") or -1)
        if lock_host != local_host_id:
            raise EncodeLockError(
                f"Destination lock held by another host ({lock_host!r}); refusing auto-reclaim."
            )
        if _is_pid_alive(lock_pid):
            raise EncodeLockError(
                f"Destination lock held by active PID {lock_pid} on {local_host_id}."
            )
        try:
            self._path.unlink()
        except FileNotFoundError:
            return

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            existing = json.loads(self._path.read_text(encoding="utf-8"))
            if existing.get("lock_nonce") == self._handle.lock_nonce:
                self._path.unlink(missing_ok=True)
        except (OSError, json.JSONDecodeError):
            pass
        finally:
            self._handle = None

    def __enter__(self) -> LockHandle:
        return self.acquire()

    def __exit__(self, *_: object) -> None:
        self.release()
