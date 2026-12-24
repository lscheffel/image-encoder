"""Tests for GUI-3.1 unified development orchestration and opt-in loopback dev proxy."""

from __future__ import annotations

import importlib.util
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_encoder.api.app import ApiConfig, create_app
from image_encoder.api.security import (
    BOOTSTRAP_INFO_PATH,
    BOOTSTRAP_PATH,
    SESSION_COOKIE_NAME,
    SESSION_TOKEN_HEADER,
    validate_dev_origin,
)
from image_encoder.application.contracts import CommandResult, ExitCode, ProgressEvent

_DEV_STACK_PATH = Path(__file__).resolve().parent.parent / "scripts" / "dev_stack.py"
_SPEC = importlib.util.spec_from_file_location("dev_stack", _DEV_STACK_PATH)
assert _SPEC is not None and _SPEC.loader is not None
dev_stack = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(dev_stack)

_DEV_CFG_PATH = Path(__file__).resolve().parent.parent / "scripts" / "dev_config.py"
_CFG_SPEC = importlib.util.spec_from_file_location("dev_config", _DEV_CFG_PATH)
assert _CFG_SPEC is not None and _CFG_SPEC.loader is not None
dev_config = importlib.util.module_from_spec(_CFG_SPEC)
_CFG_SPEC.loader.exec_module(dev_config)


@pytest.mark.parametrize(
    "bad_origin",
    [
        "*",
        "http://0.0.0.0:5173",
        "http://192.168.1.5:5173",
        "https://127.0.0.1:5173",
        "http://127.0.0.1:5173/",
        "http://127.0.0.1:5173/api",
        "http://127.0.0.1:0",
        "http://127.0.0.1:70000",
        "http://evil.test:5173",
    ],
)
def test_validate_dev_origin_rejects_unsafe_values(bad_origin: str) -> None:
    with pytest.raises(ValueError, match="dev origin|port"):
        validate_dev_origin(bad_origin)


def test_validate_dev_origin_accepts_exact_loopback_http() -> None:
    assert validate_dev_origin("http://127.0.0.1:5173") == "http://127.0.0.1:5173"
    assert validate_dev_origin("http://localhost:5173") == "http://localhost:5173"


