"""Loopback Uvicorn server lifecycle and graceful shutdown manager (ADR-011 / W6, W7)."""

from __future__ import annotations

import signal
import socket
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from image_encoder.api import require_web_dependencies
from image_encoder.api.app import ApiConfig, create_app, resolve_static_dir
from image_encoder.api.security import validate_bind_host


def serve_loopback(
    *,
    catalog_path: Path,
    allowed_roots: Sequence[Path] = (),
    host: str = "127.0.0.1",
    port: int = 0,
    dev_allowed_origins: Sequence[str] = (),
    absolute_ttl_seconds: float = 86400.0,
    idle_ttl_seconds: float = 14400.0,
    shutdown_timeout_seconds: float = 10.0,
    static_dir: Path | None = None,
) -> int:
    """Bind strictly to loopback, run Uvicorn, and perform promotion-safe graceful shutdown."""
    require_web_dependencies()
    bound_host = validate_bind_host(host)
    if port < 0 or port > 65535:
        raise ValueError(f"Invalid port: {port}")
    resolved_static = resolve_static_dir(static_dir)

    import uvicorn

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((bound_host, port))
        sock.listen(128)
        bound_port = int(sock.getsockname()[1])

        config = ApiConfig(
            catalog_path=catalog_path,
            allowed_roots=tuple(allowed_roots),
            bound_host=bound_host,
            bound_port=bound_port,
            dev_allowed_origins=tuple(dev_allowed_origins),
            absolute_ttl_seconds=absolute_ttl_seconds,
            idle_ttl_seconds=idle_ttl_seconds,
            shutdown_timeout_seconds=shutdown_timeout_seconds,
            static_dir=resolved_static,
        )
        app = create_app(config)
        uv_config = uvicorn.Config(
            app=app,
            host=bound_host,
            port=bound_port,
            log_level="warning",
            proxy_headers=False,
            forwarded_allow_ips="",
            server_header=False,
        )
        server = uvicorn.Server(uv_config)

        def _handle_signal(_signum: int, _frame: Any) -> None:
            app.state.jobs.begin_shutdown()
            server.should_exit = True

        prev_sigint = signal.getsignal(signal.SIGINT)
        prev_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGINT, _handle_signal)
        signal.signal(signal.SIGTERM, _handle_signal)
        try:
            # Print ONLY the listening URL — never expose nonce or session tokens in logs/stdout.
            sys.stdout.write(f"Listening on http://{bound_host}:{bound_port}/\n")
            sys.stdout.flush()
            server.run(sockets=[sock])
        finally:
            app.state.picker.shutdown()
            app.state.jobs.wait_for_shutdown(timeout_seconds=shutdown_timeout_seconds)
            signal.signal(signal.SIGINT, prev_sigint)
            signal.signal(signal.SIGTERM, prev_sigterm)
    finally:
        sock.close()
    return 0
