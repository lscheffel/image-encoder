"""Acceptance tests for GUI-4 / GUI-4.1 cross-platform DirectoryPicker adapter.

Note: Win32 Job Object tests use deterministic mocked ``Win32JobApi`` boundaries
on non-Windows hosts; native Windows host execution is explicitly distinguished.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from image_encoder.adapters.directory_picker import (
    DirectoryPicker,
    PickerError,
    _convert_wsl_path,
    terminate_posix_process_group,
    terminate_windows_process_tree,
)


def _fake_completed(
    returncode: int = 0, stdout: bytes = b"", stderr: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class _FakeWin32JobApi:
    """Deterministic in-memory mock for ``Win32JobApi``."""

    def __init__(
        self,
        *,
        assign_error: OSError | None = None,
        terminate_result: tuple[bool, str | None] = (True, None),
    ) -> None:
        self.created = 0
        self.assigned: list[tuple[int, int]] = []
        self.terminated: list[int] = []
        self.closed: list[int] = []
        self.assign_error = assign_error
        self.terminate_result = terminate_result

    def create_kill_on_close_job(self) -> int:
        self.created += 1
        return 1000 + self.created

    def assign_process(self, job_handle: int, pid: int) -> None:
        if self.assign_error is not None:
            raise self.assign_error
        self.assigned.append((job_handle, pid))

    def terminate_and_verify(
        self,
        job_handle: int,
        *,
        exit_code: int = 1,
        timeout_seconds: float = 5.0,
    ) -> tuple[bool, str | None]:
        self.terminated.append(job_handle)
        return self.terminate_result

    def close_job(self, job_handle: int) -> None:
        self.closed.append(job_handle)


# --- Standard picker flows ---


def test_picker_selection_and_cancellation() -> None:
    picker = DirectoryPicker()
    fake_proc = MagicMock()
    fake_proc.pid = 1234
    fake_proc.returncode = 0
    fake_proc.poll.return_value = 0
    fake_proc.communicate.return_value = (b"/home/user/photos\n", b"")

    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="linux",
        ),
        patch.object(picker, "_build_command", return_value=(["zenity"], False)),
        patch("subprocess.Popen", return_value=fake_proc),
    ):
        res = picker.pick_directory()
    assert res.status == "selected"
    assert res.path == "/home/user/photos"

    fake_proc.returncode = 1
    fake_proc.communicate.return_value = (b"", b"")
    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="linux",
        ),
        patch.object(picker, "_build_command", return_value=(["zenity"], False)),
        patch("subprocess.Popen", return_value=fake_proc),
    ):
        res2 = picker.pick_directory()
    assert res2.status == "cancelled"
    assert res2.path is None


def test_picker_busy_single_flight() -> None:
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
        assert exc.value.status_code == 409
        release.set()
        t.join(timeout=3.0)


def test_picker_unavailable_and_malformed_output() -> None:
    picker = DirectoryPicker()
    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="headless",
        ),
        pytest.raises(PickerError) as exc,
    ):
        picker.pick_directory()
    assert exc.value.code == "picker_unavailable"
    assert exc.value.status_code == 503

    fake_proc = MagicMock()
    fake_proc.pid = 42
    fake_proc.returncode = 0
    fake_proc.poll.return_value = 0
    fake_proc.communicate.return_value = (b"/tmp/bad\nline2", b"")
    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="linux",
        ),
        patch.object(picker, "_build_command", return_value=(["zenity"], False)),
        patch("subprocess.Popen", return_value=fake_proc),
        pytest.raises(PickerError) as exc_bad,
    ):
        picker.pick_directory()
    assert exc_bad.value.code == "invalid_picker_output"
    assert exc_bad.value.status_code == 400


def test_wsl2_path_conversion_utf8() -> None:
    with (
        patch("shutil.which", return_value="/usr/bin/wslpath"),
        patch(
            "subprocess.run",
            return_value=_fake_completed(0, stdout="/mnt/c/Fotos/São Paulo\n".encode()),
        ) as mock_run,
    ):
        converted = _convert_wsl_path(r"C:\Fotos\São Paulo")
    assert converted == "/mnt/c/Fotos/São Paulo"
    assert mock_run.call_args.kwargs["shell"] is False

    with (
        patch("shutil.which", return_value="/usr/bin/wslpath"),
        patch("subprocess.run", return_value=_fake_completed(1, stderr=b"bad path")),
        pytest.raises(PickerError) as exc,
    ):
        _convert_wsl_path("invalid")
    assert exc.value.code == "invalid_picker_output"


# --- GUI4-WIN-001: Windows Job Object ownership & honest cleanup ---


def test_windows_job_object_leader_alive_and_leader_exited() -> None:
    # Leader alive + descendant alive -> Job Object terminates and verifies both.
    api = _FakeWin32JobApi(terminate_result=(True, None))
    proc = MagicMock()
    proc.pid = 5001
    proc.poll.return_value = None
    res_alive = terminate_windows_process_tree(proc, job_handle=1001, job_api=api)
    assert res_alive.tree_verified is True
    assert api.terminated == [1001]
    assert api.closed == [1001]

    # Leader exited + descendant alive -> Job Object still terminates descendant.
    api2 = _FakeWin32JobApi(terminate_result=(True, None))
    proc.poll.return_value = 0
    res_exited = terminate_windows_process_tree(proc, job_handle=1002, job_api=api2)
    assert res_exited.tree_verified is True
    assert api2.terminated == [1002]
    assert api2.closed == [1002]

    # Unverified Job Object termination -> tree_verified=False, handle still closed.
    api3 = _FakeWin32JobApi(terminate_result=(False, "job_active_processes_remaining"))
    res_unverified = terminate_windows_process_tree(proc, job_handle=1003, job_api=api3)
    assert res_unverified.tree_verified is False
    assert res_unverified.error == "job_active_processes_remaining"
    assert api3.closed == [1003]


def test_windows_job_object_assignment_failure_fails_closed() -> None:
    api = _FakeWin32JobApi(assign_error=OSError(5, "Access denied"))
    picker = DirectoryPicker(win32_job_api=api)
    fake_proc = MagicMock()
    fake_proc.pid = 777
    fake_proc.poll.return_value = None

    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="windows",
        ),
        patch.object(picker, "_build_command", return_value=(["powershell.exe"], False)),
        patch("subprocess.Popen", return_value=fake_proc),
        pytest.raises(PickerError) as exc,
    ):
        picker.pick_directory()
    assert exc.value.code == "picker_unavailable"
    assert fake_proc.kill.called
    assert api.closed == [1001]


def test_windows_timeout_and_shutdown_invoke_job_cleanup() -> None:
    # Timeout path
    api_to = _FakeWin32JobApi(terminate_result=(True, None))
    picker_to = DirectoryPicker(timeout_seconds=0.1, win32_job_api=api_to)
    proc_to = MagicMock()
    proc_to.pid = 801
    proc_to.poll.return_value = None
    proc_to.communicate.side_effect = subprocess.TimeoutExpired(cmd="ps", timeout=0.1)

    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="windows",
        ),
        patch.object(picker_to, "_build_command", return_value=(["powershell.exe"], False)),
        patch("subprocess.Popen", return_value=proc_to),
        pytest.raises(PickerError) as exc,
    ):
        picker_to.pick_directory()
    assert exc.value.code == "picker_timeout"
    assert api_to.terminated == [1001]
    assert api_to.closed == [1001]

    # Shutdown path
    api_sd = _FakeWin32JobApi(terminate_result=(True, None))
    picker_sd = DirectoryPicker(win32_job_api=api_sd)
    entered = threading.Event()
    release = threading.Event()

    def _comm(timeout: float | None = None) -> tuple[bytes, bytes]:
        entered.set()
        release.wait(timeout=5.0)
        return (b"", b"")

    proc_sd = MagicMock()
    proc_sd.pid = 802
    proc_sd.returncode = 1
    proc_sd.poll.return_value = None
    proc_sd.communicate.side_effect = _comm

    with (
        patch(
            "image_encoder.adapters.directory_picker.detect_picker_environment",
            return_value="windows",
        ),
        patch.object(picker_sd, "_build_command", return_value=(["powershell.exe"], False)),
        patch("subprocess.Popen", return_value=proc_sd),
    ):
        t = threading.Thread(target=picker_sd.pick_directory)
        t.start()
        assert entered.wait(timeout=3.0)
        cleanup = picker_sd.shutdown()
        release.set()
        t.join(timeout=3.0)

    assert cleanup is not None and cleanup.tree_verified is True
    assert api_sd.terminated == [1001]
    assert api_sd.closed == [1001]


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

    with patch("image_encoder.adapters.directory_picker._resolve_windows_taskkill", return_value=None):
        res_missing = terminate_windows_process_tree(proc)
    assert res_missing.tree_verified is False
    assert res_missing.error == "taskkill_unavailable"

    with (
        patch(
            "image_encoder.adapters.directory_picker._resolve_windows_taskkill",
            return_value="taskkill.exe",
        ),
        patch("subprocess.run", return_value=_fake_completed(1, stderr=b"access denied")),
    ):
        res_fail = terminate_windows_process_tree(proc)
    assert res_fail.tree_verified is False
    assert res_fail.error == "taskkill_exit_1"


# --- GUI4-PICKER-001: Atomic launch-reservation vs shutdown races ---


def test_shutdown_before_launch_reservation_never_calls_popen() -> None:
    picker = DirectoryPicker()
    assert picker.shutdown() is None

    with patch("subprocess.Popen") as mock_popen, pytest.raises(PickerError) as exc:
        picker.pick_directory()
    assert exc.value.code == "picker_unavailable"
    assert not mock_popen.called


def test_shutdown_during_popen_terminates_launched_process() -> None:
    picker = DirectoryPicker()
    in_popen = threading.Event()
    allow_popen_return = threading.Event()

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
    shutdown_results: list[object] = []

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
        assert in_popen.wait(timeout=3.0)
        shutdown_results.append(picker.shutdown(wait_timeout=5.0))

    with patch.object(picker, "_terminate_handles") as mock_term:
        t_pick = threading.Thread(target=_run_picker)
        t_sd = threading.Thread(target=_run_shutdown)
        t_pick.start()
        t_sd.start()
        assert in_popen.wait(timeout=3.0)
        time.sleep(0.05)
        allow_popen_return.set()
        t_pick.join(timeout=5.0)
        t_sd.join(timeout=5.0)

    assert len(picker_errors) == 1
    assert picker_errors[0].code == "picker_unavailable"
    assert mock_term.call_count == 1
    # Repeated shutdown is idempotent and does not invoke terminate again.
    assert picker.shutdown() is None
    assert mock_term.call_count == 1


def test_launch_failure_racing_with_shutdown_leaves_no_stale_reservation() -> None:
    picker = DirectoryPicker()
    in_popen = threading.Event()
    allow_fail = threading.Event()

    def _failing_popen(*args: object, **kwargs: object) -> MagicMock:
        in_popen.set()
        allow_fail.wait(timeout=5.0)
        raise OSError("spawn boom")

    errors: list[PickerError] = []
    sd_res: list[object] = []

    def _run_picker() -> None:
        with (
            patch(
                "image_encoder.adapters.directory_picker.detect_picker_environment",
                return_value="linux",
            ),
            patch.object(picker, "_build_command", return_value=(["zenity"], False)),
            patch("subprocess.Popen", side_effect=_failing_popen),
        ):
            try:
                picker.pick_directory()
            except PickerError as exc:
                errors.append(exc)

    t_pick = threading.Thread(target=_run_picker)
    t_sd = threading.Thread(target=lambda: sd_res.append(picker.shutdown(wait_timeout=5.0)))
    t_pick.start()
    assert in_popen.wait(timeout=3.0)
    t_sd.start()
    time.sleep(0.05)
    allow_fail.set()
    t_pick.join(timeout=5.0)
    t_sd.join(timeout=5.0)

    assert len(errors) == 1
    assert errors[0].code == "picker_unavailable"
    assert sd_res == [None]
    assert picker._launching is False


# --- Real POSIX process-group cleanup ---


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
