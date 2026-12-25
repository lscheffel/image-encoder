"""Optional standalone loopback HTTP API package (ADR-011 / DEC-012).

Importing this package MUST NOT import FastAPI or Uvicorn or start any server.
Core CLI and library usage continue to run with ``dependencies = []``.
"""

from __future__ import annotations

WEB_INSTALL_HINT = 'Install optional web dependencies with: uv pip install -e ".[web]"'


class WebDependencyError(RuntimeError):
    """Raised when optional ``[web]`` dependencies (FastAPI/Uvicorn) are not installed."""


def require_web_dependencies() -> None:
    """Verify optional ``fastapi`` and ``uvicorn`` packages are importable."""
    missing: list[str] = []
    for module_name in ("fastapi", "uvicorn"):
        try:
            __import__(module_name)
        except ImportError:
            missing.append(module_name)
    if missing:
        raise WebDependencyError(
            f"Missing optional web dependencies: {', '.join(missing)}. {WEB_INSTALL_HINT}"
        )


__all__ = ["WEB_INSTALL_HINT", "WebDependencyError", "require_web_dependencies"]
