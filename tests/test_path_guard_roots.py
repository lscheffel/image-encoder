"""Acceptance tests for GUI-4 PathGuard roots, atomic leases, JobRegistry ownership, and API."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from image_encoder.api.app import ApiConfig, create_app
from image_encoder.api.jobs import JobRegistry, JobRegistryShuttingDownError
from image_encoder.api.path_guard import (
    PathGuard,
    PathGuardError,
    PathSpec,
    normalize_platform_path,
)
from image_encoder.api.security import (
    BOOTSTRAP_INFO_PATH,
    BOOTSTRAP_PATH,
    SESSION_TOKEN_HEADER,
)
from image_encoder.application.contracts import CommandResult, ExitCode
from image_encoder.persistence.database import CatalogDatabase


def _auth_client(app: Any, base_url: str = "http://127.0.0.1:8765") -> tuple[TestClient, str]:
    client = TestClient(app, base_url=base_url)
    r_info = client.get(BOOTSTRAP_INFO_PATH, headers={"Sec-Fetch-Site": "same-origin"})
    assert r_info.status_code == 200
    nonce = r_info.json()["nonce"]
    r_ex = client.post(BOOTSTRAP_PATH, json={"nonce": nonce}, headers={"Origin": base_url})
    assert r_ex.status_code == 200
    return client, r_ex.json()["session_token"]


def _ok_runner(_op_id: str, _emit: Any, _tok: Any, _guard: Any) -> CommandResult:
    return CommandResult(command="scan", ok=True, exit_code=ExitCode.OK)


# --- Path normalization & candidate validation ---


def test_normalize_platform_path_semantics() -> None:
    assert normalize_platform_path("/home/u/photos", platform_mode="posix") == Path("/home/u/photos")
    assert normalize_platform_path("/mnt/c/Photos", platform_mode="wsl2") == Path("/mnt/c/Photos")
    assert normalize_platform_path(r"C:\Photos\2026", platform_mode="windows") == Path(r"C:\Photos\2026")

    for bad in ("", "   ", "/tmp/a\x00b", "/tmp/../etc", r"\\server\share", "//server/share", "/tmp/CON"):
        with pytest.raises(PathGuardError):
            normalize_platform_path(bad, platform_mode="posix")

    with pytest.raises(PathGuardError) as exc_drive:
        normalize_platform_path(r"C:\Photos", platform_mode="posix")
    assert exc_drive.value.code == "drive_path_rejected"

    with pytest.raises(PathGuardError) as exc_unc:
        normalize_platform_path(r"\\?\UNC\server\share", platform_mode="windows")
    assert exc_unc.value.code == "unc_path_rejected"


def test_validate_root_candidate_independent_of_registered_roots(tmp_path: Path) -> None:
    photos = tmp_path / "photos"
    photos.mkdir()
    link = tmp_path / "link_photos"
    link.symlink_to(photos)
    broken = tmp_path / "broken_link"
    broken.symlink_to(tmp_path / "missing_target")
    regular = tmp_path / "file.txt"
    regular.write_text("hi", encoding="utf-8")

    guard = PathGuard((), allow_empty_roots=True)
    # Candidate validation works with zero registered roots.
    resolved, from_symlink = guard.validate_root_candidate(photos)
    assert resolved == photos.resolve()
    assert from_symlink is False

    resolved_link, link_flag = guard.validate_root_candidate(link)
    assert resolved_link == photos.resolve()
    assert link_flag is True

    # Relative, broken symlink, and regular file are rejected.
    with pytest.raises(PathGuardError) as exc_rel:
        guard.validate_root_candidate("relative/dir")
    assert exc_rel.value.code == "relative_root_rejected"

    with pytest.raises(PathGuardError) as exc_broken:
        guard.validate_root_candidate(broken)
    assert exc_broken.value.code == "path_not_found"

    with pytest.raises(PathGuardError) as exc_file:
        guard.validate_root_candidate(regular)
    assert exc_file.value.code == "not_a_directory"

    # Strict validate_path still fails closed with zero roots.
    with pytest.raises(PathGuardError) as exc_empty:
        guard.validate_path(photos)
    assert exc_empty.value.code == "no_authorized_roots"
    assert exc_empty.value.status_code == 409


def test_path_guard_strict_by_default_for_legacy_callers() -> None:
    with pytest.raises(PathGuardError) as exc:
        PathGuard(())
    assert exc.value.code == "no_allowed_roots"


def test_add_root_idempotent_nested_and_cli_protection(tmp_path: Path) -> None:
    cli_root = tmp_path / "cli_root"
    cli_root.mkdir()
    child = cli_root / "sub"
    child.mkdir()
    other = tmp_path / "other"
    other.mkdir()

    guard = PathGuard((cli_root,), allow_empty_roots=True)
    listed = guard.list_roots()
    assert len(listed) == 1
    assert listed[0]["source"] == "cli"
    assert listed[0]["removable"] is False

    # CLI root cannot be removed.
    with pytest.raises(PathGuardError) as exc_cli:
        guard.remove_root(listed[0]["root_id"])
    assert exc_cli.value.code == "root_not_removable"
    assert exc_cli.value.status_code == 409

    # Duplicate canonical root is idempotent.
    dup_entry, already = guard.add_root(cli_root, source="gui")
    assert already is True
    assert dup_entry["root_id"] == listed[0]["root_id"]

    # Nested child is accepted and marked redundant_under.
    sub_entry, sub_already = guard.add_root(child, source="gui")
    assert sub_already is False
    assert sub_entry["redundant_under"] == listed[0]["root_id"]

    # GUI root is removable when idle and does not delete disk content.
    other_entry, _ = guard.add_root(other, label="Outros", source="gui")
    assert other_entry["label"] == "Outros"
    assert other_entry["removable"] is True
    removed = guard.remove_root(other_entry["root_id"])
    assert removed == {"removed": True, "root_id": other_entry["root_id"]}
    assert other.is_dir()


# --- Atomic leases & race safety ---


def test_root_lease_idempotence_and_delete_blocking(tmp_path: Path) -> None:
    root = tmp_path / "pics"
    root.mkdir()
    guard = PathGuard((), allow_empty_roots=True)
    entry, _ = guard.add_root(root, source="gui")
    rid = entry["root_id"]

    lease = guard.validate_and_acquire_leases([PathSpec(root, must_be_dir=True)])
    assert lease.root_ids == (rid,)

    with pytest.raises(PathGuardError) as exc:
        guard.remove_root(rid)
    assert exc.value.code == "root_in_use"
    assert exc.value.status_code == 409
    assert exc.value.details["active_operations_count"] == 1

    # Repeated release must be idempotent with no underflow.
    lease.release()
    lease.release()
    lease.release()
    assert guard.list_roots()[0]["active_leases"] == 0

    assert guard.remove_root(rid)["removed"] is True


def test_atomic_delete_versus_lease_acquisition_race(tmp_path: Path) -> None:
    root = tmp_path / "racy"
    root.mkdir()
    guard = PathGuard((), allow_empty_roots=True)
    entry, _ = guard.add_root(root, source="gui")
    rid = entry["root_id"]

    barrier = threading.Barrier(2)
    outcomes: dict[str, str] = {}

    def _acquire() -> None:
        barrier.wait()
        try:
            lease = guard.validate_and_acquire_leases([PathSpec(root, must_be_dir=True)])
            outcomes["acquire"] = "acquired"
            time.sleep(0.02)
            lease.release()
        except PathGuardError as exc:
            outcomes["acquire"] = exc.code

    def _delete() -> None:
        barrier.wait()
        try:
            guard.remove_root(rid)
            outcomes["delete"] = "removed"
        except PathGuardError as exc:
            outcomes["delete"] = exc.code

    t1 = threading.Thread(target=_acquire)
    t2 = threading.Thread(target=_delete)
    t1.start()
    t2.start()
    t1.join(timeout=5.0)
    t2.join(timeout=5.0)

    # Either acquire won (delete got root_in_use) OR delete won (acquire got 409).
    if outcomes["acquire"] == "acquired":
        assert outcomes["delete"] == "root_in_use"
        assert guard.list_roots()[0]["active_leases"] == 0
    else:
        assert outcomes["acquire"] in ("no_authorized_roots", "root_changed_retry")
        assert outcomes["delete"] == "removed"


# --- JobRegistry atomic RootLease ownership & GUI4A-LEASE-002 / GUI4A-LEASE-003 ---


def test_job_registry_immediate_completion_and_exception_release_lease(tmp_path: Path) -> None:
    root = tmp_path / "jobs_root"
    root.mkdir()
    guard = PathGuard((), allow_empty_roots=True)
    entry, _ = guard.add_root(root, source="gui")
    rid = entry["root_id"]
    reg = JobRegistry()

    # Immediate completion
    lease1 = guard.validate_and_acquire_leases([PathSpec(root, must_be_dir=True)])
    job1 = reg.submit("scan", _ok_runner, root_lease=lease1)
    assert job1.done_event.wait(timeout=5.0)
    assert guard.list_roots()[0]["active_leases"] == 0

    # Immediate exception
    lease2 = guard.validate_and_acquire_leases([PathSpec(root, must_be_dir=True)])

    def _boom(_op_id: str, _emit: Any, _tok: Any, _guard: Any) -> CommandResult:
        raise RuntimeError("boom")

    job2 = reg.submit("scan", _boom, root_lease=lease2)
    assert job2.done_event.wait(timeout=5.0)
    assert job2.state == "failed"
    assert guard.list_roots()[0]["active_leases"] == 0
    assert guard.remove_root(rid)["removed"] is True


def test_job_registry_submit_rejection_leaves_ownership_with_caller(tmp_path: Path) -> None:
    root = tmp_path / "rej"
    root.mkdir()
    guard = PathGuard((), allow_empty_roots=True)
    entry, _ = guard.add_root(root, source="gui")
    rid = entry["root_id"]
    reg = JobRegistry()
    reg.begin_shutdown()

    lease = guard.validate_and_acquire_leases([PathSpec(root, must_be_dir=True)])
    with pytest.raises(JobRegistryShuttingDownError):
        reg.submit("scan", _ok_runner, root_lease=lease)
    # Caller still owns lease after pre-registration rejection.
    assert guard.list_roots()[0]["active_leases"] == 1
    lease.release()
    assert guard.list_roots()[0]["active_leases"] == 0
    assert guard.remove_root(rid)["removed"] is True


def test_job_record_owns_lease_before_worker_runs(tmp_path: Path) -> None:
    root = tmp_path / "owned"
    root.mkdir()
    guard = PathGuard((), allow_empty_roots=True)
    guard.add_root(root, source="gui")
    reg = JobRegistry()

    observed: list[bool] = []
    lease = guard.validate_and_acquire_leases([PathSpec(root, must_be_dir=True)])

    def _check(op_id: str, _emit: Any, _tok: Any, _guard: Any) -> CommandResult:
        rec = reg.get(op_id)
        observed.append(rec is not None and rec.root_lease is lease)
        return CommandResult(command="scan", ok=True, exit_code=ExitCode.OK)

    job = reg.submit("scan", _check, root_lease=lease)
    assert job.done_event.wait(timeout=5.0)
    assert observed == [True]
    assert guard.list_roots()[0]["active_leases"] == 0


def test_t_start_failure_no_deadlock_terminal_release_and_exception(tmp_path: Path) -> None:
    """Covers T_START_FAILURE_NO_DEADLOCK, TERMINAL, LEASE_RELEASE, and EXCEPTION (GUI4A-LEASE-003)."""
    root = tmp_path / "start_fail"
    root.mkdir()
    guard = PathGuard((), allow_empty_roots=True)
    entry, _ = guard.add_root(root, source="gui")
    rid = entry["root_id"]
    reg = JobRegistry()
    lease = guard.validate_and_acquire_leases([PathSpec(root, must_be_dir=True)])

    exc_holder: list[BaseException] = []
    op_id = "op-start-fail-001"

    def _run_submit() -> None:
        with patch("threading.Thread.start", side_effect=RuntimeError("thread_spawn_failed")):
            try:
                reg.submit("scan", _ok_runner, operation_id=op_id, root_lease=lease)
            except BaseException as exc:  # noqa: BLE001
                exc_holder.append(exc)

    t = threading.Thread(target=_run_submit)
    t.start()
    t.join(timeout=3.0)
    assert not t.is_alive(), "submit() deadlocked on promo_lock reentrancy!"

    assert len(exc_holder) == 1
    assert isinstance(exc_holder[0], RuntimeError)
    assert "thread_spawn_failed" in str(exc_holder[0])

    job = reg.get(op_id)
    assert job is not None
    assert job.state == "failed"
    assert job.finished_at is not None
    assert not job.promotion_active.is_set()
    assert job.done_event.is_set()
    evs, _, is_done = reg.read_events_after(op_id, 0)
    assert is_done is True
    assert sum(1 for e in evs if e.event.state == "failed") == 1

    # Lease released exactly once and root is removable.
    assert guard.list_roots()[0]["active_leases"] == 0
    assert guard.remove_root(rid)["removed"] is True


def test_cancellation_versus_worker_start_race_releases_lease_once(tmp_path: Path) -> None:
    root = tmp_path / "cancel_race"
    root.mkdir()
    guard = PathGuard((), allow_empty_roots=True)
    guard.add_root(root, source="gui")
    reg = JobRegistry()
    lease = guard.validate_and_acquire_leases([PathSpec(root, must_be_dir=True)])

    def _encode_runner(_op_id: str, _emit: Any, tok: Any, _g: Any) -> CommandResult:
        if tok.is_cancelled():
            return CommandResult(
                command="encode",
                ok=False,
                exit_code=ExitCode.INTERRUPTED,
                summary={"cancellation_applied": True},
            )
        return CommandResult(command="encode", ok=True, exit_code=ExitCode.OK)

    job = reg.submit("encode", _encode_runner, root_lease=lease)
    reg.cancel(job.operation_id, reason="race_test")
    assert job.done_event.wait(timeout=5.0)
    assert guard.list_roots()[0]["active_leases"] == 0


# --- Zero-root HTTP API behavior ---


def test_zero_root_api_catalog_only_vs_root_dependent_fail_closed(tmp_path: Path) -> None:
    cat = tmp_path / "catalog.sqlite"
    with CatalogDatabase(cat):
        pass
    app = create_app(
        ApiConfig(
            catalog_path=cat,
            allowed_roots=(),
            bound_host="127.0.0.1",
            bound_port=8765,
        )
    )
    client, token = _auth_client(app)
    hdrs = {"Origin": "http://127.0.0.1:8765", SESSION_TOKEN_HEADER: token}

    # Zero roots allowed on startup
    assert client.get("/api/v1/roots").json() == {"roots": []}
    assert client.get("/api/v1/system/doctor").status_code == 200
    assert client.get("/api/v1/inspection/profiles").status_code == 200
    assert client.get("/api/v1/catalog/status").status_code == 200

    # Catalog-only operations succeed with zero roots (no archive_dir check on dry_run=true).
    r_dedup = client.post("/api/v1/operations/dedup", json={"dry_run": True}, headers=hdrs)
    assert r_dedup.status_code == 202
    r_arc_dry = client.post("/api/v1/operations/archive", json={"dry_run": True}, headers=hdrs)
    assert r_arc_dry.status_code == 202

    # Root-dependent operations fail closed with 409 no_authorized_roots.
    for kind, body in (
        ("scan", {"root_dir": str(tmp_path)}),
        ("ingest", {"in_dir": str(tmp_path), "work_dir": str(tmp_path), "out_dir": str(tmp_path)}),
        ("archive", {"dry_run": False, "archive_dir": str(tmp_path)}),
    ):
        resp = client.post(f"/api/v1/operations/{kind}", json=body, headers=hdrs)
        assert resp.status_code == 409, f"{kind} expected 409 got {resp.status_code}"
        assert resp.json()["errors"][0]["code"] == "no_authorized_roots"

    # Handoff fails closed with zero roots too.
    r_ho = client.post(
        "/api/v1/handoff",
        json={"handoff_root": str(tmp_path), "source_path": str(cat)},
        headers=hdrs,
    )
    assert r_ho.status_code == 409
    assert r_ho.json()["errors"][0]["code"] == "no_authorized_roots"

    # Register root via API, verify idempotence, and remove.
    media = tmp_path / "media"
    media.mkdir()
    r_add = client.post("/api/v1/roots", json={"path": str(media)}, headers=hdrs)
    assert r_add.status_code == 201
    rid = r_add.json()["root"]["root_id"]
    r_dup = client.post("/api/v1/roots", json={"path": str(media)}, headers=hdrs)
    assert r_dup.status_code == 200
    assert r_dup.json()["already_registered"] is True
    r_del = client.delete(f"/api/v1/roots/{rid}", headers=hdrs)
    assert r_del.status_code == 200
    assert r_del.json() == {"removed": True, "root_id": rid}
