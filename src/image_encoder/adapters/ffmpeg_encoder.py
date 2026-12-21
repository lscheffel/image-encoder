"""Concrete FFmpeg (libaom-av1) still-image AVIF encoder adapter (ADR-010, TD-004)."""

from __future__ import annotations

import json
import os
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from image_encoder.adapters.process_utils import compute_executable_sha256, run_safe_process
from image_encoder.core.encoder.contracts import (
    AdapterEncodeResult,
    EncodeProfile,
    EncoderCapabilities,
    ToolIdentity,
)

_RGB_PIX_FMTS: frozenset[str] = frozenset(
    {"rgb24", "bgr24", "rgba", "bgra", "argb", "abgr", "rgb48le", "rgb48be", "pal8", "gray", "gray8"}
)
_RGB_COLOR_SPACES: frozenset[str] = frozenset({"gbr", "rgb"})
_SDR_COLOR_SPACES: frozenset[str] = frozenset(
    {"bt709", "bt470bg", "bt470m", "smpte170m", "fcc", "smpte240m"}
)
_HDR_TOKENS: frozenset[str] = frozenset(
    {
        "smpte2084",
        "arib-std-b67",
        "bt2020",
        "bt2020nc",
        "bt2020c",
        "bt2020-10",
        "bt2020-12",
        "ictcp",
        "smpte2085",
        "smpte428",
        "smpte431",
        "smpte432",
    }
)
_MISSING_TOKENS: frozenset[str] = frozenset({"", "unknown", "unspecified", "none"})


@dataclass(frozen=True)
class SourceColorInfo:
    """Minimal stream color metadata probed via ``ffprobe`` prior to encoding."""

    pix_fmt: str | None = None
    color_space: str | None = None
    color_primaries: str | None = None
    color_transfer: str | None = None
    color_range: str | None = None


def _norm_color_token(val: str | None) -> str | None:
    if val is None:
        return None
    tok = val.strip().lower()
    return None if tok in _MISSING_TOKENS else tok


def build_color_args(info: SourceColorInfo | None) -> tuple[list[str], list[str]]:
    """Return ``(vf_args, output_color_args)`` without inventing color spaces.

    Rules (TD-004):
    - ``info is None`` (no ffprobe): emit nothing.
    - Any HDR/BT.2020 tag: emit nothing (preserve fail-closed HDR handling).
    - Known explicit SDR YCbCr matrix: preserve exact source matrix/range and
      any explicitly declared SDR primaries/transfer tags.
    - RGB/GBR SDR source (e.g. PNG/BMP/TIFF): explicitly convert and tag
      ``bt709`` / ``tv`` (preserving any declared SDR primaries/transfer).
    - Untagged non-RGB source: emit nothing (never fabricate a color matrix).
    """
    if info is None:
        return [], []

    pf = _norm_color_token(info.pix_fmt) or ""
    cs = _norm_color_token(info.color_space)
    cp = _norm_color_token(info.color_primaries)
    ct = _norm_color_token(info.color_transfer)
    cr = _norm_color_token(info.color_range)

    if cs in _HDR_TOKENS or cp in _HDR_TOKENS or ct in _HDR_TOKENS:
        return [], []

    if cs in _SDR_COLOR_SPACES:
        out: list[str] = ["-colorspace", cs]
        if cp is not None:
            out.extend(["-color_primaries", cp])
        if ct is not None:
            out.extend(["-color_trc", ct])
        if cr in ("tv", "pc", "mpeg", "jpeg"):
            out.extend(["-color_range", "pc" if cr in ("pc", "jpeg") else "tv"])
        return [], out

    if cs in _RGB_COLOR_SPACES or (cs is None and pf in _RGB_PIX_FMTS):
        vf = [
            "-vf",
            "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int",
        ]
        out = ["-colorspace", "bt709", "-color_range", "tv"]
        if cp is not None:
            out.extend(["-color_primaries", cp])
        if ct is not None:
            out.extend(["-color_trc", ct])
        return vf, out

    return [], []


class FfmpegEncoderAdapter:
    """Wraps external ``ffmpeg`` binary using ``libaom-av1`` for AVIF output."""

    def __init__(
        self,
        *,
        executable: str | Path | None = None,
        ffprobe_executable: str | Path | None = None,
    ) -> None:
        self._explicit = str(executable) if executable is not None else None
        self._explicit_ffprobe = str(ffprobe_executable) if ffprobe_executable is not None else None
        self._cached_path: str | None = None

    def _resolve_path(self) -> str | None:
        if self._explicit is not None:
            p = Path(self._explicit)
            return str(p) if p.is_file() else shutil.which(self._explicit)
        return shutil.which("ffmpeg")

    def _resolve_ffprobe(self) -> str | None:
        if self._explicit_ffprobe is not None:
            p = Path(self._explicit_ffprobe)
            return str(p) if p.is_file() else shutil.which(self._explicit_ffprobe)
        ff = self._resolve_path()
        if ff:
            sibling = Path(ff).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
            if sibling.is_file():
                return str(sibling)
        return shutil.which("ffprobe")

    def _probe_source_color(self, source_path: Path) -> SourceColorInfo | None:
        ffprobe = self._resolve_ffprobe()
        if not ffprobe:
            return None
        res = run_safe_process(
            [
                ffprobe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=pix_fmt,color_space,color_primaries,color_transfer,color_range",
                "-of",
                "json",
                str(source_path),
            ],
            timeout_seconds=10.0,
        )
        if res.exit_code != 0:
            return None
        try:
            payload = json.loads(res.stdout)
        except json.JSONDecodeError:
            return None
        streams = payload.get("streams") or []
        if not streams:
            return None
        s = streams[0]
        return SourceColorInfo(
            pix_fmt=str(s["pix_fmt"]) if s.get("pix_fmt") else None,
            color_space=str(s["color_space"]) if s.get("color_space") else None,
            color_primaries=str(s["color_primaries"]) if s.get("color_primaries") else None,
            color_transfer=str(s["color_transfer"]) if s.get("color_transfer") else None,
            color_range=str(s["color_range"]) if s.get("color_range") else None,
        )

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
        vf_args, color_args = build_color_args(self._probe_source_color(source_path))
        cmd = [
            exe,
            "-v",
            "error",
            "-y",
            "-i",
            str(source_path),
            *vf_args,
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
            *color_args,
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
