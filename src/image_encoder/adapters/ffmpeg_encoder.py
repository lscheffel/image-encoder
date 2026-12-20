"""Concrete FFmpeg (libaom-av1) still-image AVIF encoder adapter (ADR-010)."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

from image_encoder.adapters.process_utils import compute_executable_sha256, run_safe_process
from image_encoder.core.encoder.contracts import (
    AdapterEncodeResult,
    EncodeProfile,
    EncoderCapabilities,
    ToolIdentity,
)


class FfmpegEncoderAdapter:
    """Wraps external ``ffmpeg`` binary using ``libaom-av1`` for AVIF output."""

    def __init__(self, *, executable: str | Path | None = None) -> None:
        self._explicit = str(executable) if executable is not None else None
        self._cached_path: str | None = None

    def _resolve_path(self) -> str | None:
        if self._explicit is not None:
            p = Path(self._explicit)
            return str(p) if p.is_file() else shutil.which(self._explicit)
        return shutil.which("ffmpeg")

    def detect(self) -> ToolIdentity | None:
        exe = self._resolve_path()
        if not exe:
            return None
        res = run_safe_process([exe, "-version"], timeout_seconds=10.0)
        if res.exit_code != 0:
            return None
        first_line = (res.stdout.splitlines() or ["unknown"])[0]
        match = re.search(r"ffmpeg version\s+([^\s]+)", first_line)
        version = match.group(1) if match else first_line.strip()
        caps = self.capabilities()
        return ToolIdentity(
            tool_id="ffmpeg",
            binary_name=Path(exe).name,
            version=version,
            executable_sha256=compute_executable_sha256(exe),
            capabilities={
                "output_formats": list(caps.output_formats),
                "supports_alpha": caps.supports_alpha,
                "supports_yuv444": caps.supports_yuv444,
                "supports_10bit": caps.supports_10bit,
                "normalizes_exif_orientation": caps.normalizes_exif_orientation,
            },
        )

    def capabilities(self) -> EncoderCapabilities:
        return EncoderCapabilities(
            output_formats=("avif",),
            supports_alpha=False,
            supports_yuv444=True,
            supports_10bit=True,
            normalizes_exif_orientation=True,
        )

    def build_args_template(self, profile: EncodeProfile) -> tuple[str, ...]:
        crf = str(profile.crf if profile.crf is not None else 25)
        cpu = str(profile.cpu_used if profile.cpu_used is not None else 6)
        return (
            "-v",
            "error",
            "-y",
            "-c:v",
            "libaom-av1",
            "-still-picture",
            "1",
            "-crf",
            crf,
            "-cpu-used",
            cpu,
            "-threads",
            "1",
            "-pix_fmt",
            profile.pix_fmt,
        )

    def encode(
        self,
        *,
        source_path: Path,
        dest_partial_path: Path,
        profile: EncodeProfile,
        timeout_seconds: float,
    ) -> AdapterEncodeResult:
        exe = self._resolve_path()
        if not exe:
            return AdapterEncodeResult(
                exit_code=127,
                output_path=dest_partial_path,
                output_bytes=0,
                stderr="ffmpeg executable not found",
            )
        dest_partial_path.parent.mkdir(parents=True, exist_ok=True)
        crf = str(profile.crf if profile.crf is not None else 25)
        cpu = str(profile.cpu_used if profile.cpu_used is not None else 6)
        cmd = [
            exe,
            "-v",
            "error",
            "-y",
            "-i",
            str(source_path),
            "-c:v",
            "libaom-av1",
            "-still-picture",
            "1",
            "-crf",
            crf,
            "-cpu-used",
            cpu,
            "-threads",
            "1",
            "-pix_fmt",
            profile.pix_fmt,
            str(dest_partial_path),
        ]
        res = run_safe_process(cmd, timeout_seconds=timeout_seconds)
        if res.timed_out or res.exit_code != 0 or not dest_partial_path.is_file():
            return AdapterEncodeResult(
                exit_code=res.exit_code,
                output_path=dest_partial_path,
                output_bytes=0,
                stderr=res.stderr.strip(),
                timed_out=res.timed_out,
            )
        with dest_partial_path.open("r+b") as fh:
            fh.flush()
            os.fsync(fh.fileno())
        return AdapterEncodeResult(
            exit_code=0,
            output_path=dest_partial_path,
            output_bytes=dest_partial_path.stat().st_size,
            stderr=res.stderr.strip(),
        )
