"""Cross-platform native OS directory picker adapter (pure stdlib, GUI-4).

Executes blocking subprocess dialogs outside the ASGI event loop with single-flight
locking, a bounded timeout, ``shell=False``, and honest process-tree cleanup reporting.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

PickerEnvironment = Literal["windows", "wsl2", "linux", "headless"]


class PickerError(RuntimeError):
    """Structured error raised by ``DirectoryPicker``."""

    def __init__(self, code: str, message: str, *, status_code: int = 503) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class PickerCleanupResult:
    """Honest outcome of process-tree cleanup; never claims success when unverified."""

    tree_verified: bool
    pid: int | None = None
    pgid: int | None = None
    error: str | None = None


@dataclass(frozen=True)
class PickerResult:
    """Outcome of a single native directory-picker invocation."""

    status: Literal["selected", "cancelled"]
    path: str | None
    picker_mode: str = "native"
    cleanup: PickerCleanupResult | None = None


_POWERSHELL_DIALOG_SCRIPT = (
    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
    "Add-Type -AssemblyName System.Windows.Forms; "
    "$dlg = New-Object System.Windows.Forms.FolderBrowserDialog; "
    "$dlg.Description = 'Selecione um diretório de imagens'; "
    "$dlg.ShowNewFolderButton = $false; "
    "if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) { "
    "Write-Output $dlg.SelectedPath }"
)

_TKINTER_DIALOG_SCRIPT = (
    "import sys, tkinter as tk\n"
    "from tkinter import filedialog\n"
    "root = tk.Tk()\n"
    "root.withdraw()\n"
    "root.attributes('-topmost', True)\n"
    "selected = filedialog.askdirectory(title='Selecione um diretório de imagens')\n"
    "root.destroy()\n"
    "if selected:\n"
    "    sys.stdout.write(selected)\n"
)


def _minimal_env() -> dict[str, str]:
    allow = (
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_RUNTIME_DIR",
        "XAUTHORITY",
        "DBUS_SESSION_BUS_ADDRESS",
        "WSL_DISTRO_NAME",
        "WSL_INTEROP",
        "SystemRoot",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "TEMP",
        "TMP",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
    )
    return {k: os.environ[k] for k in allow if k in os.environ}


def _find_powershell() -> str | None:
    if os.name == "nt":
        found = shutil.which("powershell.exe") or shutil.which("pwsh.exe")
        if found:
            return found
        return None
    wsl_ps = Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
    if wsl_ps.is_file():
        return str(wsl_ps)
    return shutil.which("powershell.exe")


def _tkinter_available() -> bool:
    if not (os.name == "nt" or os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return False
    try:
        import importlib.util

        return importlib.util.find_spec("tkinter") is not None
    except Exception:
        return False


def detect_picker_environment() -> PickerEnvironment:
    """Detect the active directory-picker strategy environment."""
    if os.name == "nt":
        return "windows"
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        if _find_powershell() and shutil.which("wslpath"):
            return "wsl2"
        if _tkinter_available():
            return "linux"
        return "headless"
    if (
        (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
        and (shutil.which("zenity") or shutil.which("kdialog") or _tkinter_available())
    ):
        return "linux"
    return "headless"


def _resolve_windows_taskkill() -> str | None:
    system_root = os.environ.get("SYSTEMROOT") or r"C:\Windows"
    candidate = Path(system_root) / "System32" / "taskkill.exe"
    if candidate.is_file():
        return str(candidate)
    return shutil.which("taskkill.exe")


def _process_group_alive(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def terminate_posix_process_group(
    proc: subprocess.Popen[bytes],
    *,
    pgid: int | None = None,
    grace_seconds: float = 2.0,
) -> PickerCleanupResult:
    """Terminate a POSIX process group even if the leader has already exited."""
    group_id = pgid if pgid is not None else proc.pid
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(group_id, signal.SIGTERM)

    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None and not _process_group_alive(group_id):
            return PickerCleanupResult(tree_verified=True, pid=proc.pid, pgid=group_id)
        time.sleep(0.05)

    if _process_group_alive(group_id) or proc.poll() is None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(group_id, signal.SIGKILL)

    if proc.poll() is None:
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=2.0)

    alive = _process_group_alive(group_id)
    return PickerCleanupResult(
        tree_verified=not alive,
        pid=proc.pid,
        pgid=group_id,
        error="process_group_still_alive" if alive else None,
    )


def terminate_windows_process_tree(
    proc: subprocess.Popen[bytes],
    *,
    timeout_seconds: float = 5.0,
) -> PickerCleanupResult:
    """Terminate a Windows process tree via ``taskkill.exe /PID <pid> /T /F``.

    Never reports ``proc.kill()`` as equivalent to verified process-tree cleanup.
    """
    taskkill = _resolve_windows_taskkill()
    if taskkill is None:
        return PickerCleanupResult(
            tree_verified=False,
            pid=proc.pid,
            pgid=proc.pid,
            error="taskkill_unavailable",
        )

    try:
        completed = subprocess.run(
            [taskkill, "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True,
            timeout=timeout_seconds,
            shell=False,
            check=False,
        )
    except FileNotFoundError:
        return PickerCleanupResult(
            tree_verified=False,
            pid=proc.pid,
            pgid=proc.pid,
            error="taskkill_not_found",
        )
    except subprocess.TimeoutExpired:
        return PickerCleanupResult(
            tree_verified=False,
            pid=proc.pid,
            pgid=proc.pid,
            error="taskkill_timeout",
        )
    except OSError as exc:
        return PickerCleanupResult(
            tree_verified=False,
            pid=proc.pid,
            pgid=proc.pid,
            error=f"taskkill_os_error: {exc}",
        )

    if completed.returncode == 0:
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=1.0)
        return PickerCleanupResult(tree_verified=True, pid=proc.pid, pgid=proc.pid)

    stderr_text = (completed.stderr or b"").decode("utf-8", errors="replace").strip().lower()
    if (
        completed.returncode == 128
        and proc.poll() is not None
        and "not found" in stderr_text
    ):
        return PickerCleanupResult(tree_verified=True, pid=proc.pid, pgid=proc.pid)

    return PickerCleanupResult(
        tree_verified=False,
        pid=proc.pid,
        pgid=proc.pid,
        error=f"taskkill_exit_{completed.returncode}",
    )


def _convert_wsl_path(raw_windows_path: str, *, timeout_seconds: float = 5.0) -> str:
    wslpath = shutil.which("wslpath")
    if not wslpath:
        raise PickerError(
            "picker_unavailable",
            "wslpath utility is unavailable for WSL2 path conversion.",
            status_code=503,
        )
    try:
        completed = subprocess.run(
            [wslpath, "-u", "--", raw_windows_path],
            capture_output=True,
            timeout=timeout_seconds,
            shell=False,
            check=False,
            env=_minimal_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise PickerError(
            "invalid_picker_output",
            "Timed out converting selected Windows path via wslpath.",
            status_code=400,
        ) from exc
    except OSError as exc:
        raise PickerError(
            "invalid_picker_output",
            f"Failed executing wslpath: {exc}",
            status_code=400,
        ) from exc

    if completed.returncode != 0:
        raise PickerError(
            "invalid_picker_output",
            "Failed to convert selected Windows path to a valid WSL2 POSIX path.",
            status_code=400,
        )
    converted = completed.stdout.decode("utf-8", errors="strict").strip()
    if not converted or "\x00" in converted or not converted.startswith("/"):
        raise PickerError(
            "invalid_picker_output",
            "Converted WSL2 path is empty or malformed.",
            status_code=400,
        )
    return converted


class DirectoryPicker:
    """Single-flight native OS directory picker with bounded timeout and clean shutdown."""

    def __init__(self, *, timeout_seconds: float = 120.0, python_executable: str | None = None) -> None:
        self._timeout_seconds = timeout_seconds
        self._python_executable = python_executable
        self._single_flight = threading.Lock()
        self._state_lock = threading.Lock()
        self._active_proc: subprocess.Popen[bytes] | None = None
        self._active_pgid: int | None = None
        self._shutting_down = False

    def _build_command(self, env_kind: PickerEnvironment) -> tuple[list[str], bool]:
        """Return ``(argv, needs_wslpath_conversion)``."""
        import sys

        py_exe = self._python_executable or sys.executable
        if env_kind == "windows":
            ps = _find_powershell()
            if ps:
                return [
                    ps,
                    "-NoProfile",
                    "-NonInteractive",
                    "-STA",
                    "-Command",
                    _POWERSHELL_DIALOG_SCRIPT,
                ], False
            if _tkinter_available():
                return [py_exe, "-c", _TKINTER_DIALOG_SCRIPT], False
            raise PickerError(
                "picker_unavailable",
                "No native directory picker is available on Windows.",
                status_code=503,
            )

        if env_kind == "wsl2":
            ps = _find_powershell()
            if ps and shutil.which("wslpath"):
                return [
                    ps,
                    "-NoProfile",
                    "-NonInteractive",
                    "-STA",
                    "-Command",
                    _POWERSHELL_DIALOG_SCRIPT,
                ], True
            if _tkinter_available():
                return [py_exe, "-c", _TKINTER_DIALOG_SCRIPT], False
            raise PickerError(
                "picker_unavailable",
                "No native directory picker is available in WSL2.",
                status_code=503,
            )

        if env_kind == "linux":
            zenity = shutil.which("zenity")
            if zenity:
                return [
                    zenity,
                    "--file-selection",
                    "--directory",
                    "--title=Selecione um diretório de imagens",
                ], False
            kdialog = shutil.which("kdialog")
            if kdialog:
                return [kdialog, "--getexistingdirectory"], False
            if _tkinter_available():
                return [py_exe, "-c", _TKINTER_DIALOG_SCRIPT], False
            raise PickerError(
                "picker_unavailable",
                "No native directory picker (zenity/kdialog/tkinter) is available.",
                status_code=503,
            )

        raise PickerError(
            "picker_unavailable",
            "No graphical directory picker is available in this environment.",
            status_code=503,
        )

    def _terminate_proc(
        self, proc: subprocess.Popen[bytes], pgid: int | None
    ) -> PickerCleanupResult:
        if os.name == "nt":
            return terminate_windows_process_tree(proc)
        return terminate_posix_process_group(proc, pgid=pgid)

    def pick_directory(self) -> PickerResult:
        """Open a single native OS directory picker dialog synchronously."""
        if not self._single_flight.acquire(blocking=False):
            raise PickerError(
                "picker_busy",
                "A directory picker dialog is already open.",
                status_code=409,
            )
        proc: subprocess.Popen[bytes] | None = None
        pgid: int | None = None
        try:
            with self._state_lock:
                if self._shutting_down:
                    raise PickerError(
                        "picker_unavailable",
                        "Server is shutting down.",
                        status_code=503,
                    )
            env_kind = detect_picker_environment()
            cmd, needs_wsl_convert = self._build_command(env_kind)

            popen_kwargs: dict[str, object] = {
                "stdout": subprocess.PIPE,
                "stderr": subprocess.PIPE,
                "shell": False,
                "env": _minimal_env(),
            }
            if os.name == "nt":
                popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            else:
                popen_kwargs["start_new_session"] = True

            try:
                proc = subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[call-overload]
            except OSError as exc:
                raise PickerError(
                    "picker_unavailable",
                    f"Failed to launch native directory picker: {exc}",
                    status_code=503,
                ) from exc

            pgid = proc.pid
            with self._state_lock:
                self._active_proc = proc
                self._active_pgid = pgid

            try:
                stdout_b, _stderr_b = proc.communicate(timeout=self._timeout_seconds)
            except subprocess.TimeoutExpired as exc:
                cleanup = self._terminate_proc(proc, pgid)
                msg = (
                    "Directory picker timed out."
                    if cleanup.tree_verified
                    else f"Directory picker timed out (cleanup unverified: {cleanup.error})."
                )
                raise PickerError("picker_timeout", msg, status_code=408) from exc

            # User cancelled dialog (zenity/kdialog exit 1, or empty stdout on cancel).
            if proc.returncode != 0:
                if proc.returncode == 1:
                    return PickerResult(status="cancelled", path=None)
                raise PickerError(
                    "picker_failed",
                    f"Native directory picker exited with status {proc.returncode}.",
                    status_code=503,
                )

            try:
                selected = stdout_b.decode("utf-8", errors="strict").strip()
            except UnicodeDecodeError as exc:
                raise PickerError(
                    "invalid_picker_output",
                    "Native directory picker emitted invalid UTF-8 output.",
                    status_code=400,
                ) from exc

            if not selected:
                return PickerResult(status="cancelled", path=None)
            if "\x00" in selected or "\n" in selected or "\r" in selected:
                raise PickerError(
                    "invalid_picker_output",
                    "Native directory picker emitted malformed path output.",
                    status_code=400,
                )

            if needs_wsl_convert:
                selected = _convert_wsl_path(selected)

            return PickerResult(status="selected", path=selected)
        finally:
            if proc is not None and proc.poll() is None:
                self._terminate_proc(proc, pgid)
            with self._state_lock:
                self._active_proc = None
                self._active_pgid = None
            self._single_flight.release()

    def shutdown(self) -> PickerCleanupResult | None:
        """Terminate any active directory-picker dialog during server shutdown."""
        with self._state_lock:
            self._shutting_down = True
            proc = self._active_proc
            pgid = self._active_pgid
        if proc is None:
            return None
        return self._terminate_proc(proc, pgid)
