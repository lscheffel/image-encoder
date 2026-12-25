"""Focused security and PathGuard tests for the standalone loopback API (ADR-011 / GUI-1)."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from image_encoder.api import WebDependencyError, require_web_dependencies
from image_encoder.api.app import ApiConfig, create_app
from image_encoder.api.path_guard import PathGuard, PathGuardError
from image_encoder.api.security import (
    BOOTSTRAP_INFO_PATH,
    BOOTSTRAP_PATH,
    SESSION_COOKIE_NAME,
    SESSION_TOKEN_HEADER,
    SessionManager,
    validate_bind_host,
)
from image_encoder.application.contracts import CommandResult, ExitCode, ProgressEvent


class _ManualClock:
    def __init__(self, start: float = 1000.0) -> None:
        self._now = start

    def __call__(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += seconds


def _make_client(
    tmp_path: Path,
    *,
    absolute_ttl: float = 86400.0,
    idle_ttl: float = 14400.0,
    use_tls: bool = False,
    clock: _ManualClock | None = None,
    runner_override: dict[str, Any] | None = None,
) -> tuple[TestClient, Any, _ManualClock, Path]:
    root = tmp_path / "media"
    root.mkdir(parents=True, exist_ok=True)
    cat = tmp_path / "catalog.sqlite"
    clk = clock or _ManualClock()
    cfg = ApiConfig(
        catalog_path=cat,
        allowed_roots=(root,),
        bound_host="127.0.0.1",
        bound_port=8765,
        absolute_ttl_seconds=absolute_ttl,
        idle_ttl_seconds=idle_ttl,
        use_tls=use_tls,
        sse_poll_interval_seconds=0.02,
    )
    app = create_app(cfg, clock=clk, operation_runner_override=runner_override)
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    return client, app, clk, root


def _bootstrap(client: TestClient, app: Any) -> str:
    nonce = app.state.sessions.get_bootstrap_nonce_for_launch()
    r = client.post(
        BOOTSTRAP_PATH,
        json={"nonce": nonce},
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert r.status_code == 200
    return str(r.json()["session_token"])


# --- W2: Bind host, DNS rebinding, Origin, headers, query params ---


@pytest.mark.parametrize("bad_host", ["0.0.0.0", "::", "192.168.1.5", "example.com", ""])
def test_non_loopback_bind_host_rejected(bad_host: str) -> None:
    with pytest.raises(ValueError, match="non-loopback"):
        validate_bind_host(bad_host)


def test_host_origin_proxy_and_query_token_guards(tmp_path: Path) -> None:
    client, app, _clk, _root = _make_client(tmp_path)
    token = _bootstrap(client, app)

    # DNS rebinding / unexpected Host header
    r_host = client.get("/api/v1/inspection/profiles", headers={"Host": "evil.attacker.test"})
    assert r_host.status_code == 403
    assert r_host.json()["errors"][0]["code"] == "invalid_host"

    # Untrusted forwarded header rejected
    r_fwd = client.get(
        "/api/v1/inspection/profiles",
        headers={"X-Forwarded-For": "203.0.113.10"},
    )
    assert r_fwd.status_code == 400
    assert r_fwd.json()["errors"][0]["code"] == "proxy_header_rejected"

    # Origin mismatch on mutating request
    r_orig = client.post(
        "/api/v1/operations/dedup",
        json={},
        headers={"Origin": "http://evil.test", SESSION_TOKEN_HEADER: token},
    )
    assert r_orig.status_code == 403
    assert r_orig.json()["errors"][0]["code"] == "invalid_origin"

    # Query-string token/nonce forbidden
    r_qs = client.get(f"/api/v1/inspection/profiles?session_token={token}")
    assert r_qs.status_code == 400
    assert r_qs.json()["errors"][0]["code"] == "token_in_query_forbidden"


def test_bootstrap_nonce_single_use_and_attempt_limit(tmp_path: Path) -> None:
    client, app, _clk, _root = _make_client(tmp_path)
    sm: SessionManager = app.state.sessions
    real_nonce = sm.get_bootstrap_nonce_for_launch()

    # 5 invalid attempts -> 403; 6th attempt -> 429 bootstrap_locked (even with real nonce!)
    for _ in range(5):
        r = client.post(
            BOOTSTRAP_PATH,
            json={"nonce": "wrong-nonce"},
            headers={"Origin": "http://127.0.0.1:8765"},
        )
        assert r.status_code == 403
        assert real_nonce not in r.text
        assert "wrong-nonce" not in r.text

    r_locked = client.post(
        BOOTSTRAP_PATH,
        json={"nonce": real_nonce},
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert r_locked.status_code == 429
    assert r_locked.json()["errors"][0]["code"] == "bootstrap_locked"

    # Fresh server instance: valid exchange succeeds once; reuse fails with 403.
    client2, app2, _clk2, _root2 = _make_client(tmp_path / "inst2")
    n2 = app2.state.sessions.get_bootstrap_nonce_for_launch()
    ok = client2.post(BOOTSTRAP_PATH, json={"nonce": n2}, headers={"Origin": "http://127.0.0.1:8765"})
    assert ok.status_code == 200
    set_cookie = ok.headers.get("set-cookie", "").lower()
    assert SESSION_COOKIE_NAME in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=strict" in set_cookie
    assert "secure" not in set_cookie  # Plain loopback HTTP must NOT falsely claim TLS.

    reuse = client2.post(BOOTSTRAP_PATH, json={"nonce": n2}, headers={"Origin": "http://127.0.0.1:8765"})
    assert reuse.status_code == 403
    assert reuse.json()["errors"][0]["code"] == "nonce_already_used"

    # TLS config sets Secure cookie attribute.
    client_tls, app_tls, _clk3, _root3 = _make_client(tmp_path / "tls", use_tls=True)
    n3 = app_tls.state.sessions.get_bootstrap_nonce_for_launch()
    ok_tls = client_tls.post(
        BOOTSTRAP_PATH, json={"nonce": n3}, headers={"Origin": "http://127.0.0.1:8765"}
    )
    assert ok_tls.status_code == 200
    assert "secure" in ok_tls.headers.get("set-cookie", "").lower()


def test_csrf_and_session_ttl_expiration(tmp_path: Path) -> None:
    clk = _ManualClock()
    client, app, _c, _root = _make_client(tmp_path, absolute_ttl=100.0, idle_ttl=30.0, clock=clk)
    _bootstrap(client, app)

    # Missing/invalid CSRF token rejected on mutating request
    r_no_csrf = client.post(
        "/api/v1/operations/dedup",
        json={},
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert r_no_csrf.status_code == 403
    assert r_no_csrf.json()["errors"][0]["code"] == "missing_csrf_token"

    r_bad_csrf = client.post(
        "/api/v1/operations/dedup",
        json={},
        headers={"Origin": "http://127.0.0.1:8765", SESSION_TOKEN_HEADER: "wrong"},
    )
    assert r_bad_csrf.status_code == 403
    assert r_bad_csrf.json()["errors"][0]["code"] == "invalid_csrf_token"

    # Idle TTL expiration
    clk.advance(31.0)
    r_idle = client.get("/api/v1/inspection/profiles")
    assert r_idle.status_code == 401
    assert r_idle.json()["errors"][0]["code"] == "session_expired"

    # Absolute TTL expiration (even while actively touching every 10s)
    clk2 = _ManualClock()
    client2, app2, _c2, _root2 = _make_client(tmp_path / "abs", absolute_ttl=50.0, idle_ttl=30.0, clock=clk2)
    _bootstrap(client2, app2)
    for _ in range(4):
        clk2.advance(10.0)
        assert client2.get("/api/v1/inspection/profiles").status_code == 200
    clk2.advance(11.0)
    r_abs = client2.get("/api/v1/inspection/profiles")
    assert r_abs.status_code == 401
    assert r_abs.json()["errors"][0]["code"] == "session_expired"


@pytest.mark.anyio
async def test_open_sse_stream_terminates_on_session_expiration(tmp_path: Path) -> None:
    clk2 = _ManualClock()
    stop_job2 = threading.Event()
    sse_opened = threading.Event()

    def _runner2(op_id: str, emit: Any, _tok: Any, _promo: threading.Event) -> CommandResult:
        emit(
            ProgressEvent(
                command="scan",
                message="working",
                operation_id=op_id,
                stage="scan",
                state="running",
            )
        )
        if sse_opened.wait(timeout=2.0):
            clk2.advance(25.0)
        stop_job2.wait(timeout=2.0)
        return CommandResult(command="scan", ok=True, exit_code=ExitCode.OK)

    client2, app2, _c2, _root2 = _make_client(
        tmp_path / "sse2",
        absolute_ttl=100.0,
        idle_ttl=20.0,
        clock=clk2,
        runner_override={"scan": _runner2},
    )
    token2 = _bootstrap(client2, app2)
    sid2 = client2.cookies.get(SESSION_COOKIE_NAME)
    assert sid2 is not None

    start = client2.post(
        "/api/v1/operations/scan",
        json={},
        headers={"Origin": "http://127.0.0.1:8765", SESSION_TOKEN_HEADER: token2},
    )
    assert start.status_code == 202
    op_id = start.json()["operation_id"]

    # Expire session right after middleware admits the SSE stream so the open loop terminates it.
    orig_validate = app2.state.sessions.validate_session
    calls = 0

    def _wrap_validate(raw_sid: str | None, *, touch: bool = True) -> Any:
        nonlocal calls
        calls += 1
        rec = orig_validate(raw_sid, touch=touch)
        if not touch and calls == 2:
            sse_opened.set()
            clk2.advance(25.0)
        return rec

    app2.state.sessions.validate_session = _wrap_validate
    transport = httpx.ASGITransport(app=app2)
    chunks: list[str] = []
    try:
        async with (
            httpx.AsyncClient(
                transport=transport,
                base_url="http://127.0.0.1:8765",
                cookies={SESSION_COOKIE_NAME: sid2},
            ) as ac,
            ac.stream(
                "GET",
                f"/api/v1/operations/{op_id}/events",
                headers={"Origin": "http://127.0.0.1:8765"},
            ) as resp,
        ):
            assert resp.status_code == 200
            async for line in resp.aiter_lines():
                chunks.append(line)
                if "session_expired" in line:
                    break
    finally:
        stop_job2.set()
        time.sleep(0.05)

    joined = "\n".join(chunks)
    assert "event: session_expired" in joined


def test_missing_web_dependencies_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    real_import = builtins.__import__

    def _block_fastapi(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "fastapi":
            raise ImportError("blocked for test")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_fastapi)
    with pytest.raises(WebDependencyError, match=r"\[web\]"):
        require_web_dependencies()


# --- W1 (GUI-1.1): Same-origin bootstrap-info delivery ---


def test_bootstrap_info_same_origin_delivery_and_cross_origin_block(tmp_path: Path) -> None:
    client, _app, _clk, _root = _make_client(tmp_path)

    # Cross-site Sec-Fetch-Site rejected
    r_cross = client.get(BOOTSTRAP_INFO_PATH, headers={"Sec-Fetch-Site": "cross-site"})
    assert r_cross.status_code == 403
    assert "no-store" in r_cross.headers.get("cache-control", "")

    # Missing browser fetch context rejected
    r_bare = client.get(BOOTSTRAP_INFO_PATH)
    assert r_bare.status_code == 403
    assert r_bare.json()["errors"][0]["code"] == "browser_context_required"

    # Foreign Origin rejected
    r_orig = client.get(BOOTSTRAP_INFO_PATH, headers={"Origin": "http://evil.test"})
    assert r_orig.status_code == 403

    # Valid same-origin browser context obtains nonce with no-store headers
    r_info = client.get(BOOTSTRAP_INFO_PATH, headers={"Sec-Fetch-Site": "same-origin"})
    assert r_info.status_code == 200
    assert "no-store" in r_info.headers.get("cache-control", "")
    assert r_info.headers.get("pragma") == "no-cache"
    nonce = r_info.json()["nonce"]
    assert isinstance(nonce, str) and len(nonce) >= 20

    # Exchange nonce -> establishes HttpOnly cookie + separate X-Session-Token
    r_ex = client.post(
        BOOTSTRAP_PATH,
        json={"nonce": nonce},
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert r_ex.status_code == 200
    assert "no-store" in r_ex.headers.get("cache-control", "")
    assert r_ex.json()["session_token"] != nonce

    # After exchange, bootstrap-info no longer exposes the nonce
    r_after = client.get(BOOTSTRAP_INFO_PATH, headers={"Sec-Fetch-Site": "same-origin"})
    assert r_after.status_code == 403
    assert r_after.json()["errors"][0]["code"] == "nonce_already_used"


# --- W3: PathGuard ---


def test_path_guard_blocks_traversal_symlink_windows_and_allows_nested(tmp_path: Path) -> None:
    root_a = tmp_path / "root_a"
    root_b = tmp_path / "root_b"
    nested = root_a / "photos" / "2026"
    outside = tmp_path / "outside"
    nested.mkdir(parents=True)
    root_b.mkdir(parents=True)
    outside.mkdir(parents=True)

    with pytest.raises(PathGuardError, match="At least one"):
        PathGuard([])

    pg = PathGuard([root_a, root_b], catalog_path=tmp_path / "catalog.sqlite")

    # Valid nested and multi-root paths accepted.
    assert pg.validate_path(nested / "img.jpg") == (nested / "img.jpg").resolve()
    assert pg.validate_path(root_b / "other.png") == (root_b / "other.png").resolve()
    assert pg.validate_catalog_path() == (tmp_path / "catalog.sqlite").resolve()

    # Traversal & outside absolute rejected.
    for bad in ("../outside", "photos/../../outside", r"photos\..\..\outside", str(outside / "secret")):
        with pytest.raises(PathGuardError):
            pg.validate_path(bad)

    # Windows reserved names, drive paths, UNC paths rejected.
    for bad_win in ("CON", "NUL.txt", "COM1", "LPT9.jpg", "C:\\Windows\\System32", "\\\\server\\share"):
        with pytest.raises(PathGuardError):
            pg.validate_path(bad_win)

    # Symlink escape rejected.
    link = root_a / "escape_link"
    os.symlink(outside, link)
    with pytest.raises(PathGuardError, match="outside"):
        pg.validate_path(link / "secret.jpg")
