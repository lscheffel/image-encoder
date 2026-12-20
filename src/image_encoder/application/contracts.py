"""Stable DTOs, exit codes, and JSON envelope contract for Application Services (ADR-007)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any

ENVELOPE_SCHEMA_VERSION = "1.0"


class ExitCode(IntEnum):
    """Deterministic exit codes shared across CLI and future API adapters (ADR-007)."""

    OK = 0
    PARTIAL_OR_CONFLICT = 1
    INVALID_USAGE = 2
    INTEGRITY_ERROR = 3
    ENVIRONMENT_ERROR = 4
    INTERRUPTED = 130


@dataclass(frozen=True)
class CommandError:
    """Structured operational error attached to ``CommandResult.errors``."""

    code: str
    message: str


@dataclass(frozen=True)
class ProgressEvent:
    """Non-data progress event emitted exclusively to stderr by CLI renderers."""

    command: str
    message: str
    current: int | None = None
    total: int | None = None


ProgressCallback = Callable[[ProgressEvent], None]


@dataclass(frozen=True)
class CommandResult:
    """Canonical serializable response envelope returned by every Application Service."""

    command: str
    ok: bool
    exit_code: ExitCode
    dry_run: bool = False
    summary: dict[str, Any] = field(default_factory=dict)
    data: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    errors: list[CommandError] = field(default_factory=list)
    schema_version: str = ENVELOPE_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        """Serialize into the canonical ADR-007 JSON envelope."""
        return {
            "schema_version": self.schema_version,
            "command": self.command,
            "ok": self.ok,
            "exit_code": int(self.exit_code),
            "dry_run": self.dry_run,
            "summary": self.summary,
            "data": self.data,
            "warnings": self.warnings,
            "errors": [{"code": e.code, "message": e.message} for e in self.errors],
        }


def error_result(
    command: str,
    *,
    exit_code: ExitCode,
    code: str,
    message: str,
    dry_run: bool = False,
) -> CommandResult:
    """Construct a structured failure ``CommandResult``."""
    return CommandResult(
        command=command,
        ok=False,
        exit_code=exit_code,
        dry_run=dry_run,
        errors=[CommandError(code=code, message=message)],
    )
