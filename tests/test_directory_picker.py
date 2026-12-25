"""Acceptance tests for GUI-4.2 cross-platform DirectoryPicker adapter.

Note: Win32 Job Object and CreateProcessW(CREATE_SUSPENDED) tests use deterministic
mocked ``Win32JobApi`` / kernel32 boundaries on non-Windows hosts; native Windows
execution is explicitly NOT claimed on Linux/WSL2.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from image_encoder.adapters.directory_picker import (
    CREATE_NO_WINDOW,
    CREATE_SUSPENDED,
    CREATE_UNICODE_ENVIRONMENT,
    EXTENDED_STARTUPINFO_PRESENT,
    PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
    STARTF_USESTDHANDLES,
    DirectoryPicker,
    PickerError,
    SuspendedWindowsProcess,
    _convert_wsl_path,
    _RealWin32JobApi,
    build_windows_environment_block,
    configure_kernel32_signatures,
    terminate_posix_process_group,
    terminate_windows_process_tree,
)

# 64-bit handle values strictly above 0xFFFFFFFF to prove zero c_int truncation (GUI4-WIN-002).
_H_JOB_64 = 0x00000123456789AB
_H_PROC_64 = 0x00000123456789CD
_H_THREAD_64 = 0x00000123456789EF


def _fake_completed(
    returncode: int = 0, stdout: bytes = b"", stderr: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class _FakeWin32JobApi:
    """Deterministic in-memory mock for ``Win32JobApi`` recording exact call ordering."""

    def __init__(
        self,
        *,
        assign_error: OSError | None = None,
        resume_error: OSError | None = None,
        terminate_result: tuple[bool, str | None] = (True, None),
        wait_result: tuple[bool, int | None] = (True, 0),
        on_create_suspended: threading.Event | None = None,
        allow_create_return: threading.Event | None = None,
        on_assign: threading.Event | None = None,
        allow_assign_return: threading.Event | None = None,
    ) -> None:
        self.events: list[tuple[str, ...]] = []
        self.closed: list[int] = []
        self.terminated_jobs: list[int] = []
        self.terminated_procs: list[int] = []
        self.assign_error = assign_error
        self.resume_error = resume_error
        self.terminate_result = terminate_result
        self.wait_result = wait_result
        self.on_create_suspended = on_create_suspended
        self.allow_create_return = allow_create_return
        self.on_assign = on_assign
        self.allow_assign_return = allow_assign_return

    def create_kill_on_close_job(self) -> int:
        self.events.append(("create_job", hex(_H_JOB_64)))
        return _H_JOB_64

    def create_suspended_process(
        self,
        cmd: Sequence[str],
        *,
        env: dict[str, str] | None = None,
        stdout_path: Path | None = None,
    ) -> SuspendedWindowsProcess:
        if self.on_create_suspended is not None:
            self.on_create_suspended.set()
        if self.allow_create_return is not None:
            self.allow_create_return.wait(timeout=5.0)
        self.events.append(("create_suspended", hex(_H_PROC_64)))
        if stdout_path is not None:
            stdout_path.write_text("", encoding="utf-8")
        return SuspendedWindowsProcess(
            pid=9001,
            process_handle=_H_PROC_64,
            thread_handle=_H_THREAD_64,
            stdout_path=stdout_path,
        )

    def assign_process_handle(self, job_handle: int, process_handle: int) -> None:
        if self.on_assign is not None:
            self.on_assign.set()
        if self.allow_assign_return is not None:
            self.allow_assign_return.wait(timeout=5.0)
        self.events.append(("assign_job", hex(job_handle), hex(process_handle)))
        if self.assign_error is not None:
            raise self.assign_error

    def resume_thread(self, thread_handle: int) -> None:
        self.events.append(("resume_thread", hex(thread_handle)))
        if self.resume_error is not None:
            raise self.resume_error

    def wait_for_process(
        self, process_handle: int, *, timeout_seconds: float
    ) -> tuple[bool, int | None]:
        self.events.append(("wait_process", hex(process_handle)))
        return self.wait_result

    def terminate_process_handle(self, process_handle: int, *, exit_code: int = 1) -> None:
        self.events.append(("terminate_process", hex(process_handle)))
        self.terminated_procs.append(process_handle)

    def terminate_and_verify(
        self,
        job_handle: int,
        *,
        exit_code: int = 1,
        timeout_seconds: float = 5.0,
    ) -> tuple[bool, str | None]:
        self.events.append(("terminate_job", hex(job_handle)))
        self.terminated_jobs.append(job_handle)
        return self.terminate_result

    def close_handle(self, handle: int) -> None:
        self.events.append(("close_handle", hex(handle)))
        self.closed.append(handle)


# --- GUI4-WIN-002: Explicit 64-bit-safe kernel32 signatures ---


def test_configure_kernel32_signatures_uses_pointer_sized_handles() -> None:
    fn_names = (
        "CreateJobObjectW",
        "SetInformationJobObject",
        "AssignProcessToJobObject",
        "TerminateJobObject",
        "QueryInformationJobObject",
        "CloseHandle",
        "OpenProcess",
        "CreateProcessW",
        "ResumeThread",
        "TerminateProcess",
        "WaitForSingleObject",
        "GetExitCodeProcess",
        "CreateFileW",
        "InitializeProcThreadAttributeList",
        "UpdateProcThreadAttribute",
        "DeleteProcThreadAttributeList",
    )
    fake_k32 = SimpleNamespace(**{name: SimpleNamespace(argtypes=None, restype="UNSET") for name in fn_names})
    configure_kernel32_signatures(fake_k32)

    for name in fn_names:
        fn = getattr(fake_k32, name)
        assert fn.argtypes is not None, f"{name} missing argtypes"
        if name == "DeleteProcThreadAttributeList":
            assert fn.restype is None
        else:
            assert fn.restype not in (None, "UNSET"), f"{name} missing restype"

    # Handle-returning APIs MUST use pointer-sized wintypes.HANDLE (c_void_p), never c_int.
    for handle_ret in ("CreateJobObjectW", "OpenProcess", "CreateFileW"):
        assert getattr(fake_k32, handle_ret).restype is ctypes.c_void_p


# --- GUI4-WIN-004 & GUI4-WIN-005: Sorted env block + valid STARTF_USESTDHANDLES ---


def test_build_windows_environment_block_sorted_case_insensitive_double_nul() -> None:
    block = build_windows_environment_block(
        {"zebra": "1", "Alpha": "2", "PATH": "C:\\bin", "alpha_2": "3", "HOME": "C:\\u"}
    )
    assert block.endswith("\x00\x00")
    entries = block[:-2].split("\x00")
    assert entries == ["Alpha=2", "alpha_2=3", "HOME=C:\\u", "PATH=C:\\bin", "zebra=1"]
    assert build_windows_environment_block({}) == "\x00\x00"


@pytest.mark.parametrize("create_proc_ok", [True, False])
def test_real_win32_create_suspended_env_order_std_handles_and_cleanup(
    tmp_path: Path, create_proc_ok: bool
) -> None:
    api = object.__new__(_RealWin32JobApi)
    closed_handles: list[int] = []
    captured: dict[str, object] = {}
    h_in_val = 0x100000001
    h_out_val = 0x100000002
    h_calls: list[str] = []
    attr_events: list[str] = []
    attr_handle_list: list[int] = []
    attr_id_seen: list[int] = []

    def _init_attr_list(buf: object, count: int, flags: int, size_ptr: object) -> bool:
        assert count == 1 and flags == 0
        if buf is None:
            size_ptr._obj.value = 64  # type: ignore[attr-defined]
            attr_events.append("init_size")
            return False
        attr_events.append("init_buf")
        return True

    def _update_attr(
        _buf: object,
        flags: int,
        attr_id: int,
        value_ptr: object,
        cb_size: int,
        _prev: object,
        _ret: object,
    ) -> bool:
        assert flags == 0
        attr_id_seen.append(int(attr_id))
        arr = value_ptr._obj  # type: ignore[attr-defined]
        assert cb_size == ctypes.sizeof(arr)
        attr_handle_list.extend(int(h) for h in arr)
        attr_events.append("update")
        return True

    def _delete_attr_list(_buf: object) -> None:
        attr_events.append("delete")

    def _create_file_w(
        lp_name: str,
        _access: int,
        _share: int,
        _sa: object,
        _disp: int,
        _attrs: int,
        _tpl: object,
    ) -> int:
        h_calls.append(lp_name)
        return h_in_val if lp_name == "NUL" else h_out_val

    def _create_process_w(
        _app: object,
        _cmd: object,
        _pa: object,
        _ta: object,
        b_inherit: bool,
        dw_flags: int,
        lp_env: object,
        _cwd: object,
        lp_si: object,
        lp_pi: object,
    ) -> bool:
        captured["inherit"] = b_inherit
        captured["flags"] = dw_flags
        # Decode exact Unicode env block (excluding create_unicode_buffer's extra NUL).
        raw_env = "".join(lp_env[:-1])  # type: ignore[index]
        captured["env_prefix"] = raw_env
        si_ex_obj = lp_si._obj  # type: ignore[attr-defined]
        captured["si_ex_size"] = ctypes.sizeof(si_ex_obj)
        captured["si_obj"] = si_ex_obj.StartupInfo
        captured["lp_attr_list"] = si_ex_obj.lpAttributeList
        if create_proc_ok:
            pi_obj = lp_pi._obj  # type: ignore[attr-defined]
            pi_obj.dwProcessId = 4242
            pi_obj.hProcess = _H_PROC_64
            pi_obj.hThread = _H_THREAD_64
        return create_proc_ok

    def _close_handle(h: int) -> bool:
        closed_handles.append(int(h))
        return True

    api._kernel32 = SimpleNamespace(
        CreateFileW=_create_file_w,
        CreateProcessW=_create_process_w,
        CloseHandle=_close_handle,
        InitializeProcThreadAttributeList=_init_attr_list,
        UpdateProcThreadAttribute=_update_attr,
        DeleteProcThreadAttributeList=_delete_attr_list,
    )
    out_file = tmp_path / "picker.out"

    with patch("ctypes.get_last_error", create=True, return_value=5):
        if create_proc_ok:
            proc = api.create_suspended_process(
                ["powershell.exe"],
                env={"zeta": "z", "Alpha": "a", "PATH": "p"},
                stdout_path=out_file,
            )
            assert proc.pid == 4242
            assert proc.process_handle == _H_PROC_64
            assert proc.thread_handle == _H_THREAD_64
        else:
            with pytest.raises(OSError, match="CreateProcessW failed"):
                api.create_suspended_process(
                    ["powershell.exe"],
                    env={"zeta": "z", "Alpha": "a", "PATH": "p"},
                    stdout_path=out_file,
                )

    assert h_calls == ["NUL", str(out_file)]
    assert captured["inherit"] is True
    assert captured["flags"] == (
        CREATE_SUSPENDED
        | CREATE_NO_WINDOW
        | CREATE_UNICODE_ENVIRONMENT
        | EXTENDED_STARTUPINFO_PRESENT
    )
    assert captured["env_prefix"] == "Alpha=a\x00PATH=p\x00zeta=z\x00\x00"

    assert attr_events == ["init_size", "init_buf", "update", "delete"]
    assert attr_id_seen == [PROC_THREAD_ATTRIBUTE_HANDLE_LIST]
    assert attr_handle_list == [h_in_val, h_out_val]
    assert captured["lp_attr_list"] is not None

    si_obj = captured["si_obj"]
    assert si_obj.cb == captured["si_ex_size"]  # type: ignore[attr-defined]
    assert si_obj.dwFlags == STARTF_USESTDHANDLES  # type: ignore[attr-defined]
    assert int(si_obj.hStdInput) == h_in_val  # type: ignore[attr-defined]
    assert int(si_obj.hStdOutput) == h_out_val  # type: ignore[attr-defined]
    assert int(si_obj.hStdError) == h_out_val  # type: ignore[attr-defined]

    # Parent handles MUST be closed exactly once in both success and failure paths.
    assert closed_handles == [h_out_val, h_in_val]


# --- GUI4-WIN-003: Suspended spawn -> Job assignment -> Resume ordering ---


def test_windows_exact_ordering_and_64bit_handles_preserved() -> None:
    api = _FakeWin32JobApi(wait_result=(True, 1))
    picker = DirectoryPicker(win32_job_api=api)

    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="windows",
        ),
        patch.object(picker, "_build_command", return_value=(["powershell.exe"], False)),
    ):
        res = picker.pick_directory()

    assert res.status == "cancelled"
    op_names = [e[0] for e in api.events]
    assert op_names[:5] == [
        "create_job",
        "create_suspended",
        "assign_job",
        "resume_thread",
        "close_handle",
    ]
    # Verify exact 64-bit handle values passed un-truncated across every call.
    assert ("assign_job", hex(_H_JOB_64), hex(_H_PROC_64)) in api.events
    assert ("terminate_job", hex(_H_JOB_64)) in api.events
    assert api.closed.count(_H_THREAD_64) == 1
    assert api.closed.count(_H_PROC_64) == 1
    assert api.closed.count(_H_JOB_64) == 1


def test_windows_assign_failure_terminates_suspended_and_closes_all_handles() -> None:
    api = _FakeWin32JobApi(assign_error=OSError(5, "Access denied"))
    picker = DirectoryPicker(win32_job_api=api)

    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="windows",
        ),
        patch.object(picker, "_build_command", return_value=(["powershell.exe"], False)),
        pytest.raises(PickerError) as exc,
    ):
        picker.pick_directory()

    assert exc.value.code == "picker_unavailable"
    assert "resume_thread" not in [e[0] for e in api.events]
    assert api.terminated_procs == [_H_PROC_64]
    assert sorted(api.closed) == sorted([_H_THREAD_64, _H_PROC_64, _H_JOB_64])


def test_windows_resume_failure_terminates_job_and_closes_all_handles() -> None:
    api = _FakeWin32JobApi(resume_error=OSError(6, "Invalid handle"))
    picker = DirectoryPicker(win32_job_api=api)

    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="windows",
        ),
        patch.object(picker, "_build_command", return_value=(["powershell.exe"], False)),
        pytest.raises(PickerError) as exc,
    ):
        picker.pick_directory()

    assert exc.value.code == "picker_unavailable"
    assert api.terminated_jobs == [_H_JOB_64]
    assert sorted(api.closed) == sorted([_H_THREAD_64, _H_PROC_64, _H_JOB_64])


def test_windows_taskkill_never_treats_exit_128_as_verified() -> None:
    proc = MagicMock()
    proc.pid = 5678
    proc.poll.return_value = 0

    with (
        patch(
            "image_encoder.adapters.directory_picker._resolve_windows_taskkill",
            return_value=r"C:\Windows\System32\taskkill.exe",
        ),
        patch(
            "subprocess.run",
            return_value=_fake_completed(128, stderr=b"ERROR: The process was not found."),
        ),
    ):
        res_128 = terminate_windows_process_tree(proc)
    assert res_128.tree_verified is False
    assert res_128.error == "leader_not_found_descendants_unverified"


# --- GUI4-PICKER-002: Shutdown waits until launch completes; zero spawn after return ---


def test_shutdown_before_launch_reservation_never_calls_popen() -> None:
    picker = DirectoryPicker()
    assert picker.shutdown() is None

    with patch("subprocess.Popen") as mock_popen, pytest.raises(PickerError) as exc:
        picker.pick_directory()
    assert exc.value.code == "picker_unavailable"
    assert not mock_popen.called


def test_shutdown_waits_for_blocked_popen_and_terminates_before_returning() -> None:
    picker = DirectoryPicker()
    in_popen = threading.Event()
    allow_popen_return = threading.Event()
    shutdown_returned = threading.Event()

    fake_proc = MagicMock()
    fake_proc.pid = 4321
    fake_proc.returncode = 1
    fake_proc.poll.return_value = None
    fake_proc.communicate.return_value = (b"", b"")

    def _slow_popen(*args: object, **kwargs: object) -> MagicMock:
        in_popen.set()
        allow_popen_return.wait(timeout=5.0)
        return fake_proc

    picker_errors: list[PickerError] = []

    def _run_picker() -> None:
        with (
            patch(
                "image_encoder.adapters.directory_picker.detect_picker_environment",
                return_value="linux",
            ),
            patch.object(picker, "_build_command", return_value=(["zenity"], False)),
            patch("subprocess.Popen", side_effect=_slow_popen),
        ):
            try:
                picker.pick_directory()
            except PickerError as exc:
                picker_errors.append(exc)

    def _run_shutdown() -> None:
        picker.shutdown()
        shutdown_returned.set()

    with patch.object(picker, "_terminate_claimed") as mock_term:
        t_pick = threading.Thread(target=_run_picker)
        t_sd = threading.Thread(target=_run_shutdown)
        t_pick.start()
        assert in_popen.wait(timeout=3.0)
        t_sd.start()
        # Prove shutdown() does NOT return prematurely while Popen is still blocked.
        assert not shutdown_returned.wait(timeout=0.15)
        allow_popen_return.set()
        t_pick.join(timeout=5.0)
        t_sd.join(timeout=5.0)

    assert shutdown_returned.is_set()
    assert len(picker_errors) == 1
    assert picker_errors[0].code == "picker_unavailable"
    assert mock_term.call_count == 1
    # Repeated shutdown is idempotent.
    assert picker.shutdown() is None
    assert mock_term.call_count == 1


def test_shutdown_during_windows_job_assignment_cleans_up_before_returning() -> None:
    in_assign = threading.Event()
    allow_assign = threading.Event()
    shutdown_done = threading.Event()
    api = _FakeWin32JobApi(on_assign=in_assign, allow_assign_return=allow_assign)
    picker = DirectoryPicker(win32_job_api=api)

    errors: list[PickerError] = []

    def _run_picker() -> None:
        with (
            patch(
                "image_encoder.adapters.directory_picker.detect_picker_environment",
                return_value="windows",
            ),
            patch.object(picker, "_build_command", return_value=(["powershell.exe"], False)),
        ):
            try:
                picker.pick_directory()
            except PickerError as exc:
                errors.append(exc)

    def _run_sd() -> None:
        picker.shutdown()
        shutdown_done.set()

    t_pick = threading.Thread(target=_run_picker)
    t_sd = threading.Thread(target=_run_sd)
    t_pick.start()
    assert in_assign.wait(timeout=3.0)
    t_sd.start()
    assert not shutdown_done.wait(timeout=0.15)
    allow_assign.set()
    t_pick.join(timeout=5.0)
    t_sd.join(timeout=5.0)

    assert shutdown_done.is_set()
    assert len(errors) == 1 and errors[0].code == "picker_unavailable"
    assert api.terminated_jobs == [_H_JOB_64]
    assert api.closed.count(_H_JOB_64) == 1
    assert api.closed.count(_H_PROC_64) == 1


# --- Single-flight, unavailable, malformed output, WSL2, POSIX ---


def test_picker_busy_unavailable_malformed_and_wsl2() -> None:
    picker = DirectoryPicker()
    entered = threading.Event()
    release = threading.Event()

    def _slow_comm(timeout: float | None = None) -> tuple[bytes, bytes]:
        entered.set()
        release.wait(timeout=5.0)
        return (b"/tmp\n", b"")

    fake_proc = MagicMock()
    fake_proc.pid = 999
    fake_proc.returncode = 0
    fake_proc.poll.return_value = 0
    fake_proc.communicate.side_effect = _slow_comm

    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="linux",
        ),
        patch.object(picker, "_build_command", return_value=(["zenity"], False)),
        patch("subprocess.Popen", return_value=fake_proc),
    ):
        t = threading.Thread(target=picker.pick_directory)
        t.start()
        assert entered.wait(timeout=3.0)
        with pytest.raises(PickerError) as exc:
            picker.pick_directory()
        assert exc.value.code == "picker_busy"
        release.set()
        t.join(timeout=3.0)

    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="headless",
        ),
        pytest.raises(PickerError) as exc_unav,
    ):
        picker.pick_directory()
    assert exc_unav.value.code == "picker_unavailable"

    with (
        patch("shutil.which", return_value="/usr/bin/wslpath"),
        patch(
            "subprocess.run",
            return_value=_fake_completed(0, stdout="/mnt/c/Fotos/São Paulo\n".encode()),
        ),
    ):
        assert _convert_wsl_path(r"C:\Fotos\São Paulo") == "/mnt/c/Fotos/São Paulo"


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group test")
def test_posix_process_group_cleanup_after_leader_exit() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        pid_file = Path(tmp) / "child.pid"
        leader_code = (
            "import subprocess, sys; "
            f"p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
            f"open({str(pid_file)!r}, 'w').write(str(p.pid)); "
            "sys.exit(0)"
        )
        leader = subprocess.Popen([sys.executable, "-c", leader_code], start_new_session=True)
        pgid = leader.pid
        assert leader.wait(timeout=3.0) == 0

        deadline = time.monotonic() + 3.0
        while not pid_file.is_file() and time.monotonic() < deadline:
            time.sleep(0.05)
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())

        cleanup = terminate_posix_process_group(leader, pgid=pgid, grace_seconds=2.0)
        assert cleanup.tree_verified is True
        stat_path = Path(f"/proc/{child_pid}/stat")
        if stat_path.exists():
            state = stat_path.read_text(encoding="utf-8").rsplit(")", 1)[1].strip().split()[0]
            assert state in ("Z", "X", "x")
