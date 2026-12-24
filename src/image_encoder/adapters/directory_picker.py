"""Cross-platform native OS directory picker adapter (pure stdlib, GUI-4 / GUI-4.1).

Executes blocking subprocess dialogs outside the ASGI event loop with:
- Single-flight locking and a bounded 120-second timeout;
- ``shell=False`` and a minimal environment allowlist for all subprocesses;
- Atomic launch-reservation coordination with ``shutdown()`` (GUI4-PICKER-001);
- POSIX process-group cleanup and Windows Job Object ownership with
  ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`` (GUI4-WIN-001);
- Honest ``PickerCleanupResult`` reporting (never equates ``proc.kill()`` or
  "leader PID not found" with verified process-tree termination).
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
from typing import Literal, Protocol

PickerEnvironment = Literal["windows", "wsl2", "linux", "headless"]

# Win32 Job Object constants (stdlib ctypes only; no external dependencies).
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION_CLASS = 1
PROCESS_SET_QUOTA = 0x0100
PROCESS_TERMINATE = 0x0001
CREATE_SUSPENDED = 0x00000004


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


class Win32JobApi(Protocol):
    """Minimal injectable Win32 Job Object boundary for deterministic testing."""

    def create_kill_on_close_job(self) -> int:
        """Create a Job Object configured with ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE``."""
        ...

    def assign_process(self, job_handle: int, pid: int) -> None:
        """Assign ``pid`` to ``job_handle``; raise ``OSError`` on failure."""
        ...

    def terminate_and_verify(
        self,
        job_handle: int,
        *,
        exit_code: int = 1,
        timeout_seconds: float = 5.0,
    ) -> tuple[bool, str | None]:
        """Terminate all processes in the job and verify ``ActiveProcesses == 0``."""
        ...

    def close_job(self, job_handle: int) -> None:
        """Close the Job Object handle deterministically."""
        ...


class _RealWin32JobApi:
    """Stdlib ``ctypes`` implementation of ``Win32JobApi`` for native Windows hosts."""

    def __init__(self) -> None:
        import ctypes

        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]

    def create_kill_on_close_job(self) -> int:
        import ctypes
        from ctypes import wintypes

        k32 = self._kernel32

        class _IoCounters(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class _BasicLimitInfo(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class _ExtendedLimitInfo(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", _BasicLimitInfo),
                ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        job = k32.CreateJobObjectW(None, None)
        if not job:
            raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")  # type: ignore[attr-defined]

        info = _ExtendedLimitInfo()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = k32.SetInformationJobObject(
            job,
            JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            err = ctypes.get_last_error()  # type: ignore[attr-defined]
            k32.CloseHandle(job)
            raise OSError(err, "SetInformationJobObject failed")
        return int(job)

    def assign_process(self, job_handle: int, pid: int) -> None:
        import ctypes

        k32 = self._kernel32
        proc_handle = k32.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, int(pid))
        if not proc_handle:
            raise OSError(
                ctypes.get_last_error(),  # type: ignore[attr-defined]
                "OpenProcess failed for Job Object assignment",
            )
        try:
            if not k32.AssignProcessToJobObject(job_handle, proc_handle):
                raise OSError(
                    ctypes.get_last_error(),  # type: ignore[attr-defined]
                    "AssignProcessToJobObject failed",
                )
        finally:
            k32.CloseHandle(proc_handle)

    def _active_processes(self, job_handle: int) -> int:
        import ctypes
        from ctypes import wintypes

        k32 = self._kernel32

        class _BasicAccountingInfo(ctypes.Structure):
            _fields_ = [
                ("TotalUserTime", ctypes.c_int64),
                ("TotalKernelTime", ctypes.c_int64),
                ("ThisPeriodTotalUserTime", ctypes.c_int64),
                ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                ("TotalPageFaultCount", wintypes.DWORD),
                ("TotalProcesses", wintypes.DWORD),
                ("ActiveProcesses", wintypes.DWORD),
                ("TotalTerminatedProcesses", wintypes.DWORD),
            ]

        acct = _BasicAccountingInfo()
        ret_len = wintypes.DWORD(0)
        ok = k32.QueryInformationJobObject(
            job_handle,
            JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION_CLASS,
            ctypes.byref(acct),
            ctypes.sizeof(acct),
            ctypes.byref(ret_len),
        )
        if not ok:
            raise OSError(
                ctypes.get_last_error(),  # type: ignore[attr-defined]
                "QueryInformationJobObject failed",
            )
        return int(acct.ActiveProcesses)

    def terminate_and_verify(
        self,
        job_handle: int,
        *,
        exit_code: int = 1,
        timeout_seconds: float = 5.0,
    ) -> tuple[bool, str | None]:
        k32 = self._kernel32
        if not k32.TerminateJobObject(job_handle, int(exit_code)):
            return False, "job_terminate_failed"
        deadline = time.monotonic() + timeout_seconds
        while time.monotonic() < deadline:
            try:
                active = self._active_processes(job_handle)
            except OSError as exc:
                return False, f"job_query_failed: {exc}"
            if active == 0:
                return True, None
            time.sleep(0.05)
        return False, "job_active_processes_remaining"

    def close_job(self, job_handle: int) -> None:
        self._kernel32.CloseHandle(job_handle)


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
        return shutil.which("powershell.exe") or shutil.which("pwsh.exe")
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
    job_handle: int | None = None,
    job_api: Win32JobApi | None = None,
    timeout_seconds: float = 5.0,
) -> PickerCleanupResult:
    """Terminate a Windows process tree via Job Object ownership (preferred) or taskkill.

    Invariants (GUI4-WIN-001):
    - When ``job_handle`` is owned, calls ``TerminateJobObject`` and verifies
      ``ActiveProcesses == 0`` before closing the handle deterministically.
    - Without a Job Object handle, never treats ``taskkill`` exit 128 ("leader PID
      not found") as proof that descendants have exited.
    - Never downgrades to ``proc.kill()`` while reporting ``tree_verified=True``.
    """
    if job_handle is not None and job_api is not None:
        verified = False
        err: str | None = None
        try:
            verified, err = job_api.terminate_and_verify(
                job_handle,
                exit_code=1,
                timeout_seconds=timeout_seconds,
            )
            with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                proc.wait(timeout=1.0)
        finally:
            with contextlib.suppress(OSError):
                job_api.close_job(job_handle)
        return PickerCleanupResult(
            tree_verified=verified,
            pid=proc.pid,
            pgid=proc.pid,
            error=err,
        )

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

    # Exit 128 ("process not found") is NOT evidence that descendants exited (GUI4-WIN-001).
    if completed.returncode == 128:
        return PickerCleanupResult(
            tree_verified=False,
            pid=proc.pid,
            pgid=proc.pid,
            error="leader_not_found_descendants_unverified",
        )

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
    """Single-flight native OS directory picker with atomic shutdown coordination."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 120.0,
        python_executable: str | None = None,
        win32_job_api: Win32JobApi | None = None,
    ) -> None:
        self._timeout_seconds = timeout_seconds
        self._python_executable = python_executable
        self._win32_job_api: Win32JobApi | None = win32_job_api
        self._single_flight = threading.Lock()
        self._state_lock = threading.Lock()
        self._state_cond = threading.Condition(self._state_lock)
        self._shutting_down = False
        self._launching = False
        self._active_proc: subprocess.Popen[bytes] | None = None
        self._active_pgid: int | None = None
        self._active_job: int | None = None

    def _effective_job_api(self) -> Win32JobApi | None:
        if self._win32_job_api is not None:
            return self._win32_job_api
        if os.name == "nt":
            return _RealWin32JobApi()
        return None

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

    def _terminate_handles(
        self,
        proc: subprocess.Popen[bytes],
        pgid: int | None,
        job_handle: int | None,
    ) -> PickerCleanupResult:
        if os.name == "nt" or job_handle is not None:
            return terminate_windows_process_tree(
                proc,
                job_handle=job_handle,
                job_api=self._effective_job_api(),
            )
        return terminate_posix_process_group(proc, pgid=pgid)

    def _claim_active_handles(
        self,
    ) -> tuple[subprocess.Popen[bytes] | None, int | None, int | None]:
        """Atomically claim and clear active process/job handles so cleanup runs at most once."""
        with self._state_cond:
            proc = self._active_proc
            pgid = self._active_pgid
            job_handle = self._active_job
            self._active_proc = None
            self._active_pgid = None
            self._active_job = None
            return proc, pgid, job_handle

    def _spawn_with_optional_job(
        self, cmd: list[str]
    ) -> tuple[subprocess.Popen[bytes], int | None]:
        """Launch picker subprocess and attach Windows Job Object when applicable."""
        job_api = self._effective_job_api()
        job_handle: int | None = None
        use_windows_job = os.name == "nt" or self._win32_job_api is not None

        if use_windows_job and job_api is not None:
            try:
                job_handle = job_api.create_kill_on_close_job()
            except OSError as exc:
                raise PickerError(
                    "picker_unavailable",
                    f"Failed to create Windows Job Object for picker: {exc}",
                    status_code=503,
                ) from exc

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
            if job_handle is not None and job_api is not None:
                with contextlib.suppress(OSError):
                    job_api.close_job(job_handle)
            raise PickerError(
                "picker_unavailable",
                f"Failed to launch native directory picker: {exc}",
                status_code=503,
            ) from exc

        if job_handle is not None and job_api is not None:
            try:
                job_api.assign_process(job_handle, proc.pid)
            except OSError as exc:
                # Fail closed: terminate spawned process immediately and close job handle.
                with contextlib.suppress(OSError):
                    proc.kill()
                with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                    proc.wait(timeout=2.0)
                with contextlib.suppress(OSError):
                    job_api.close_job(job_handle)
                raise PickerError(
                    "picker_unavailable",
                    f"Failed to assign picker process to Job Object: {exc}",
                    status_code=503,
                ) from exc

        return proc, job_handle

    def pick_directory(self) -> PickerResult:
        """Open a single native OS directory picker dialog synchronously."""
        if not self._single_flight.acquire(blocking=False):
            raise PickerError(
                "picker_busy",
                "A directory picker dialog is already open.",
                status_code=409,
            )
        reservation_active = False
        try:
            # Step 1: Atomically reserve launch right only if shutdown has not begun.
            with self._state_cond:
                if self._shutting_down:
                    raise PickerError(
                        "picker_unavailable",
                        "Server is shutting down.",
                        status_code=503,
                    )
                self._launching = True
                reservation_active = True

            # Step 2: Build command and launch outside _state_lock (never block shutdown forever).
            env_kind = detect_picker_environment()
            cmd, needs_wsl_convert = self._build_command(env_kind)
            proc, job_handle = self._spawn_with_optional_job(cmd)

            # Step 3: Atomically publish handles and release launch reservation.
            with self._state_cond:
                self._active_proc = proc
                self._active_pgid = proc.pid
                self._active_job = job_handle
                self._launching = False
                reservation_active = False
                shutdown_won = self._shutting_down
                self._state_cond.notify_all()

            if shutdown_won:
                claimed_proc, claimed_pgid, claimed_job = self._claim_active_handles()
                if claimed_proc is not None:
                    self._terminate_handles(claimed_proc, claimed_pgid, claimed_job)
                raise PickerError(
                    "picker_unavailable",
                    "Server is shutting down.",
                    status_code=503,
                )

            try:
                stdout_b, _stderr_b = proc.communicate(timeout=self._timeout_seconds)
            except subprocess.TimeoutExpired as exc:
                claimed_proc, claimed_pgid, claimed_job = self._claim_active_handles()
                cleanup = (
                    self._terminate_handles(claimed_proc, claimed_pgid, claimed_job)
                    if claimed_proc is not None
                    else PickerCleanupResult(tree_verified=False, error="handle_already_claimed")
                )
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
            if reservation_active:
                with self._state_cond:
                    self._launching = False
                    self._state_cond.notify_all()
            claimed_proc, claimed_pgid, claimed_job = self._claim_active_handles()
            if claimed_proc is not None:
                if claimed_proc.poll() is None:
                    self._terminate_handles(claimed_proc, claimed_pgid, claimed_job)
                elif claimed_job is not None:
                    # Ensure Windows Job Object is terminated & closed even after leader exit.
                    self._terminate_handles(claimed_proc, claimed_pgid, claimed_job)
            self._single_flight.release()

    def shutdown(self, *, wait_timeout: float = 5.0) -> PickerCleanupResult | None:
        """Stop new launches, wait boundedly for any in-flight launch, and clean up active tree."""
        deadline = time.monotonic() + wait_timeout
        with self._state_cond:
            self._shutting_down = True
            while self._launching:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return PickerCleanupResult(
                        tree_verified=False,
                        error="launch_reservation_timeout",
                    )
                self._state_cond.wait(timeout=remaining)
            proc = self._active_proc
            pgid = self._active_pgid
            job_handle = self._active_job
            self._active_proc = None
            self._active_pgid = None
            self._active_job = None

        if proc is None:
            return None
        return self._terminate_handles(proc, pgid, job_handle)
