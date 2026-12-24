"""Concrete ExifTool metadata applier targeting staged ``.partial`` files (ADR-010)."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from image_encoder.adapters.avifenc_encoder import compute_icc_sha256
from image_encoder.adapters.process_utils import compute_executable_sha256, run_safe_process
from image_encoder.core.encoder.contracts import MetadataPolicy, ToolIdentity


class ExifToolMetadataApplier:
    """Copies EXIF/GPS/XMP/ICC tags from original to staged ``.partial`` with fsync."""

    def __init__(self, *, executable: str | Path | None = None) -> None:
        self._explicit = str(executable) if executable is not None else None

    def _resolve_path(self) -> str | None:
        if self._explicit is not None:
            p = Path(self._explicit)
            return str(p) if p.is_file() else shutil.which(self._explicit)
        return shutil.which("exiftool")

    def detect(self) -> ToolIdentity | None:
        exe = self._resolve_path()
        if not exe:
            return None
        res = run_safe_process([exe, "-ver"], timeout_seconds=10.0)
        if res.exit_code != 0:
            return None
        ver = res.stdout.strip() or "unknown"
        return ToolIdentity(
            tool_id="exiftool",
            binary_name=Path(exe).name,
            version=ver,
            executable_sha256=compute_executable_sha256(exe),
            capabilities={
                "copies_exif": True,
                "copies_gps": True,
                "copies_xmp": True,
                "preserves_icc": True,
                "preserves_icc_avif": False,
            },
        )

    def apply_metadata(
        self,
        *,
        source_path: Path,
        target_partial_path: Path,
        policy: MetadataPolicy,
        timeout_seconds: float,
    ) -> None:
        if not (policy.copy_exif or policy.copy_gps or policy.copy_xmp or policy.preserve_icc):
            return
        exe = self._resolve_path()
        if not exe:
            raise RuntimeError("exiftool executable not found; cannot apply metadata policy.")
        cmd = [exe, "-m", "-q", "-q", "-overwrite_original", "-tagsFromFile", str(source_path)]
        if policy.copy_exif:
            cmd.append("-EXIF:All")
        if policy.copy_gps:
            cmd.append("-GPS:All")
        if policy.copy_xmp:
            cmd.append("-XMP:All")
        if policy.preserve_icc:
            cmd.append("-ICC_Profile:All")
        cmd.extend(
            [
                "--EXIF:Orientation",
                "--EXIF:ThumbnailImage",
                "--EXIF:ThumbnailLength",
                "--EXIF:ThumbnailOffset",
                str(target_partial_path),
            ]
        )
        res = run_safe_process(cmd, timeout_seconds=timeout_seconds)
        if res.timed_out or res.exit_code != 0:
            raise RuntimeError(
                f"exiftool metadata copy failed (rc={res.exit_code}, timeout={res.timed_out}): "
                f"{res.stderr.strip()}"
            )
        # Fail closed when preserve_icc=True on AVIF targets: ExifTool may exit rc=0
        # without writing ICC_Profile into ISOBMFF/AVIF containers.
        if policy.preserve_icc and target_partial_path.suffix.lower() == ".avif":
            src_icc_sha, src_ok = compute_icc_sha256(
                source_path,
                exiftool_executable=exe,
                timeout_seconds=min(timeout_seconds, 15.0),
            )
            if not src_ok:
                raise RuntimeError("Failed to verify source ICC profile via exiftool.")
            if src_icc_sha is not None:
                out_icc_sha, out_ok = compute_icc_sha256(
                    target_partial_path,
                    exiftool_executable=exe,
                    timeout_seconds=min(timeout_seconds, 15.0),
                )
                if not out_ok or out_icc_sha != src_icc_sha:
                    raise RuntimeError(
                        "ExifTool did not preserve ICC profile in AVIF output "
                        f"(src={src_icc_sha}, out={out_icc_sha}, ok={out_ok}). "
                        "Use AvifencEncoderAdapter (libavif) for ICC-preserving AVIF output."
                    )
        with target_partial_path.open("r+b") as fh:
            fh.flush()
            os.fsync(fh.fileno())
