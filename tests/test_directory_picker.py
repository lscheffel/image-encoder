"""Acceptance tests for GUI-4 cross-platform DirectoryPicker adapter."""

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


def test_picker_selection_and_cancellation() -> None:
    picker = DirectoryPicker()
    fake_proc = MagicMock()
    fake_proc.pid = 1234
    fake_proc.returncode = 0
    fake_proc.poll.return_value = 0
    fake_proc.communicate.return_value = (b"/home/user/photos\n", b"")

    with (
        patch("image_encoder.adapters.directory_picker.detect_picker_environment", return_value="linux"),
        patch.object(picker, "_build_command", return_value=(["zenity"], False)),
        patch("subprocess.Popen", return_value=fake_proc),
    ):
        res = picker.pick_directory()
    assert res.status == "selected"
    assert res.path == "/home/user/photos"

    # Cancellation (exit 1)
    fake_proc.returncode = 1
    fake_proc.communicate.return_value = (b"", b"")
    with (
        patch("image_encoder.adapters.directory_picker.detect_picker_environment", return_value="linux"),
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
        patch("image_encoder.adapters.directory_picker.detect_picker_environment", return_value="linux"),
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


def test_windows_taskkill_success_missing_failure_and_leader_exited() -> None:
    proc = MagicMock()
    proc.pid = 5678
    proc.poll.return_value = None

    # 1. taskkill succeeds
    with (
        patch(
            "image_encoder.adapters.directory_picker._resolve_windows_taskkill",
            return_value=r"C:\Windows\System32\taskkill.exe",
        ),
        patch("subprocess.run", return_value=_fake_completed(0)) as mock_run,
    ):
        res_ok = terminate_windows_process_tree(proc)
    assert res_ok.tree_verified is True
    assert mock_run.call_args.args[0] == [r"C:\Windows\System32\taskkill.exe", "/PID", "5678", "/T", "/F"]
    assert mock_run.call_args.kwargs["shell"] is False

    # 2. taskkill missing -> honest degraded result (never false success)
    with patch("image_encoder.adapters.directory_picker._resolve_windows_taskkill", return_value=None):
        res_missing = terminate_windows_process_tree(proc)
    assert res_missing.tree_verified is False
    assert res_missing.error == "taskkill_unavailable"

    # 3. taskkill unexpected non-zero exit -> honest degraded result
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

    # 4. leader already exited + descendant alive -> still calls taskkill /T /F
    proc.poll.return_value = 0
    with (
        patch(
            "image_encoder.adapters.directory_picker._resolve_windows_taskkill",
            return_value="taskkill.exe",
        ),
        patch("subprocess.run", return_value=_fake_completed(0)) as mock_run_exited,
    ):
        res_desc = terminate_windows_process_tree(proc)
    assert res_desc.tree_verified is True
    assert mock_run_exited.called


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
        # Confirm child is gone or zombie.
        stat_path = Path(f"/proc/{child_pid}/stat")
        if stat_path.exists():
            state = stat_path.read_text(encoding="utf-8").rsplit(")", 1)[1].strip().split()[0]
            assert state in ("Z", "X", "x")
