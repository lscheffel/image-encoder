"""Cross-platform native OS directory picker adapter (pure stdlib, GUI-4 / GUI-4.2).

Executes blocking subprocess dialogs outside the ASGI event loop with:
- Single-flight locking and a bounded 120-second operational timeout;
- ``shell=False`` and a minimal environment allowlist for all subprocesses;
- Strict launch-reservation coordination with ``shutdown()`` so no process can
  ever be launched after ``shutdown()`` returns (GUI4-PICKER-002);
- Explicit 64-bit-safe ``argtypes`` / ``restype`` for all Win32 kernel32 APIs
  (GUI4-WIN-002);
- Windows suspended process creation -> Job Object assignment -> ``ResumeThread``
  with ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`` (GUI4-WIN-003);
- Honest ``PickerCleanupResult`` reporting (never equates ``proc.kill()`` or
  "leader PID not found" with verified process-tree termination).
"""

from __future__ import annotations

import contextlib
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

PickerEnvironment = Literal["windows", "wsl2", "linux", "headless"]

# Win32 Job Object & Process constants (stdlib ctypes only; zero external dependencies).
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9
JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION_CLASS = 1
PROCESS_SET_QUOTA = 0x0100
PROCESS_TERMINATE = 0x0001
CREATE_SUSPENDED = 0x00000004
CREATE_NO_WINDOW = 0x08000000
CREATE_UNICODE_ENVIRONMENT = 0x00000400
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
STARTF_USESTDHANDLES = 0x00000100
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
CREATE_ALWAYS = 2
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x00000080


def build_windows_environment_block(env: Mapping[str, str]) -> str:
    """Build a Win32 Unicode environment block sorted case-insensitively with double-NUL end."""
    if not env:
        return "\x00\x00"
    ordered = sorted(env.items(), key=lambda item: item[0].casefold())
    return "".join(f"{key}={value}\x00" for key, value in ordered) + "\x00"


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


@dataclass(frozen=True)
class SuspendedWindowsProcess:
    """Opaque Win32 process/thread handles returned by ``create_suspended_process``."""

    pid: int
    process_handle: int
    thread_handle: int
    stdout_path: Path | None = None


class Win32JobApi(Protocol):
    """Minimal injectable Win32 Job Object + suspended-spawn boundary for deterministic tests."""

    def create_kill_on_close_job(self) -> int:
        """Create a Job Object configured with ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE``."""
        ...

    def create_suspended_process(
        self,
        cmd: Sequence[str],
        *,
        env: dict[str, str] | None = None,
        stdout_path: Path | None = None,
    ) -> SuspendedWindowsProcess:
        """Spawn a Windows process in suspended state (``CREATE_SUSPENDED``)."""
        ...

    def assign_process_handle(self, job_handle: int, process_handle: int) -> None:
        """Assign a suspended ``process_handle`` to ``job_handle``; raise ``OSError`` on failure."""
        ...

    def resume_thread(self, thread_handle: int) -> None:
        """Resume the primary thread ONLY after Job Object assignment succeeds."""
        ...

    def wait_for_process(self, process_handle: int, *, timeout_seconds: float) -> tuple[bool, int | None]:
        """Wait for process handle up to ``timeout_seconds``; return ``(exited, exit_code)``."""
        ...

    def terminate_process_handle(self, process_handle: int, *, exit_code: int = 1) -> None:
        """Terminate an individual suspended/failed process handle."""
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

    def close_handle(self, handle: int) -> None:
        """Close a Win32 HANDLE deterministically."""
        ...


