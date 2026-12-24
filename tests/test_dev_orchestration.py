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

    missing_cfg = subprocess.run(["make", "dev"], capture_output=True, text=True, check=False)
    assert missing_cfg.returncode != 0
    assert "CATALOG" in missing_cfg.stdout or "CATALOG" in missing_cfg.stderr

    dry = subprocess.run(
        ["make", "-n", "dev", "CATALOG=/tmp/c.sqlite", "ROOT=/tmp/r"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry.returncode == 0
    assert "scripts/dev_stack.py" in dry.stdout
