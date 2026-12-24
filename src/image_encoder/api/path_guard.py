"""Strict filesystem path confinement guard for the standalone loopback API (ADR-011 / W3)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

WINDOWS_RESERVED_NAMES: frozenset[str] = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)
_WINDOWS_DRIVE_RE = re.compile(r"^[A-Za-z]:")


class PathGuardError(ValueError):
    """Structured, non-sensitive validation error raised by ``PathGuard``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _check_component(part: str) -> None:
    if not part or part == ".":
        return
    if part == "..":
        raise PathGuardError("path_traversal", "Path traversal segments are not allowed.")
    if part.endswith((" ", ".")):
        raise PathGuardError("invalid_path_component", "Trailing dots or spaces are not allowed.")
    stem = part.split(".", 1)[0].upper()
    if stem in WINDOWS_RESERVED_NAMES:
        raise PathGuardError("reserved_name", "Reserved device names are not allowed.")


def _reject_foreign_syntax(raw: str) -> None:
    if not raw or not raw.strip():
        raise PathGuardError("empty_path", "Path must be non-empty.")
    if "\x00" in raw:
        raise PathGuardError("invalid_path", "Path contains invalid control characters.")
    if raw.startswith(("\\\\", "//")):
        raise PathGuardError("unc_path_rejected", "UNC or network paths are not allowed.")
    if _WINDOWS_DRIVE_RE.match(raw):
        raise PathGuardError("drive_path_rejected", "Windows drive-qualified paths are not allowed.")
    for piece in re.split(r"[\\/]+", raw):
        _check_component(piece)


class PathGuard:
    """Confines user-supplied paths to explicitly configured allowed roots (pure stdlib)."""

    def __init__(
        self,
        allowed_roots: Sequence[Path],
        *,
        catalog_path: Path | None = None,
    ) -> None:
        if not allowed_roots:
            raise PathGuardError(
                "no_allowed_roots",
                "At least one allowed root directory must be explicitly configured.",
            )
        resolved_roots: list[Path] = []
        for root in allowed_roots:
            rr = root.expanduser().resolve(strict=False)
            if rr.exists() and not rr.is_dir():
                raise PathGuardError("root_not_directory", "Configured root path is not a directory.")
            if rr not in resolved_roots:
                resolved_roots.append(rr)
        self._roots: tuple[Path, ...] = tuple(resolved_roots)
        self._catalog_path: Path | None = (
            catalog_path.expanduser().resolve(strict=False) if catalog_path is not None else None
        )

    @property
    def allowed_roots(self) -> tuple[Path, ...]:
        return self._roots

    @property
    def catalog_path(self) -> Path | None:
        return self._catalog_path

    def validate_path(
        self,
        raw_path: str | Path,
        *,
        must_exist: bool = False,
        must_be_dir: bool = False,
        must_be_file: bool = False,
        allow_root_itself: bool = True,
    ) -> Path:
        """Validate and resolve a user-supplied path against configured allowed roots."""
        raw = str(raw_path)
        _reject_foreign_syntax(raw)

        # Normalize backslashes so Windows-style relative traversal is blocked on POSIX too.
        normalized = raw.replace("\\", "/")
        candidate = Path(normalized)
        if candidate.is_absolute():
            resolved = candidate.resolve(strict=False)
        else:
            # Resolve relative paths strictly against the first allowed root.
            resolved = (self._roots[0] / candidate).resolve(strict=False)

        matched_root: Path | None = None
        for root in self._roots:
            if resolved == root:
                if not allow_root_itself:
                    raise PathGuardError("root_not_allowed", "Target path must be inside an allowed root.")
                matched_root = root
                break
            if resolved.is_relative_to(root):
                matched_root = root
                break

        if matched_root is None:
            raise PathGuardError("outside_allowed_roots", "Path is outside configured allowed roots.")

        if must_exist and not resolved.exists():
            raise PathGuardError("path_not_found", "Requested path does not exist.")
        if must_be_dir and not resolved.is_dir():
            raise PathGuardError("not_a_directory", "Requested path is not a directory.")
        if must_be_file and not resolved.is_file():
            raise PathGuardError("not_a_file", "Requested path is not a file.")
        return resolved

    def validate_catalog_path(self, raw_path: str | Path | None = None) -> Path:
        """Allow the configured catalog path or a validated path inside allowed roots."""
        if raw_path is None:
            if self._catalog_path is None:
                raise PathGuardError("catalog_not_configured", "No catalog path configured.")
            return self._catalog_path
        raw = str(raw_path)
        _reject_foreign_syntax(raw)
        resolved = Path(raw.replace("\\", "/")).resolve(strict=False)
        if self._catalog_path is not None and resolved == self._catalog_path:
            return resolved
        return self.validate_path(raw_path)
