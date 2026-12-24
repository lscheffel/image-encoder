"""Optional libavif/avifenc AVIF encoder adapter with verified ICC preservation (ADR-010)."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from image_encoder.adapters.process_utils import (
    build_allowlisted_env,
    compute_executable_sha256,
    run_safe_process,
)
from image_encoder.core.encoder.contracts import (
    AdapterEncodeResult,
    EncodeProfile,
    EncoderCapabilities,
    MetadataPolicy,
    ToolIdentity,
)


# Map FFmpeg/EncodeProfile CRF (0..63, lower=better) conservatively to avifenc qcolor (0..100, higher=better).
def _crf_to_qcolor(crf: int | None) -> int:
    if crf is None:
        return 70
    clamped = max(0, min(63, int(crf)))
    return max(1, min(100, round(100 - (clamped * 100 / 63))))


def _cpu_used_to_speed(cpu_used: int | None) -> int:
    if cpu_used is None:
        return 6
    return max(0, min(10, int(cpu_used)))


def _resolve_yuv_flag(pix_fmt: str) -> str:
    pf = pix_fmt.lower()
    if "444" in pf:
        return "444"
    if "422" in pf:
        return "422"
    return "420"


_SUPPORTED_ICC_DATA_SPACES: frozenset[bytes] = frozenset({b"RGB ", b"GRAY"})


def validate_icc_profile_bytes(data: bytes) -> tuple[bool, str]:
    """Validate minimal ICC.1 container structure without external dependencies.

    Checks mandatory length (>= 132 bytes: 128-byte header + 4-byte tag count),
    declared size match, ``acsp`` signature, supported data color space (RGB/GRAY),
    non-empty tag table, and non-overlapping tag data bounds.
    """
    if len(data) < 132:
        return False, f"icc_header_or_tag_count_too_short:{len(data)}"
    declared_size = struct.unpack(">I", data[0:4])[0]
    if declared_size != len(data):
        return False, f"icc_size_mismatch:declared={declared_size},actual={len(data)}"
    if data[36:40] != b"acsp":
        return False, "icc_missing_acsp_signature"
    data_space = data[16:20]
    if data_space not in _SUPPORTED_ICC_DATA_SPACES:
        return False, f"icc_unsupported_color_space:{data_space.decode('ascii', 'replace').strip()}"
    tag_count = struct.unpack(">I", data[128:132])[0]
    if tag_count == 0:
        return False, "icc_empty_tag_table"
    table_end = 132 + tag_count * 12
    if table_end > len(data):
        return False, f"icc_truncated_tag_table:count={tag_count}"
    for idx in range(tag_count):
        base = 132 + idx * 12
        offset, size = struct.unpack(">II", data[base + 4 : base + 12])
        if offset < table_end:
            return (
                False,
                f"icc_tag_overlaps_header_or_table:index={idx},offset={offset},table_end={table_end}",
            )
        if size == 0 or offset + size > len(data):
            return False, f"icc_tag_out_of_bounds:index={idx},offset={offset},size={size}"
    return True, "ok"


def extract_icc_bytes(
    path: Path,
    *,
    exiftool_executable: str | Path | None = None,
    timeout_seconds: float = 15.0,
) -> tuple[bytes | None, bool]:
    """Extract raw ICC profile bytes via ``exiftool -q -ICC_Profile -b``.

    Returns ``(icc_bytes_or_none, ok)`` where ``ok=False`` indicates tool unavailability
    or execution error (distinguishing read failure from absent ICC).
    """
    exe = (
        str(exiftool_executable)
        if exiftool_executable is not None and Path(exiftool_executable).is_file()
        else shutil.which(str(exiftool_executable) if exiftool_executable is not None else "exiftool")
    )
    if not exe:
        return None, False
    try:
        proc = subprocess.run(
            [exe, "-q", "-ICC_Profile", "-b", str(path)],
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
            shell=False,
            env=build_allowlisted_env(),
        )
    except (OSError, subprocess.SubprocessError):
        return None, False
    if proc.returncode != 0:
        return None, False
    if not proc.stdout:
        return None, True
    return proc.stdout, True


def compute_icc_sha256(
    path: Path,
    *,
    exiftool_executable: str | Path | None = None,
    timeout_seconds: float = 15.0,
) -> tuple[str | None, bool]:
    """Return ``(sha256_hex_or_none, ok)`` for the embedded ICC profile of ``path``."""
    data, ok = extract_icc_bytes(
        path,
        exiftool_executable=exiftool_executable,
        timeout_seconds=timeout_seconds,
    )
    if not ok:
        return None, False
    if data is None:
        return None, True
    return hashlib.sha256(data).hexdigest(), True


class AvifencEncoderAdapter:
    """Wraps external ``avifenc`` (libavif) with fail-closed post-write ICC verification.

    This adapter is **optional** and does not replace ``FfmpegEncoderAdapter``.
    Use ``encode_with_icc`` when preserving embedded ICC profiles into AVIF output.
    """

    def __init__(
        self,
        *,
        executable: str | Path | None = None,
        exiftool_executable: str | Path | None = None,
        ffmpeg_executable: str | Path | None = None,
    ) -> None:
        self._explicit = str(executable) if executable is not None else None
        self._explicit_exiftool = str(exiftool_executable) if exiftool_executable is not None else None
        self._explicit_ffmpeg = str(ffmpeg_executable) if ffmpeg_executable is not None else None

    def _resolve_path(self) -> str | None:
        if self._explicit is not None:
            p = Path(self._explicit)
            return str(p) if p.is_file() else shutil.which(self._explicit)
        return shutil.which("avifenc")

    def _resolve_exiftool(self) -> str | None:
        if self._explicit_exiftool is not None:
            p = Path(self._explicit_exiftool)
            return str(p) if p.is_file() else shutil.which(self._explicit_exiftool)
        return shutil.which("exiftool")

    def _resolve_ffmpeg(self) -> str | None:
        if self._explicit_ffmpeg is not None:
            p = Path(self._explicit_ffmpeg)
            return str(p) if p.is_file() else shutil.which(self._explicit_ffmpeg)
        return shutil.which("ffmpeg")

    def detect(self) -> ToolIdentity | None:
        exe = self._resolve_path()
        if not exe:
            return None
        res = run_safe_process([exe, "--version"], timeout_seconds=10.0)
        if res.exit_code != 0:
            return None
        first_line = (res.stdout.splitlines() or ["unknown"])[0]
        match = re.search(r"Version:\s*([^\s]+)", first_line)
        version = match.group(1) if match else first_line.strip()
        caps = self.capabilities()
        return ToolIdentity(
            tool_id="avifenc",
            binary_name=Path(exe).name,
            version=version,
            executable_sha256=compute_executable_sha256(exe),
            capabilities={
                "output_formats": list(caps.output_formats),
                "supports_alpha": caps.supports_alpha,
                "supports_yuv444": caps.supports_yuv444,
                "supports_10bit": caps.supports_10bit,
                "normalizes_exif_orientation": caps.normalizes_exif_orientation,
                "preserves_icc": True,
                "copies_exif": True,
                "copies_xmp": True,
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

    def encode_with_icc(
        self,
        *,
        source_path: Path,
        dest_partial_path: Path,
        profile: EncodeProfile,
        policy: MetadataPolicy | None = None,
        timeout_seconds: float = 60.0,
        codec: str = "aom",
    ) -> AdapterEncodeResult:
        """Encode ``source_path`` to AVIF with optional verified ICC preservation.

        Fails closed (non-zero ``exit_code``, removes ``dest_partial_path``) when
        ``policy.preserve_icc`` is ``True`` and the source carries an ICC profile that
        cannot be embedded and independently verified via SHA-256 post-write.
        """
        eff_policy = policy if policy is not None else MetadataPolicy()
        exe = self._resolve_path()
        if not exe:
            return AdapterEncodeResult(
                exit_code=127,
                output_path=dest_partial_path,
                output_bytes=0,
                stderr="avifenc executable not found; cannot preserve ICC in AVIF output.",
            )

        exiftool_exe = self._resolve_exiftool()
        if eff_policy.preserve_icc and not exiftool_exe:
            return AdapterEncodeResult(
                exit_code=127,
                output_path=dest_partial_path,
                output_bytes=0,
                stderr="exiftool executable not found; cannot extract or verify ICC profile.",
            )

        src_icc_bytes: bytes | None = None
        src_icc_sha256: str | None = None
        if eff_policy.preserve_icc:
            src_icc_bytes, read_ok = extract_icc_bytes(
                source_path,
                exiftool_executable=exiftool_exe,
                timeout_seconds=min(timeout_seconds, 15.0),
            )
            if not read_ok:
                return AdapterEncodeResult(
                    exit_code=1,
                    output_path=dest_partial_path,
                    output_bytes=0,
                    stderr="Failed to read source ICC profile via exiftool.",
                )
            if src_icc_bytes is not None:
                src_icc_sha256 = hashlib.sha256(src_icc_bytes).hexdigest()

        dest_partial_path.parent.mkdir(parents=True, exist_ok=True)
        qcolor = _crf_to_qcolor(profile.crf)
        speed = _cpu_used_to_speed(profile.cpu_used)
        yuv = _resolve_yuv_flag(profile.pix_fmt)
        depth = "10" if "10" in profile.pix_fmt else "8"

        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            enc_input = source_path
            if source_path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".y4m"):
                ff_exe = self._resolve_ffmpeg()
                if not ff_exe:
                    return AdapterEncodeResult(
                        exit_code=127,
                        output_path=dest_partial_path,
                        output_bytes=0,
                        stderr="ffmpeg executable not found; cannot decode non-JPEG/PNG input for avifenc.",
                    )
                enc_input = tmp_dir / "input.png"
                dec = run_safe_process(
                    [ff_exe, "-v", "error", "-y", "-i", str(source_path), str(enc_input)],
                    timeout_seconds=timeout_seconds,
                )
                if dec.timed_out or dec.exit_code != 0 or not enc_input.is_file():
                    return AdapterEncodeResult(
                        exit_code=dec.exit_code or 1,
                        output_path=dest_partial_path,
                        output_bytes=0,
                        stderr=f"ffmpeg pre-decode failed: {dec.stderr.strip()}",
                        timed_out=dec.timed_out,
                    )

            cmd = [
                exe,
                "-c",
                codec,
                "-d",
                depth,
                "-y",
                yuv,
                "-s",
                str(speed),
                "-q",
                str(qcolor),
            ]
            if not eff_policy.copy_exif:
                cmd.append("--ignore-exif")
            if not eff_policy.copy_xmp:
                cmd.append("--ignore-xmp")
            if src_icc_bytes is not None:
                icc_file = tmp_dir / "source.icc"
                icc_file.write_bytes(src_icc_bytes)
                cmd.extend(["--icc", str(icc_file)])
            elif not eff_policy.preserve_icc:
                cmd.append("--ignore-icc")
            cmd.extend([str(enc_input), str(dest_partial_path)])

            res = run_safe_process(cmd, timeout_seconds=timeout_seconds)
            if res.timed_out or res.exit_code != 0 or not dest_partial_path.is_file():
                return AdapterEncodeResult(
                    exit_code=res.exit_code or 1,
                    output_path=dest_partial_path,
                    output_bytes=0,
                    stderr=res.stderr.strip(),
                    timed_out=res.timed_out,
                )

        # Mandatory independent post-write ICC SHA-256 verification (fail-closed).
        if eff_policy.preserve_icc and src_icc_sha256 is not None:
            out_icc_sha256, out_ok = compute_icc_sha256(
                dest_partial_path,
                exiftool_executable=exiftool_exe,
                timeout_seconds=min(timeout_seconds, 15.0),
            )
            if not out_ok or out_icc_sha256 is None or out_icc_sha256 != src_icc_sha256:
                dest_partial_path.unlink(missing_ok=True)
                return AdapterEncodeResult(
                    exit_code=1,
                    output_path=dest_partial_path,
                    output_bytes=0,
                    stderr=(
                        "ICC verification failed after avifenc write: "
                        f"src={src_icc_sha256}, out={out_icc_sha256}, ok={out_ok}"
                    ),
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
