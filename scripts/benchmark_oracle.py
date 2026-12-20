#!/usr/bin/env python3
"""Read-only oracle-case benchmark harness for image-encoder.

Measures hashing/IO throughput, compound/dynamic media detection, optional
defensive staging copy speed, AVIF/WebP encoding backends (when installed),
and exiftool single-spawn vs -stay_open overhead.

Never modifies or deletes files inside --source.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

MEDIA_EXTS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".heic",
    ".heif",
    ".avif",
    ".tif",
    ".tiff",
    ".bmp",
    ".mov",
    ".mp4",
}
STILL_CANDIDATE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif", ".tif", ".tiff", ".bmp"}
PARTIAL_CHUNK_BYTES = 64 * 1024  # 64 KiB head + 64 KiB tail
COPY_BUFFER_BYTES = 1024 * 1024  # 1 MiB


@dataclass
class FileMetric:
    rel_path: str
    ext: str
    size_bytes: int
    mtime_ns: int
    partial_sha256: str = ""
    full_sha256: str = ""
    hash_seconds: float = 0.0
    is_zero_bytes: bool = False
    is_motion_photo: bool = False
    is_animated: bool = False
    has_live_photo_pair: bool = False
    protected_reason: str | None = None
    copy_seconds: float | None = None
    copy_verified: bool | None = None
    encode_results: list[dict[str, Any]] = field(default_factory=list)


def compute_hashes(path: Path) -> tuple[str, str, float, bool, bool]:
    """Compute partial+full SHA-256 and detect Motion Photo / animated markers in one pass."""
    t0 = time.perf_counter()
    size = path.stat().st_size
    if size == 0:
        return "", "", time.perf_counter() - t0, False, False

    full_h = hashlib.sha256()
    partial_h = hashlib.sha256()
    partial_h.update(f"{size}:".encode())

    head = bytearray()
    tail = bytearray()
    read_total = 0

    with path.open("rb") as fh:
        while True:
            chunk = fh.read(COPY_BUFFER_BYTES)
            if not chunk:
                break
            full_h.update(chunk)
            if len(head) < PARTIAL_CHUNK_BYTES:
                need = PARTIAL_CHUNK_BYTES - len(head)
                head.extend(chunk[:need])
            if size > PARTIAL_CHUNK_BYTES:
                if len(chunk) >= PARTIAL_CHUNK_BYTES:
                    tail = bytearray(chunk[-PARTIAL_CHUNK_BYTES:])
                else:
                    tail.extend(chunk)
                    if len(tail) > PARTIAL_CHUNK_BYTES:
                        del tail[:-PARTIAL_CHUNK_BYTES]
            read_total += len(chunk)

    partial_h.update(head)
    partial_h.update(tail)

    ext = path.suffix.lower()
    is_motion_photo = False
    is_animated = False

    head_bytes = bytes(head)
    tail_bytes = bytes(tail)

    # Heuristic Android Motion Photo detection (XMP GCamera:MotionPhoto or embedded MP4 ftyp near tail)
    if ext in {".jpg", ".jpeg", ".heic", ".heif"}:
        if b"GCamera:MotionPhoto" in head_bytes or b"MotionPhoto" in head_bytes:
            is_motion_photo = True
        elif b"ftypmp4" in tail_bytes or b"ftypisom" in tail_bytes:
            is_motion_photo = True

    # Heuristic animated GIF / WebP detection
    if ext == ".gif" and head_bytes.count(b"\x21\xf9\x04") > 1:
        is_animated = True
    elif ext == ".webp" and b"ANIM" in head_bytes[:64]:
        is_animated = True

    elapsed = time.perf_counter() - t0
    _ = read_total
    return partial_h.hexdigest(), full_h.hexdigest(), elapsed, is_motion_photo, is_animated


def defensive_copy(src: Path, dst: Path) -> tuple[float, bool]:
    """Copy src -> dst.partial -> atomic rename, checking size+mtime stability."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    before = src.stat()
    tmp = dst.with_name(f"{dst.name}.partial")
    t0 = time.perf_counter()
    try:
        src_h = hashlib.sha256()
        with src.open("rb") as fin, tmp.open("wb") as fout:
            while True:
                chunk = fin.read(COPY_BUFFER_BYTES)
                if not chunk:
                    break
                src_h.update(chunk)
                fout.write(chunk)
            fout.flush()
            os.fsync(fout.fileno())
        os.replace(tmp, dst)
        after = src.stat()
        stable = (before.st_size == after.st_size) and (before.st_mtime_ns == after.st_mtime_ns)
        return time.perf_counter() - t0, stable
    except Exception:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
        return time.perf_counter() - t0, False


