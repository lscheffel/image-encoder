"""ExifTool metadata inspector with optional ``-stay_open`` session, locking, and recovery."""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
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

PROVIDER_ID = "exiftool_inspector"
PROVIDER_VERSION = "0.1.0"

EXIFTOOL_SUPPORTED_PROPERTIES = frozenset(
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
        "icc_profile_name",
        "is_motion_photo",
    }
)
EXIFTOOL_UNSUPPORTED_PROPERTIES = frozenset(
    {
        "decode_ok",
        "frame_count",
        "is_animated",
        "bit_depth",
        "is_hdr",
        "color_space",
        "compound_components_present",
    }
)
EXIFTOOL_FORMATS = frozenset(
    {"jpg", "jpeg", "png", "webp", "gif", "heic", "heif", "avif", "tif", "tiff", "bmp", "mov", "mp4"}
)


class ExifToolInspector:
    """Read-only metadata inspector backed by ExifTool (JSON mode, optional ``-stay_open``)."""

    def __init__(
        self,
        *,
        executable: str | None = None,
        stay_open: bool = False,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    ) -> None:
        self._exe = executable if executable is not None else shutil.which("exiftool")
        self._stay_open = stay_open
        self._timeout_s = timeout_s
        self._max_output_bytes = max_output_bytes
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[bytes] | None = None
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
            out = run_bounded_subprocess([self._exe, "-ver"], timeout_s=min(self._timeout_s, 10.0))
            if out.returncode == 0:
                self._tool_version = out.stdout.decode("utf-8", errors="replace").strip()
        except ProviderExecutionError:
            self._tool_version = None
        return self._tool_version

    def capabilities(self) -> ProviderCapabilities:
        ver = self._probe_version()
        avail: AvailabilityStatus = "available" if (self._exe and ver) else "unavailable"
        return ProviderCapabilities(
            provider_id=PROVIDER_ID,
            provider_version=PROVIDER_VERSION,
            tool_version=ver,
            supported_formats=EXIFTOOL_FORMATS if avail == "available" else frozenset(),
            supported_properties=EXIFTOOL_SUPPORTED_PROPERTIES if avail == "available" else frozenset(),
            unsupported_properties=EXIFTOOL_UNSUPPORTED_PROPERTIES,
            decode_capability="none",
            color_capability="icc_profile_name_only",
            bit_depth_capability="none",
            availability=avail,
        )

    def _start_stay_open(self) -> subprocess.Popen[bytes]:
        assert self._exe is not None
        return subprocess.Popen(
            [self._exe, "-stay_open", "True", "-@", "-"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            shell=False,
        )

    def _query_stay_open(self, path: Path) -> bytes:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._proc = self._start_stay_open()
            proc = self._proc
            assert proc.stdin is not None and proc.stdout is not None
            cmd_block = (
                f"-j\n-n\n-charset\nfilename=UTF8\n{path}\n-execute\n"
            ).encode()
            try:
                proc.stdin.write(cmd_block)
                proc.stdin.flush()
                chunks: list[bytes] = []
                total = 0
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        raise ProviderExecutionError("exiftool -stay_open closed unexpectedly")
                    if b"{ready}" in line:
                        break
                    total += len(line)
                    if total > self._max_output_bytes:
                        raise ProviderExecutionError("exiftool stdout exceeded bound")
                    chunks.append(line)
                return b"".join(chunks)
            except Exception:
                self.close()
                raise

    def close(self) -> None:
        """Cleanly terminate the persistent ``-stay_open`` ExifTool process if active."""
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin is not None and proc.poll() is None:
                proc.stdin.write(b"-stay_open\nFalse\n")
                proc.stdin.flush()
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
            proc.wait(timeout=5)

    def _query_json(self, path: Path) -> dict[str, Any]:
        if not self._exe:
            raise ProviderExecutionError("exiftool executable not found.")
        if self._stay_open:
            raw = self._query_stay_open(path)
        else:
            out = run_bounded_subprocess(
                [self._exe, "-j", "-n", "-charset", "filename=UTF8", str(path)],
                timeout_s=self._timeout_s,
                max_output_bytes=self._max_output_bytes,
            )
            if out.returncode != 0:
                stderr_txt = out.stderr.decode("utf-8", errors="replace").strip()
                raise ProviderExecutionError(f"exiftool exit {out.returncode}: {stderr_txt}")
            raw = out.stdout

        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ProviderExecutionError(f"Invalid exiftool JSON output: {exc}") from exc
        if not isinstance(parsed, list) or not parsed or not isinstance(parsed[0], dict):
            raise ProviderExecutionError("Unexpected exiftool JSON shape.")
        return parsed[0]

    def inspect(self, path: Path) -> MediaInspectionFact:
        """Inspect metadata read-only; returns empty supported_properties when unavailable."""
        ver = self._probe_version()
        if not self._exe or not ver:
            return MediaInspectionFact(
                inspector_name=PROVIDER_ID,
                inspector_version=PROVIDER_VERSION,
                supported_properties=frozenset(),
            )
        meta = self._query_json(path)
        supported: set[str] = set()

        fmt_raw = meta.get("FileType")
        fmt = str(fmt_raw).lower() if fmt_raw else None
        if fmt is not None:
            supported.add("format")

        w = meta.get("ImageWidth")
        h = meta.get("ImageHeight")
        width = int(w) if isinstance(w, (int, float)) else None
        height = int(h) if isinstance(h, (int, float)) else None
        if width is not None:
            supported.add("width")
        if height is not None:
            supported.add("height")

        orient_raw = meta.get("Orientation")
        if isinstance(orient_raw, int) and 1 <= orient_raw <= 8:
            exif_orient = orient_raw
            eff_orient = orient_raw
        else:
            exif_orient = 1
            eff_orient = 1
        supported.update({"exif_orientation", "effective_orientation"})

        dt_orig = meta.get("DateTimeOriginal")
        has_dt = bool(dt_orig)
        supported.add("has_exif_datetime_original")
        if has_dt:
            supported.add("exif_datetime_original")

        lat = meta.get("GPSLatitude")
        lon = meta.get("GPSLongitude")
        has_gps = lat is not None and lon is not None
        gps_summary = f"{lat},{lon}" if has_gps else None
        supported.add("has_gps")
        if has_gps:
            supported.add("gps_summary")

        icc_raw = meta.get("ProfileDescription") or meta.get("ColorSpace")
        icc_name: str | None = str(icc_raw) if icc_raw else None
        if icc_name is not None:
            supported.add("icc_profile_name")

        mp_flag = meta.get("MotionPhoto")
        is_motion = bool(mp_flag in (1, True, "1", "true"))
        supported.add("is_motion_photo")

        return MediaInspectionFact(
            inspector_name=f"{PROVIDER_ID}:{ver}",
            inspector_version=PROVIDER_VERSION,
            supported_properties=frozenset(supported),
            format=fmt,
            width=width,
            height=height,
            exif_orientation=exif_orient,
            effective_orientation=eff_orient,
            has_exif_datetime_original=has_dt,
            exif_datetime_original=str(dt_orig) if has_dt else None,
            has_gps=has_gps,
            gps_summary=gps_summary,
            icc_profile_name=icc_name,
            is_motion_photo=is_motion,
            size_bytes=path.stat().st_size if path.is_file() else None,
        )