def configure_kernel32_signatures(k32: Any) -> None:
    """Declare explicit 64-bit-safe ``argtypes`` and ``restype`` for all Win32 calls (GUI4-WIN-002).

    Prevents default ``c_int`` return-type truncation of 64-bit ``HANDLE`` values on Windows x64.
    """
    import ctypes
    from ctypes import wintypes

    handle_t = wintypes.HANDLE
    dword_t = wintypes.DWORD
    bool_t = wintypes.BOOL
    lpvoid_t = wintypes.LPVOID
    lpcwstr_t = wintypes.LPCWSTR
    lpwstr_t = wintypes.LPWSTR

    k32.CreateJobObjectW.argtypes = [lpvoid_t, lpcwstr_t]
    k32.CreateJobObjectW.restype = handle_t

    k32.SetInformationJobObject.argtypes = [handle_t, dword_t, lpvoid_t, dword_t]
    k32.SetInformationJobObject.restype = bool_t

    k32.AssignProcessToJobObject.argtypes = [handle_t, handle_t]
    k32.AssignProcessToJobObject.restype = bool_t

    k32.TerminateJobObject.argtypes = [handle_t, wintypes.UINT]
    k32.TerminateJobObject.restype = bool_t

    k32.QueryInformationJobObject.argtypes = [
        handle_t,
        dword_t,
        lpvoid_t,
        dword_t,
        ctypes.POINTER(dword_t),
    ]
    k32.QueryInformationJobObject.restype = bool_t

    k32.CloseHandle.argtypes = [handle_t]
    k32.CloseHandle.restype = bool_t

    k32.OpenProcess.argtypes = [dword_t, bool_t, dword_t]
    k32.OpenProcess.restype = handle_t

    k32.CreateProcessW.argtypes = [
        lpcwstr_t,
        lpwstr_t,
        lpvoid_t,
        lpvoid_t,
        bool_t,
        dword_t,
        lpvoid_t,
        lpcwstr_t,
        lpvoid_t,
        lpvoid_t,
    ]
    k32.CreateProcessW.restype = bool_t

    k32.ResumeThread.argtypes = [handle_t]
    k32.ResumeThread.restype = dword_t

    k32.TerminateProcess.argtypes = [handle_t, wintypes.UINT]
    k32.TerminateProcess.restype = bool_t

    k32.WaitForSingleObject.argtypes = [handle_t, dword_t]
    k32.WaitForSingleObject.restype = dword_t

    k32.GetExitCodeProcess.argtypes = [handle_t, ctypes.POINTER(dword_t)]
    k32.GetExitCodeProcess.restype = bool_t

    k32.CreateFileW.argtypes = [
        lpcwstr_t,
        dword_t,
        dword_t,
        lpvoid_t,
        dword_t,
        dword_t,
        handle_t,
    ]
    k32.CreateFileW.restype = handle_t

    k32.InitializeProcThreadAttributeList.argtypes = [
        lpvoid_t,
        dword_t,
        dword_t,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    k32.InitializeProcThreadAttributeList.restype = bool_t

    k32.UpdateProcThreadAttribute.argtypes = [
        lpvoid_t,
        dword_t,
        ctypes.c_size_t,
        lpvoid_t,
        ctypes.c_size_t,
        lpvoid_t,
        lpvoid_t,
    ]
    k32.UpdateProcThreadAttribute.restype = bool_t

    k32.DeleteProcThreadAttributeList.argtypes = [lpvoid_t]
    k32.DeleteProcThreadAttributeList.restype = None


class _RealWin32JobApi:
    """Stdlib ``ctypes`` implementation of ``Win32JobApi`` for native Windows hosts."""

    def __init__(self) -> None:
        import ctypes

        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        configure_kernel32_signatures(self._kernel32)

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

    def create_suspended_process(
        self,
        cmd: Sequence[str],
        *,
        env: dict[str, str] | None = None,
        stdout_path: Path | None = None,
    ) -> SuspendedWindowsProcess:
        import ctypes
        from ctypes import wintypes

        k32 = self._kernel32

        class _SecurityAttributes(ctypes.Structure):
            _fields_ = [
                ("nLength", wintypes.DWORD),
                ("lpSecurityDescriptor", wintypes.LPVOID),
                ("bInheritHandle", wintypes.BOOL),
            ]

        class _StartupInfoW(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("lpReserved", wintypes.LPWSTR),
                ("lpDesktop", wintypes.LPWSTR),
                ("lpTitle", wintypes.LPWSTR),
                ("dwX", wintypes.DWORD),
                ("dwY", wintypes.DWORD),
                ("dwXSize", wintypes.DWORD),
                ("dwYSize", wintypes.DWORD),
                ("dwXCountChars", wintypes.DWORD),
                ("dwYCountChars", wintypes.DWORD),
                ("dwFillAttribute", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("wShowWindow", wintypes.WORD),
                ("cbReserved2", wintypes.WORD),
                ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
                ("hStdInput", wintypes.HANDLE),
                ("hStdOutput", wintypes.HANDLE),
                ("hStdError", wintypes.HANDLE),
            ]

        class _StartupInfoExW(ctypes.Structure):
            _fields_ = [
                ("StartupInfo", _StartupInfoW),
                ("lpAttributeList", wintypes.LPVOID),
            ]

        class _ProcessInformation(ctypes.Structure):
            _fields_ = [
                ("hProcess", wintypes.HANDLE),
                ("hThread", wintypes.HANDLE),
                ("dwProcessId", wintypes.DWORD),
                ("dwThreadId", wintypes.DWORD),
            ]

        si_ex = _StartupInfoExW()
        pi = _ProcessInformation()

        stdin_handle: int | None = None
        stdout_handle: int | None = None
        attr_buf: Any = None
        attr_list_initialized = False
        handle_array: Any = None
        inherit_handles = False
        creation_flags = CREATE_SUSPENDED | CREATE_NO_WINDOW | CREATE_UNICODE_ENVIRONMENT
        try:
            if stdout_path is not None:
                sa = _SecurityAttributes()
                sa.nLength = ctypes.sizeof(sa)
                sa.lpSecurityDescriptor = None
                sa.bInheritHandle = True
                invalid = ctypes.c_void_p(-1).value

                h_in = k32.CreateFileW(
                    "NUL",
                    GENERIC_READ,
                    FILE_SHARE_READ | FILE_SHARE_WRITE,
                    ctypes.byref(sa),
                    OPEN_EXISTING,
                    FILE_ATTRIBUTE_NORMAL,
                    None,
                )
                if not h_in or int(h_in) == invalid:
                    raise OSError(
                        ctypes.get_last_error(),  # type: ignore[attr-defined]
                        "CreateFileW failed for stdin NUL handle",
                    )
                stdin_handle = int(h_in)

                h_out = k32.CreateFileW(
                    str(stdout_path),
                    GENERIC_WRITE,
                    FILE_SHARE_READ | FILE_SHARE_WRITE,
                    ctypes.byref(sa),
                    CREATE_ALWAYS,
                    FILE_ATTRIBUTE_NORMAL,
                    None,
                )
                if not h_out or int(h_out) == invalid:
                    raise OSError(
                        ctypes.get_last_error(),  # type: ignore[attr-defined]
                        "CreateFileW failed for stdout capture",
                    )
                stdout_handle = int(h_out)

                # Restrict inherited handles strictly to [stdin_handle, stdout_handle] (GUI4-WIN-006).
                attr_size = ctypes.c_size_t(0)
                k32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(attr_size))
                if attr_size.value == 0:
                    raise OSError(
                        ctypes.get_last_error(),  # type: ignore[attr-defined]
                        "InitializeProcThreadAttributeList size query failed",
                    )
                attr_buf = ctypes.create_string_buffer(attr_size.value)
                if not k32.InitializeProcThreadAttributeList(attr_buf, 1, 0, ctypes.byref(attr_size)):
                    raise OSError(
                        ctypes.get_last_error(),  # type: ignore[attr-defined]
                        "InitializeProcThreadAttributeList failed",
                    )
                attr_list_initialized = True

                handle_array = (wintypes.HANDLE * 2)(stdin_handle, stdout_handle)
                if not k32.UpdateProcThreadAttribute(
                    attr_buf,
                    0,
                    PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                    ctypes.byref(handle_array),
                    ctypes.sizeof(handle_array),
                    None,
                    None,
                ):
                    raise OSError(
                        ctypes.get_last_error(),  # type: ignore[attr-defined]
                        "UpdateProcThreadAttribute failed for handle allowlist",
                    )

                si_ex.StartupInfo.cb = ctypes.sizeof(_StartupInfoExW)
                si_ex.StartupInfo.dwFlags = STARTF_USESTDHANDLES
                si_ex.StartupInfo.hStdInput = stdin_handle
                si_ex.StartupInfo.hStdOutput = stdout_handle
                si_ex.StartupInfo.hStdError = stdout_handle
                si_ex.lpAttributeList = ctypes.cast(attr_buf, wintypes.LPVOID)
                creation_flags |= EXTENDED_STARTUPINFO_PRESENT
                inherit_handles = True
            else:
                si_ex.StartupInfo.cb = ctypes.sizeof(_StartupInfoW)

            cmd_line = ctypes.create_unicode_buffer(subprocess.list2cmdline(list(cmd)))
            env_block: Any = None
            if env is not None:
                env_block = ctypes.create_unicode_buffer(build_windows_environment_block(env))

            ok = k32.CreateProcessW(
                None,
                cmd_line,
                None,
                None,
                inherit_handles,
                creation_flags,
                env_block,
                None,
                ctypes.byref(si_ex),
                ctypes.byref(pi),
            )
            if not ok:
                raise OSError(ctypes.get_last_error(), "CreateProcessW failed")  # type: ignore[attr-defined]
        finally:
            if attr_list_initialized and attr_buf is not None:
                k32.DeleteProcThreadAttributeList(attr_buf)
            if stdout_handle is not None:
                k32.CloseHandle(stdout_handle)
            if stdin_handle is not None:
                k32.CloseHandle(stdin_handle)

        return SuspendedWindowsProcess(
            pid=int(pi.dwProcessId),
            process_handle=int(pi.hProcess),
            thread_handle=int(pi.hThread),
            stdout_path=stdout_path,
        )

    def assign_process_handle(self, job_handle: int, process_handle: int) -> None:
        import ctypes

        if not self._kernel32.AssignProcessToJobObject(job_handle, process_handle):
            raise OSError(
                ctypes.get_last_error(),  # type: ignore[attr-defined]
                "AssignProcessToJobObject failed",
            )

    def resume_thread(self, thread_handle: int) -> None:
        import ctypes

        prev_suspend = self._kernel32.ResumeThread(thread_handle)
        if prev_suspend == 0xFFFFFFFF:
            raise OSError(
                ctypes.get_last_error(),  # type: ignore[attr-defined]
                "ResumeThread failed",
            )

    def wait_for_process(
        self, process_handle: int, *, timeout_seconds: float
    ) -> tuple[bool, int | None]:
        import ctypes
        from ctypes import wintypes

        timeout_ms = max(0, int(timeout_seconds * 1000))
        wait_res = int(self._kernel32.WaitForSingleObject(process_handle, timeout_ms))
        if wait_res == WAIT_TIMEOUT:
            return False, None
        if wait_res != WAIT_OBJECT_0:
            raise OSError(ctypes.get_last_error(), "WaitForSingleObject failed")  # type: ignore[attr-defined]
        exit_code = wintypes.DWORD(0)
        if not self._kernel32.GetExitCodeProcess(process_handle, ctypes.byref(exit_code)):
            return True, None
        return True, int(exit_code.value)

    def terminate_process_handle(self, process_handle: int, *, exit_code: int = 1) -> None:
        import ctypes

        if not self._kernel32.TerminateProcess(process_handle, int(exit_code)):
            err = ctypes.get_last_error()  # type: ignore[attr-defined]
            raise OSError(err, "TerminateProcess failed")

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
        if not self._kernel32.TerminateJobObject(job_handle, int(exit_code)):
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

    def close_handle(self, handle: int) -> None:
        self._kernel32.CloseHandle(handle)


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


def terminate_windows_job(
    *,
    pid: int,
    job_handle: int,
    process_handle: int | None,
    job_api: Win32JobApi,
    timeout_seconds: float = 5.0,
) -> PickerCleanupResult:
    """Terminate a Windows Job Object, verify ``ActiveProcesses == 0``, and close handles once."""
    verified = False
    err: str | None = None
    try:
        verified, err = job_api.terminate_and_verify(
            job_handle,
            exit_code=1,
            timeout_seconds=timeout_seconds,
        )
        if process_handle is not None:
            with contextlib.suppress(OSError):
                job_api.wait_for_process(process_handle, timeout_seconds=1.0)
    finally:
        if process_handle is not None:
            with contextlib.suppress(OSError):
                job_api.close_handle(process_handle)
        with contextlib.suppress(OSError):
            job_api.close_handle(job_handle)
    return PickerCleanupResult(tree_verified=verified, pid=pid, pgid=pid, error=err)


def terminate_windows_process_tree(
    proc: subprocess.Popen[bytes] | None,
    *,
    job_handle: int | None = None,
    process_handle: int | None = None,
    pid: int | None = None,
    job_api: Win32JobApi | None = None,
    timeout_seconds: float = 5.0,
) -> PickerCleanupResult:
    """Terminate a Windows process tree via Job Object ownership (preferred) or taskkill."""
    target_pid = pid if pid is not None else (proc.pid if proc is not None else 0)
    if job_handle is not None and job_api is not None:
        return terminate_windows_job(
            pid=target_pid,
            job_handle=job_handle,
            process_handle=process_handle,
            job_api=job_api,
            timeout_seconds=timeout_seconds,
        )

    taskkill = _resolve_windows_taskkill()
    if taskkill is None:
        return PickerCleanupResult(
            tree_verified=False,
            pid=target_pid,
            pgid=target_pid,
            error="taskkill_unavailable",
        )

    try:
        completed = subprocess.run(
            [taskkill, "/PID", str(target_pid), "/T", "/F"],
            capture_output=True,
            timeout=timeout_seconds,
            shell=False,
            check=False,
        )
    except FileNotFoundError:
        return PickerCleanupResult(
            tree_verified=False,
            pid=target_pid,
            pgid=target_pid,
            error="taskkill_not_found",
        )
    except subprocess.TimeoutExpired:
        return PickerCleanupResult(
            tree_verified=False,
            pid=target_pid,
            pgid=target_pid,
            error="taskkill_timeout",
        )
    except OSError as exc:
        return PickerCleanupResult(
            tree_verified=False,
            pid=target_pid,
            pgid=target_pid,
            error=f"taskkill_os_error: {exc}",
        )

    if completed.returncode == 0:
        if proc is not None:
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=1.0)
        return PickerCleanupResult(tree_verified=True, pid=target_pid, pgid=target_pid)

    # Exit 128 ("process not found") is NOT evidence that descendants exited (GUI4-WIN-001).
    if completed.returncode == 128:
        return PickerCleanupResult(
            tree_verified=False,
            pid=target_pid,
            pgid=target_pid,
            error="leader_not_found_descendants_unverified",
        )

    return PickerCleanupResult(
        tree_verified=False,
        pid=target_pid,
        pgid=target_pid,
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
    """Single-flight native OS directory picker with strict atomic shutdown coordination."""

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
        self._active_posix_proc: subprocess.Popen[bytes] | None = None
        self._active_posix_pgid: int | None = None
        self._active_win_proc: SuspendedWindowsProcess | None = None
        self._active_job_handle: int | None = None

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

    def _claim_active_handles(
        self,
    ) -> tuple[subprocess.Popen[bytes] | None, int | None, SuspendedWindowsProcess | None, int | None]:
        """Atomically claim and clear active handles so cleanup/close executes at most once."""
        with self._state_cond:
            p_proc = self._active_posix_proc
            p_pgid = self._active_posix_pgid
            w_proc = self._active_win_proc
            j_handle = self._active_job_handle
            self._active_posix_proc = None
            self._active_posix_pgid = None
            self._active_win_proc = None
            self._active_job_handle = None
            return p_proc, p_pgid, w_proc, j_handle

    def _terminate_claimed(
        self,
        p_proc: subprocess.Popen[bytes] | None,
        p_pgid: int | None,
        w_proc: SuspendedWindowsProcess | None,
        j_handle: int | None,
    ) -> PickerCleanupResult | None:
        if w_proc is not None and j_handle is not None:
            job_api = self._effective_job_api()
            if job_api is None:
                return PickerCleanupResult(
                    tree_verified=False,
                    pid=w_proc.pid,
                    pgid=w_proc.pid,
                    error="win32_job_api_unavailable",
                )
            return terminate_windows_job(
                pid=w_proc.pid,
                job_handle=j_handle,
                process_handle=w_proc.process_handle,
                job_api=job_api,
            )
        if p_proc is not None:
            return terminate_posix_process_group(p_proc, pgid=p_pgid)
        return None

    def _spawn_windows_suspended_and_assign(
        self,
        cmd: list[str],
        job_api: Win32JobApi,
        stdout_path: Path,
    ) -> tuple[SuspendedWindowsProcess, int]:
        """Strictly ordered: CreateJob -> CreateProcess(SUSPENDED) -> AssignJob -> ResumeThread."""
        try:
            job_handle = job_api.create_kill_on_close_job()
        except OSError as exc:
            raise PickerError(
                "picker_unavailable",
                f"Failed to create Windows Job Object for picker: {exc}",
                status_code=503,
            ) from exc

        try:
            w_proc = job_api.create_suspended_process(
                cmd,
                env=_minimal_env(),
                stdout_path=stdout_path,
            )
        except OSError as exc:
            with contextlib.suppress(OSError):
                job_api.close_handle(job_handle)
            raise PickerError(
                "picker_unavailable",
                f"Failed to create suspended Windows picker process: {exc}",
                status_code=503,
            ) from exc

        try:
            job_api.assign_process_handle(job_handle, w_proc.process_handle)
        except OSError as exc:
            # Fail closed: terminate suspended process and release ALL handles.
            with contextlib.suppress(OSError):
                job_api.terminate_process_handle(w_proc.process_handle, exit_code=1)
            with contextlib.suppress(OSError):
                job_api.close_handle(w_proc.thread_handle)
            with contextlib.suppress(OSError):
                job_api.close_handle(w_proc.process_handle)
            with contextlib.suppress(OSError):
                job_api.close_handle(job_handle)
            raise PickerError(
                "picker_unavailable",
                f"Failed to assign suspended picker process to Job Object: {exc}",
                status_code=503,
            ) from exc

        try:
            job_api.resume_thread(w_proc.thread_handle)
        except OSError as exc:
            with contextlib.suppress(OSError):
                job_api.terminate_and_verify(job_handle, exit_code=1, timeout_seconds=5.0)
            with contextlib.suppress(OSError):
                job_api.close_handle(w_proc.thread_handle)
            with contextlib.suppress(OSError):
                job_api.close_handle(w_proc.process_handle)
            with contextlib.suppress(OSError):
                job_api.close_handle(job_handle)
            raise PickerError(
                "picker_unavailable",
                f"Failed to resume picker process thread after Job assignment: {exc}",
                status_code=503,
            ) from exc

        # Primary thread handle is no longer needed once resumed.
        with contextlib.suppress(OSError):
            job_api.close_handle(w_proc.thread_handle)
        return w_proc, job_handle

    def _decode_and_validate_output(self, raw_bytes: bytes, *, needs_wsl_convert: bool) -> PickerResult:
        try:
            selected = raw_bytes.decode("utf-8", errors="strict").strip()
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

    def pick_directory(self) -> PickerResult:
        """Open a single native OS directory picker dialog synchronously."""
        if not self._single_flight.acquire(blocking=False):
            raise PickerError(
                "picker_busy",
                "A directory picker dialog is already open.",
                status_code=409,
            )
        reservation_active = False
        win_stdout_path: Path | None = None
        try:
            # Step 1: Atomically reserve launch right only while shutdown has not begun.
            with self._state_cond:
                if self._shutting_down:
                    raise PickerError(
                        "picker_unavailable",
                        "Server is shutting down.",
                        status_code=503,
                    )
                self._launching = True
                reservation_active = True

            # Step 2: Build command and launch outside _state_lock.
            env_kind = detect_picker_environment()
            cmd, needs_wsl_convert = self._build_command(env_kind)
            job_api = self._effective_job_api()
            use_windows_job = job_api is not None and (os.name == "nt" or self._win32_job_api is not None)

            p_proc: subprocess.Popen[bytes] | None = None
            w_proc: SuspendedWindowsProcess | None = None
            j_handle: int | None = None

            if use_windows_job and job_api is not None:
                with tempfile.NamedTemporaryFile(
                    prefix="ie-picker-", suffix=".out", delete=False
                ) as tmpf:
                    win_stdout_path = Path(tmpf.name)
                w_proc, j_handle = self._spawn_windows_suspended_and_assign(
                    cmd, job_api, win_stdout_path
                )
            else:
                try:
                    p_proc = subprocess.Popen(
                        cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        shell=False,
                        env=_minimal_env(),
                        start_new_session=True,
                    )
                except OSError as exc:
                    raise PickerError(
                        "picker_unavailable",
                        f"Failed to launch native directory picker: {exc}",
                        status_code=503,
                    ) from exc

            # Step 3: Publish active handles and release launch reservation atomically.
            with self._state_cond:
                if p_proc is not None:
                    self._active_posix_proc = p_proc
                    self._active_posix_pgid = p_proc.pid
                if w_proc is not None and j_handle is not None:
                    self._active_win_proc = w_proc
                    self._active_job_handle = j_handle
                self._launching = False
                reservation_active = False
                shutdown_won = self._shutting_down
                self._state_cond.notify_all()

            if shutdown_won:
                cp, cg, cw, cj = self._claim_active_handles()
                self._terminate_claimed(cp, cg, cw, cj)
                raise PickerError(
                    "picker_unavailable",
                    "Server is shutting down.",
                    status_code=503,
                )

            if w_proc is not None and j_handle is not None and job_api is not None:
                exited, exit_code = job_api.wait_for_process(
                    w_proc.process_handle,
                    timeout_seconds=self._timeout_seconds,
                )
                if not exited:
                    cp, cg, cw, cj = self._claim_active_handles()
                    cleanup = self._terminate_claimed(cp, cg, cw, cj)
                    err_label = cleanup.error if cleanup else "unknown"
                    msg = (
                        "Directory picker timed out."
                        if cleanup is not None and cleanup.tree_verified
                        else f"Directory picker timed out (cleanup unverified: {err_label})."
                    )
                    raise PickerError("picker_timeout", msg, status_code=408)
                # Ensure Job Object is terminated & verified even after leader exit.
                cp, cg, cw, cj = self._claim_active_handles()
                self._terminate_claimed(cp, cg, cw, cj)
                if exit_code is not None and exit_code != 0:
                    if exit_code == 1:
                        return PickerResult(status="cancelled", path=None)
                    raise PickerError(
                        "picker_failed",
                        f"Native directory picker exited with status {exit_code}.",
                        status_code=503,
                    )
                raw = win_stdout_path.read_bytes() if (win_stdout_path and win_stdout_path.exists()) else b""
                return self._decode_and_validate_output(raw, needs_wsl_convert=needs_wsl_convert)

            assert p_proc is not None
            try:
                stdout_b, _stderr_b = p_proc.communicate(timeout=self._timeout_seconds)
            except subprocess.TimeoutExpired as exc:
                cp, cg, cw, cj = self._claim_active_handles()
                cleanup = self._terminate_claimed(cp, cg, cw, cj)
                err_label = cleanup.error if cleanup else "unknown"
                msg = (
                    "Directory picker timed out."
                    if cleanup is not None and cleanup.tree_verified
                    else f"Directory picker timed out (cleanup unverified: {err_label})."
                )
                raise PickerError("picker_timeout", msg, status_code=408) from exc

            if p_proc.returncode != 0:
                if p_proc.returncode == 1:
                    return PickerResult(status="cancelled", path=None)
                raise PickerError(
                    "picker_failed",
                    f"Native directory picker exited with status {p_proc.returncode}.",
                    status_code=503,
                )
            return self._decode_and_validate_output(stdout_b, needs_wsl_convert=needs_wsl_convert)
        finally:
            if reservation_active:
                with self._state_cond:
                    self._launching = False
                    self._state_cond.notify_all()
            cp, cg, cw, cj = self._claim_active_handles()
            if (cw is not None and cj is not None) or (cp is not None and cp.poll() is None):
                self._terminate_claimed(cp, cg, cw, cj)
            if win_stdout_path is not None:
                with contextlib.suppress(OSError):
                    win_stdout_path.unlink(missing_ok=True)
            self._single_flight.release()

    def shutdown(self) -> PickerCleanupResult | None:
        """Stop new launches, wait for any in-flight launch reservation, and clean up active tree.

        Guarantee (GUI4-PICKER-002): ``shutdown()`` never returns while ``_launching`` is True,
        so no picker process can be spawned after ``shutdown()`` returns.
        """
        with self._state_cond:
            self._shutting_down = True
            while self._launching:
                self._state_cond.wait()
            p_proc = self._active_posix_proc
            p_pgid = self._active_posix_pgid
            w_proc = self._active_win_proc
            j_handle = self._active_job_handle
            self._active_posix_proc = None
            self._active_posix_pgid = None
            self._active_win_proc = None
            self._active_job_handle = None

        if p_proc is None and (w_proc is None or j_handle is None):
            return None
        return self._terminate_claimed(p_proc, p_pgid, w_proc, j_handle)
