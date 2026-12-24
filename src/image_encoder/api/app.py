"""Standalone loopback FastAPI application factory (ADR-011 / DEC-012).

All FastAPI/Starlette imports are deferred inside ``create_app`` so importing
``image_encoder.api`` or using core CLI commands never requires ``[web]``.
"""

import asyncio
import json
import re
import time
import urllib.parse
from collections.abc import AsyncIterator, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from image_encoder.adapters.directory_picker import DirectoryPicker, PickerError
from image_encoder.api import require_web_dependencies
from image_encoder.api.jobs import (
    JobRegistry,
    JobRegistryShuttingDownError,
    JobRunner,
)
from image_encoder.api.path_guard import PathGuard, PathGuardError, PathSpec, RootLease
from image_encoder.api.security import (
    BOOTSTRAP_INFO_PATH,
    BOOTSTRAP_PATH,
    FORBIDDEN_QUERY_PARAMS,
    MUTATING_METHODS,
    NO_STORE_HEADERS,
    SESSION_COOKIE_NAME,
    SESSION_TOKEN_HEADER,
    SessionError,
    SessionManager,
    build_allowed_hosts_and_origins,
)
from image_encoder.application.archive import create_archive_shards, plan_archive_shards
from image_encoder.application.catalog import (
    catalog_status,
    list_assets,
    list_derivations,
    scan_root,
)
from image_encoder.application.contracts import CommandResult, ExitCode, error_result
from image_encoder.application.dedup import run_dedup_exact
from image_encoder.application.doctor import run_doctor
from image_encoder.application.encode import execute_encode
from image_encoder.application.handoff import create_handoff, get_handoff_status
from image_encoder.application.ingest import run_ingest
from image_encoder.application.quality_gate import (
    build_default_composite_inspector,
    list_profiles,
    list_review_queue,
)


@dataclass(frozen=True)
class ApiConfig:
    """Immutable per-instance configuration for the standalone loopback API."""

    catalog_path: Path
    allowed_roots: tuple[Path, ...]
    bound_host: str = "127.0.0.1"
    bound_port: int = 8000
    dev_allowed_origins: tuple[str, ...] = ()
    absolute_ttl_seconds: float = 86400.0
    idle_ttl_seconds: float = 14400.0
    max_invalid_bootstrap_attempts: int = 5
    use_tls: bool = False
    max_events_per_job: int = 500
    sse_poll_interval_seconds: float = 0.25
    shutdown_timeout_seconds: float = 10.0
    static_dir: Path | None = None


_STATIC_DRIVE_RE = re.compile(r"^[A-Za-z]:")


def resolve_static_dir(static_dir: Path | None) -> Path | None:
    """Validate an explicit production frontend dist directory (fail-closed if missing)."""
    if static_dir is None:
        return None
    resolved = static_dir.expanduser().resolve(strict=False)
    if not resolved.is_dir():
        raise ValueError(f"Frontend build directory does not exist: {resolved}")
    index_file = resolved / "index.html"
    if not index_file.is_file():
        raise ValueError(
            f"Frontend build directory is missing index.html (run 'cd frontend && npm run build'): {resolved}"
        )
    return resolved


def _exit_code_to_http_status(code: ExitCode) -> int:
    mapping = {
        ExitCode.OK: 200,
        ExitCode.PARTIAL_OR_CONFLICT: 409,
        ExitCode.INVALID_USAGE: 400,
        ExitCode.INTEGRITY_ERROR: 409,
        ExitCode.ENVIRONMENT_ERROR: 503,
        ExitCode.INTERRUPTED: 409,
    }
    return mapping.get(code, 500)


def _envelope_error(
    status_code: int,
    code: str,
    message: str,
    *,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "command": "api",
        "ok": False,
        "exit_code": int(ExitCode.INVALID_USAGE if status_code < 500 else ExitCode.ENVIRONMENT_ERROR),
        "dry_run": False,
        "summary": {},
        "data": dict(details or {}),
        "warnings": [],
        "errors": [{"code": code, "message": message}],
    }


def _is_sse_path(path: str) -> bool:
    return path.startswith("/api/v1/operations/") and path.endswith("/events")


