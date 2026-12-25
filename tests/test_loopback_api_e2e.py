"""End-to-end API, JobRegistry, SSE, shutdown, and CLI serve tests (ADR-011 / GUI-1)."""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_encoder.api.app import ApiConfig, create_app
from image_encoder.api.jobs import JobRegistry
from image_encoder.api.security import BOOTSTRAP_PATH, SESSION_TOKEN_HEADER
from image_encoder.api.server import serve_loopback
from image_encoder.application.contracts import CommandResult, ExitCode, ProgressEvent
from image_encoder.cli.main import main as cli_main
from image_encoder.persistence.database import CatalogDatabase


def _seed_mini_catalog(cat_path: Path) -> None:
    with CatalogDatabase(cat_path) as db:
        conn = db.connection
        sha = f"{1:064x}"
        conn.execute(
            "INSERT INTO blobs (content_sha256, size_bytes, partial_sha256, format, created_at) "
            "VALUES (?, 100, ?, 'jpeg', '2026-12-24T00:00:00Z')",
            (sha, sha[:16]),
        )
        conn.execute(
            "INSERT INTO assets (asset_id, kind, ingest_status, dedup_status, edit_status, "
            "encode_status, gate_status, retention_status, created_at, updated_at) "
            "VALUES ('a-01', 'still', 'staged', 'unique', 'none', 'pending', 'pending', "
            "'active_local', '2026-12-24T00:00:00Z', '2026-12-24T00:00:00Z')"
        )


