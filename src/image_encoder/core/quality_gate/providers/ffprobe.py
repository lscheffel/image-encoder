"""FFprobe container/stream/color-characteristics inspector (Phase 4B.5)."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from image_encoder.core.quality_gate.contracts import MediaInspectionFact
from image_encoder.core.quality_gate.providers.base import (
    DEFAULT_MAX_OUTPUT_BYTES,
    DEFAULT_TIMEOUT_S,
    AvailabilityStatus,
    ProviderCapabilities,
    ProviderExecutionError,
    run_bounded_subprocess,
)

PROVIDER_ID = "ffprobe_inspector"
PROVIDER_VERSION = "0.1.0"

HDR_TRANSFERS = frozenset({"smpte2084", "arib-std-b67"})
_PIX_FMT_BITS_RE = re.compile(r"(\d+)(?:le|be)$")

FFPROBE_SUPPORTED_PROPERTIES = frozenset(
    {
        "format",
        "width",
        "height",
        "frame_count",
        "is_animated",
        "bit_depth",
        "color_space",
        "is_hdr",
    }
)
FFPROBE_UNSUPPORTED_PROPERTIES = frozenset(
    {
        "decode_ok",
        "exif_orientation",
        "effective_orientation",
        "has_exif_datetime_original",
        "exif_datetime_original",
        "has_gps",
        "gps_summary",
        "icc_profile_name",
        "is_motion_photo",
        "compound_components_present",
    }
)
FFPROBE_FORMATS = frozenset(
    {"jpg", "jpeg", "png", "webp", "gif", "heic", "heif", "avif", "tif", "tiff", "bmp", "mov", "mp4"}
)


def _infer_bit_depth(stream: dict[str, Any]) -> int | None:
    bprs = stream.get("bits_per_raw_sample")
    if bprs is not None:
        try:
            val = int(bprs)
            if val > 0:
                return val
        except (ValueError, TypeError):
            pass
    pix_fmt = str(stream.get("pix_fmt") or "")
    m = _PIX_FMT_BITS_RE.search(pix_fmt)
    if m:
        bits = int(m.group(1))
        if bits in (8, 10, 12, 16):
            return bits
    if pix_fmt in ("yuv420p", "yuvj420p", "yuv422p", "yuvj422p", "yuv444p", "yuvj444p", "rgb24", "rgba"):
        return 8
    return None


class FFprobeInspector:
    """Read-only container, stream, frame-count, bit-depth, and NCLX color inspector."""

    def __init__(
        self,
        *,
        executable: str | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    ) -> None:
        self._exe = executable if executable is not None else shutil.which("ffprobe")
        self._timeout_s = timeout_s
        self._max_output_bytes = max_output_bytes
        self._tool_version: str | None = None
        self._probed = False

    @property
    def name(self) -> str:
        return PROVIDER_ID

    @property
    def version(self) -> str:
        return PROVIDER_VERSION

    def _probe_version(self) -> str | None:
        if self._probed:
            return self._tool_version
        self._probed = True
        if not self._exe:
            return None
        try:
            out = run_bounded_subprocess([self._exe, "-version"], timeout_s=min(self._timeout_s, 10.0))
            if out.returncode == 0:
                first_line = out.stdout.decode("utf-8", errors="replace").splitlines()[0]
                self._tool_version = first_line.strip()
        except (ProviderExecutionError, IndexError):
            self._tool_version = None
        return self._tool_version

    def capabilities(self) -> ProviderCapabilities:
        ver = self._probe_version()
        avail: AvailabilityStatus = "available" if (self._exe and ver) else "unavailable"
        return ProviderCapabilities(
            provider_id=PROVIDER_ID,
            provider_version=PROVIDER_VERSION,
            tool_version=ver,
            supported_formats=FFPROBE_FORMATS if avail == "available" else frozenset(),
            supported_properties=FFPROBE_SUPPORTED_PROPERTIES if avail == "available" else frozenset(),
            unsupported_properties=FFPROBE_UNSUPPORTED_PROPERTIES,
            decode_capability="container_probe_only",
            color_capability="nclx_stream_tags_when_present",
            bit_depth_capability="bits_per_raw_sample_or_pix_fmt",
            availability=avail,
        )

    def inspect(self, path: Path) -> MediaInspectionFact:
        """Probe container/stream metadata via ffprobe JSON output."""
        ver = self._probe_version()
        if not self._exe or not ver:
            return MediaInspectionFact(
                inspector_name=PROVIDER_ID,
                inspector_version=PROVIDER_VERSION,
                supported_properties=frozenset(),
            )
        out = run_bounded_subprocess(
            [
                self._exe,
                "-v", "error",
                "-print_format", "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            timeout_s=self._timeout_s,
            max_output_bytes=self._max_output_bytes,
        )
        if out.returncode != 0:
            stderr_txt = out.stderr.decode("utf-8", errors="replace").strip()
            raise ProviderExecutionError(f"ffprobe exit {out.returncode}: {stderr_txt}")
        try:
            data = json.loads(out.stdout.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderExecutionError(f"Invalid ffprobe JSON output: {exc}") from exc

        streams = data.get("streams") or []
        fmt_info = data.get("format") or {}
        video_streams = [s for s in streams if s.get("codec_type") == "video"]
        primary = video_streams[0] if video_streams else None

        supported: set[str] = set()
        fmt_name = str(fmt_info.get("format_name") or "").split(",")[0] or None
        if fmt_name:
            supported.add("format")

        width: int | None = None
        height: int | None = None
        frame_count: int | None = None
        is_animated: bool | None = None
        bit_depth: int | None = None
        color_space: str | None = None
        is_hdr: bool | None = None

        if primary is not None:
            if isinstance(primary.get("width"), int):
                width = primary["width"]
                supported.add("width")
            if isinstance(primary.get("height"), int):
                height = primary["height"]
                supported.add("height")

            nb_frames = primary.get("nb_frames")
            if nb_frames is not None:
                try:
                    frame_count = int(nb_frames)
                    is_animated = frame_count > 1
                    supported.update({"frame_count", "is_animated"})
                except (ValueError, TypeError):
                    pass

            bit_depth = _infer_bit_depth(primary)
            if bit_depth is not None:
                supported.add("bit_depth")

            transfer = str(primary.get("color_transfer") or "").lower()
            primaries = str(primary.get("color_primaries") or "").lower()
            cspace = str(primary.get("color_space") or "").lower()
            if cspace or primaries or transfer:
                color_space = (
                    f"space={cspace or 'unk'};"
                    f"primaries={primaries or 'unk'};"
                    f"transfer={transfer or 'unk'}"
                )
                supported.add("color_space")
            if transfer:
                is_hdr = transfer in HDR_TRANSFERS
                supported.add("is_hdr")

        return MediaInspectionFact(
            inspector_name=f"{PROVIDER_ID}:{ver}",
            inspector_version=PROVIDER_VERSION,
            supported_properties=frozenset(supported),
            format=fmt_name,
            width=width,
            height=height,
            frame_count=frame_count,
            is_animated=is_animated,
            bit_depth=bit_depth,
            color_space=color_space,
            is_hdr=is_hdr,
            size_bytes=path.stat().st_size if path.is_file() else None,
        )
