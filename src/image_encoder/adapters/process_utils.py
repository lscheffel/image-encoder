"""Hardened subprocess execution utilities for external encoder/metadata adapters."""

from __future__ import annotations

import contextlib
import hashlib
import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ALLOWED_ENV_POSIX: frozenset[str] = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TERM",
        "TMPDIR",
        "TMP",
        "TEMP",
        "PYTHONUTF8",
        "PYTHONIOENCODING",
    }
)
ALLOWED_ENV_WINDOWS: frozenset[str] = frozenset(
    {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "SYSTEMDRIVE",
        "USERPROFILE",
        "HOME",
        "HOMEDRIVE",
        "HOMEPATH",
        "LOCALAPPDATA",
        "APPDATA",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "TEMP",
        "TMP",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "PYTHONUTF8",
        "PYTHONIOENCODING",
    }
)


def build_allowlisted_env() -> dict[str, str]:
    """Return a minimal allowlisted environment dictionary for child processes."""
    if os.name == "nt":
        allowed = {k.upper() for k in ALLOWED_ENV_WINDOWS}
        return {k: v for k, v in os.environ.items() if k.upper() in allowed}
    return {k: v for k, v in os.environ.items() if k in ALLOWED_ENV_POSIX}


def compute_executable_sha256(exe_path: str | Path) -> str | None:
    """Compute SHA-256 of an external binary to prevent silent binary substitution."""
    p = Path(exe_path)
    if not p.is_file():
        return None
    digest = hashlib.sha256()
    try:
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    """Kill a subprocess and any descendants across POSIX and Windows."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        with contextlib.suppress(OSError):
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                shell=False,
                capture_output=True,
                timeout=5,
                check=False,
            )
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=2)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        proc.kill()


@dataclass(frozen=True)
class ProcessResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool = False


def run_safe_process(
    cmd: list[str],
    *,
    timeout_seconds: float,
    max_capture_chars: int = 65536,
) -> ProcessResult:
    """Execute a subprocess with ``shell=False``, allowlisted env, timeout, and tree-kill."""
    kwargs: dict[str, Any] = {
        "shell": False,
        "env": build_allowlisted_env(),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
    }
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **kwargs)
    try:
        out, err = proc.communicate(timeout=timeout_seconds)
        return ProcessResult(
            exit_code=int(proc.returncode if proc.returncode is not None else -1),
            stdout=(out or "")[:max_capture_chars],
            stderr=(err or "")[:max_capture_chars],
            timed_out=False,
        )
    except subprocess.TimeoutExpired:
        terminate_process_tree(proc)
        out, err = proc.communicate()
        return ProcessResult(
            exit_code=-1,
            stdout=(out or "")[:max_capture_chars],
            stderr=(err or "")[:max_capture_chars],
            timed_out=True,
        )
