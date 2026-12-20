"""Capability contract and bounded subprocess runner for concrete media inspectors."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from typing import Literal

AvailabilityStatus = Literal["available", "unavailable", "error"]
DEFAULT_TIMEOUT_S = 30.0
DEFAULT_MAX_OUTPUT_BYTES = 8 * 1024 * 1024  # 8 MiB safety cap


class ProviderExecutionError(RuntimeError):
    """Raised when an external inspection tool fails, times out, or emits invalid output."""


@dataclass(frozen=True)
class ProviderCapabilities:
    """Honest, runtime-verified capability declaration for an inspection provider."""

    provider_id: str
    provider_version: str
    tool_version: str | None
    supported_formats: frozenset[str]
    supported_properties: frozenset[str]
    unsupported_properties: frozenset[str]
    decode_capability: str
    color_capability: str
    bit_depth_capability: str
    availability: AvailabilityStatus


@dataclass(frozen=True)
class SubprocessOutput:
    returncode: int
    stdout: bytes
    stderr: bytes


def run_bounded_subprocess(
    args: list[str],
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
) -> SubprocessOutput:
    """Execute ``args`` without ``shell=True``, enforcing timeout and output size bounds."""
    if not args:
        raise ProviderExecutionError("Empty command arguments.")
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            shell=False,
            timeout=timeout_s,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ProviderExecutionError(
            f"Command timed out after {timeout_s}s: {args[0]}"
        ) from exc
    except OSError as exc:
        raise ProviderExecutionError(f"Failed to execute {args[0]}: {exc}") from exc

    if len(proc.stdout) > max_output_bytes:
        raise ProviderExecutionError(
            f"stdout exceeded {max_output_bytes} bytes for {args[0]}"
        )
    if len(proc.stderr) > max_output_bytes:
        raise ProviderExecutionError(
            f"stderr exceeded {max_output_bytes} bytes for {args[0]}"
        )
    return SubprocessOutput(returncode=proc.returncode, stdout=proc.stdout, stderr=proc.stderr)