def detect_tools() -> dict[str, str | None]:
    tools = {
        "ffmpeg": shutil.which("ffmpeg"),
        "ffprobe": shutil.which("ffprobe"),
        "exiftool": shutil.which("exiftool"),
        "avifenc": shutil.which("avifenc"),
        "node": shutil.which("node"),
        "rustc": shutil.which("rustc"),
        "go": shutil.which("go"),
    }
    return tools


def run_encode(
    tool_path: str,
    profile_name: str,
    cmd: list[str],
    in_bytes: int,
    out_path: Path,
) -> dict[str, Any]:
    _ = tool_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
        elapsed = time.perf_counter() - t0
        ok = proc.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0
        out_bytes = out_path.stat().st_size if out_path.exists() else 0
        ratio = (out_bytes / in_bytes) if (ok and in_bytes > 0) else None
        return {
            "profile": profile_name,
            "ok": ok,
            "exit_code": proc.returncode,
            "elapsed_s": round(elapsed, 4),
            "out_bytes": out_bytes,
            "ratio": round(ratio, 4) if ratio is not None else None,
            "no_worse_off_size": bool(ok and out_bytes < in_bytes),
            "stderr_tail": proc.stderr.strip()[-200:] if not ok else "",
        }
    except Exception as exc:
        return {
            "profile": profile_name,
            "ok": False,
            "exit_code": -1,
            "elapsed_s": round(time.perf_counter() - t0, 4),
            "out_bytes": 0,
            "ratio": None,
            "no_worse_off_size": False,
            "stderr_tail": str(exc)[:200],
        }


