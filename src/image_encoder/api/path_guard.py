"""Strict filesystem path confinement guard for the standalone loopback API (ADR-011 / GUI-4)."""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from image_encoder.core.identity import generate_uuidv7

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

RootSource = Literal["cli", "gui"]
PlatformMode = Literal["posix", "wsl2", "windows"]


class PathGuardError(ValueError):
    """Structured, non-sensitive validation error raised by ``PathGuard``."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details: dict[str, Any] = dict(details or {})


@dataclass(frozen=True)
class PathSpec:
    """Path validation descriptor passed to ``PathGuard.validate_and_acquire_leases``."""

    raw_path: str | Path
    must_exist: bool = False
    must_be_dir: bool = False
    must_be_file: bool = False
    allow_root_itself: bool = True


@dataclass(frozen=True)
class RootEntry:
    """Registered authorized root entry held in memory for the standalone MVP."""

    root_id: str
    path: Path
    label: str
    source: RootSource
    resolved_from_symlink: bool = False
    redundant_under: str | None = None


@dataclass(frozen=True)
class RootLease:
    """Opaque, idempotent lease handle returned by ``PathGuard.validate_and_acquire_leases``."""

    root_ids: tuple[str, ...]
    resolved_paths: tuple[Path, ...]
    release: Callable[[], None] = field(repr=False)


def detect_platform_mode() -> PlatformMode:
    """Detect whether path semantics should follow Windows native, WSL2, or POSIX."""
    if os.name == "nt":
        return "windows"
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return "wsl2"
    return "posix"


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


def _check_unc(raw: str) -> None:
    if raw.startswith(("\\\\", "//")) or raw.lower().startswith("\\\\?\\unc\\"):
        raise PathGuardError("unc_path_rejected", "UNC or network paths are not allowed.")


def normalize_platform_path(
    raw_path: str | Path,
    *,
    platform_mode: PlatformMode | None = None,
) -> Path:
    """Validate syntax and normalize a path according to the active platform mode.

    - ``posix`` / ``wsl2``: rejects raw Windows drive-qualified paths (``C:\\...``) and UNC.
    - ``windows``: accepts drive-qualified local paths, rejects UNC, reserved names,
      traversal, NUL, and trailing dots/spaces.
    """
    raw = str(raw_path)
    if not raw or not raw.strip():
        raise PathGuardError("empty_path", "Path must be non-empty.")
    if "\x00" in raw:
        raise PathGuardError("invalid_path", "Path contains invalid control characters.")
    _check_unc(raw)

    mode = platform_mode or detect_platform_mode()
    if mode in ("posix", "wsl2"):
        if _WINDOWS_DRIVE_RE.match(raw):
            raise PathGuardError(
                "drive_path_rejected",
                "Windows drive-qualified paths are not allowed in POSIX/WSL2 mode.",
            )
        for piece in re.split(r"[\\/]+", raw):
            _check_component(piece)
        return Path(raw.replace("\\", "/"))

    # Windows native semantics
    rest = raw
    if _WINDOWS_DRIVE_RE.match(raw):
        rest = raw[2:]
    for piece in re.split(r"[\\/]+", rest):
        _check_component(piece)
    return Path(raw)


def _identity_key(path: Path, *, platform_mode: PlatformMode | None = None) -> str:
    mode = platform_mode or detect_platform_mode()
    raw = str(path)
    if mode == "windows":
        return os.path.normcase(raw)
    return raw


def _is_same_or_under(
    candidate: Path,
    root: Path,
    *,
    platform_mode: PlatformMode | None = None,
) -> bool:
    mode = platform_mode or detect_platform_mode()
    if mode == "windows":
        c_key = _identity_key(candidate, platform_mode=mode).rstrip("\\/")
        r_key = _identity_key(root, platform_mode=mode).rstrip("\\/")
        return c_key == r_key or c_key.startswith(r_key + os.sep)
    return candidate == root or candidate.is_relative_to(root)


def _is_strictly_under(
    candidate: Path,
    root: Path,
    *,
    platform_mode: PlatformMode | None = None,
) -> bool:
    if _identity_key(candidate, platform_mode=platform_mode) == _identity_key(
        root, platform_mode=platform_mode
    ):
        return False
    return _is_same_or_under(candidate, root, platform_mode=platform_mode)


def _is_dir_accessible(path: Path) -> bool:
    try:
        with os.scandir(path):
            pass
    except OSError:
        return False
    return os.access(path, os.R_OK | os.X_OK)


class PathGuard:
    """Confines user-supplied paths to explicitly registered allowed roots (pure stdlib)."""

    def __init__(
        self,
        allowed_roots: Sequence[Path] = (),
        *,
        catalog_path: Path | None = None,
        allow_empty_roots: bool = False,
        platform_mode: PlatformMode | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._platform_mode: PlatformMode | None = platform_mode
        self._roots_by_id: dict[str, RootEntry] = {}
        self._active_leases: dict[str, int] = {}
        self._catalog_path: Path | None = (
            catalog_path.expanduser().resolve(strict=False) if catalog_path is not None else None
        )

        if not allowed_roots and not allow_empty_roots:
            raise PathGuardError(
                "no_allowed_roots",
                "At least one allowed root directory must be explicitly configured.",
            )

        for root in allowed_roots:
            rr = root.expanduser().resolve(strict=False)
            if rr.exists() and not rr.is_dir():
                raise PathGuardError("root_not_directory", "Configured root path is not a directory.")
            self._register_resolved_root(
                rr,
                label=rr.name or str(rr),
                source="cli",
                resolved_from_symlink=root.expanduser().is_symlink(),
            )

    def _effective_mode(self) -> PlatformMode:
        return self._platform_mode or detect_platform_mode()

    def _find_by_identity_locked(self, canonical: Path) -> RootEntry | None:
        target_key = _identity_key(canonical, platform_mode=self._effective_mode())
        for entry in self._roots_by_id.values():
            if _identity_key(entry.path, platform_mode=self._effective_mode()) == target_key:
                return entry
        return None

    def _find_parent_root_id_locked(self, canonical: Path) -> str | None:
        mode = self._effective_mode()
        for entry in self._roots_by_id.values():
            if _is_strictly_under(canonical, entry.path, platform_mode=mode):
                return entry.root_id
        return None

    def _register_resolved_root(
        self,
        canonical: Path,
        *,
        label: str,
        source: RootSource,
        resolved_from_symlink: bool,
    ) -> tuple[RootEntry, bool]:
        with self._lock:
            existing = self._find_by_identity_locked(canonical)
            if existing is not None:
                return existing, True
            parent_id = self._find_parent_root_id_locked(canonical)
            entry = RootEntry(
                root_id=generate_uuidv7(),
                path=canonical,
                label=label,
                source=source,
                resolved_from_symlink=resolved_from_symlink,
                redundant_under=parent_id,
            )
            self._roots_by_id[entry.root_id] = entry
            self._active_leases[entry.root_id] = 0
            return entry, False

    def _entry_to_dict_locked(self, entry: RootEntry) -> dict[str, Any]:
        return {
            "root_id": entry.root_id,
            "path": str(entry.path),
            "label": entry.label,
            "source": entry.source,
            "accessible": entry.path.is_dir() and _is_dir_accessible(entry.path),
            "removable": entry.source == "gui",
            "active_leases": self._active_leases.get(entry.root_id, 0),
            "resolved_from_symlink": entry.resolved_from_symlink,
            "redundant_under": entry.redundant_under,
        }

    @property
    def allowed_roots(self) -> tuple[Path, ...]:
        with self._lock:
            return tuple(entry.path for entry in self._roots_by_id.values())

    @property
    def catalog_path(self) -> Path | None:
        return self._catalog_path

    def has_roots(self) -> bool:
        with self._lock:
            return bool(self._roots_by_id)

    def validate_root_candidate(self, raw_path: str | Path) -> tuple[Path, bool]:
        """Validate a candidate directory independent of currently registered roots.

        Returns ``(canonical_path, resolved_from_symlink)``.
        """
        candidate = normalize_platform_path(raw_path, platform_mode=self._effective_mode())
        if not candidate.is_absolute():
            raise PathGuardError(
                "relative_root_rejected",
                "Authorized root path must be absolute.",
                status_code=400,
            )
        expanded = candidate.expanduser()
        is_symlink = expanded.is_symlink()
        try:
            resolved = expanded.resolve(strict=True)
        except FileNotFoundError as exc:
            raise PathGuardError(
                "path_not_found",
                "Requested root directory does not exist.",
                status_code=400,
            ) from exc
        except PermissionError as exc:
            raise PathGuardError(
                "permission_denied",
                "Permission denied accessing the requested root directory.",
                status_code=403,
            ) from exc
        except OSError as exc:
            raise PathGuardError(
                "invalid_root",
                f"Cannot resolve requested root directory: {exc}",
                status_code=400,
            ) from exc

        if not resolved.is_dir():
            raise PathGuardError(
                "not_a_directory",
                "Requested root path is not a directory.",
                status_code=400,
            )
        if not _is_dir_accessible(resolved):
            raise PathGuardError(
                "permission_denied",
                "Requested root directory is not readable or searchable.",
                status_code=403,
            )
        return resolved, is_symlink

    def add_root(
        self,
        raw_path: str | Path,
        *,
        label: str | None = None,
        source: RootSource = "gui",
    ) -> tuple[dict[str, Any], bool]:
        """Validate and register an authorized root in memory.

        Returns ``(root_dict, already_registered)``.
        """
        canonical, resolved_from_symlink = self.validate_root_candidate(raw_path)
        clean_label = (label or "").strip() or canonical.name or str(canonical)
        entry, already_registered = self._register_resolved_root(
            canonical,
            label=clean_label,
            source=source,
            resolved_from_symlink=resolved_from_symlink,
        )
        with self._lock:
            return self._entry_to_dict_locked(entry), already_registered

    def remove_root(self, root_id: str) -> dict[str, Any]:
        """Remove a GUI-registered root atomically if it has no active leases.

        Never deletes any file or directory on disk.
        """
        with self._lock:
            entry = self._roots_by_id.get(root_id)
            if entry is None:
                raise PathGuardError(
                    "root_not_found",
                    f"Unknown root_id: {root_id}",
                    status_code=404,
                )
            if entry.source == "cli":
                raise PathGuardError(
                    "root_not_removable",
                    "CLI-configured roots cannot be removed from the GUI.",
                    status_code=409,
                )
            active = self._active_leases.get(root_id, 0)
            if active > 0:
                raise PathGuardError(
                    "root_in_use",
                    "Root cannot be removed while operations are actively using it.",
                    status_code=409,
                    details={"active_operations_count": active},
                )
            del self._roots_by_id[root_id]
            self._active_leases.pop(root_id, None)
            return {"removed": True, "root_id": root_id}

    def list_roots(self) -> list[dict[str, Any]]:
        """Return status snapshots for all currently registered roots."""
        with self._lock:
            return [self._entry_to_dict_locked(entry) for entry in self._roots_by_id.values()]

    def _prevalidate_path(self, spec: PathSpec) -> Path:
        mode = self._effective_mode()
        candidate = normalize_platform_path(spec.raw_path, platform_mode=mode)
        if candidate.is_absolute():
            resolved = candidate.resolve(strict=False)
        else:
            with self._lock:
                if not self._roots_by_id:
                    raise PathGuardError(
                        "no_authorized_roots",
                        "No authorized image root directories are currently registered.",
                        status_code=409,
                    )
                first_root = next(iter(self._roots_by_id.values())).path
            resolved = (first_root / candidate).resolve(strict=False)

        if spec.must_exist and not resolved.exists():
            raise PathGuardError("path_not_found", "Requested path does not exist.", status_code=400)
        if spec.must_be_dir and not resolved.is_dir():
            raise PathGuardError("not_a_directory", "Requested path is not a directory.", status_code=400)
        if spec.must_be_file and not resolved.is_file():
            raise PathGuardError("not_a_file", "Requested path is not a file.", status_code=400)
        return resolved

    def _match_roots_locked(self, resolved: Path, *, allow_root_itself: bool) -> list[str]:
        if not self._roots_by_id:
            raise PathGuardError(
                "no_authorized_roots",
                "No authorized image root directories are currently registered.",
                status_code=409,
            )
        mode = self._effective_mode()
        resolved_key = _identity_key(resolved, platform_mode=mode)
        matched: list[str] = []
        for root_id, entry in self._roots_by_id.items():
            root_key = _identity_key(entry.path, platform_mode=mode)
            if resolved_key == root_key:
                if not allow_root_itself:
                    raise PathGuardError(
                        "root_not_allowed",
                        "Target path must be inside an allowed root.",
                        status_code=400,
                    )
                matched.append(root_id)
            elif _is_same_or_under(resolved, entry.path, platform_mode=mode):
                matched.append(root_id)
        return matched

    def validate_path(
        self,
        raw_path: str | Path,
        *,
        must_exist: bool = False,
        must_be_dir: bool = False,
        must_be_file: bool = False,
        allow_root_itself: bool = True,
    ) -> Path:
        """Validate and resolve a user-supplied path against registered roots."""
        resolved = self._prevalidate_path(
            PathSpec(
                raw_path=raw_path,
                must_exist=must_exist,
                must_be_dir=must_be_dir,
                must_be_file=must_be_file,
                allow_root_itself=allow_root_itself,
            )
        )
        with self._lock:
            matched = self._match_roots_locked(resolved, allow_root_itself=allow_root_itself)
            if not matched:
                raise PathGuardError(
                    "outside_allowed_roots",
                    "Path is outside configured allowed roots.",
                    status_code=400,
                )
        return resolved

    def validate_and_acquire_leases(self, specs: Sequence[PathSpec]) -> RootLease:
        """Atomically validate containment and acquire idempotent leases for all ``specs``.

        Pre-validation runs outside the lock; final containment check and refcount increment
        occur in a single critical section under ``self._lock``. If any path no longer maps
        to a currently registered root, aborts with ``409 root_changed_retry`` without incrementing
        any refcount.
        """
        if not specs:
            return RootLease(root_ids=(), resolved_paths=(), release=lambda: None)

        prevalidated: list[tuple[Path, PathSpec]] = [
            (self._prevalidate_path(spec), spec) for spec in specs
        ]

        with self._lock:
            if not self._roots_by_id:
                raise PathGuardError(
                    "no_authorized_roots",
                    "No authorized image root directories are currently registered.",
                    status_code=409,
                )
            matched_ids: set[str] = set()
            resolved_paths: list[Path] = []
            for resolved, spec in prevalidated:
                ids = self._match_roots_locked(resolved, allow_root_itself=spec.allow_root_itself)
                if not ids:
                    raise PathGuardError(
                        "root_changed_retry",
                        "An authorized root changed while validating paths; please retry.",
                        status_code=409,
                    )
                matched_ids.update(ids)
                resolved_paths.append(resolved)

            leased_ids = tuple(sorted(matched_ids))
            for rid in leased_ids:
                self._active_leases[rid] = self._active_leases.get(rid, 0) + 1

        released = False

        def _release() -> None:
            nonlocal released
            with self._lock:
                if released:
                    return
                released = True
                for rid in leased_ids:
                    if rid in self._active_leases:
                        new_val = self._active_leases[rid] - 1
                        self._active_leases[rid] = new_val if new_val > 0 else 0

        return RootLease(
            root_ids=leased_ids,
            resolved_paths=tuple(resolved_paths),
            release=_release,
        )

    def validate_catalog_path(self, raw_path: str | Path | None = None) -> Path:
        """Allow the configured fixed catalog path or a validated path inside allowed roots."""
        if raw_path is None:
            if self._catalog_path is None:
                raise PathGuardError("catalog_not_configured", "No catalog path configured.")
            return self._catalog_path
        candidate = normalize_platform_path(raw_path, platform_mode=self._effective_mode())
        resolved = candidate.resolve(strict=False)
        if self._catalog_path is not None and _identity_key(
            resolved, platform_mode=self._effective_mode()
        ) == _identity_key(self._catalog_path, platform_mode=self._effective_mode()):
            return resolved
        return self.validate_path(raw_path)
