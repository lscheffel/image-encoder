"""FFmpeg-based objective perceptual metric provider (SSIM, PSNR, optional XPSNR — Phase 5B).

Implements ``PerceptualMetricProvider`` with zero mandatory Python dependencies.
Contract invariants (Rev. 2 — post independent adjudication):
- Filter input order follows official FFmpeg contracts:
  - ``xpsnr``: ``[ref][dist]xpsnr`` (first input = reference, second = distorted candidate).
  - ``ssim`` / ``psnr``: ``[dist][ref]ssim`` / ``[dist][ref]psnr``.
- Explicit canonical SDR measurement domain: ``yuv444p``, full-range (``out_range=pc``),
  ``bt709`` matrix via ``scale=flags=accurate_rnd+full_chroma_int,format=yuv444p`` so
  4:2:0 vs 4:4:4 chroma subsampling loss is faithfully measured without downsampling reference.
- Strict static single-frame preflight using ``ffprobe -count_frames`` (rejects animated GIF/APNG,
  multipage TIFF, video, or unreadable frame count — never silently evaluates only frame 0).
- Explicit incompatible color primaries/transfer rejection (e.g. HDR/BT.2020 vs SDR).
- Conservative XPSNR primary metric: ``xpsnr_min_db = min(Y, U, V)`` alongside per-plane values
  and complementary arithmetic mean ``xpsnr_plane_mean_db``.
- Independent lossless-cap markers (``psnr_capped``, ``xpsnr_capped``) so capped ``99.99 dB``
  values are never confused with measured points on a rate-distortion curve.
- Pins both FFmpeg AND FFprobe executable SHA-256 and version in ``detect()``.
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
COMMON_COLOR_RANGE = "pc"
COMMON_COLOR_MATRIX = "bt709"
RGB_LIKE_PIX_FMTS: frozenset[str] = frozenset(
    {"rgb24", "bgr24", "rgba", "bgra", "argb", "abgr", "rgb48le", "rgb48be", "pal8", "gray", "gray8"}
)
HDR_TRANSFER_OR_PRIMARIES: frozenset[str] = frozenset(
    {"smpte2084", "arib-std-b67", "bt2020", "bt2020nc", "bt2020c", "bt2020-10", "bt2020-12"}
)


@dataclass(frozen=True)
class StreamProbeInfo:
    """Verified stream metadata and counted frame count prior to pixel comparison."""

    width: int | None = None
    height: int | None = None
    pix_fmt: str | None = None
    color_range: str | None = None
    color_space: str | None = None
    color_primaries: str | None = None
    color_transfer: str | None = None
    nb_frames: int | None = None
    nb_read_frames: int | None = None

    @property
    def effective_frame_count(self) -> int | None:
        if self.nb_read_frames is not None:
            return self.nb_read_frames
        return self.nb_frames


@dataclass
class PerceptualDiagnostics:
    """Structured availability, color normalization, and cap diagnostics."""

    measurement_domain: str = COMMON_MEASUREMENT_PIX_FMT
    color_normalization: str = f"scale:out_range={COMMON_COLOR_RANGE}:out_color_matrix={COMMON_COLOR_MATRIX}"
    available_filters: dict[str, bool] = field(default_factory=dict)
    unavailable_metrics: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    original_stream: dict[str, Any] = field(default_factory=dict)
    candidate_stream: dict[str, Any] = field(default_factory=dict)
    psnr_capped: bool = False
    xpsnr_capped: bool = False
    ffmpeg_version: str | None = None
    ffmpeg_sha256: str | None = None
    ffprobe_version: str | None = None
    ffprobe_sha256: str | None = None

    def to_warning_tokens(self) -> list[str]:
        tokens: list[str] = [f"perceptual_domain:{self.measurement_domain}"]
        if self.psnr_capped:
            tokens.append("perceptual_psnr_lossless_capped")
        if self.xpsnr_capped:
            tokens.append("perceptual_xpsnr_lossless_capped")
        if self.unavailable_metrics:
            tokens.append(f"perceptual_unavailable:{','.join(self.unavailable_metrics)}")
        tokens.extend(f"perceptual:{w}" for w in self.warnings)
        return tokens


def _infer_input_range(info: StreamProbeInfo) -> str:
    if info.color_range in ("pc", "jpeg"):
        return "pc"
    if info.color_range in ("tv", "mpeg"):
        return "tv"
    pf = (info.pix_fmt or "").lower()
    if pf.startswith("yuvj") or pf in RGB_LIKE_PIX_FMTS:
        return "pc"
    return "tv"


def _parse_float_or_cap(raw: str, *, cap: float | None = None) -> tuple[float | None, bool]:
    token = raw.strip().lower()
    if token in ("inf", "+inf", "infinity", "+infinity"):
        return cap, True
    try:
        val = float(token)
    except ValueError:
        return None, False
    if math.isnan(val):
        return None, False
    if math.isinf(val):
        return cap, True
    return val, False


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
    for key, raw in [
        ("psnr_y_db", match.group(1)),
        ("psnr_u_db", match.group(2)),
        ("psnr_v_db", match.group(3)),
        ("psnr_avg_db", match.group(4)),
    ]:
        val, was_capped = _parse_float_or_cap(raw, cap=PSNR_LOSSLESS_CAP_DB)
        if was_capped:
            capped = True
        if val is not None:
            out[key] = val
    if capped:
        out["psnr_lossless_capped"] = 1.0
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
        val, was_capped = _parse_float_or_cap(raw, cap=PSNR_LOSSLESS_CAP_DB)
        if was_capped:
            capped = True
        if val is not None:
            out[key] = val
            vals.append(val)
    if vals:
        out["xpsnr_min_db"] = min(vals)  # Conservative primary metric per FFmpeg XPSNR guidance.
        out["xpsnr_plane_mean_db"] = sum(vals) / len(vals)  # Complementary arithmetic mean.
    if capped:
        out["xpsnr_lossless_capped"] = 1.0
    return out, capped


def build_filter_graph(
    *,
    filter_expr: str,
    orig_in_range: str,
    cand_in_range: str,
) -> str:
    """Build explicit normalized ``yuv444p`` filtergraph respecting per-filter input order.

    - ``xpsnr`` expects ``[ref][dist]xpsnr`` (official FFmpeg contract).
    - ``ssim`` and ``psnr`` expect ``[dist][ref]<filter>``.
    """
    ref_norm = (
        f"[0:v]scale=in_range={orig_in_range}:out_range={COMMON_COLOR_RANGE}"
        f":out_color_matrix={COMMON_COLOR_MATRIX}:flags=accurate_rnd+full_chroma_int,"
        f"format={COMMON_MEASUREMENT_PIX_FMT}[ref]"
    )
    dist_norm = (
        f"[1:v]scale=in_range={cand_in_range}:out_range={COMMON_COLOR_RANGE}"
        f":out_color_matrix={COMMON_COLOR_MATRIX}:flags=accurate_rnd+full_chroma_int,"
        f"format={COMMON_MEASUREMENT_PIX_FMT}[dist]"
    )
    if filter_expr == "xpsnr":
        return f"{ref_norm};{dist_norm};[ref][dist]xpsnr"
    return f"{ref_norm};{dist_norm};[dist][ref]{filter_expr}"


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

    def _probe_tool_version(self, exe: str, pattern: str) -> str | None:
        res = run_safe_process([exe, "-version"], timeout_seconds=10.0)
        if res.exit_code != 0:
            return None
        first_line = (res.stdout.splitlines() or ["unknown"])[0]
        match = re.search(pattern, first_line)
        return match.group(1) if match else first_line.strip()

    def detect(self) -> ToolIdentity | None:
        """Detect and pin BOTH ``ffmpeg`` AND ``ffprobe`` (required for alignment preflight)."""
        ffmpeg_exe = self._resolve_ffmpeg()
        ffprobe_exe = self._resolve_ffprobe()
        if not ffmpeg_exe or not ffprobe_exe:
            return None
        ffmpeg_ver = self._probe_tool_version(ffmpeg_exe, r"ffmpeg version\s+([^\s]+)")
        ffprobe_ver = self._probe_tool_version(ffprobe_exe, r"ffprobe version\s+([^\s]+)")
        if not ffmpeg_ver or not ffprobe_ver:
            return None
        self._detected_version = ffmpeg_ver
        filters = self.detect_filters()
        return ToolIdentity(
            tool_id="ffmpeg_perceptual",
            binary_name=Path(ffmpeg_exe).name,
            version=ffmpeg_ver,
            executable_sha256=compute_executable_sha256(ffmpeg_exe),
            capabilities={
                "filters": filters,
                "measurement_domain": COMMON_MEASUREMENT_PIX_FMT,
                "color_range": COMMON_COLOR_RANGE,
                "color_matrix": COMMON_COLOR_MATRIX,
                "ffprobe_binary": Path(ffprobe_exe).name,
                "ffprobe_version": ffprobe_ver,
                "ffprobe_sha256": compute_executable_sha256(ffprobe_exe),
            },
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
                "-count_frames",
                "-show_entries",
                (
                    "stream=width,height,pix_fmt,color_range,color_space,"
                    "color_primaries,color_transfer,nb_frames,nb_read_frames"
                ),
                "-of",
                "json",
                str(path),
            ],
            timeout_seconds=15.0,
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

        def _parse_int(val: Any) -> int | None:
            if isinstance(val, int):
                return val
            if isinstance(val, str) and val.isdigit():
                return int(val)
            return None

        return StreamProbeInfo(
            width=_parse_int(s.get("width")),
            height=_parse_int(s.get("height")),
            pix_fmt=str(s["pix_fmt"]) if s.get("pix_fmt") else None,
            color_range=str(s["color_range"]) if s.get("color_range") else None,
            color_space=str(s["color_space"]) if s.get("color_space") else None,
            color_primaries=str(s["color_primaries"]) if s.get("color_primaries") else None,
            color_transfer=str(s["color_transfer"]) if s.get("color_transfer") else None,
            nb_frames=_parse_int(s.get("nb_frames")),
            nb_read_frames=_parse_int(s.get("nb_read_frames")),
        )

    def _run_pair_filter(
        self,
        *,
        ffmpeg_exe: str,
        original_path: Path,
        candidate_path: Path,
        filter_expr: str,
        orig_in_range: str,
        cand_in_range: str,
    ) -> tuple[int, str, bool]:
        graph = build_filter_graph(
            filter_expr=filter_expr,
            orig_in_range=orig_in_range,
            cand_in_range=cand_in_range,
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

    def _validate_color_compatibility(
        self,
        orig_info: StreamProbeInfo,
        cand_info: StreamProbeInfo,
        diag: PerceptualDiagnostics,
    ) -> bool:
        for attr, label in (
            ("color_primaries", "color_primaries"),
            ("color_transfer", "color_transfer"),
        ):
            o_val = (getattr(orig_info, attr) or "").lower()
            c_val = (getattr(cand_info, attr) or "").lower()
            if o_val in HDR_TRANSFER_OR_PRIMARIES or c_val in HDR_TRANSFER_OR_PRIMARIES:
                diag.warnings.append(f"unsupported_hdr_{label}:{o_val}->{c_val}")
                return False
            if (
                o_val
                and c_val
                and o_val != "unknown"
                and c_val != "unknown"
                and o_val != c_val
            ):
                diag.warnings.append(f"incompatible_{label}:{o_val}->{c_val}")
                return False
        return True

    def compare(self, original_path: Path, candidate_path: Path) -> dict[str, float]:
        """Compare two verified single-frame SDR images in canonical ``yuv444p`` full-range."""
        diag = PerceptualDiagnostics()
        self.last_diagnostics = diag
        ffmpeg_exe = self._resolve_ffmpeg()
        ffprobe_exe = self._resolve_ffprobe()
        if not ffmpeg_exe:
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.warnings.append("ffmpeg_executable_not_found")
            return {}
        if not ffprobe_exe:
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.warnings.append("ffprobe_executable_not_found")
            return {}
        if not original_path.is_file() or not candidate_path.is_file():
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.warnings.append("input_file_missing")
            return {}

        ident = self.detect()
        if ident is not None:
            diag.ffmpeg_version = ident.version
            diag.ffmpeg_sha256 = ident.executable_sha256
            diag.ffprobe_version = str(ident.capabilities.get("ffprobe_version") or "")
            diag.ffprobe_sha256 = ident.capabilities.get("ffprobe_sha256")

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
            "frame_count": orig_info.effective_frame_count,
        }
        diag.candidate_stream = {
            "width": cand_info.width,
            "height": cand_info.height,
            "pix_fmt": cand_info.pix_fmt,
            "color_range": cand_info.color_range,
            "color_space": cand_info.color_space,
            "color_primaries": cand_info.color_primaries,
            "color_transfer": cand_info.color_transfer,
            "frame_count": cand_info.effective_frame_count,
        }

        # P0: Reject animated, multipage, video, or indeterminate frame counts.
        orig_fc = orig_info.effective_frame_count
        cand_fc = cand_info.effective_frame_count
        if orig_fc != 1 or cand_fc != 1:
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.warnings.append(f"non_static_media_rejected:{orig_fc}->{cand_fc}")
            return {}

        # P0: Strict dimension alignment (zero automatic resize/crop).
        if (
            orig_info.width is None
            or orig_info.height is None
            or orig_info.width != cand_info.width
            or orig_info.height != cand_info.height
        ):
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.warnings.append("dimension_mismatch")
            return {}

        # P0: Color primaries/transfer compatibility guard.
        if not self._validate_color_compatibility(orig_info, cand_info, diag):
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            return {}

        orig_in_range = _infer_input_range(orig_info)
        cand_in_range = _infer_input_range(cand_info)
        if orig_in_range != cand_in_range:
            diag.warnings.append(
                f"color_range_normalized:{orig_in_range}->{COMMON_COLOR_RANGE},"
                f"{cand_in_range}->{COMMON_COLOR_RANGE}"
            )

        metrics: dict[str, float] = {}

        if filters.get("ssim"):
            rc, stderr, timed_out = self._run_pair_filter(
                ffmpeg_exe=ffmpeg_exe,
                original_path=original_path,
                candidate_path=candidate_path,
                filter_expr="ssim",
                orig_in_range=orig_in_range,
                cand_in_range=cand_in_range,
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
                orig_in_range=orig_in_range,
                cand_in_range=cand_in_range,
            )
            parsed, capped = _parse_psnr(stderr) if (rc == 0 and not timed_out) else ({}, False)
            if parsed:
                metrics.update(parsed)
                if capped:
                    diag.psnr_capped = True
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
                orig_in_range=orig_in_range,
                cand_in_range=cand_in_range,
            )
            parsed, capped = _parse_xpsnr(stderr) if (rc == 0 and not timed_out) else ({}, False)
            if parsed:
                metrics.update(parsed)
                if capped:
                    diag.xpsnr_capped = True
            else:
                diag.unavailable_metrics.append("xpsnr")
                diag.warnings.append("xpsnr_timeout" if timed_out else "xpsnr_failed")
        else:
            diag.unavailable_metrics.append("xpsnr")

        return metrics