def benchmark_exiftool(exiftool: str, files: list[Path]) -> dict[str, Any]:
    """Compare per-file exiftool spawn vs single -stay_open session (read-only metadata dump)."""
    if not files:
        return {"skipped": True, "reason": "no_files"}

    sample = files[:20]
    t0 = time.perf_counter()
    ok_single = 0
    for f in sample:
        p = subprocess.run(
            [exiftool, "-q", "-s3", "-DateTimeOriginal", "-ICCProfileName", str(f)],
            capture_output=True,
            text=True,
            check=False,
        )
        if p.returncode == 0:
            ok_single += 1
    single_s = time.perf_counter() - t0

    t1 = time.perf_counter()
    proc = subprocess.Popen(
        [exiftool, "-stay_open", "True", "-@", "-"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert proc.stdin is not None and proc.stdout is not None
    ok_stay = 0
    for f in sample:
        proc.stdin.write(f"-q\n-s3\n-DateTimeOriginal\n-ICCProfileName\n{f}\n-execute\n")
        proc.stdin.flush()
        while True:
            line = proc.stdout.readline()
            if not line or "{ready}" in line:
                break
        ok_stay += 1
    proc.stdin.write("-stay_open\nFalse\n")
    proc.stdin.flush()
    proc.wait(timeout=30)
    stay_s = time.perf_counter() - t1

    return {
        "sample_count": len(sample),
        "single_spawn_s": round(single_s, 4),
        "single_ok": ok_single,
        "stay_open_s": round(stay_s, 4),
        "stay_ok": ok_stay,
        "speedup": round(single_s / max(stay_s, 0.0001), 2),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only oracle-case benchmark for image-encoder.")
    parser.add_argument("--source", required=True, help="Input directory with sample media files.")
    parser.add_argument("--out-dir", required=True, help="Directory for benchmark outputs and JSON report.")
    parser.add_argument("--copy-stage", action="store_true", help="Benchmark defensive copy into out-dir/stage.")
    parser.add_argument("--skip-encode", action="store_true", help="Skip ffmpeg/avifenc encode tests.")
    parser.add_argument("--quality-avif", type=int, default=60, help="Baseline AVIF quality (0-100).")
    parser.add_argument("--speed-avif", type=int, default=6, help="Baseline libaom cpu-used (0-8).")
    parser.add_argument("--quality-webp", type=int, default=85, help="Baseline WebP quality (0-100).")
    parser.add_argument("--universe", type=int, default=15000, help="Total library size for projection.")
    parser.add_argument("--max-files", type=int, default=50, help="Max files to inspect in this run.")
    args = parser.parse_args()

    src = Path(args.source).resolve()
    out = Path(args.out_dir).resolve()
    if not src.is_dir():
        print(f"ERROR: source directory does not exist: {src}", file=sys.stderr)
        return 2
    if out == src or src in out.parents:
        print("ERROR: --out-dir must not be inside --source.", file=sys.stderr)
        return 2

    out.mkdir(parents=True, exist_ok=True)
    tools = detect_tools()

    all_files = sorted(
        p for p in src.rglob("*") if p.is_file() and p.suffix.lower() in MEDIA_EXTS
    )[: args.max_files]
    if not all_files:
        print(f"ERROR: no supported media files found in {src}", file=sys.stderr)
        return 3

    # Build Live Photo index: same folder + same lowercase stem having both still + .mov
    stems_by_dir: dict[Path, dict[str, set[str]]] = {}
    for f in all_files:
        stems_by_dir.setdefault(f.parent, {}).setdefault(f.stem.lower(), set()).add(f.suffix.lower())

    metrics: list[FileMetric] = []
    total_bytes = 0
    total_hash_s = 0.0
    total_copy_s = 0.0

    for f in all_files:
        rel = str(f.relative_to(src))
        st = f.stat()
        ext = f.suffix.lower()
        partial_h, full_h, h_s, is_motion, is_anim = compute_hashes(f)
        siblings = stems_by_dir.get(f.parent, {}).get(f.stem.lower(), set())
        has_pair = (ext in {".heic", ".heif"} and ".mov" in siblings) or (
            ext == ".mov" and bool(siblings & {".heic", ".heif"})
        )

        protected_reason: str | None = None
        if st.st_size == 0:
            protected_reason = "zero_bytes"
        elif is_motion:
            protected_reason = "motion_photo_embedded_video"
        elif is_anim:
            protected_reason = "animated_multiframe"
        elif has_pair:
            protected_reason = "live_photo_pair"

        m = FileMetric(
            rel_path=rel,
            ext=ext,
            size_bytes=st.st_size,
            mtime_ns=st.st_mtime_ns,
            partial_sha256=partial_h,
            full_sha256=full_h,
            hash_seconds=round(h_s, 6),
            is_zero_bytes=(st.st_size == 0),
            is_motion_photo=is_motion,
            is_animated=is_anim,
            has_live_photo_pair=has_pair,
            protected_reason=protected_reason,
        )
        total_bytes += st.st_size
        total_hash_s += h_s

        if args.copy_stage and st.st_size > 0:
            copy_s, stable = defensive_copy(f, out / "stage" / rel)
            m.copy_seconds = round(copy_s, 6)
            m.copy_verified = stable
            total_copy_s += copy_s

        if (
            not args.skip_encode
            and protected_reason is None
            and ext in STILL_CANDIDATE_EXTS
            and st.st_size > 0
        ):
            enc_dir = out / "encoded"
            crf = round((100 - args.quality_avif) * 0.63)
            if tools["ffmpeg"]:
                ff = tools["ffmpeg"]
                stem_safe = rel.replace(os.sep, "__").replace(".", "_")
                m.encode_results.append(
                    run_encode(
                        ff,
                        f"ffmpeg_avif_8bit_q{args.quality_avif}_s{args.speed_avif}",
                        [
                            ff, "-v", "error", "-y", "-i", str(f),
                            "-c:v", "libaom-av1", "-still-picture", "1",
                            "-crf", str(crf), "-cpu-used", str(args.speed_avif),
                            "-threads", "1", "-pix_fmt", "yuv420p",
                            str(enc_dir / f"{stem_safe}_8bit.avif"),
                        ],
                        st.st_size,
                        enc_dir / f"{stem_safe}_8bit.avif",
                    )
                )
                m.encode_results.append(
                    run_encode(
                        ff,
                        f"ffmpeg_avif_10bit_q{args.quality_avif}_s{args.speed_avif}",
                        [
                            ff, "-v", "error", "-y", "-i", str(f),
                            "-c:v", "libaom-av1", "-still-picture", "1",
                            "-crf", str(crf), "-cpu-used", str(args.speed_avif),
                            "-threads", "1", "-pix_fmt", "yuv420p10le",
                            str(enc_dir / f"{stem_safe}_10bit.avif"),
                        ],
                        st.st_size,
                        enc_dir / f"{stem_safe}_10bit.avif",
                    )
                )
                m.encode_results.append(
                    run_encode(
                        ff,
                        f"ffmpeg_webp_q{args.quality_webp}_m4",
                        [
                            ff, "-v", "error", "-y", "-i", str(f),
                            "-c:v", "libwebp", "-quality", str(args.quality_webp),
                            "-compression_level", "4", "-preset", "picture",
                            str(enc_dir / f"{stem_safe}.webp"),
                        ],
                        st.st_size,
                        enc_dir / f"{stem_safe}.webp",
                    )
                )
            if tools["avifenc"]:
                av = tools["avifenc"]
                stem_safe = rel.replace(os.sep, "__").replace(".", "_")
                m.encode_results.append(
                    run_encode(
                        av,
                        f"avifenc_q{args.quality_avif}_s{args.speed_avif}",
                        [
                            av, "-q", str(args.quality_avif),
                            "-s", str(args.speed_avif),
                            str(f), str(enc_dir / f"{stem_safe}_avifenc.avif"),
                        ],
                        st.st_size,
                        enc_dir / f"{stem_safe}_avifenc.avif",
                    )
                )

        metrics.append(m)

    exif_bench: dict[str, Any] = {"skipped": True, "reason": "exiftool_not_found"}
    if tools["exiftool"]:
        non_zero = [f for f in all_files if f.stat().st_size > 0]
        exif_bench = benchmark_exiftool(tools["exiftool"], non_zero)

    hash_mb_s = (total_bytes / (1024 * 1024)) / max(total_hash_s, 1e-6)
    files_s = len(metrics) / max(total_hash_s, 1e-6)

    report: dict[str, Any] = {
        "environment": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "cpu_count": os.cpu_count(),
            "tools": tools,
        },
        "parameters": {
            "source": str(src),
            "out_dir": str(out),
            "copy_stage": args.copy_stage,
            "skip_encode": args.skip_encode,
            "universe": args.universe,
        },
        "summary": {
            "files_scanned": len(metrics),
            "total_bytes": total_bytes,
            "total_mb": round(total_bytes / (1024 * 1024), 3),
            "hash_total_s": round(total_hash_s, 4),
            "hash_mb_s": round(hash_mb_s, 2),
            "hash_files_s": round(files_s, 2),
            "projected_hash_minutes_universe": round((args.universe / max(files_s, 1e-6)) / 60.0, 2),
            "copy_total_s": round(total_copy_s, 4) if args.copy_stage else None,
            "protected_count": sum(1 for m in metrics if m.protected_reason is not None),
            "exiftool_benchmark": exif_bench,
        },
        "files": [asdict(m) for m in metrics],
    }

    report_path = out / "benchmark-report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print("=== image-encoder oracle benchmark ===")
    print(f"Platform:  {report['environment']['platform']} | Python {report['environment']['python']}")
    print("Tools:     " + ", ".join(f"{k}={'OK' if v else 'MISSING'}" for k, v in tools.items()))
    print(
        f"Scanned:   {len(metrics)} files | {report['summary']['total_mb']} MB | "
        f"hash {report['summary']['hash_mb_s']} MB/s ({report['summary']['hash_files_s']} files/s)"
    )
    print(f"Protected: {report['summary']['protected_count']} (zero-bytes / live / motion / animated)")
    if args.copy_stage:
        print(f"Stage copy: {total_copy_s:.4f}s")
    if not exif_bench.get("skipped"):
        print(
            f"ExifTool:  single={exif_bench['single_spawn_s']}s vs "
            f"stay_open={exif_bench['stay_open_s']}s (speedup {exif_bench['speedup']}x)"
        )
    print(f"Report:    {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
