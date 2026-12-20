"""FFmpeg-based objective perceptual metric provider (SSIM, PSNR, optional XPSNR — Phase 5B).

Implements ``PerceptualMetricProvider`` using zero mandatory Python dependencies.
Design invariants:
- Runtime filter detection via ``ffmpeg -hide_banner -filters`` (never infers ``xpsnr`` from version).
- Common measurement domain: ``yuv444p`` (8-bit YCbCr) so 4:2:0 chroma subsampling loss
  against a higher-fidelity RGB/4:4:4 reference is measurable (reference is NEVER downsampled to 4:2:0).
- Zero automatic resize, crop, or geometric alignment to mask differences.
- Partial results supported: absent or failing ``xpsnr`` never discards valid ``ssim``/``psnr``.
- Read-only inputs; strict RFC 8259 finite floats (``inf`` lossless PSNR capped at ``99.99`` dB).
"""

from __future__ import annotations

import json
import math
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from image_encoder.adapters.process_utils import compute_executable_sha256, run_safe_process
from image_encoder.core.encoder.contracts import ToolIdentity

PSNR_LOSSLESS_CAP_DB = 99.99
COMMON_MEASUREMENT_PIX_FMT = "yuv444p"


@dataclass(frozen=True)
class StreamProbeInfo:
    """Minimal stream properties verified before pixel-domain comparison."""

    width: int | None = None
    height: int | None = None
    pix_fmt: str | None = None
    color_range: str | None = None
    color_space: str | None = None
    color_primaries: str | None = None
    color_transfer: str | None = None
    nb_frames: int | None = None


@dataclass
class PerceptualDiagnostics:
    """Structured availability and alignment diagnostics from the last comparison."""

    measurement_domain: str = COMMON_MEASUREMENT_PIX_FMT
    available_filters: dict[str, bool] = field(default_factory=dict)
    unavailable_metrics: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    original_stream: dict[str, Any] = field(default_factory=dict)
    candidate_stream: dict[str, Any] = field(default_factory=dict)
    exact_match_psnr_capped: bool = False


def _parse_float_or_cap(raw: str, *, cap: float | None = None) -> float | None:
    token = raw.strip().lower()
    if token in ("inf", "+inf", "infinity", "+infinity"):
        return cap
    try:
        val = float(token)
    except ValueError:
        return None
    if math.isnan(val) or math.isinf(val):
        return cap if (cap is not None and math.isinf(val)) else None
    return val


def _parse_ssim(stderr: str) -> dict[str, float]:
    out: dict[str, float] = {}
    match = re.search(
        r"SSIM\s+Y:([0-9.]+)\s+\([^)]*\)\s+U:([0-9.]+)\s+\([^)]*\)\s+"
        r"V:([0-9.]+)\s+\([^)]*\)\s+All:([0-9.]+)",
        stderr,
    )
    if match:
        out["ssim_y"] = float(match.group(1))
        out["ssim_u"] = float(match.group(2))
        out["ssim_v"] = float(match.group(3))
        out["ssim_all"] = float(match.group(4))
    return out


def _parse_psnr(stderr: str) -> tuple[dict[str, float], bool]:
    out: dict[str, float] = {}
    capped = False
    match = re.search(
        r"PSNR\s+y:([^\s]+)\s+u:([^\s]+)\s+v:([^\s]+)\s+average:([^\s]+)",
        stderr,
    )
    if not match:
        return out, capped
    mapping = [
        ("psnr_y_db", match.group(1)),
        ("psnr_u_db", match.group(2)),
        ("psnr_v_db", match.group(3)),
        ("psnr_avg_db", match.group(4)),
    ]
    for key, raw in mapping:
        if raw.strip().lower() in ("inf", "+inf", "infinity"):
            capped = True
        val = _parse_float_or_cap(raw, cap=PSNR_LOSSLESS_CAP_DB)
        if val is not None:
            out[key] = val
    return out, capped


def _parse_xpsnr(stderr: str) -> tuple[dict[str, float], bool]:
    out: dict[str, float] = {}
    capped = False
    match = re.search(
        r"XPSNR\s+y:\s*([^\s]+)\s+u:\s*([^\s]+)\s+v:\s*([^\s]+)",
        stderr,
        re.IGNORECASE,
    )
    if not match:
        return out, capped
    vals: list[float] = []
    for key, raw in [
        ("xpsnr_y_db", match.group(1)),
        ("xpsnr_u_db", match.group(2)),
        ("xpsnr_v_db", match.group(3)),
    ]:
        if raw.strip().lower() in ("inf", "+inf", "infinity"):
            capped = True
        val = _parse_float_or_cap(raw, cap=PSNR_LOSSLESS_CAP_DB)
        if val is not None:
            out[key] = val
            vals.append(val)
    if vals:
        out["xpsnr_min_db"] = min(vals)
        out["xpsnr_avg_db"] = sum(vals) / len(vals)
    return out, capped


