"""Persistent volume identity resolution independent of drive letters (P3B-01)."""

from __future__ import annotations

import json
import os
import platform
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

VOLUME_MARKER_FILENAME = ".image-encoder-volume.json"

ProviderKind = Literal["local_volume", "cloud_virtual", "explicit_marker"]


class UnresolvedVolumeIdentityError(RuntimeError):
    """Raised when a storage root cannot be bound to a persistent volume identity.

    P3B-01 forbids silently falling back to a mutable drive letter (e.g., ``E:\\`` or ``G:\\``)
    as permanent identity.
    """


@dataclass(frozen=True)
class VolumeIdentity:
    """Persistent storage identity decoupled from mutable mount aliases."""

    volume_id: str
    provider_kind: ProviderKind
    mount_alias: str | None
    resolution_method: str
    is_persistent: bool


def _read_marker_file(root: Path) -> VolumeIdentity | None:
    marker = root / VOLUME_MARKER_FILENAME
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise UnresolvedVolumeIdentityError(
            f"Invalid volume marker file at {marker}: {exc}"
        ) from exc

    vol_id = data.get("volume_id")
    if not isinstance(vol_id, str) or not vol_id.strip():
        raise UnresolvedVolumeIdentityError(
            f"Volume marker {marker} is missing non-empty 'volume_id'."
        )
    provider_raw = data.get("provider_kind", "explicit_marker")
    provider_kind: ProviderKind = (
        provider_raw
        if provider_raw in ("local_volume", "cloud_virtual", "explicit_marker")
        else "explicit_marker"
    )
    return VolumeIdentity(
        volume_id=vol_id.strip(),
        provider_kind=provider_kind,
        mount_alias=str(root.anchor) if root.anchor else None,
        resolution_method="marker_file",
        is_persistent=True,
    )


def _resolve_windows_volume_id(root: Path) -> VolumeIdentity | None:
    if platform.system() != "Windows":
        return None
    import ctypes

    anchor = root.anchor
    if not anchor:
        return None
    serial = ctypes.c_uint32(0)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(  # type: ignore[attr-defined]
        anchor,
        None,
        0,
        ctypes.byref(serial),
        None,
        None,
        None,
        0,
    )
    if not ok:
        return None
    return VolumeIdentity(
        volume_id=f"win-vol:{serial.value:08X}",
        provider_kind="local_volume",
        mount_alias=anchor,
        resolution_method="windows_volume_serial",
        is_persistent=True,
    )


def _resolve_posix_volume_id(root: Path) -> VolumeIdentity | None:
    if platform.system() == "Windows":
        return None
    try:
        st = os.stat(root)
    except OSError:
        return None

    # Attempt stable filesystem UUID lookup via findmnt when available (Linux).
    try:
        proc = subprocess.run(
            ["findmnt", "-no", "UUID", "-T", str(root)],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        fs_uuid = proc.stdout.strip()
        if proc.returncode == 0 and fs_uuid:
            return VolumeIdentity(
                volume_id=f"posix-uuid:{fs_uuid}",
                provider_kind="local_volume",
                mount_alias=str(root.anchor) if root.anchor else None,
                resolution_method="findmnt_uuid",
                is_persistent=True,
            )
    except (OSError, subprocess.SubprocessError):
        pass

    return VolumeIdentity(
        volume_id=f"posix-dev:{st.st_dev}",
        provider_kind="local_volume",
        mount_alias=str(root.anchor) if root.anchor else None,
        resolution_method="posix_st_dev",
        is_persistent=False,
    )


def resolve_volume_identity(root: Path, *, explicit_volume_id: str | None = None) -> VolumeIdentity:
    """Resolve persistent storage identity for ``root`` without silent drive-letter fallback."""
    resolved_root = root.resolve()
    if not resolved_root.exists():
        raise UnresolvedVolumeIdentityError(f"Storage root is unavailable: {resolved_root}")

    if explicit_volume_id is not None:
        cleaned = explicit_volume_id.strip()
        if not cleaned:
            raise UnresolvedVolumeIdentityError("explicit_volume_id must not be empty.")
        return VolumeIdentity(
            volume_id=cleaned,
            provider_kind="explicit_marker",
            mount_alias=str(resolved_root.anchor) if resolved_root.anchor else None,
            resolution_method="explicit_override",
            is_persistent=True,
        )

    marker_id = _read_marker_file(resolved_root)
    if marker_id is not None:
        return marker_id

    win_id = _resolve_windows_volume_id(resolved_root)
    if win_id is not None:
        return win_id

    posix_id = _resolve_posix_volume_id(resolved_root)
    if posix_id is not None:
        return posix_id

    raise UnresolvedVolumeIdentityError(
        f"Cannot resolve persistent volume identity for {resolved_root}. "
        f"Provide {VOLUME_MARKER_FILENAME} or explicit_volume_id."
    )
