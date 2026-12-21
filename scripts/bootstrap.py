#!/usr/bin/env python3
"""Cross-platform installation & dependency bootstrap assistant for image-encoder.

Read-only by default: detects OS, Python, uv, external media tools, and optional
Python modules, and prints exact OS-appropriate install commands.

Never performs privileged or system-level package installations unless the user
explicitly passes ``--install-system`` (and confirms interactively or passes ``--yes``).
Zero external Python dependencies (stdlib only).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass
from typing import Any

ACTIVE_TOOLS = ("ffmpeg", "ffprobe", "exiftool")
RESERVED_TOOLS = ("avifenc", "jpegtran")

DEBIAN_PACKAGES: dict[str, str] = {
    "ffmpeg": "ffmpeg",
    "ffprobe": "ffmpeg",
    "exiftool": "libimage-exiftool-perl",
    "avifenc": "libavif-bin",
    "jpegtran": "libjpeg-turbo-progs",
}

WINDOWS_WINGET_PACKAGES: dict[str, str] = {
    "ffmpeg": "Gyan.FFmpeg",
    "ffprobe": "Gyan.FFmpeg",
    "exiftool": "OliverBetz.ExifTool",
}

PROFILE_UV_COMMANDS: dict[str, list[str]] = {
    "full": ["uv", "sync", "--locked", "--extra", "perceptual", "--extra", "dev"],
    "runtime-full": ["uv", "sync", "--locked", "--extra", "perceptual"],
    "minimal": ["uv", "sync", "--locked"],
    "dev": ["uv", "sync", "--locked", "--extra", "dev"],
}

DOCTOR_UV_COMMAND: list[str] = ["uv", "run", "--locked", "image-encoder", "doctor", "--format", "text"]


@dataclass(frozen=True)
class PlatformPlan:
    os_family: str
    distro_id: str | None
    package_manager: str | None
    missing_active_tools: list[str]
    missing_reserved_tools: list[str]
    system_install_commands: list[list[str]]
    manual_notes: list[str]
    uv_sync_command: list[str]


def _detect_distro_id() -> str | None:
    if sys.platform != "linux":
        return None
    try:
        with open("/etc/os-release", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("ID="):
                    return line.split("=", 1)[1].strip().strip('"').lower()
    except OSError:
        return None
    return None


def _is_debian_like(distro_id: str | None) -> bool:
    if distro_id in {"debian", "ubuntu", "linuxmint", "pop", "elementary", "kali"}:
        return True
    return shutil.which("apt-get") is not None


def build_install_plan(
    *,
    profile: str = "full",
    include_reserved: bool = False,
    tools_override: dict[str, str | None] | None = None,
    os_override: str | None = None,
    distro_override: str | None = None,
) -> PlatformPlan:
    """Build a deterministic, side-effect-free installation plan for the target host."""
    os_family = os_override or (
        "windows" if os.name == "nt" else ("linux" if sys.platform.startswith("linux") else sys.platform)
    )
    distro_id = distro_override if distro_override is not None else _detect_distro_id()
    tools = tools_override or {name: shutil.which(name) for name in (*ACTIVE_TOOLS, *RESERVED_TOOLS)}
    missing_active = [t for t in ACTIVE_TOOLS if not tools.get(t)]
    missing_reserved = [t for t in RESERVED_TOOLS if not tools.get(t)]
    requested_tools = missing_active + (missing_reserved if include_reserved else [])

    commands: list[list[str]] = []
    manual_notes: list[str] = []
    pkg_mgr: str | None = None

    if os_family == "linux" and _is_debian_like(distro_id):
        pkg_mgr = "apt-get"
        pkgs = sorted({DEBIAN_PACKAGES[t] for t in requested_tools if t in DEBIAN_PACKAGES})
        if pkgs:
            commands.append(["sudo", "apt-get", "update"])
            commands.append(["sudo", "apt-get", "install", "-y", *pkgs])
        if not include_reserved and missing_reserved:
            res_pkgs = sorted({DEBIAN_PACKAGES[t] for t in missing_reserved})
            manual_notes.append(
                f"Optional/reserved tools ({', '.join(missing_reserved)}) are not invoked by src/ yet. "
                f"Install on Debian/Ubuntu with: sudo apt-get install -y {' '.join(res_pkgs)}"
            )
    elif os_family == "windows":
        if shutil.which("winget"):
            pkg_mgr = "winget"
            winget_ids = sorted(
                {WINDOWS_WINGET_PACKAGES[t] for t in requested_tools if t in WINDOWS_WINGET_PACKAGES}
            )
            for pkg_id in winget_ids:
                commands.append(
                    ["winget", "install", "--id", pkg_id, "-e", "--accept-source-agreements"]
                )
        else:
            pkg_mgr = None
            if requested_tools:
                manual_notes.append(
                    "WinGet was not found. Install Gyan.FFmpeg (ffmpeg/ffprobe) and "
                    "OliverBetz.ExifTool manually and add their bin directories to PATH."
                )
        if missing_reserved:
            manual_notes.append(
                "On Windows, avifenc and jpegtran are optional/reserved (not invoked by src/ yet). "
                "Install libavif/libjpeg-turbo builds manually if needed for benchmarks or image-rotation."
            )
    else:
        if requested_tools:
            manual_notes.append(
                f"Automated system provisioning is not implemented for platform {os_family!r}. "
                f"Install {', '.join(requested_tools)} using your OS package manager."
            )

    return PlatformPlan(
        os_family=os_family,
        distro_id=distro_id,
        package_manager=pkg_mgr,
        missing_active_tools=missing_active,
        missing_reserved_tools=missing_reserved,
        system_install_commands=commands,
        manual_notes=manual_notes,
        uv_sync_command=list(PROFILE_UV_COMMANDS[profile]),
    )


def _python_module_status() -> dict[str, bool]:
    return {
        "pillow": importlib.util.find_spec("PIL") is not None,
        "imagehash": importlib.util.find_spec("imagehash") is not None,
    }


def _confirm(prompt: str) -> bool:
    if not sys.stdin.isatty():
        return False
    answer = input(f"{prompt} [y/N]: ").strip().lower()
    return answer in {"y", "yes", "s", "sim"}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check and plan reproducible installation for image-encoder (read-only by default)."
    )
    parser.add_argument(
        "--profile",
        choices=tuple(PROFILE_UV_COMMANDS),
        default="full",
        help="Python environment profile (default: full = perceptual + dev).",
    )
    parser.add_argument(
        "--include-reserved",
        action="store_true",
        help="Include reserved optional tools (avifenc, jpegtran) in the system install plan.",
    )
    parser.add_argument(
        "--install-system",
        action="store_true",
        help="Explicitly run OS package manager commands for missing tools (requires confirmation or --yes).",
    )
    parser.add_argument(
        "--install-python",
        action="store_true",
        help="Run the selected uv sync command.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip interactive confirmation prompt when --install-system is passed.",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text).",
    )
    args = parser.parse_args()

    plan = build_install_plan(profile=args.profile, include_reserved=args.include_reserved)
    py_mods = _python_module_status()
    uv_available = shutil.which("uv") is not None

    payload: dict[str, Any] = {
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "uv_available": uv_available,
        "optional_python_modules": py_mods,
        "profile": args.profile,
        "plan": asdict(plan),
    }

    if args.format == "json" and not args.install_system and not args.install_python:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0

    print("=== image-encoder bootstrap check ===")
    print(f"Platform:  {payload['platform']} (os={plan.os_family}, distro={plan.distro_id or 'n/a'})")
    print(f"Python:    {payload['python_version']} | uv={'OK' if uv_available else 'MISSING'}")
    print(
        "Optional Python (extra 'perceptual'): "
        + ", ".join(f"{k}={'OK' if v else 'MISSING'}" for k, v in py_mods.items())
    )
    print(
        "Missing active tools:   "
        + (", ".join(plan.missing_active_tools) if plan.missing_active_tools else "none")
    )
    print(
        "Missing reserved tools: "
        + (", ".join(plan.missing_reserved_tools) if plan.missing_reserved_tools else "none")
    )
    if plan.system_install_commands:
        print("\nSystem install commands:")
        for cmd in plan.system_install_commands:
            print("  " + " ".join(cmd))
    print(f"\nPython environment command ({args.profile}):")
    print("  " + " ".join(plan.uv_sync_command))
    for note in plan.manual_notes:
        print(f"\nNOTE: {note}")

    if args.install_system and plan.system_install_commands:
        if not args.yes and not _confirm("\nExecute the system install commands above?"):
            print("Aborted system installation (no confirmation).")
            return 1
        for cmd in plan.system_install_commands:
            proc = subprocess.run(cmd, check=False, shell=False)
            if proc.returncode != 0:
                print(f"ERROR: command failed (exit {proc.returncode}): {' '.join(cmd)}", file=sys.stderr)
                return proc.returncode

    if args.install_python:
        if not uv_available:
            print("ERROR: uv is not installed or not in PATH.", file=sys.stderr)
            return 2
        proc = subprocess.run(plan.uv_sync_command, check=False, shell=False)
        if proc.returncode != 0:
            print(f"ERROR: uv sync failed (exit {proc.returncode}).", file=sys.stderr)
            return proc.returncode
        doc_proc = subprocess.run(
            DOCTOR_UV_COMMAND,
            check=False,
            shell=False,
        )
        return doc_proc.returncode

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
