"""Full-decode verification inspector backed by FFmpeg null-sink (Phase 4B.5)."""

from __future__ import annotations

import shutil
from pathlib import Path

from image_encoder.core.quality_gate.contracts import MediaInspectionFact
from image_encoder.core.quality_gate.providers.base import (
    DEFAULT_MAX_OUTPUT_BYTES,
    DEFAULT_TIMEOUT_S,
    AvailabilityStatus,
    ProviderCapabilities,
    ProviderExecutionError,
    run_bounded_subprocess,
)

PROVIDER_ID = "ffmpeg_decode_inspector"
PROVIDER_VERSION = "0.1.0"

DECODE_SUPPORTED_PROPERTIES = frozenset({"decode_ok"})
DECODE_UNSUPPORTED_PROPERTIES = frozenset(
    {
        "format",
        "width",
        "height",
        "exif_orientation",
        "effective_orientation",
        "has_exif_datetime_original",
        "exif_datetime_original",
        "has_gps",
        "gps_summary",
        "bit_depth",
        "is_hdr",
        "color_space",
        "icc_profile_name",
        "frame_count",
        "is_animated",
        "is_motion_photo",
        "compound_components_present",
    }
)
DECODE_FORMATS = frozenset(
    {"jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff", "heic", "heif", "avif", "mov", "mp4"}
)


class FFmpegDecodeInspector:
    """Verifies full media decode integrity via ``ffmpeg -v error -xerror -i <path> -f null -``."""

    def __init__(
        self,
        *,
        executable: str | None = None,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    ) -> None:
        self._exe = executable if executable is not None else shutil.which("ffmpeg")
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
            supported_formats=DECODE_FORMATS if avail == "available" else frozenset(),
            supported_properties=DECODE_SUPPORTED_PROPERTIES if avail == "available" else frozenset(),
            unsupported_properties=DECODE_UNSUPPORTED_PROPERTIES,
            decode_capability="full_decode_null_sink",
            color_capability="none",
            bit_depth_capability="none",
            availability=avail,
        )

    def inspect(self, path: Path) -> MediaInspectionFact:
        """Decode the full stream/image to null sink; returns ``decode_ok=False`` on corruption."""
        ver = self._probe_version()
        if not self._exe or not ver:
            return MediaInspectionFact(
                inspector_name=PROVIDER_ID,
                inspector_version=PROVIDER_VERSION,
                supported_properties=frozenset(),
            )
        out = run_bounded_subprocess(
            [self._exe, "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-"],
            timeout_s=self._timeout_s,
            max_output_bytes=self._max_output_bytes,
        )
        decode_ok = out.returncode == 0 and len(out.stderr.strip()) == 0
        return MediaInspectionFact(
            inspector_name=f"{PROVIDER_ID}:{ver}",
            inspector_version=PROVIDER_VERSION,
            supported_properties=frozenset({"decode_ok"}),
            decode_ok=decode_ok,
            size_bytes=path.stat().st_size if path.is_file() else None,
        )