def _boot(client: TestClient, app: Any) -> str:
    nonce = app.state.sessions.get_bootstrap_nonce_for_launch()
    r = client.post(
        BOOTSTRAP_PATH,
        json={"nonce": nonce},
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert r.status_code == 200
    return str(r.json()["session_token"])


def test_mvp_readonly_routes_and_pagination(tmp_path: Path) -> None:
    root = tmp_path / "media"
    root.mkdir()
    cat = tmp_path / "catalog.sqlite"
    _seed_mini_catalog(cat)

    app = create_app(
        ApiConfig(
            catalog_path=cat,
            allowed_roots=(root,),
            bound_host="127.0.0.1",
            bound_port=8765,
        )
    )
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    # Unauthenticated read rejected with 401
    assert client.get("/api/v1/system/doctor").status_code == 401

    _boot(client, app)
    assert client.get("/api/v1/system/doctor").status_code == 200
    assert client.get("/api/v1/inspection/profiles").status_code == 200
    st = client.get("/api/v1/catalog/status")
    assert st.status_code == 200
    assert st.json()["summary"]["assets"] == 1

    assets = client.get("/api/v1/catalog/assets?limit=10")
    assert assets.status_code == 200
    assert assets.json()["data"]["consistency"] == "per_page_read_snapshot"
    assert assets.json()["data"]["assurance_scope"] == "structural_only"
    assert assets.json()["data"]["items"][0]["asset_id"] == "a-01"

    bad_cur = client.get("/api/v1/catalog/assets?cursor=not-valid")
    assert bad_cur.status_code == 400
    assert bad_cur.json()["errors"][0]["code"] == "invalid_cursor"

    assert client.get("/api/v1/catalog/derivations").status_code == 200
    assert client.get("/api/v1/inspection/review-queue").status_code == 200


def test_job_registry_bounded_buffer_single_terminal_and_cancellation() -> None:
    reg = JobRegistry(max_events_per_job=5)

    def _burst_runner(op_id: str, emit: Any, _tok: Any, _promo: threading.Event) -> CommandResult:
        for i in range(12):
            emit(
                ProgressEvent(
                    command="encode",
                    message=f"step {i}",
                    operation_id=op_id,
                    state="running",
                    current=i,
                    total=12,
                    determinate=True,
                )
            )
        # Try emitting two terminal events; registry must keep only one.
        emit(ProgressEvent(command="encode", message="done1", operation_id=op_id, state="completed"))
        emit(ProgressEvent(command="encode", message="done2", operation_id=op_id, state="failed"))
        return CommandResult(command="encode", ok=True, exit_code=ExitCode.OK)

    j = reg.submit("encode", _burst_runner)
    assert j.done_event.wait(timeout=5.0)
    evs, truncated_before, is_done = reg.read_events_after(j.operation_id, 0)
    assert is_done is True
    assert len(evs) <= 5
    assert truncated_before > 0
    terminals = [e for e in evs if e.event.state in ("completed", "failed", "cancelled")]
    assert len(terminals) == 1
    assert terminals[0].event.state == "completed"

    # Terminal job cancel returns terminal state cleanly.
    post_outcome, post_cancel = reg.cancel(j.operation_id)
    assert post_outcome == "terminal"
    assert post_cancel["state"] == "completed"

    # Unknown job cancel raises KeyError.
    try:
        reg.cancel("does-not-exist")
        raise AssertionError("Expected KeyError")
    except KeyError:
        pass


def test_shutdown_cancels_non_promotion_and_waits_for_active_promotion() -> None:
    # 1. No active jobs
    empty_reg = JobRegistry()
    assert empty_reg.wait_for_shutdown(timeout_seconds=1.0)["clean"] is True

    # 2. Active cancellable non-promotion job ("encode") gets cancelled cleanly
    reg_non = JobRegistry()
    started_non = threading.Event()

    def _cancellable(op_id: str, _emit: Any, tok: Any, _guard: Any) -> CommandResult:
        started_non.set()
        while not tok.is_cancelled():
            time.sleep(0.01)
        return CommandResult(
            command="encode",
            ok=False,
            exit_code=ExitCode.INTERRUPTED,
            summary={"cancellation_applied": True},
        )

    j_non = reg_non.submit("encode", _cancellable)
    assert started_non.wait(timeout=2.0)
    res_non = reg_non.wait_for_shutdown(timeout_seconds=2.0)
    assert res_non["clean"] is True
    assert j_non.state == "cancelled"

    # 3. Active promotion job MUST finish before shutdown returns (atomic guard)
    reg_promo = JobRegistry()
    promo_entered = threading.Event()
    promo_release = threading.Event()

    def _promo_job(_op_id: str, _emit: Any, _tok: Any, guard: Any) -> CommandResult:
        assert guard.try_enter_promotion() is True
        try:
            promo_entered.set()
            promo_release.wait(timeout=5.0)
            return CommandResult(command="encode", ok=True, exit_code=ExitCode.OK)
        finally:
            guard.exit_promotion()

    j_promo = reg_promo.submit("encode", _promo_job)
    assert promo_entered.wait(timeout=2.0)

    def _release_soon() -> None:
        time.sleep(0.08)
        promo_release.set()

    releaser = threading.Thread(target=_release_soon)
    releaser.start()
    res_promo = reg_promo.wait_for_shutdown(timeout_seconds=0.05)
    releaser.join(timeout=2.0)
    assert res_promo["clean"] is True
    assert j_promo.state == "completed"


def test_real_execute_encode_promotion_guard_blocks_shutdown_and_cancel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Integration test using the REAL execute_encode boundary (no fake runner)."""
    import image_encoder.application.encode as encode_mod
    from image_encoder.application.encode import execute_encode, plan_encode
    from image_encoder.core.encoder.contracts import MetadataPolicy
    from image_encoder.core.encoder.journal import EncodeJournal

    src = tmp_path / "src"
    dst = tmp_path / "dst"
    work = tmp_path / "work"
    jdir = tmp_path / "journal"
    cat = tmp_path / "catalog.sqlite"
    plan = tmp_path / "plan.json"
    src.mkdir()
    (src / "protected.avif").write_bytes(b"real-execute-encode-gui11-payload")
    pres = plan_encode(
        source_root=src,
        dest_root=dst,
        plan_path=plan,
        profile_id="sdr_default",
        uncalibrated_perceptual_opt_in=True,
        metadata_policy=MetadataPolicy(),
    )
    assert pres.ok

    intent_written = threading.Event()
    allow_finish = threading.Event()
    real_append = EncodeJournal.append

    def _pause_after_real_intent(self: EncodeJournal, *args: Any, **kwargs: Any) -> Any:
        out = real_append(self, *args, **kwargs)
        if kwargs.get("event_type") == "promotion_intent":
            intent_written.set()
            allow_finish.wait(timeout=5.0)
        return out

    monkeypatch.setattr(encode_mod.EncodeJournal, "append", _pause_after_real_intent)

    reg = JobRegistry()

    def _real_encode_runner(op_id: str, emit: Any, tok: Any, guard: Any) -> CommandResult:
        return execute_encode(
            plan_path=plan,
            source_root=src,
            work_root=work,
            dest_root=dst,
            catalog_path=cat,
            journal_dir=jdir,
            progress_callback=emit,
            cancellation_token=tok,
            promotion_guard=guard,
            operation_id=op_id,
        )

    job = reg.submit("encode", _real_encode_runner)
    assert intent_written.wait(timeout=3.0)

    # Cancel during active durable promotion MUST return 'promotion_active' (not accepted!).
    outcome, status = reg.cancel(job.operation_id, reason="mid_promotion")
    assert outcome == "promotion_active"
    assert status["promotion_active"] is True
    assert status["cancellation_requested"] is False

    def _release() -> None:
        time.sleep(0.05)
        allow_finish.set()

    t = threading.Thread(target=_release)
    t.start()
    shut = reg.wait_for_shutdown(timeout_seconds=0.02)
    t.join(timeout=2.0)

    assert shut["clean"] is True
    assert job.state == "completed"
    assert job.promotion_active.is_set() is False
    assert (dst / "protected.avif").is_file()


def test_non_cancellable_operation_returns_explicit_409(tmp_path: Path) -> None:
    root = tmp_path / "media"
    root.mkdir()
    cat = tmp_path / "catalog.sqlite"
    started = threading.Event()
    release = threading.Event()

    def _blocking_dedup(op_id: str, _emit: Any, _tok: Any, _guard: Any) -> CommandResult:
        started.set()
        release.wait(timeout=3.0)
        return CommandResult(command="dedup", ok=True, exit_code=ExitCode.OK)

    app = create_app(
        ApiConfig(catalog_path=cat, allowed_roots=(root,), bound_host="127.0.0.1", bound_port=8765),
        operation_runner_override={"dedup": _blocking_dedup},
    )
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    token = _boot(client, app)

    r_start = client.post(
        "/api/v1/operations/dedup",
        json={},
        headers={"Origin": "http://127.0.0.1:8765", SESSION_TOKEN_HEADER: token},
    )
    assert r_start.status_code == 202
    body = r_start.json()
    assert body["cancellable"] is False
    assert body["progress_granularity"] == "terminal_only"
    op_id = body["operation_id"]
    assert started.wait(timeout=2.0)

    r_cancel = client.post(
        f"/api/v1/operations/{op_id}/cancel",
        headers={"Origin": "http://127.0.0.1:8765", SESSION_TOKEN_HEADER: token},
    )
    assert r_cancel.status_code == 409
    assert r_cancel.json()["errors"][0]["code"] == "cancellation_not_supported"

    release.set()
    job = app.state.jobs.get(op_id)
    assert job is not None and job.done_event.wait(timeout=3.0)
    assert job.state == "completed"


def test_cli_serve_rejects_non_loopback_host(tmp_path: Path, capsys: Any) -> None:
    root = tmp_path / "media"
    root.mkdir()
    cat = tmp_path / "catalog.sqlite"
    rc = cli_main(
        ["serve", "--catalog", str(cat), "--root", str(root), "--host", "0.0.0.0", "--format", "json"]
    )
    assert rc == int(ExitCode.INVALID_USAGE)
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is False
    assert out["errors"][0]["code"] == "invalid_host"


def test_serve_loopback_binds_and_releases_port(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import uvicorn

    root = tmp_path / "media"
    root.mkdir()
    cat = tmp_path / "catalog.sqlite"
    captured_port: list[int] = []

    class _InstantServer:
        def __init__(self, cfg: uvicorn.Config) -> None:
            self.cfg = cfg
            self.should_exit = False

        def run(self, sockets: list[socket.socket] | None = None) -> None:
            assert sockets and len(sockets) == 1
            captured_port.append(int(sockets[0].getsockname()[1]))

    monkeypatch.setattr(uvicorn, "Server", _InstantServer)
    rc = serve_loopback(catalog_path=cat, allowed_roots=[root], host="127.0.0.1", port=0)
    assert rc == 0
    assert len(captured_port) == 1
    assert captured_port[0] > 0

    # Port must be cleanly released after shutdown.
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        probe.bind(("127.0.0.1", captured_port[0]))
    finally:
        probe.close()


def test_api_operation_status_and_cancel_routes(tmp_path: Path) -> None:
    root = tmp_path / "media"
    root.mkdir()
    cat = tmp_path / "catalog.sqlite"

    def _quick_runner(op_id: str, emit: Any, _tok: Any, _promo: threading.Event) -> CommandResult:
        emit(ProgressEvent(command="dedup", message="ok", operation_id=op_id, state="running"))
        return CommandResult(command="dedup", ok=True, exit_code=ExitCode.OK)

    app = create_app(
        ApiConfig(
            catalog_path=cat,
            allowed_roots=(root,),
            bound_host="127.0.0.1",
            bound_port=8765,
        ),
        operation_runner_override={"dedup": _quick_runner},
    )
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    token = _boot(client, app)

    r_start = client.post(
        "/api/v1/operations/dedup",
        json={},
        headers={"Origin": "http://127.0.0.1:8765", SESSION_TOKEN_HEADER: token},
    )
    assert r_start.status_code == 202
    op_id = r_start.json()["operation_id"]

    job = app.state.jobs.get(op_id)
    assert job is not None
    assert job.done_event.wait(timeout=3.0)

    r_status = client.get(f"/api/v1/operations/{op_id}")
    assert r_status.status_code == 200
    assert r_status.json()["state"] == "completed"

    # Unknown operation -> 404
    assert client.get("/api/v1/operations/unknown-op").status_code == 404
    r_unk = client.post(
        "/api/v1/operations/unknown-op/cancel",
        headers={"Origin": "http://127.0.0.1:8765", SESSION_TOKEN_HEADER: token},
    )
    assert r_unk.status_code == 404