def create_app(
    config: ApiConfig,
    *,
    clock: Callable[[], float] = time.monotonic,
    operation_runner_override: dict[str, JobRunner] | None = None,
    directory_picker: DirectoryPicker | None = None,
) -> Any:
    """Construct an isolated FastAPI loopback application with zero global mutable state."""
    require_web_dependencies()

    from fastapi import FastAPI, Query, Request
    from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
    from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
    from starlette.responses import Response

    allowed_hosts, allowed_origins = build_allowed_hosts_and_origins(
        config.bound_host,
        config.bound_port,
        dev_allowed_origins=config.dev_allowed_origins,
    )
    static_root = resolve_static_dir(config.static_dir)
    path_guard = PathGuard(
        config.allowed_roots,
        catalog_path=config.catalog_path,
        allow_empty_roots=True,
    )
    picker = directory_picker or DirectoryPicker()
    sessions = SessionManager(
        absolute_ttl_seconds=config.absolute_ttl_seconds,
        idle_ttl_seconds=config.idle_ttl_seconds,
        max_invalid_bootstrap_attempts=config.max_invalid_bootstrap_attempts,
        clock=clock,
    )
    jobs = JobRegistry(max_events_per_job=config.max_events_per_job)
    overrides = dict(operation_runner_override or {})

    app = FastAPI(
        title="image-encoder standalone loopback API",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    # Expose per-instance handles for server lifecycle and deterministic testing.
    app.state.config = config
    app.state.path_guard = path_guard
    app.state.picker = picker
    app.state.sessions = sessions
    app.state.jobs = jobs

    class LoopbackSecurityMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
            # 1. Reject duplicate/ambiguous security headers.
            raw_headers: list[tuple[bytes, bytes]] = request.scope.get("headers", [])
            header_counts: dict[str, int] = {}
            for raw_k, _raw_v in raw_headers:
                k = raw_k.decode("latin-1").lower()
                header_counts[k] = header_counts.get(k, 0) + 1
            for must_be_unique in ("host", "origin", "x-session-token", "cookie"):
                if header_counts.get(must_be_unique, 0) > 1:
                    return JSONResponse(
                        status_code=400,
                        content=_envelope_error(
                            400,
                            "ambiguous_header",
                            f"Duplicate {must_be_unique} header is not permitted.",
                        ),
                    )

            # 2. Ignore/reject untrusted forwarded/proxy headers.
            for k in header_counts:
                if k == "forwarded" or k.startswith("x-forwarded-"):
                    return JSONResponse(
                        status_code=400,
                        content=_envelope_error(
                            400,
                            "proxy_header_rejected",
                            "Forwarded or proxy-derived headers are not permitted on loopback API.",
                        ),
                    )

            # 3. Exact Host validation (DNS-rebinding protection).
            host_header = (request.headers.get("host") or "").strip().lower()
            if host_header not in allowed_hosts:
                return JSONResponse(
                    status_code=403,
                    content=_envelope_error(403, "invalid_host", "Unexpected Host header."),
                )

            # 4. Never accept credentials or nonces in query strings.
            for qkey in request.query_params:
                if qkey.lower() in FORBIDDEN_QUERY_PARAMS:
                    return JSONResponse(
                        status_code=400,
                        content=_envelope_error(
                            400,
                            "token_in_query_forbidden",
                            "Session tokens and nonces must never be passed in query strings.",
                        ),
                    )

            path = request.url.path
            method = request.method.upper()
            is_mutating = method in MUTATING_METHODS
            is_sse = _is_sse_path(path)

            # 5. Strict Origin validation on mutating requests and SSE.
            if is_mutating or is_sse:
                origin = (request.headers.get("origin") or "").strip()
                if not origin or origin not in allowed_origins:
                    return JSONResponse(
                        status_code=403,
                        content=_envelope_error(403, "invalid_origin", "Origin header rejected."),
                    )

            # 6. Bootstrap endpoints are allowed after Host (+ browser context) validation.
            if (path == BOOTSTRAP_PATH and method == "POST") or (
                path == BOOTSTRAP_INFO_PATH and method == "GET"
            ):
                return await call_next(request)

            # 7. Session cookie authentication for all other /api/v1/ routes.
            if path.startswith("/api/v1/"):
                raw_sid = request.cookies.get(SESSION_COOKIE_NAME)
                try:
                    # Passive SSE open does not touch idle TTL; regular requests do.
                    rec = sessions.validate_session(raw_sid, touch=not is_sse)
                    if is_mutating:
                        raw_csrf = request.headers.get(SESSION_TOKEN_HEADER)
                        sessions.validate_csrf(rec, raw_csrf)
                except SessionError as exc:
                    return JSONResponse(
                        status_code=exc.status_code,
                        content=_envelope_error(exc.status_code, exc.code, exc.message),
                    )
                request.state.session_raw_id = raw_sid

            return await call_next(request)

    app.add_middleware(LoopbackSecurityMiddleware)

    def _cmd_response(res: CommandResult) -> JSONResponse:
        status = _exit_code_to_http_status(res.exit_code)
        return JSONResponse(status_code=status, content=res.to_dict())

    def _safe_catalog() -> Path:
        return path_guard.validate_catalog_path()

    # --- Session bootstrap ---

    @app.get(BOOTSTRAP_INFO_PATH)
    async def bootstrap_info(request: Request) -> JSONResponse:
        sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
        origin = (request.headers.get("origin") or "").strip()
        if sec_fetch_site and sec_fetch_site != "same-origin":
            return JSONResponse(
                status_code=403,
                headers=NO_STORE_HEADERS,
                content=_envelope_error(
                    403, "cross_origin_rejected", "Bootstrap info requires same-origin fetch context."
                ),
            )
        if origin and origin not in allowed_origins:
            return JSONResponse(
                status_code=403,
                headers=NO_STORE_HEADERS,
                content=_envelope_error(403, "invalid_origin", "Origin header rejected."),
            )
        if sec_fetch_site != "same-origin" and origin not in allowed_origins:
            return JSONResponse(
                status_code=403,
                headers=NO_STORE_HEADERS,
                content=_envelope_error(
                    403,
                    "browser_context_required",
                    "Bootstrap info requires a same-origin browser fetch context.",
                ),
            )
        try:
            nonce = sessions.peek_bootstrap_nonce()
        except SessionError as exc:
            return JSONResponse(
                status_code=exc.status_code,
                headers=NO_STORE_HEADERS,
                content=_envelope_error(exc.status_code, exc.code, exc.message),
            )
        return JSONResponse(
            status_code=200,
            headers=NO_STORE_HEADERS,
            content={"nonce": nonce},
        )

    @app.post(BOOTSTRAP_PATH)
    async def bootstrap_session(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:
            return JSONResponse(
                status_code=400,
                headers=NO_STORE_HEADERS,
                content=_envelope_error(400, "invalid_json", "Invalid JSON request body."),
            )
        if not isinstance(body, dict):
            return JSONResponse(
                status_code=400,
                headers=NO_STORE_HEADERS,
                content=_envelope_error(400, "invalid_payload", "Request body must be a JSON object."),
            )
        provided_nonce = body.get("nonce")
        try:
            creds = sessions.exchange_bootstrap_nonce(
                provided_nonce if isinstance(provided_nonce, str) else None
            )
        except SessionError as exc:
            return JSONResponse(
                status_code=exc.status_code,
                headers=NO_STORE_HEADERS,
                content=_envelope_error(exc.status_code, exc.code, exc.message),
            )

        resp = JSONResponse(
            status_code=200,
            headers=NO_STORE_HEADERS,
            content={
                "session_token": creds.session_token,
                "expires_in_seconds": creds.expires_in_seconds,
                "assurance_scope": "structural_only",
            },
        )
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=creds.session_id,
            httponly=True,
            samesite="strict",
            secure=config.use_tls,
            path="/",
        )
        return resp

    # --- System ---

    @app.get("/api/v1/system/doctor")
    def system_doctor() -> JSONResponse:
        try:
            cat = _safe_catalog()
        except PathGuardError as exc:
            return JSONResponse(status_code=400, content=_envelope_error(400, exc.code, exc.message))
        res = run_doctor(catalog_path=cat if cat.is_file() else None)
        return _cmd_response(res)

    # --- Catalog (read-only) ---

    @app.get("/api/v1/catalog/status")
    def get_catalog_status() -> JSONResponse:
        try:
            cat = _safe_catalog()
        except PathGuardError as exc:
            return JSONResponse(status_code=400, content=_envelope_error(400, exc.code, exc.message))
        return _cmd_response(catalog_status(catalog_path=cat))

    @app.get("/api/v1/catalog/assets")
    def get_catalog_assets(
        query: str | None = Query(default=None),
        kind: str | None = Query(default=None),
        ingest_status: str | None = Query(default=None),
        dedup_status: str | None = Query(default=None),
        encode_status: str | None = Query(default=None),
        gate_status: str | None = Query(default=None),
        retention_status: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        cursor: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            cat = _safe_catalog()
        except PathGuardError as exc:
            return JSONResponse(status_code=400, content=_envelope_error(400, exc.code, exc.message))
        return _cmd_response(
            list_assets(
                catalog_path=cat,
                query=query,
                kind=kind,
                ingest_status=ingest_status,
                dedup_status=dedup_status,
                encode_status=encode_status,
                gate_status=gate_status,
                retention_status=retention_status,
                limit=limit,
                cursor=cursor,
            )
        )

    @app.get("/api/v1/catalog/derivations")
    def get_catalog_derivations(
        asset_id: str | None = Query(default=None),
        kind: str | None = Query(default=None),
        tool: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        cursor: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            cat = _safe_catalog()
        except PathGuardError as exc:
            return JSONResponse(status_code=400, content=_envelope_error(400, exc.code, exc.message))
        return _cmd_response(
            list_derivations(
                catalog_path=cat,
                asset_id=asset_id,
                kind=kind,
                tool=tool,
                limit=limit,
                cursor=cursor,
            )
        )

    # --- Inspection (read-only) ---

    @app.get("/api/v1/inspection/review-queue")
    def get_review_queue(
        profile_id: str | None = Query(default=None),
        reason: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        cursor: str | None = Query(default=None),
    ) -> JSONResponse:
        try:
            cat = _safe_catalog()
        except PathGuardError as exc:
            return JSONResponse(status_code=400, content=_envelope_error(400, exc.code, exc.message))
        return _cmd_response(
            list_review_queue(
                catalog_path=cat,
                profile_id=profile_id,
                reason=reason,
                limit=limit,
                cursor=cursor,
            )
        )

    @app.get("/api/v1/inspection/profiles")
    def get_profiles() -> JSONResponse:
        return _cmd_response(list_profiles())

    def _path_guard_error_response(exc: PathGuardError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_envelope_error(exc.status_code, exc.code, exc.message, details=exc.details),
        )

    # --- Authorized image roots (in-memory for standalone MVP, GUI-4) ---

    @app.get("/api/v1/roots")
    def get_roots() -> JSONResponse:
        return JSONResponse(status_code=200, content={"roots": path_guard.list_roots()})

    @app.post("/api/v1/roots")
    async def add_root(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:
            return JSONResponse(
                status_code=400,
                content=_envelope_error(400, "invalid_json", "Invalid JSON request body."),
            )
        if not isinstance(body, dict) or not isinstance(body.get("path"), str):
            return JSONResponse(
                status_code=400,
                content=_envelope_error(400, "invalid_payload", "Request body must include string 'path'."),
            )
        label = body.get("label") if isinstance(body.get("label"), str) else None
        try:
            entry, already = path_guard.add_root(body["path"], label=label, source="gui")
        except PathGuardError as exc:
            return _path_guard_error_response(exc)
        return JSONResponse(
            status_code=200 if already else 201,
            content={"root": entry, "already_registered": already},
        )

    @app.post("/api/v1/roots/pick")
    async def pick_and_add_root() -> JSONResponse:
        try:
            result = await asyncio.to_thread(picker.pick_directory)
        except PickerError as exc:
            return JSONResponse(
                status_code=exc.status_code,
                content=_envelope_error(exc.status_code, exc.code, exc.message),
            )
        if result.status == "cancelled" or not result.path:
            return JSONResponse(
                status_code=200,
                content={"status": "cancelled", "picker_mode": result.picker_mode},
            )
        try:
            entry, already = path_guard.add_root(result.path, source="gui")
        except PathGuardError as exc:
            return _path_guard_error_response(exc)
        return JSONResponse(
            status_code=200,
            content={
                "status": "selected",
                "picker_mode": result.picker_mode,
                "root": entry,
                "already_registered": already,
            },
        )

    @app.delete("/api/v1/roots/{root_id}")
    def delete_root(root_id: str) -> JSONResponse:
        try:
            outcome = path_guard.remove_root(root_id)
        except PathGuardError as exc:
            return _path_guard_error_response(exc)
        return JSONResponse(status_code=200, content=outcome)

    # --- Operations (async jobs + SSE + cooperative cancellation) ---

    def _build_operation_runner(kind: str, payload: dict[str, Any]) -> tuple[JobRunner, RootLease | None]:
        if kind in overrides:
            return overrides[kind], None

        cat = _safe_catalog()

        if kind == "dedup":
            dry_run = bool(payload.get("dry_run", False))

            def _dedup_runner(
                _op_id: str,
                _emit: Any,
                _tok: Any,
                _promo: Any,
            ) -> CommandResult:
                return run_dedup_exact(catalog_path=cat, dry_run=dry_run)

            return _dedup_runner, None

        if kind == "archive":
            dry_run = bool(payload.get("dry_run", False))
            if dry_run:

                def _archive_plan_runner(
                    _op_id: str,
                    _emit: Any,
                    _tok: Any,
                    _promo: Any,
                ) -> CommandResult:
                    return plan_archive_shards(catalog_path=cat)

                return _archive_plan_runner, None

            lease = path_guard.validate_and_acquire_leases(
                [PathSpec(str(payload.get("archive_dir", "")), must_be_dir=True)]
            )
            archive_dir = lease.resolved_paths[0]

            def _archive_create_runner(
                _op_id: str,
                _emit: Any,
                _tok: Any,
                _promo: Any,
            ) -> CommandResult:
                return create_archive_shards(catalog_path=cat, archive_dir=archive_dir)

            return _archive_create_runner, lease

        if kind == "scan":
            lease = path_guard.validate_and_acquire_leases(
                [PathSpec(str(payload.get("root_dir", "")), must_be_dir=True)]
            )
            root_path = lease.resolved_paths[0]
            dry_run = bool(payload.get("dry_run", False))
            vol_id = payload.get("volume_id")

            def _scan_runner(
                _op_id: str,
                _emit: Any,
                _tok: Any,
                _promo: Any,
            ) -> CommandResult:
                return scan_root(
                    catalog_path=cat,
                    root_dir=root_path,
                    volume_id=str(vol_id) if vol_id is not None else None,
                    dry_run=dry_run,
                )

            return _scan_runner, lease

        if kind == "ingest":
            lease = path_guard.validate_and_acquire_leases(
                [
                    PathSpec(str(payload.get("in_dir", "")), must_be_dir=True),
                    PathSpec(str(payload.get("work_dir", "")), must_be_dir=True),
                    PathSpec(str(payload.get("out_dir", "")), must_be_dir=True),
                ]
            )
            in_dir, work_dir, out_dir = lease.resolved_paths
            dry_run = bool(payload.get("dry_run", False))

            def _ingest_runner(
                _op_id: str,
                _emit: Any,
                _tok: Any,
                _promo: Any,
            ) -> CommandResult:
                return run_ingest(
                    catalog_path=cat,
                    in_dir=in_dir,
                    work_dir=work_dir,
                    out_dir=out_dir,
                    dry_run=dry_run,
                )

            return _ingest_runner, lease

        if kind == "encode":
            lease = path_guard.validate_and_acquire_leases(
                [
                    PathSpec(str(payload.get("plan_path", "")), must_be_file=True),
                    PathSpec(str(payload.get("source_root", "")), must_be_dir=True),
                    PathSpec(str(payload.get("work_root", "")), must_be_dir=True),
                    PathSpec(str(payload.get("dest_root", "")), must_be_dir=True),
                    PathSpec(str(payload.get("journal_dir", "")), must_be_dir=True),
                ]
            )
            plan_path, src_root, work_root, dst_root, jdir = lease.resolved_paths
            is_resume = bool(payload.get("is_resume", False))

            def _encode_runner(
                op_id: str,
                emit: Any,
                tok: Any,
                promo_guard: Any,
            ) -> CommandResult:
                return execute_encode(
                    plan_path=plan_path,
                    source_root=src_root,
                    work_root=work_root,
                    dest_root=dst_root,
                    catalog_path=cat,
                    journal_dir=jdir,
                    inspector=build_default_composite_inspector(),
                    is_resume=is_resume,
                    progress_callback=emit,
                    cancellation_token=tok,
                    promotion_guard=promo_guard,
                    operation_id=op_id,
                )

            return _encode_runner, lease

        raise ValueError(f"Unsupported operation kind: {kind!r}")

    @app.post("/api/v1/operations/{kind}")
    async def start_operation(kind: str, request: Request) -> JSONResponse:
        if kind not in ("scan", "ingest", "dedup", "encode", "archive"):
            return JSONResponse(
                status_code=400,
                content=_envelope_error(400, "unsupported_operation", f"Unknown operation kind: {kind}"),
            )
        if jobs.is_shutting_down:
            return JSONResponse(
                status_code=503,
                content=_envelope_error(503, "server_shutting_down", "Server is shutting down."),
            )
        try:
            body = await request.json()
        except Exception:
            body = {}
        if not isinstance(body, dict):
            return JSONResponse(
                status_code=400,
                content=_envelope_error(400, "invalid_payload", "Request body must be a JSON object."),
            )
        try:
            runner, lease = _build_operation_runner(kind, body)
        except PathGuardError as exc:
            return _path_guard_error_response(exc)
        except ValueError as exc:
            return JSONResponse(status_code=400, content=_envelope_error(400, "invalid_request", str(exc)))

        try:
            # Ownership of ``lease`` transfers atomically inside submit() before thread.start().
            job = jobs.submit(kind, runner, root_lease=lease)
        except JobRegistryShuttingDownError as exc:
            if lease is not None:
                lease.release()
            return JSONResponse(
                status_code=503,
                content=_envelope_error(503, "server_shutting_down", str(exc)),
            )
        except ValueError as exc:
            if lease is not None:
                lease.release()
            return JSONResponse(
                status_code=409,
                content=_envelope_error(409, "job_submission_rejected", str(exc)),
            )
        return JSONResponse(
            status_code=202,
            content={
                "operation_id": job.operation_id,
                "kind": job.kind,
                "state": job.state,
                "cancellable": job.cancellable,
                "progress_granularity": job.progress_granularity,
            },
        )

    @app.get("/api/v1/operations/{op_id}")
    def get_operation_status(op_id: str) -> JSONResponse:
        job = jobs.get(op_id)
        if job is None:
            return JSONResponse(
                status_code=404,
                content=_envelope_error(404, "operation_not_found", f"Unknown operation_id: {op_id}"),
            )
        return JSONResponse(status_code=200, content=job.to_status_dict())

    @app.post("/api/v1/operations/{op_id}/cancel")
    async def cancel_operation(op_id: str, request: Request) -> JSONResponse:
        reason: str | None = None
        try:
            body = await request.json()
            if isinstance(body, dict) and isinstance(body.get("reason"), str):
                reason = body["reason"]
        except Exception:
            reason = None
        try:
            outcome, state = jobs.cancel(op_id, reason=reason)
        except KeyError:
            return JSONResponse(
                status_code=404,
                content=_envelope_error(404, "operation_not_found", f"Unknown operation_id: {op_id}"),
            )
        if outcome == "unsupported":
            return JSONResponse(
                status_code=409,
                content={
                    **_envelope_error(
                        409,
                        "cancellation_not_supported",
                        f"Operation kind {state['kind']!r} does not support cooperative cancellation.",
                    ),
                    "data": state,
                },
            )
        if outcome == "promotion_active":
            return JSONResponse(
                status_code=409,
                content={
                    **_envelope_error(
                        409,
                        "cancellation_deferred_promotion_active",
                        "Durable promotion is active; cancellation cannot interrupt it.",
                    ),
                    "data": state,
                },
            )
        if outcome == "terminal":
            return JSONResponse(
                status_code=200,
                content={**state, "cancellation_accepted": False, "already_terminal": True},
            )
        return JSONResponse(
            status_code=200,
            content={**state, "cancellation_accepted": True},
        )

    @app.get("/api/v1/operations/{op_id}/events")
    async def stream_operation_events(op_id: str, request: Request) -> Response:
        if jobs.get(op_id) is None:
            return JSONResponse(
                status_code=404,
                content=_envelope_error(404, "operation_not_found", f"Unknown operation_id: {op_id}"),
            )
        raw_sid: str | None = getattr(request.state, "session_raw_id", None)
        last_seq = 0
        raw_last_id = request.headers.get("last-event-id")
        if raw_last_id is not None:
            try:
                last_seq = max(0, int(raw_last_id))
            except ValueError:
                return JSONResponse(
                    status_code=400,
                    content=_envelope_error(400, "invalid_last_event_id", "Invalid Last-Event-ID."),
                )

        async def _event_stream() -> AsyncIterator[str]:
            nonlocal last_seq
            sent_truncation_notice = False
            while True:
                # Revalidate session TTL (absolute + idle, passive check touch=False) during open SSE.
                try:
                    sessions.validate_session(raw_sid, touch=False)
                except SessionError as exc:
                    payload = json.dumps({"code": exc.code, "message": exc.message})
                    yield f"event: session_expired\ndata: {payload}\n\n"
                    break

                if jobs.is_shutting_down and not jobs.has_active_promotion():
                    yield 'event: shutdown\ndata: {"reason":"server_shutting_down"}\n\n'
                    break

                evs, truncated_before, is_done = jobs.read_events_after(op_id, last_seq)
                if not sent_truncation_notice and truncated_before > last_seq:
                    sent_truncation_notice = True
                    trunc = json.dumps({"truncated_before_seq": truncated_before})
                    yield f"event: truncated\ndata: {trunc}\n\n"

                for se in evs:
                    last_seq = se.seq
                    ev = se.event
                    data = json.dumps(
                        {
                            "command": ev.command,
                            "message": ev.message,
                            "operation_id": ev.operation_id,
                            "stage": ev.stage,
                            "state": ev.state,
                            "current": ev.current,
                            "total": ev.total,
                            "determinate": ev.determinate,
                            "warnings_count": ev.warnings_count,
                        }
                    )
                    yield f"id: {se.seq}\nevent: progress\ndata: {data}\n\n"

                if is_done:
                    break
                if await request.is_disconnected():
                    # Client disconnect MUST NOT cancel or corrupt the running job.
                    break
                await asyncio.sleep(config.sse_poll_interval_seconds)

        return StreamingResponse(
            _event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    # --- Handoff (explicit, zero credential forwarding) ---

    @app.post("/api/v1/handoff")
    async def api_create_handoff(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:
            return JSONResponse(
                status_code=400,
                content=_envelope_error(400, "invalid_json", "Invalid JSON request body."),
            )
        if not isinstance(body, dict):
            return JSONResponse(
                status_code=400,
                content=_envelope_error(400, "invalid_payload", "Request body must be a JSON object."),
            )
        lease: RootLease | None = None
        try:
            lease = path_guard.validate_and_acquire_leases(
                [
                    PathSpec(str(body.get("handoff_root", "")), must_be_dir=True),
                    PathSpec(str(body.get("source_path", "")), must_be_file=True),
                ]
            )
            handoff_root, source_path = lease.resolved_paths
            ops_raw: Sequence[str] = body.get("requested_ops") or []
            if not isinstance(ops_raw, list) or not all(isinstance(a, str) for a in ops_raw):
                return JSONResponse(
                    status_code=400,
                    content=_envelope_error(
                        400, "invalid_requested_ops", "requested_ops must be a list of strings."
                    ),
                )
            res = create_handoff(
                handoff_root=handoff_root,
                request_id=str(body["request_id"]) if body.get("request_id") is not None else None,
                image_encoder_asset_id=str(body.get("image_encoder_asset_id", "")),
                source_path=source_path,
                source_blob_sha256=str(body.get("source_blob_sha256", "")),
                requested_ops=list(ops_raw),
                dry_run=bool(body.get("dry_run", False)),
            )
            return _cmd_response(res)
        except PathGuardError as exc:
            return _path_guard_error_response(exc)
        except Exception as exc:
            return _cmd_response(
                error_result(
                    "handoff.create",
                    exit_code=ExitCode.INVALID_USAGE,
                    code="handoff_error",
                    message=str(exc),
                )
            )
        finally:
            if lease is not None:
                lease.release()

    @app.get("/api/v1/handoff/{request_id}")
    def api_get_handoff(request_id: str, handoff_root: str = Query(...)) -> JSONResponse:
        lease: RootLease | None = None
        try:
            lease = path_guard.validate_and_acquire_leases([PathSpec(handoff_root, must_be_dir=True)])
            hroot = lease.resolved_paths[0]
            return _cmd_response(get_handoff_status(handoff_root=hroot, request_id=request_id))
        except PathGuardError as exc:
            return _path_guard_error_response(exc)
        finally:
            if lease is not None:
                lease.release()

    # --- Same-origin production frontend serving (GUI-7) ---

    if static_root is not None:
        index_html = static_root / "index.html"
        allowed_spa_routes: frozenset[str] = frozenset(
            {"", "index.html", "acervo", "operacoes", "inspecao", "sistema"}
        )

        @app.get("/{full_path:path}")
        def serve_frontend(full_path: str) -> Response:
            # Never mask missing or malformed /api routes with SPA index.html.
            if full_path == "api" or full_path.startswith("api/"):
                return JSONResponse(
                    status_code=404,
                    content=_envelope_error(404, "not_found", f"Unknown API route: /{full_path}"),
                )

            decoded = urllib.parse.unquote(full_path)
            if (
                "\x00" in decoded
                or "\\" in decoded
                or decoded.startswith("/")
                or _STATIC_DRIVE_RE.match(decoded)
            ):
                return JSONResponse(
                    status_code=400,
                    content=_envelope_error(400, "invalid_path", "Invalid static asset path."),
                )

            parts = [p for p in decoded.split("/") if p]
            if any(p == ".." for p in parts):
                return JSONResponse(
                    status_code=403,
                    content=_envelope_error(403, "path_traversal_rejected", "Path traversal is forbidden."),
                )

            rel = "/".join(parts)
            # Explicit allowlist for SPA client routes only (GUI7-BLOCKER-02).
            if rel in allowed_spa_routes:
                return FileResponse(
                    index_html,
                    headers={
                        "Cache-Control": "no-cache",
                        "X-Content-Type-Options": "nosniff",
                    },
                )

            candidate = (static_root / rel).resolve(strict=False)
            if not candidate.is_relative_to(static_root):
                return JSONResponse(
                    status_code=403,
                    content=_envelope_error(403, "path_traversal_rejected", "Asset escapes static root."),
                )

            # Requests under /assets must NEVER receive index.html fallback.
            if rel == "assets" or rel.startswith("assets/"):
                if candidate.is_file():
                    return FileResponse(
                        candidate,
                        headers={
                            "Cache-Control": "public, max-age=31536000, immutable",
                            "X-Content-Type-Options": "nosniff",
                        },
                    )
                return JSONResponse(
                    status_code=404,
                    content=_envelope_error(404, "asset_not_found", f"Static asset not found: /{rel}"),
                )

            if candidate.is_file():
                return FileResponse(
                    candidate,
                    headers={
                        "Cache-Control": "no-cache",
                        "X-Content-Type-Options": "nosniff",
                    },
                )

            code = "asset_not_found" if "." in parts[-1] else "not_found"
            return JSONResponse(
                status_code=404,
                content=_envelope_error(404, code, f"Route or asset not found: /{rel}"),
            )

    return app