class FfmpegPerceptualMetricProvider:
    """Zero-dep FFmpeg perceptual metric provider implementing ``PerceptualMetricProvider``."""

    def __init__(
        self,
        *,
        ffmpeg_executable: str | Path | None = None,
        ffprobe_executable: str | Path | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._explicit_ffmpeg = str(ffmpeg_executable) if ffmpeg_executable is not None else None
        self._explicit_ffprobe = str(ffprobe_executable) if ffprobe_executable is not None else None
        self._timeout_seconds = timeout_seconds
        self._detected_version: str | None = None
        self._detected_filters: dict[str, bool] | None = None
        self.last_diagnostics = PerceptualDiagnostics()

    def _resolve_ffmpeg(self) -> str | None:
        if self._explicit_ffmpeg is not None:
            p = Path(self._explicit_ffmpeg)
            return str(p) if p.is_file() else shutil.which(self._explicit_ffmpeg)
        return shutil.which("ffmpeg")

    def _resolve_ffprobe(self) -> str | None:
        if self._explicit_ffprobe is not None:
            p = Path(self._explicit_ffprobe)
            return str(p) if p.is_file() else shutil.which(self._explicit_ffprobe)
        return shutil.which("ffprobe")

    @property
    def name(self) -> str:
        return "ffmpeg_perceptual"

    @property
    def version(self) -> str:
        if self._detected_version is None:
            ident = self.detect()
            self._detected_version = ident.version if ident is not None else "unavailable"
        return self._detected_version

    def detect_filters(self) -> dict[str, bool]:
        """Detect actual compiled filters in runtime via ``ffmpeg -hide_banner -filters``."""
        if self._detected_filters is not None:
            return dict(self._detected_filters)
        exe = self._resolve_ffmpeg()
        if not exe:
            self._detected_filters = {"ssim": False, "psnr": False, "xpsnr": False}
            return dict(self._detected_filters)
        res = run_safe_process([exe, "-hide_banner", "-filters"], timeout_seconds=10.0)
        text = res.stdout if res.exit_code == 0 else ""
        caps = {
            "ssim": bool(re.search(r"\bssim\b", text)),
            "psnr": bool(re.search(r"\bpsnr\b", text)),
            "xpsnr": bool(re.search(r"\bxpsnr\b", text)),
        }
        self._detected_filters = caps
        return dict(caps)

    def detect(self) -> ToolIdentity | None:
        exe = self._resolve_ffmpeg()
        if not exe:
            return None
        res = run_safe_process([exe, "-version"], timeout_seconds=10.0)
        if res.exit_code != 0:
            return None
        first_line = (res.stdout.splitlines() or ["unknown"])[0]
        match = re.search(r"ffmpeg version\s+([^\s]+)", first_line)
        ver = match.group(1) if match else first_line.strip()
        self._detected_version = ver
        filters = self.detect_filters()
        return ToolIdentity(
            tool_id="ffmpeg_perceptual",
            binary_name=Path(exe).name,
            version=ver,
            executable_sha256=compute_executable_sha256(exe),
            capabilities={"filters": filters, "measurement_domain": COMMON_MEASUREMENT_PIX_FMT},
        )

    def _probe_stream(self, path: Path) -> StreamProbeInfo | None:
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
                "stream=width,height,pix_fmt,color_range,color_space,color_primaries,color_transfer,nb_frames",
                "-of",
                "json",
                str(path),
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
        raw_frames = s.get("nb_frames")
        nb_frames: int | None = None
        if isinstance(raw_frames, str) and raw_frames.isdigit():
            nb_frames = int(raw_frames)
        elif isinstance(raw_frames, int):
            nb_frames = raw_frames
        return StreamProbeInfo(
            width=int(s["width"]) if s.get("width") is not None else None,
            height=int(s["height"]) if s.get("height") is not None else None,
            pix_fmt=str(s["pix_fmt"]) if s.get("pix_fmt") else None,
            color_range=str(s["color_range"]) if s.get("color_range") else None,
            color_space=str(s["color_space"]) if s.get("color_space") else None,
            color_primaries=str(s["color_primaries"]) if s.get("color_primaries") else None,
            color_transfer=str(s["color_transfer"]) if s.get("color_transfer") else None,
            nb_frames=nb_frames,
        )

    def _run_pair_filter(
        self,
        *,
        ffmpeg_exe: str,
        original_path: Path,
        candidate_path: Path,
        filter_expr: str,
    ) -> tuple[int, str, bool]:
        graph = (
            f"[0:v]format={COMMON_MEASUREMENT_PIX_FMT}[ref];"
            f"[1:v]format={COMMON_MEASUREMENT_PIX_FMT}[dist];"
            f"[dist][ref]{filter_expr}"
        )
        cmd = [
            ffmpeg_exe,
            "-hide_banner",
            "-nostats",
            "-v",
            "info",
            "-i",
            str(original_path),
            "-i",
            str(candidate_path),
            "-lavfi",
            graph,
            "-frames:v",
            "1",
            "-f",
            "null",
            "-",
        ]
        res = run_safe_process(cmd, timeout_seconds=self._timeout_seconds)
        return res.exit_code, res.stderr, res.timed_out

    def compare(self, original_path: Path, candidate_path: Path) -> dict[str, float]:
        """Compare two still images in a common ``yuv444p`` domain (read-only)."""
        diag = PerceptualDiagnostics()
        self.last_diagnostics = diag
        ffmpeg_exe = self._resolve_ffmpeg()
        if not ffmpeg_exe:
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.warnings.append("ffmpeg_executable_not_found")
            return {}
        if not original_path.is_file() or not candidate_path.is_file():
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.warnings.append("input_file_missing")
            return {}

        filters = self.detect_filters()
        diag.available_filters = dict(filters)

        orig_info = self._probe_stream(original_path)
        cand_info = self._probe_stream(candidate_path)
        if orig_info is None or cand_info is None:
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.warnings.append("ffprobe_stream_unreadable")
            return {}
        diag.original_stream = {
            "width": orig_info.width,
            "height": orig_info.height,
            "pix_fmt": orig_info.pix_fmt,
            "color_range": orig_info.color_range,
            "color_space": orig_info.color_space,
            "color_primaries": orig_info.color_primaries,
            "color_transfer": orig_info.color_transfer,
            "nb_frames": orig_info.nb_frames,
        }
        diag.candidate_stream = {
            "width": cand_info.width,
            "height": cand_info.height,
            "pix_fmt": cand_info.pix_fmt,
            "color_range": cand_info.color_range,
            "color_space": cand_info.color_space,
            "color_primaries": cand_info.color_primaries,
            "color_transfer": cand_info.color_transfer,
            "nb_frames": cand_info.nb_frames,
        }

        # Strict alignment guard: NO automatic resize/crop/alignment.
        if (
            orig_info.width is None
            or orig_info.height is None
            or orig_info.width != cand_info.width
            or orig_info.height != cand_info.height
        ):
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.warnings.append("dimension_mismatch")
            return {}

        if (
            orig_info.color_range
            and cand_info.color_range
            and orig_info.color_range != cand_info.color_range
        ):
            diag.warnings.append(
                f"color_range_differs:{orig_info.color_range}->{cand_info.color_range}"
            )

        metrics: dict[str, float] = {}

        if filters.get("ssim"):
            rc, stderr, timed_out = self._run_pair_filter(
                ffmpeg_exe=ffmpeg_exe,
                original_path=original_path,
                candidate_path=candidate_path,
                filter_expr="ssim",
            )
            parsed = _parse_ssim(stderr) if (rc == 0 and not timed_out) else {}
            if parsed:
                metrics.update(parsed)
            else:
                diag.unavailable_metrics.append("ssim")
                diag.warnings.append("ssim_timeout" if timed_out else "ssim_failed")
        else:
            diag.unavailable_metrics.append("ssim")

        if filters.get("psnr"):
            rc, stderr, timed_out = self._run_pair_filter(
                ffmpeg_exe=ffmpeg_exe,
                original_path=original_path,
                candidate_path=candidate_path,
                filter_expr="psnr",
            )
            parsed, capped = _parse_psnr(stderr) if (rc == 0 and not timed_out) else ({}, False)
            if parsed:
                metrics.update(parsed)
                if capped:
                    diag.exact_match_psnr_capped = True
            else:
                diag.unavailable_metrics.append("psnr")
                diag.warnings.append("psnr_timeout" if timed_out else "psnr_failed")
        else:
            diag.unavailable_metrics.append("psnr")

        if filters.get("xpsnr"):
            rc, stderr, timed_out = self._run_pair_filter(
                ffmpeg_exe=ffmpeg_exe,
                original_path=original_path,
                candidate_path=candidate_path,
                filter_expr="xpsnr",
            )
            parsed, capped = _parse_xpsnr(stderr) if (rc == 0 and not timed_out) else ({}, False)
            if parsed:
                metrics.update(parsed)
                if capped:
                    diag.exact_match_psnr_capped = True
            else:
                diag.unavailable_metrics.append("xpsnr")
                diag.warnings.append("xpsnr_timeout" if timed_out else "xpsnr_failed")
        else:
            diag.unavailable_metrics.append("xpsnr")

        return metrics
