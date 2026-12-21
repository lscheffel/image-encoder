"""FFmpeg-based objective perceptual metric provider (SSIM, PSNR, optional XPSNR — Phase 5B Rev. 3).

Implements ``PerceptualMetricProvider`` with zero mandatory Python dependencies.
Contract invariants (Rev. 2 + Rev. 3 — color-domain & ICC validation):
- Filter input order follows official FFmpeg contracts:
  - ``xpsnr``: ``[ref][dist]xpsnr`` (first input = reference, second = distorted candidate).
  - ``ssim`` / ``psnr``: ``[dist][ref]ssim`` / ``[dist][ref]psnr``.
- Explicit canonical SDR measurement domain: ``yuv444p``, full-range (``out_range=pc``),
  ``bt709`` matrix via ``scale`` with explicit ``in_color_matrix`` for known SDR YCbCr
  matrices (``bt709``, ``bt601``/``bt470bg``/``smpte170m``, ``fcc``, ``smpte240m``) and
  identity input handling for RGB/GBR sources.
- Strict fail-closed color-domain validation: rejects (returns ``{}`` with persistent
  diagnostics in ``PerceptualDiagnostics`` / ``GateEvaluationRecord.warnings``, without
  failing Hard Gates) on:
  - unknown or unsupported ``color_space`` matrix;
  - color metadata (``color_space``, ``color_primaries``, ``color_transfer``,
    ``color_range``) missing on only one side;
  - incompatible ``color_primaries`` or ``color_transfer``;
  - HDR / BT.2020 color tags;
  - ICC profile mismatch or ICC present on only one side (checked via ``exiftool -ICC_Profile -b``
    SHA-256 without adding Python dependencies).
- Strict static single-frame preflight using ``ffprobe -count_frames``.
- Conservative XPSNR primary metric: ``xpsnr_min_db = min(Y, U, V)`` alongside per-plane values
  and complementary arithmetic mean ``xpsnr_plane_mean_db``.
- Independent lossless-cap markers (``psnr_capped``, ``xpsnr_capped``).
- Pins FFmpeg, FFprobe, and (when present) ExifTool executable metadata in diagnostics.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import subprocess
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
RGB_COLOR_SPACES: frozenset[str] = frozenset({"gbr", "rgb"})

# Maps ffprobe color_space tokens to FFmpeg scale filter in_color_matrix values.
KNOWN_SDR_IN_COLOR_MATRICES: dict[str, str] = {
    "bt709": "bt709",
    "bt601": "bt601",
    "bt470bg": "bt601",
    "bt470m": "bt601",
    "bt470": "bt601",
    "smpte170m": "bt601",
    "fcc": "fcc",
    "smpte240m": "smpte240m",
}

HDR_TRANSFER_OR_PRIMARIES: frozenset[str] = frozenset(
    {
        "smpte2084",
        "arib-std-b67",
        "bt2020",
        "bt2020nc",
        "bt2020c",
        "bt2020-10",
        "bt2020-12",
        "smpte428",
        "smpte431",
        "smpte432",
    }
)
HDR_COLOR_SPACES: frozenset[str] = frozenset(
    {
        "bt2020",
        "bt2020nc",
        "bt2020c",
        "bt2020-10",
        "bt2020-12",
        "ictcp",
        "smpte2085",
        "chroma-derived-nc",
        "chroma-derived-c",
    }
)

_MISSING_TOKENS: frozenset[str] = frozenset({"", "unknown", "unspecified", "none"})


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
    """Structured availability, color-domain, ICC, transform, rejection, and cap diagnostics."""

    measurement_domain: str = COMMON_MEASUREMENT_PIX_FMT
    color_normalization: str = f"scale:out_range={COMMON_COLOR_RANGE}:out_color_matrix={COMMON_COLOR_MATRIX}"
    available_filters: dict[str, bool] = field(default_factory=dict)
    unavailable_metrics: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    rejection_reasons: list[str] = field(default_factory=list)
    input_domain: dict[str, dict[str, Any]] = field(default_factory=dict)
    applied_transforms: list[str] = field(default_factory=list)
    icc_comparison: dict[str, Any] = field(default_factory=dict)
    original_stream: dict[str, Any] = field(default_factory=dict)
    candidate_stream: dict[str, Any] = field(default_factory=dict)
    psnr_capped: bool = False
    xpsnr_capped: bool = False
    ffmpeg_version: str | None = None
    ffmpeg_sha256: str | None = None
    ffprobe_version: str | None = None
    ffprobe_sha256: str | None = None
    exiftool_version: str | None = None
    exiftool_sha256: str | None = None

    def to_warning_tokens(self) -> list[str]:
        tokens: list[str] = [f"perceptual_domain:{self.measurement_domain}"]
        if self.psnr_capped:
            tokens.append("perceptual_psnr_lossless_capped")
        if self.xpsnr_capped:
            tokens.append("perceptual_xpsnr_lossless_capped")
        icc_status = self.icc_comparison.get("status")
        if icc_status and icc_status not in ("equal", "both_absent"):
            tokens.append(f"perceptual_icc:{icc_status}")
        if self.unavailable_metrics:
            tokens.append(f"perceptual_unavailable:{','.join(self.unavailable_metrics)}")
        tokens.extend(f"perceptual_rejected:{r}" for r in self.rejection_reasons)
        tokens.extend(f"perceptual:{w}" for w in self.warnings)
        return tokens


def _norm_tag(val: str | None) -> str | None:
    if val is None:
        return None
    token = val.strip().lower()
    if token in _MISSING_TOKENS:
        return None
    return token


def _infer_input_range(info: StreamProbeInfo) -> str:
    cr = _norm_tag(info.color_range)
    if cr in ("pc", "jpeg"):
        return "pc"
    if cr in ("tv", "mpeg"):
        return "tv"
    pf = (info.pix_fmt or "").lower()
    if pf.startswith("yuvj") or pf in RGB_LIKE_PIX_FMTS:
        return "pc"
    return "tv"


def _resolve_in_color_matrix(info: StreamProbeInfo) -> tuple[str | None, str]:
    """Resolve input color matrix classification for ``scale`` filter.

    Returns ``(in_color_matrix_for_scale, domain_kind)`` where ``domain_kind`` is one of:
    - ``"rgb_identity"``: RGB/GBR input (no YCbCr input matrix parameter needed).
    - ``"sdr_matrix"``: known SDR YCbCr matrix mapped to FFmpeg ``in_color_matrix``.
    - ``"hdr_matrix"``: HDR/BT.2020 matrix (must be rejected fail-closed).
    - ``"missing"``: no ``color_space`` declared.
    - ``"unknown"``: declared ``color_space`` is unsupported/unknown.
    """
    cs = _norm_tag(info.color_space)
    pf = (info.pix_fmt or "").lower()

    if cs is None:
        if pf in RGB_LIKE_PIX_FMTS:
            return None, "rgb_identity"
        return None, "missing"
    if cs in RGB_COLOR_SPACES:
        return None, "rgb_identity"
    if cs in HDR_COLOR_SPACES:
        return None, "hdr_matrix"
    mapped = KNOWN_SDR_IN_COLOR_MATRICES.get(cs)
    if mapped is not None:
        return mapped, "sdr_matrix"
    return None, "unknown"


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


def _build_scale_chain(
    *,
    input_label: str,
    output_label: str,
    in_range: str,
    in_color_matrix: str | None,
) -> str:
    opts: list[str] = []
    if in_color_matrix is not None:
        opts.append(f"in_color_matrix={in_color_matrix}")
    opts.extend(
        [
            f"in_range={in_range}",
            f"out_range={COMMON_COLOR_RANGE}",
            f"out_color_matrix={COMMON_COLOR_MATRIX}",
            "flags=accurate_rnd+full_chroma_int",
        ]
    )
    return f"[{input_label}]scale={':'.join(opts)},format={COMMON_MEASUREMENT_PIX_FMT}[{output_label}]"


def build_filter_graph(
    *,
    filter_expr: str,
    orig_in_range: str,
    cand_in_range: str,
    orig_in_color_matrix: str | None = None,
    cand_in_color_matrix: str | None = None,
) -> str:
    """Build explicit normalized ``yuv444p`` filtergraph respecting per-filter input order.

    - ``xpsnr`` expects ``[ref][dist]xpsnr`` (official FFmpeg contract).
    - ``ssim`` and ``psnr`` expect ``[dist][ref]<filter>``.
    - Passes ``in_color_matrix`` explicitly for known SDR YCbCr matrices.
    """
    ref_norm = _build_scale_chain(
        input_label="0:v",
        output_label="ref",
        in_range=orig_in_range,
        in_color_matrix=orig_in_color_matrix,
    )
    dist_norm = _build_scale_chain(
        input_label="1:v",
        output_label="dist",
        in_range=cand_in_range,
        in_color_matrix=cand_in_color_matrix,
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
        exiftool_executable: str | Path | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        self._explicit_ffmpeg = str(ffmpeg_executable) if ffmpeg_executable is not None else None
        self._explicit_ffprobe = str(ffprobe_executable) if ffprobe_executable is not None else None
        self._explicit_exiftool = str(exiftool_executable) if exiftool_executable is not None else None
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

    def _resolve_exiftool(self) -> str | None:
        if self._explicit_exiftool is not None:
            p = Path(self._explicit_exiftool)
            return str(p) if p.is_file() else shutil.which(self._explicit_exiftool)
        return shutil.which("exiftool")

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

    def _probe_exiftool_version(self, exe: str) -> str | None:
        res = run_safe_process([exe, "-ver"], timeout_seconds=10.0)
        if res.exit_code != 0:
            return None
        return res.stdout.strip() or None

    def detect(self) -> ToolIdentity | None:
        """Detect and pin ``ffmpeg``, ``ffprobe``, and (when available) ``exiftool``."""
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
        caps: dict[str, Any] = {
            "filters": filters,
            "measurement_domain": COMMON_MEASUREMENT_PIX_FMT,
            "color_range": COMMON_COLOR_RANGE,
            "color_matrix": COMMON_COLOR_MATRIX,
            "ffprobe_binary": Path(ffprobe_exe).name,
            "ffprobe_version": ffprobe_ver,
            "ffprobe_sha256": compute_executable_sha256(ffprobe_exe),
        }
        exif_exe = self._resolve_exiftool()
        if exif_exe:
            caps["exiftool_binary"] = Path(exif_exe).name
            caps["exiftool_version"] = self._probe_exiftool_version(exif_exe)
            caps["exiftool_sha256"] = compute_executable_sha256(exif_exe)
        return ToolIdentity(
            tool_id="ffmpeg_perceptual",
            binary_name=Path(ffmpeg_exe).name,
            version=ffmpeg_ver,
            executable_sha256=compute_executable_sha256(ffmpeg_exe),
            capabilities=caps,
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

    def _probe_icc_sha256(self, exiftool_exe: str, path: Path) -> tuple[str | None, bool]:
        """Extract raw ICC profile via ``exiftool -ICC_Profile -b`` and return ``(sha256, ok)``."""
        try:
            proc = subprocess.run(
                [exiftool_exe, "-q", "-ICC_Profile", "-b", str(path)],
                capture_output=True,
                timeout=15.0,
                check=False,
                shell=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None, False
        if proc.returncode != 0:
            return None, False
        data = proc.stdout
        if not data:
            return None, True
        return hashlib.sha256(data).hexdigest(), True

    def _validate_icc_profiles(
        self,
        original_path: Path,
        candidate_path: Path,
        diag: PerceptualDiagnostics,
    ) -> bool:
        exif_exe = self._resolve_exiftool()
        if not exif_exe:
            diag.icc_comparison = {
                "status": "unavailable_exiftool",
                "original_sha256": None,
                "candidate_sha256": None,
            }
            reason = "icc_check_unavailable_exiftool"
            diag.rejection_reasons.append(reason)
            diag.warnings.append(reason)
            return False

        orig_icc, orig_ok = self._probe_icc_sha256(exif_exe, original_path)
        cand_icc, cand_ok = self._probe_icc_sha256(exif_exe, candidate_path)
        if not orig_ok or not cand_ok:
            diag.icc_comparison = {
                "status": "read_error",
                "original_sha256": orig_icc,
                "candidate_sha256": cand_icc,
            }
            reason = "icc_read_error"
            diag.rejection_reasons.append(reason)
            diag.warnings.append(reason)
            return False

        if orig_icc is None and cand_icc is None:
            diag.icc_comparison = {
                "status": "both_absent",
                "original_sha256": None,
                "candidate_sha256": None,
            }
            return True
        if orig_icc is not None and cand_icc is None:
            diag.icc_comparison = {
                "status": "present_only_original",
                "original_sha256": orig_icc,
                "candidate_sha256": None,
            }
            reason = "icc_present_only_original"
            diag.rejection_reasons.append(reason)
            diag.warnings.append(reason)
            return False
        if orig_icc is None and cand_icc is not None:
            diag.icc_comparison = {
                "status": "present_only_candidate",
                "original_sha256": None,
                "candidate_sha256": cand_icc,
            }
            reason = "icc_present_only_candidate"
            diag.rejection_reasons.append(reason)
            diag.warnings.append(reason)
            return False
        if orig_icc != cand_icc:
            diag.icc_comparison = {
                "status": "mismatch",
                "original_sha256": orig_icc,
                "candidate_sha256": cand_icc,
            }
            reason = "icc_profile_mismatch"
            diag.rejection_reasons.append(reason)
            diag.warnings.append(reason)
            return False

        diag.icc_comparison = {
            "status": "equal",
            "original_sha256": orig_icc,
            "candidate_sha256": cand_icc,
        }
        return True

    def _validate_color_domain(
        self,
        orig_info: StreamProbeInfo,
        cand_info: StreamProbeInfo,
        diag: PerceptualDiagnostics,
    ) -> tuple[bool, str | None, str | None]:
        """Validate ``color_space``, ``color_primaries``, ``color_transfer``, and ``color_range``."""
        orig_matrix, orig_kind = _resolve_in_color_matrix(orig_info)
        cand_matrix, cand_kind = _resolve_in_color_matrix(cand_info)

        orig_cs = _norm_tag(orig_info.color_space)
        cand_cs = _norm_tag(cand_info.color_space)
        orig_cr = _norm_tag(orig_info.color_range)
        cand_cr = _norm_tag(cand_info.color_range)
        orig_cp = _norm_tag(orig_info.color_primaries)
        cand_cp = _norm_tag(cand_info.color_primaries)
        orig_ct = _norm_tag(orig_info.color_transfer)
        cand_ct = _norm_tag(cand_info.color_transfer)

        diag.input_domain = {
            "original": {
                "pix_fmt": orig_info.pix_fmt,
                "color_space": orig_cs,
                "color_space_kind": orig_kind,
                "resolved_in_color_matrix": orig_matrix,
                "color_range": orig_cr,
                "color_primaries": orig_cp,
                "color_transfer": orig_ct,
            },
            "candidate": {
                "pix_fmt": cand_info.pix_fmt,
                "color_space": cand_cs,
                "color_space_kind": cand_kind,
                "resolved_in_color_matrix": cand_matrix,
                "color_range": cand_cr,
                "color_primaries": cand_cp,
                "color_transfer": cand_ct,
            },
        }

        def _reject(reason: str) -> tuple[bool, str | None, str | None]:
            diag.rejection_reasons.append(reason)
            diag.warnings.append(reason)
            return False, None, None

        # HDR / BT.2020 checks across primaries, transfer, and color_space matrix.
        if orig_kind == "hdr_matrix" or cand_kind == "hdr_matrix":
            return _reject(f"unsupported_hdr_color_space:{orig_cs or 'missing'}->{cand_cs or 'missing'}")

        for attr_val_o, attr_val_c, label in (
            (orig_cp, cand_cp, "color_primaries"),
            (orig_ct, cand_ct, "color_transfer"),
        ):
            if (attr_val_o in HDR_TRANSFER_OR_PRIMARIES) or (attr_val_c in HDR_TRANSFER_OR_PRIMARIES):
                return _reject(
                    f"unsupported_hdr_{label}:{attr_val_o or 'missing'}->{attr_val_c or 'missing'}"
                )

        # Reject unknown/unsupported color_space matrices.
        if orig_kind == "unknown" or cand_kind == "unknown":
            return _reject(f"unknown_color_space:{orig_cs or 'missing'}->{cand_cs or 'missing'}")

        # Reject color_space missing on only one side when that side is not intrinsically RGB
        # (some FFmpeg builds omit color_space='gbr' on rgb24 PNGs while reporting it on rgba).
        if (orig_kind == "missing") != (cand_kind == "missing"):
            return _reject(
                f"missing_color_space_one_side:{orig_cs or orig_kind}->{cand_cs or cand_kind}"
            )

        for o_val, c_val, label in (
            (orig_cp, cand_cp, "color_primaries"),
            (orig_ct, cand_ct, "color_transfer"),
            (orig_cr, cand_cr, "color_range"),
        ):
            if (o_val is None) != (c_val is None):
                return _reject(f"missing_{label}_one_side:{o_val or 'missing'}->{c_val or 'missing'}")

        # Reject incompatible primaries or transfer when present on both sides.
        if orig_cp is not None and cand_cp is not None and orig_cp != cand_cp:
            return _reject(f"incompatible_color_primaries:{orig_cp}->{cand_cp}")
        if orig_ct is not None and cand_ct is not None and orig_ct != cand_ct:
            return _reject(f"incompatible_color_transfer:{orig_ct}->{cand_ct}")

        # Reject unconvertible missing YCbCr matrices on both sides.
        if orig_kind == "missing" or cand_kind == "missing":
            return _reject(f"missing_color_space_matrix:{orig_kind}->{cand_kind}")

        return True, orig_matrix, cand_matrix

    def _run_pair_filter(
        self,
        *,
        ffmpeg_exe: str,
        original_path: Path,
        candidate_path: Path,
        filter_expr: str,
        orig_in_range: str,
        cand_in_range: str,
        orig_in_color_matrix: str | None,
        cand_in_color_matrix: str | None,
    ) -> tuple[int, str, bool]:
        graph = build_filter_graph(
            filter_expr=filter_expr,
            orig_in_range=orig_in_range,
            cand_in_range=cand_in_range,
            orig_in_color_matrix=orig_in_color_matrix,
            cand_in_color_matrix=cand_in_color_matrix,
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
        """Compare two verified single-frame SDR images in canonical ``yuv444p`` full-range."""
        diag = PerceptualDiagnostics()
        self.last_diagnostics = diag
        ffmpeg_exe = self._resolve_ffmpeg()
        ffprobe_exe = self._resolve_ffprobe()
        if not ffmpeg_exe:
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.rejection_reasons.append("ffmpeg_executable_not_found")
            diag.warnings.append("ffmpeg_executable_not_found")
            return {}
        if not ffprobe_exe:
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.rejection_reasons.append("ffprobe_executable_not_found")
            diag.warnings.append("ffprobe_executable_not_found")
            return {}
        if not original_path.is_file() or not candidate_path.is_file():
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.rejection_reasons.append("input_file_missing")
            diag.warnings.append("input_file_missing")
            return {}

        ident = self.detect()
        if ident is not None:
            diag.ffmpeg_version = ident.version
            diag.ffmpeg_sha256 = ident.executable_sha256
            diag.ffprobe_version = str(ident.capabilities.get("ffprobe_version") or "")
            diag.ffprobe_sha256 = ident.capabilities.get("ffprobe_sha256")
            if ident.capabilities.get("exiftool_version"):
                diag.exiftool_version = str(ident.capabilities["exiftool_version"])
            if ident.capabilities.get("exiftool_sha256"):
                diag.exiftool_sha256 = str(ident.capabilities["exiftool_sha256"])

        filters = self.detect_filters()
        diag.available_filters = dict(filters)

        orig_info = self._probe_stream(original_path)
        cand_info = self._probe_stream(candidate_path)
        if orig_info is None or cand_info is None:
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.rejection_reasons.append("ffprobe_stream_unreadable")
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
            reason = f"non_static_media_rejected:{orig_fc}->{cand_fc}"
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.rejection_reasons.append(reason)
            diag.warnings.append(reason)
            return {}

        # P0: Strict dimension alignment (zero automatic resize/crop).
        if (
            orig_info.width is None
            or orig_info.height is None
            or orig_info.width != cand_info.width
            or orig_info.height != cand_info.height
        ):
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            diag.rejection_reasons.append("dimension_mismatch")
            diag.warnings.append("dimension_mismatch")
            return {}

        # P1: Explicit color-domain validation (color_space, primaries, transfer, range).
        domain_ok, orig_in_matrix, cand_in_matrix = self._validate_color_domain(
            orig_info, cand_info, diag
        )
        if not domain_ok:
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            return {}

        # P1: Explicit ICC profile comparison via exiftool -ICC_Profile -b SHA-256.
        if not self._validate_icc_profiles(original_path, candidate_path, diag):
            diag.unavailable_metrics.extend(["ssim", "psnr", "xpsnr"])
            return {}

        orig_in_range = _infer_input_range(orig_info)
        cand_in_range = _infer_input_range(cand_info)
        if orig_in_range != cand_in_range:
            diag.warnings.append(
                f"color_range_normalized:{orig_in_range}->{COMMON_COLOR_RANGE},"
                f"{cand_in_range}->{COMMON_COLOR_RANGE}"
            )

        diag.applied_transforms = [
            (
                f"ref:in_color_matrix={orig_in_matrix or 'rgb_identity'}"
                f",in_range={orig_in_range}->out_range={COMMON_COLOR_RANGE}"
                f",out_color_matrix={COMMON_COLOR_MATRIX},format={COMMON_MEASUREMENT_PIX_FMT}"
            ),
            (
                f"dist:in_color_matrix={cand_in_matrix or 'rgb_identity'}"
                f",in_range={cand_in_range}->out_range={COMMON_COLOR_RANGE}"
                f",out_color_matrix={COMMON_COLOR_MATRIX},format={COMMON_MEASUREMENT_PIX_FMT}"
            ),
        ]

        metrics: dict[str, float] = {}

        for metric_name in ("ssim", "psnr", "xpsnr"):
            if not filters.get(metric_name):
                diag.unavailable_metrics.append(metric_name)
                continue
            rc, stderr, timed_out = self._run_pair_filter(
                ffmpeg_exe=ffmpeg_exe,
                original_path=original_path,
                candidate_path=candidate_path,
                filter_expr=metric_name,
                orig_in_range=orig_in_range,
                cand_in_range=cand_in_range,
                orig_in_color_matrix=orig_in_matrix,
                cand_in_color_matrix=cand_in_matrix,
            )
            if rc != 0 or timed_out:
                diag.unavailable_metrics.append(metric_name)
                diag.warnings.append(f"{metric_name}_timeout" if timed_out else f"{metric_name}_failed")
                continue

            if metric_name == "ssim":
                parsed = _parse_ssim(stderr)
                if parsed:
                    metrics.update(parsed)
                else:
                    diag.unavailable_metrics.append("ssim")
                    diag.warnings.append("ssim_failed")
            elif metric_name == "psnr":
                parsed, capped = _parse_psnr(stderr)
                if parsed:
                    metrics.update(parsed)
                    if capped:
                        diag.psnr_capped = True
                else:
                    diag.unavailable_metrics.append("psnr")
                    diag.warnings.append("psnr_failed")
            else:
                parsed, capped = _parse_xpsnr(stderr)
                if parsed:
                    metrics.update(parsed)
                    if capped:
                        diag.xpsnr_capped = True
                else:
                    diag.unavailable_metrics.append("xpsnr")
                    diag.warnings.append("xpsnr_failed")

        return metrics
