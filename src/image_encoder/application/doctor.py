"""Environment and optional catalog diagnostics service (ADR-007)."""

from __future__ import annotations

import importlib.util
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

ACTIVE_EXTERNAL_TOOLS: dict[str, tuple[str, ...]] = {
    "ffmpeg": ("encode.run", "gate.evaluate --inspect", "perceptual_metrics"),
    "ffprobe": ("gate.evaluate --inspect", "perceptual_metrics"),
    "exiftool": ("encode.run", "gate.evaluate --inspect", "icc_validation"),
}
OPTIONAL_EXTERNAL_TOOLS: dict[str, tuple[str, ...]] = {
    "avifenc": ("avif_icc_preservation",),
}
RESERVED_EXTERNAL_TOOLS: dict[str, tuple[str, ...]] = {
    "jpegtran": ("companion_image_rotation_lossless_jpeg",),
}


def _module_present(module_name: str) -> bool:
    return importlib.util.find_spec(module_name) is not None


def run_doctor(*, catalog_path: Path | None = None) -> CommandResult:
    """Inspect runtime environment, external media tools, and optional SQLite catalog."""
    tools: dict[str, str | None] = {
        name: shutil.which(name)
        for name in ("ffmpeg", "ffprobe", "exiftool", "avifenc", "jpegtran")
    }
    optional_phash = detect_optional_pillow_adapter()
    optional_python_modules: dict[str, bool] = {
        "pillow": _module_present("PIL"),
        "imagehash": _module_present("imagehash"),
    }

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

    missing_active_external = [name for name in ACTIVE_EXTERNAL_TOOLS if tools.get(name) is None]
    missing_reserved_external = [name for name in RESERVED_EXTERNAL_TOOLS if tools.get(name) is None]
    missing_optional_python = [name for name, ok in optional_python_modules.items() if not ok]

    feature_availability: dict[str, dict[str, Any]] = {
        "core_ledger_ingest_archive": {
            "available": True,
            "requires": ["python>=3.12,<3.15", "sqlite3 (stdlib)"],
            "verification": "runtime_active",
        },
        "quality_gate_inspection": {
            "available": all(tools.get(t) is not None for t in ("ffmpeg", "ffprobe", "exiftool")),
            "requires": ["ffmpeg", "ffprobe", "exiftool"],
            "missing": [t for t in ("ffmpeg", "ffprobe", "exiftool") if tools.get(t) is None],
            "verification": "executable_presence_only",
        },
        "batch_encode_avif": {
            "available": tools.get("ffmpeg") is not None and tools.get("exiftool") is not None,
            "requires": ["ffmpeg", "exiftool"],
            "missing": [t for t in ("ffmpeg", "exiftool") if tools.get(t) is None],
            "verification": "executable_presence_only",
        },
        "perceptual_metrics_ffmpeg": {
            "available": all(tools.get(t) is not None for t in ("ffmpeg", "ffprobe", "exiftool")),
            "requires": ["ffmpeg", "ffprobe", "exiftool"],
            "missing": [t for t in ("ffmpeg", "ffprobe", "exiftool") if tools.get(t) is None],
            "verification": "executable_presence_only",
        },
        "avif_icc_preservation": {
            "available": tools.get("avifenc") is not None and tools.get("exiftool") is not None,
            "adapter_available": tools.get("avifenc") is not None and tools.get("exiftool") is not None,
            "workflow_integrated": True,
            "requires": ["avifenc", "exiftool"],
            "missing": [t for t in ("avifenc", "exiftool") if tools.get(t) is None],
            "verification": "executable_presence_and_code_integrated_not_runtime_encode_probed",
        },
        "dedup_perceptual_phash": {
            "available": optional_phash is not None,
            "requires": ["pillow", "imagehash"],
            "missing": missing_optional_python,
            "verification": "find_spec_only_not_runtime_verified",
        },
    }

    dependency_classification: dict[str, Any] = {
        "required_runtime": {
            "python": sys.version.split()[0],
            "sqlite3": sqlite3.sqlite_version,
        },
        "external_active": {
            name: {
                "path": tools[name],
                "available": tools[name] is not None,
                "used_by": list(used_by),
                "verification": "executable_presence_only" if tools[name] is not None else "missing",
            }
            for name, used_by in ACTIVE_EXTERNAL_TOOLS.items()
        },
        "external_optional": {
            name: {
                "path": tools[name],
                "available": tools[name] is not None,
                "used_by": list(used_by),
                "verification": "executable_presence_only" if tools[name] is not None else "missing",
            }
            for name, used_by in OPTIONAL_EXTERNAL_TOOLS.items()
        },
        "external_reserved": {
            name: {
                "path": tools[name],
                "available": tools[name] is not None,
                "used_by_src": False,
                "notes": list(notes),
            }
            for name, notes in RESERVED_EXTERNAL_TOOLS.items()
        },
        "optional_python": {
            name: {
                "available": present,
                "extra": "perceptual",
                "verification": "find_spec_only_not_runtime_verified" if present else "missing",
            }
            for name, present in optional_python_modules.items()
        },
    }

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
        "optional_python_modules": optional_python_modules,
        "dependency_classification": dependency_classification,
        "feature_availability": feature_availability,
        "verification_note": (
            "External executables are checked by PATH presence only; optional Python modules "
            "are checked by importlib.util.find_spec without runtime functional probing."
        ),
    }
    warnings: list[str] = []
    if missing_active_external:
        warnings.append(
            f"Missing active external tools (optional for core CLI): {', '.join(missing_active_external)}"
        )
    if missing_optional_python:
        warnings.append(
            f"Missing optional Python extra 'perceptual' modules: {', '.join(missing_optional_python)}"
        )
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
            "active_external_available": len(ACTIVE_EXTERNAL_TOOLS) - len(missing_active_external),
            "active_external_total": len(ACTIVE_EXTERNAL_TOOLS),
            "reserved_external_available": len(RESERVED_EXTERNAL_TOOLS) - len(missing_reserved_external),
            "reserved_external_total": len(RESERVED_EXTERNAL_TOOLS),
            "perceptual_backend_available": optional_phash is not None,
        },
        data=data,
        warnings=warnings,
    )
