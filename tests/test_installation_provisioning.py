"""Tests for pyproject extras, doctor dependency classification, and bootstrap planning."""

from __future__ import annotations

import importlib.util
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

from image_encoder.application.doctor import run_doctor


def _load_bootstrap_module() -> Any:
    path = Path(__file__).resolve().parents[1] / "scripts" / "bootstrap.py"
    spec = importlib.util.spec_from_file_location("bootstrap_script", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["bootstrap_script"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_pyproject_keeps_zero_mandatory_deps_and_declares_extras() -> None:
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    pkg_name = data["project"]["name"].lower()
    assert data["project"]["dependencies"] == []
    extras = data["project"]["optional-dependencies"]
    assert set(extras.keys()) == {"perceptual", "web", "dev"}
    assert any(p.startswith("pillow") for p in extras["perceptual"])
    assert any(p.startswith("imagehash") for p in extras["perceptual"])
    # Ensure no extra contains a self-referential dependency on image-encoder.
    for extra_name, deps in extras.items():
        for dep in deps:
            assert not dep.lower().startswith(pkg_name), f"Self-reference in extra {extra_name!r}: {dep!r}"


def test_doctor_reports_full_vs_reduced_without_failing_on_optional_deps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Full environment: all 5 external tools + both Python modules present
    monkeypatch.setattr(
        "image_encoder.application.doctor.shutil.which",
        lambda name: f"/usr/bin/{name}",
    )
    monkeypatch.setattr(
        "image_encoder.application.doctor._module_present",
        lambda _name: True,
    )
    monkeypatch.setattr(
        "image_encoder.application.doctor.detect_optional_pillow_adapter",
        lambda: "pillow+imagehash",
    )
    full_res = run_doctor()
    assert full_res.ok is True
    # Verify backward compatibility of legacy doctor JSON keys
    for key in (
        "package_version",
        "python_version",
        "platform",
        "os_name",
        "cpu_count",
        "sqlite_version",
        "external_tools",
        "inspection_providers",
        "optional_perceptual_backend",
    ):
        assert key in full_res.data
    for skey in (
        "python_version",
        "external_tools_available",
        "external_tools_total",
        "perceptual_backend_available",
    ):
        assert skey in full_res.summary
    assert full_res.summary["external_tools_available"] == 5
    assert full_res.summary["active_external_available"] == 3
    assert full_res.summary["reserved_external_available"] == 1
    assert full_res.summary["perceptual_backend_available"] is True
    assert full_res.data["feature_availability"]["dedup_perceptual_phash"]["available"] is True
    assert full_res.data["dependency_classification"]["external_reserved"]["jpegtran"]["used_by_src"] is False
    assert full_res.data["dependency_classification"]["external_optional"]["avifenc"]["available"] is True
    assert full_res.warnings == []

    # 2. Reduced environment: missing active tools and only imagehash missing
    monkeypatch.setattr(
        "image_encoder.application.doctor.shutil.which",
        lambda _name: None,
    )
    monkeypatch.setattr(
        "image_encoder.application.doctor._module_present",
        lambda name: name == "PIL",
    )
    monkeypatch.setattr(
        "image_encoder.application.doctor.detect_optional_pillow_adapter",
        lambda: None,
    )
    red_res = run_doctor()
    assert red_res.ok is True  # Optional deps missing must NOT fail doctor
    assert red_res.summary["active_external_available"] == 0
    assert red_res.summary["perceptual_backend_available"] is False
    assert red_res.data["optional_python_modules"] == {"pillow": True, "imagehash": False}
    assert red_res.data["feature_availability"]["core_ledger_ingest_archive"]["available"] is True
    assert red_res.data["feature_availability"]["batch_encode_avif"]["available"] is False
    assert red_res.data["feature_availability"]["dedup_perceptual_phash"]["missing"] == ["imagehash"]
    assert any("Missing active external tools" in w for w in red_res.warnings)
    assert any("imagehash" in w for w in red_res.warnings)


def test_bootstrap_plan_debian_and_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    bs = _load_bootstrap_module()

    # Debian/Ubuntu missing all tools
    deb_plan = bs.build_install_plan(
        profile="full",
        include_reserved=False,
        tools_override={t: None for t in ("ffmpeg", "ffprobe", "exiftool", "avifenc", "jpegtran")},
        os_override="linux",
        distro_override="debian",
    )
    assert deb_plan.package_manager == "apt-get"
    assert deb_plan.missing_active_tools == ["ffmpeg", "ffprobe", "exiftool"]
    assert deb_plan.uv_sync_command == ["uv", "sync", "--locked", "--extra", "perceptual", "--extra", "dev"]
    joined = " ".join(" ".join(c) for c in deb_plan.system_install_commands)
    assert "ffmpeg" in joined and "libimage-exiftool-perl" in joined
    assert "libavif-bin" not in joined  # reserved excluded by default

    # Debian/Ubuntu including reserved
    deb_res = bs.build_install_plan(
        profile="runtime-full",
        include_reserved=True,
        tools_override={t: None for t in ("ffmpeg", "ffprobe", "exiftool", "avifenc", "jpegtran")},
        os_override="linux",
        distro_override="ubuntu",
    )
    joined_res = " ".join(" ".join(c) for c in deb_res.system_install_commands)
    assert "libavif-bin" in joined_res and "libjpeg-turbo-progs" in joined_res
    assert deb_res.uv_sync_command == ["uv", "sync", "--locked", "--extra", "perceptual"]

    # Windows with winget present
    monkeypatch.setattr(bs.shutil, "which", lambda name: "C:\\winget.exe" if name == "winget" else None)
    win_plan = bs.build_install_plan(
        profile="minimal",
        include_reserved=False,
        tools_override={t: None for t in ("ffmpeg", "ffprobe", "exiftool", "avifenc", "jpegtran")},
        os_override="windows",
        distro_override=None,
    )
    assert win_plan.package_manager == "winget"
    assert win_plan.uv_sync_command == ["uv", "sync", "--locked"]
    win_cmds = " ".join(" ".join(c) for c in win_plan.system_install_commands)
    assert "Gyan.FFmpeg" in win_cmds and "OliverBetz.ExifTool" in win_cmds

    # Confirm every bootstrap profile enforces --locked
    for profile_name, cmd in bs.PROFILE_UV_COMMANDS.items():
        assert cmd[:3] == ["uv", "sync", "--locked"], f"Profile {profile_name!r} missing --locked: {cmd}"
    assert bs.DOCTOR_UV_COMMAND == ["uv", "run", "--locked", "image-encoder", "doctor", "--format", "text"]


def test_bootstrap_install_python_invokes_locked_doctor(monkeypatch: pytest.MonkeyPatch) -> None:
    bs = _load_bootstrap_module()
    recorded: list[list[str]] = []

    class _FakeProc:
        returncode = 0

    def _fake_run(cmd: list[str], **_kwargs: Any) -> _FakeProc:
        recorded.append(list(cmd))
        return _FakeProc()

    monkeypatch.setattr(
        bs.shutil,
        "which",
        lambda name: "/usr/bin/uv" if name == "uv" else f"/usr/bin/{name}",
    )
    monkeypatch.setattr(bs.subprocess, "run", _fake_run)
    monkeypatch.setattr(sys, "argv", ["bootstrap.py", "--profile", "full", "--install-python"])

    assert bs.main() == 0
    assert recorded == [
        ["uv", "sync", "--locked", "--extra", "perceptual", "--extra", "dev"],
        ["uv", "run", "--locked", "image-encoder", "doctor", "--format", "text"],
    ]