def test_production_default_rejects_dev_origin_and_opt_in_allows_exact_proxy_flow(
    tmp_path: Path,
) -> None:
    root = tmp_path / "media"
    root.mkdir()
    cat = tmp_path / "catalog.sqlite"

    # Production default: dev origin MUST be rejected.
    prod_app = create_app(
        ApiConfig(catalog_path=cat, allowed_roots=(root,), bound_host="127.0.0.1", bound_port=8765)
    )
    prod_client = TestClient(prod_app, base_url="http://127.0.0.1:8765")
    r_prod = prod_client.get(BOOTSTRAP_INFO_PATH, headers={"Origin": "http://127.0.0.1:5173"})
    assert r_prod.status_code == 403

    # Opt-in dev mode: exact loopback dev origin works end-to-end while guards stay active.
    def _quick_scan(op_id: str, emit: Any, _tok: Any, _guard: Any) -> CommandResult:
        emit(ProgressEvent(command="scan", message="ok", operation_id=op_id, state="running"))
        return CommandResult(command="scan", ok=True, exit_code=ExitCode.OK)

    dev_app = create_app(
        ApiConfig(
            catalog_path=cat,
            allowed_roots=(root,),
            bound_host="127.0.0.1",
            bound_port=8765,
            dev_allowed_origins=("http://127.0.0.1:5173",),
        ),
        operation_runner_override={"scan": _quick_scan},
    )
    dev_client = TestClient(dev_app, base_url="http://127.0.0.1:8765")

    # 1. bootstrap-info via exact dev origin
    r_info = dev_client.get(
        BOOTSTRAP_INFO_PATH,
        headers={"Origin": "http://127.0.0.1:5173", "Sec-Fetch-Site": "same-origin"},
    )
    assert r_info.status_code == 200
    nonce = r_info.json()["nonce"]

    # 2. bootstrap exchange sets HttpOnly cookie and returns CSRF token
    r_ex = dev_client.post(
        BOOTSTRAP_PATH,
        json={"nonce": nonce},
        headers={"Origin": "http://127.0.0.1:5173"},
    )
    assert r_ex.status_code == 200
    assert SESSION_COOKIE_NAME in r_ex.headers.get("set-cookie", "").lower()
    assert "httponly" in r_ex.headers.get("set-cookie", "").lower()
    assert "access-control-allow-origin" not in {k.lower() for k in r_ex.headers}
    token = r_ex.json()["session_token"]

    # 3. Protected GET succeeds
    assert dev_client.get("/api/v1/inspection/profiles").status_code == 200

    # 4. Mutating POST succeeds with valid anti-CSRF token and dev origin
    r_op = dev_client.post(
        "/api/v1/operations/scan",
        json={},
        headers={"Origin": "http://127.0.0.1:5173", SESSION_TOKEN_HEADER: token},
    )
    assert r_op.status_code == 202
    op_id = r_op.json()["operation_id"]

    # 5. SSE stream works with exact dev origin + HttpOnly cookie
    with dev_client.stream(
        "GET",
        f"/api/v1/operations/{op_id}/events",
        headers={"Origin": "http://127.0.0.1:5173"},
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
        assert "event: progress" in body

    # 6. Foreign Origin, bad Host, and proxy headers remain strictly rejected
    assert (
        dev_client.get(
            "/api/v1/inspection/profiles",
            headers={"Host": "evil.test:8765"},
        ).status_code
        == 403
    )
    assert (
        dev_client.post(
            "/api/v1/operations/scan",
            json={},
            headers={"Origin": "http://evil.test:5173", SESSION_TOKEN_HEADER: token},
        ).status_code
        == 403
    )
    assert (
        dev_client.get(
            "/api/v1/inspection/profiles",
            headers={"X-Forwarded-For": "127.0.0.1"},
        ).status_code
        == 400
    )


def test_dev_stack_stops_peer_on_backend_or_frontend_exit() -> None:
    # Backend exits immediately -> frontend sleeper must be terminated cleanly.
    rc1 = dev_stack.run_dev_stack(
        backend_cmd=[sys.executable, "-c", "import sys; sys.exit(7)"],
        frontend_cmd=[sys.executable, "-c", "import time; time.sleep(30)"],
        poll_interval=0.05,
    )
    assert rc1 == 7

    # Frontend exits immediately -> backend sleeper must be terminated cleanly.
    rc2 = dev_stack.run_dev_stack(
        backend_cmd=[sys.executable, "-c", "import time; time.sleep(30)"],
        frontend_cmd=[sys.executable, "-c", "import sys; sys.exit(9)"],
        poll_interval=0.05,
    )
    assert rc2 == 9


def test_dev_stack_sigterm_stops_both_cleanly() -> None:
    proc = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import sys, importlib.util; "
                f"s = importlib.util.spec_from_file_location('d', {str(_DEV_STACK_PATH)!r}); "
                "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); "
                "sys.exit(m.run_dev_stack("
                "backend_cmd=[sys.executable, '-c', 'import time; time.sleep(30)'], "
                "frontend_cmd=[sys.executable, '-c', 'import time; time.sleep(30)'], "
                "poll_interval=0.05))"
            ),
        ]
    )
    def _send_term() -> None:
        time.sleep(0.2)
        os.kill(proc.pid, signal.SIGTERM)

    t = threading.Thread(target=_send_term)
    t.start()
    rc = proc.wait(timeout=5.0)
    t.join(timeout=2.0)
    assert rc == 0


