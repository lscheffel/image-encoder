"""Environment and optional catalog diagnostics service (ADR-007)."""

from __future__ import annotations

import os
import platform
import shutil
import sqlite3
import sys
from pathlib import Path
from typing import Any

from image_encoder import __version__
from image_encoder.application.contracts import CommandResult, ExitCode
from image_encoder.core.dedup import detect_optional_pillow_adapter
from image_encoder.core.quality_gate.providers.decoder import FFmpegDecodeInspector
from image_encoder.core.quality_gate.providers.exiftool import ExifToolInspector
from image_encoder.core.quality_gate.providers.ffprobe import FFprobeInspector
from image_encoder.persistence.database import CatalogDatabase


def run_doctor(*, catalog_path: Path | None = None) -> CommandResult:
    """Inspect runtime environment, external media tools, and optional SQLite catalog."""
    tools: dict[str, str | None] = {
        name: shutil.which(name)
        for name in ("ffmpeg", "ffprobe", "exiftool", "avifenc", "jpegtran")
    }
    optional_phash = detect_optional_pillow_adapter()

    provider_caps = []
    for prov in (ExifToolInspector(), FFprobeInspector(), FFmpegDecodeInspector()):
        cap = prov.capabilities()
        provider_caps.append(
            {
                "provider_id": cap.provider_id,
                "provider_version": cap.provider_version,
                "tool_version": cap.tool_version,
                "availability": cap.availability,
                "decode_capability": cap.decode_capability,
                "color_capability": cap.color_capability,
                "bit_depth_capability": cap.bit_depth_capability,
                "supported_properties": sorted(cap.supported_properties),
                "unsupported_properties": sorted(cap.unsupported_properties),
            }
        )

    data: dict[str, Any] = {
        "package_version": __version__,
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "os_name": os.name,
        "cpu_count": os.cpu_count(),
        "sqlite_version": sqlite3.sqlite_version,
        "external_tools": tools,
        "inspection_providers": provider_caps,
        "optional_perceptual_backend": optional_phash,
    }
    warnings: list[str] = []
    if catalog_path is not None:
        if not catalog_path.is_file():
            warnings.append(f"Catalog file not found yet: {catalog_path}")
            data["catalog"] = {"exists": False, "path": str(catalog_path)}
        else:
            with CatalogDatabase(catalog_path) as db:
                ok, issues = db.integrity_check()
                data["catalog"] = {
                    "exists": True,
                    "path": str(catalog_path),
                    "schema_version": db.schema_version(),
                    "journal_mode": db.journal_mode(),
                    "synchronous": db.synchronous_level(),
                    "foreign_keys": db.foreign_keys_enabled(),
                    "integrity_ok": ok,
                    "issues": issues,
                }
                if not ok:
                    return CommandResult(
                        command="doctor",
                        ok=False,
                        exit_code=ExitCode.INTEGRITY_ERROR,
                        summary={"integrity_ok": False, "issues_count": len(issues)},
                        data=data,
                        warnings=warnings,
                    )

    available_tools = sum(1 for v in tools.values() if v is not None)
    return CommandResult(
        command="doctor",
        ok=True,
        exit_code=ExitCode.OK,
        summary={
            "python_version": data["python_version"],
            "external_tools_available": available_tools,
            "external_tools_total": len(tools),
            "perceptual_backend_available": optional_phash is not None,
        },
        data=data,
        warnings=warnings,
    )
