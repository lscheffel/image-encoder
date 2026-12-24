"""Zero-dependency POSIX development orchestrator for backend + Vite frontend (GUI-3.1).

Starts both processes in dedicated process groups, monitors them continuously,
stops the peer immediately if either exits unexpectedly, and handles SIGINT/SIGTERM
without leaving orphaned child processes.
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path


def _terminate_process_group(proc: subprocess.Popen[bytes], *, grace_seconds: float = 5.0) -> None:
    if proc.poll() is not None:
        return
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return

    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return
        time.sleep(0.05)

    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except ProcessLookupError:
        return
    proc.wait(timeout=2.0)


def run_dev_stack(
    *,
    backend_cmd: Sequence[str],
    frontend_cmd: Sequence[str],
    frontend_cwd: Path | None = None,
    env: dict[str, str] | None = None,
    poll_interval: float = 0.1,
) -> int:
    """Supervise backend and frontend processes until signal or unexpected exit."""
    child_env = os.environ.copy()
    if env:
        child_env.update(env)

    stop_requested = False

    def _on_signal(_signum: int, _frame: object) -> None:
        nonlocal stop_requested
        stop_requested = True

    prev_int = signal.signal(signal.SIGINT, _on_signal)
    prev_term = signal.signal(signal.SIGTERM, _on_signal)

    backend: subprocess.Popen[bytes] | None = None
    frontend: subprocess.Popen[bytes] | None = None
    exit_code = 0

    try:
        backend = subprocess.Popen(list(backend_cmd), env=child_env, start_new_session=True)
        frontend = subprocess.Popen(
            list(frontend_cmd),
            cwd=str(frontend_cwd) if frontend_cwd is not None else None,
            env=child_env,
            start_new_session=True,
        )

        while not stop_requested:
            b_rc = backend.poll()
            f_rc = frontend.poll()
            if b_rc is not None:
                sys.stderr.write(f"[dev] backend exited unexpectedly (code={b_rc}); stopping frontend.\n")
                sys.stderr.flush()
                exit_code = b_rc if b_rc != 0 else 1
                break
            if f_rc is not None:
                sys.stderr.write(f"[dev] frontend exited unexpectedly (code={f_rc}); stopping backend.\n")
                sys.stderr.flush()
                exit_code = f_rc if f_rc != 0 else 1
                break
            time.sleep(poll_interval)
    finally:
        if frontend is not None:
            _terminate_process_group(frontend)
        if backend is not None:
            _terminate_process_group(backend)
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)

    return exit_code


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Run image-encoder backend and Vite frontend together.")
    p.add_argument("--python", required=True, help="Path to venv Python executable.")
    p.add_argument("--npm", required=True, help="Path to npm executable.")
    p.add_argument("--catalog", required=True, help="Path to local catalog SQLite file.")
    p.add_argument("--root", action="append", required=True, help="Allowed root directory (repeatable).")
    p.add_argument("--backend-port", type=int, default=8765)
    p.add_argument("--frontend-port", type=int, default=5173)
    p.add_argument("--frontend-dir", type=Path, default=Path("frontend"))
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.backend_port < 1 or args.backend_port > 65535:
        sys.stderr.write(f"[dev] Invalid BACKEND_PORT: {args.backend_port}\n")
        return 2
    if args.frontend_port < 1 or args.frontend_port > 65535:
        sys.stderr.write(f"[dev] Invalid FRONTEND_PORT: {args.frontend_port}\n")
        return 2

    backend_cmd = [
        args.python,
        "-m",
        "image_encoder.cli.main",
        "serve",
        "--catalog",
        args.catalog,
        *[item for r in args.root for item in ("--root", r)],
        "--host",
        "127.0.0.1",
        "--port",
        str(args.backend_port),
        "--dev-origin",
        f"http://127.0.0.1:{args.frontend_port}",
        "--dev-origin",
        f"http://localhost:{args.frontend_port}",
    ]
    frontend_cmd = [args.npm, "run", "dev"]
    env = {
        "BACKEND_PORT": str(args.backend_port),
        "FRONTEND_PORT": str(args.frontend_port),
    }
    sys.stdout.write(
        f"[dev] Starting backend on http://127.0.0.1:{args.backend_port} "
        f"and frontend on http://127.0.0.1:{args.frontend_port} (proxy /api -> backend)\n"
    )
    sys.stdout.flush()
    return run_dev_stack(
        backend_cmd=backend_cmd,
        frontend_cmd=frontend_cmd,
        frontend_cwd=args.frontend_dir,
        env=env,
    )


if __name__ == "__main__":
    raise SystemExit(main())