def test_make_help_and_missing_config_checks() -> None:
    help_proc = subprocess.run(["make", "help"], capture_output=True, text=True, check=False)
    assert help_proc.returncode == 0
    assert "make dev" in help_proc.stdout
    assert "make dev-backend" in help_proc.stdout
    assert "make dev-frontend" in help_proc.stdout

    # DEV-CATALOG-001: make dev and make dev-backend work WITHOUT CATALOG or ROOT.
    dry_default = subprocess.run(["make", "-n", "dev"], capture_output=True, text=True, check=False)
    assert dry_default.returncode == 0
    assert "scripts/dev_stack.py" in dry_default.stdout
    assert "--catalog" not in dry_default.stdout
    assert "--root" not in dry_default.stdout

    dry_backend_default = subprocess.run(
        ["make", "-n", "dev-backend"], capture_output=True, text=True, check=False
    )
    assert dry_backend_default.returncode == 0
    assert "scripts/dev_config.py --ensure" in dry_backend_default.stdout
    assert "--root" not in dry_backend_default.stdout

    dry = subprocess.run(
        ["make", "-n", "dev", "CATALOG=/tmp/c.sqlite", "ROOT=/tmp/r"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry.returncode == 0
    assert "scripts/dev_stack.py" in dry.stdout
    assert "--catalog" in dry.stdout
    assert "--root" in dry.stdout


def test_dev_catalog_resolution_reuse_migrations_and_cli_contract(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    xdg = tmp_path / "xdg_data"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg))

    # 1. Both resolve_dev_catalog_path() and CLI helper resolve the EXACT same persistent path.
    p1 = dev_config.resolve_dev_catalog_path()
    p2 = dev_config.resolve_dev_catalog_path()
    assert p1 == p2
    assert "corpora" not in str(p1)
    assert "image-encoder-corpus" not in str(p1)
    assert p1 == (xdg / "image-encoder" / "dev" / "catalog.sqlite").resolve()

    cli_out = subprocess.run(
        [sys.executable, str(_DEV_CFG_PATH)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert Path(cli_out.stdout.strip()) == p1

    # 2. ensure_dev_catalog() applies CatalogDatabase migrations idempotently and reuses the file.
    ensured_1 = dev_config.ensure_dev_catalog()
    assert ensured_1 == p1
    assert ensured_1.is_file()
    mtime_1 = ensured_1.stat().st_ino
    ensured_2 = dev_config.ensure_dev_catalog()
    assert ensured_2 == p1
    assert ensured_2.stat().st_ino == mtime_1

    # 3. Override CATALOG works when explicitly supplied.
    custom = tmp_path / "custom" / "my.sqlite"
    assert dev_config.resolve_dev_catalog_path(custom) == custom.resolve()

    # 4. CLI `image-encoder serve` still requires --catalog explicitly.
    serve_no_cat = subprocess.run(
        [sys.executable, "-m", "image_encoder.cli.main", "serve"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert serve_no_cat.returncode != 0
    assert "--catalog" in serve_no_cat.stderr or "--catalog" in serve_no_cat.stdout


def test_dev_stack_parser_root_optional_and_repeatable() -> None:
    parser = dev_stack._build_parser()
    args0 = parser.parse_args(["--python", "py", "--npm", "npm", "--catalog", "/c.db"])
    assert args0.root == []

    args2 = parser.parse_args(
        ["--python", "py", "--npm", "npm", "--catalog", "/c.db", "--root", "/a", "--root", "/b"]
    )
    assert args2.root == ["/a", "/b"]


# --- GUI31-PROC-001: Process group cleanup when leader exits with live descendant ---


def _is_pid_alive_non_zombie(pid: int) -> bool:
    """Distinguish a running process from a terminated/zombie process on POSIX."""
    stat_path = Path(f"/proc/{pid}/stat")
    if stat_path.exists():
        try:
            content = stat_path.read_text(encoding="utf-8")
            # State char follows the closing ')' of comm field.
            after_comm = content.rsplit(")", 1)[1].strip()
            state = after_comm.split()[0]
            return state not in ("Z", "X", "x")
        except (OSError, IndexError, ValueError):
            return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def _wait_for_pid_file(pid_file: Path, *, timeout: float = 3.0) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pid_file.is_file():
            raw = pid_file.read_text(encoding="utf-8").strip()
            if raw.isdigit():
                return int(raw)
        time.sleep(0.02)
    raise AssertionError(f"Timed out waiting for descendant PID in {pid_file}")


def _wait_until_dead(pid: int, *, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _is_pid_alive_non_zombie(pid):
            return True
        time.sleep(0.03)
    return not _is_pid_alive_non_zombie(pid)


def test_t1_terminate_process_group_kills_descendant_after_leader_exit(tmp_path: Path) -> None:
    child_pid_file = tmp_path / "child.pid"
    leader_script = (
        "import pathlib, subprocess, sys; "
        f"c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        f"pathlib.Path({str(child_pid_file)!r}).write_text(str(c.pid), encoding='utf-8')"
    )
    leader = subprocess.Popen([sys.executable, "-c", leader_script], start_new_session=True)
    stable_pgid = leader.pid
    child_pid = _wait_for_pid_file(child_pid_file)
    leader.wait(timeout=3.0)
    assert leader.poll() is not None
    assert _is_pid_alive_non_zombie(child_pid) is True

    dev_stack._terminate_process_group(leader, pgid=stable_pgid, grace_seconds=1.0)
    assert _wait_until_dead(child_pid), f"Descendant PID {child_pid} survived leader exit cleanup!"


def test_t2_run_dev_stack_cleans_descendant_on_leader_unexpected_exit(tmp_path: Path) -> None:
    backend_child_file = tmp_path / "backend_child.pid"
    frontend_child_file = tmp_path / "frontend_child.pid"

    backend_script = (
        "import pathlib, subprocess, sys; "
        f"c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        f"pathlib.Path({str(backend_child_file)!r}).write_text(str(c.pid), encoding='utf-8'); "
        "sys.exit(7)"
    )
    frontend_script = (
        "import pathlib, subprocess, sys, time; "
        f"c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        f"pathlib.Path({str(frontend_child_file)!r}).write_text(str(c.pid), encoding='utf-8'); "
        "time.sleep(30)"
    )
    rc = dev_stack.run_dev_stack(
        backend_cmd=[sys.executable, "-c", backend_script],
        frontend_cmd=[sys.executable, "-c", frontend_script],
        poll_interval=0.05,
        grace_seconds=1.0,
    )
    assert rc == 7
    b_child = int(backend_child_file.read_text(encoding="utf-8").strip())
    assert _wait_until_dead(b_child), f"Backend descendant {b_child} survived unexpected exit!"
    if frontend_child_file.is_file():
        f_child = int(frontend_child_file.read_text(encoding="utf-8").strip())
        assert _wait_until_dead(f_child), f"Frontend descendant {f_child} survived peer exit!"


def test_t3_sigterm_cleans_surviving_descendant_when_leader_exits_first(tmp_path: Path) -> None:
    child_pid_file = tmp_path / "sigterm_child.pid"
    backend_script = (
        "import os, pathlib, signal, subprocess, sys, time; "
        "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        f"pathlib.Path({str(child_pid_file)!r}).write_text(str(c.pid), encoding='utf-8'); "
        "signal.signal(signal.SIGTERM, lambda *_: os._exit(0)); "
        "time.sleep(30)"
    )
    sup_code = (
        "import sys, importlib.util; "
        f"s = importlib.util.spec_from_file_location('d', {str(_DEV_STACK_PATH)!r}); "
        "m = importlib.util.module_from_spec(s); s.loader.exec_module(m); "
        "sys.exit(m.run_dev_stack("
        f"backend_cmd=[sys.executable, '-c', {backend_script!r}], "
        "frontend_cmd=[sys.executable, '-c', 'import time; time.sleep(30)'], "
        "poll_interval=0.05, grace_seconds=1.0))"
    )
    sup = subprocess.Popen([sys.executable, "-c", sup_code])
    child_pid = _wait_for_pid_file(child_pid_file)
    assert _is_pid_alive_non_zombie(child_pid) is True

    os.kill(sup.pid, signal.SIGTERM)
    rc = sup.wait(timeout=5.0)
    assert rc == 0
    assert _wait_until_dead(child_pid), f"Descendant {child_pid} survived SIGTERM cleanup!"

