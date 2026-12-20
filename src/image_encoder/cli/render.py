"""Output rendering for the ADR-007 CLI (JSON envelope, human text, stderr progress)."""

from __future__ import annotations

import json
import sys
from typing import Literal, TextIO

from image_encoder.application.contracts import CommandResult, ProgressEvent

OutputFormat = Literal["text", "json"]


def emit_progress(event: ProgressEvent, *, stream: TextIO | None = None, enabled: bool = True) -> None:
    """Write human progress strictly to stderr so stdout remains clean for JSON."""
    if not enabled:
        return
    out = stream if stream is not None else sys.stderr
    prefix = f"[{event.command}]"
    if event.current is not None and event.total is not None:
        out.write(f"{prefix} {event.current}/{event.total} {event.message}\n")
    else:
        out.write(f"{prefix} {event.message}\n")
    out.flush()


def render_result(
    result: CommandResult,
    *,
    output_format: OutputFormat = "text",
    stream: TextIO | None = None,
) -> None:
    """Render a ``CommandResult`` to stdout as canonical JSON or concise human text."""
    out = stream if stream is not None else sys.stdout
    if output_format == "json":
        out.write(json.dumps(result.to_dict(), indent=2, ensure_ascii=False) + "\n")
        out.flush()
        return

    status = "OK" if result.ok else f"FAIL (exit {int(result.exit_code)})"
    dry_tag = " [DRY-RUN]" if result.dry_run else ""
    out.write(f"{result.command}{dry_tag}: {status}\n")
    for key, value in result.summary.items():
        out.write(f"  {key}: {value}\n")
    for warning in result.warnings:
        out.write(f"  warning: {warning}\n")
    for err in result.errors:
        out.write(f"  error [{err.code}]: {err.message}\n")
    out.flush()
