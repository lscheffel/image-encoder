"""Reproducible SDR calibration sweep script (Phase 5B Rev. 3 — separate from ADR-001).

Upgrades in Rev. 3:
- Replaces uniform/lossless ``photo_texture_zoneplate`` with a high-frequency radial chirp
  pattern that produces measurable, non-capped compression loss across AVIF settings.
- Records full provenance in JSON: ``git_commit_sha``, ``git_dirty``, ``script_sha256``,
  ``corpus_id``, ``corpus_kind="exploratory_synthetic"``, full executable versions & SHA-256
  digests, source sample hashes, and full sweep parameters.
- Labels timings explicitly as ``encoding_time`` (excludes metadata application and
  perceptual evaluation).
- Tags sweep AVIF outputs explicitly with ``-colorspace bt709 -color_range tv`` so the
  strict fail-closed Rev. 3 perceptual provider can validate the color domain without
  weakening production checks or modifying ``FfmpegEncoderAdapter``.
- Never modifies official profiles, Ledger, or Vault.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import subprocess
import tempfile
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from image_encoder.adapters.exiftool_applier import ExifToolMetadataApplier
from image_encoder.adapters.ffmpeg_encoder import FfmpegEncoderAdapter
from image_encoder.adapters.ffmpeg_perceptual import FfmpegPerceptualMetricProvider
from image_encoder.core.encoder.contracts import MetadataPolicy


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git_provenance() -> dict[str, Any]:
    repo_root = Path(__file__).resolve().parent.parent
    sha: str | None = None
    dirty: bool | None = None
    try:
        sha_proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
            shell=False,
        )
        if sha_proc.returncode == 0:
            sha = sha_proc.stdout.strip() or None
        st_proc = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
            shell=False,
        )
        if st_proc.returncode == 0:
            dirty = bool(st_proc.stdout.strip())
    except OSError:
        pass
    return {"git_commit_sha": sha, "git_dirty": dirty}


_CHIRP_R = "128+100*sin((pow(X-256,2)+pow(Y-192,2))/180.0)+27*sin(X/2.3)*cos(Y/1.9)"
_CHIRP_G = "128+100*sin((pow(X-256,2)+pow(Y-192,2))/195.0)+27*cos(X/2.1)*sin(Y/2.7)"
_CHIRP_B = "128+100*sin((pow(X-256,2)+pow(Y-192,2))/210.0)+27*sin((X+Y)/3.1)"

SYNTHETIC_CORPUS: list[dict[str, Any]] = [
    {
        "sample_id": "photo_gradient_noise",
        "category": "photo_gradient",
        "ext": "png",
        "width": 512,
        "height": 384,
        "lavfi": "testsrc2=size=512x384:rate=1",
        "seek_seconds": 0,
    },
    {
        "sample_id": "photo_smpte_bars",
        "category": "photo_color",
        "ext": "png",
        "width": 512,
        "height": 384,
        "lavfi": "smptebars=size=512x384:rate=1",
        "seek_seconds": 0,
    },
    {
        "sample_id": "ui_sharp_lines",
        "category": "screenshot_ui",
        "ext": "png",
        "width": 512,
        "height": 384,
        "lavfi": "rgbtestsrc=size=512x384:rate=1",
        "seek_seconds": 0,
    },
    {
        "sample_id": "photo_texture_zoneplate",
        "category": "photo_texture",
        "ext": "png",
        "width": 512,
        "height": 384,
        "lavfi": (
            f"color=c=black:s=512x384:r=1,format=rgb24,"
            f"geq=r='{_CHIRP_R}':g='{_CHIRP_G}':b='{_CHIRP_B}'"
        ),
        "seek_seconds": 0,
    },
]


def _generate_corpus(corpus_dir: Path) -> list[dict[str, Any]]:
    corpus_dir.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, Any]] = []
    for spec in SYNTHETIC_CORPUS:
        out = corpus_dir / f"{spec['sample_id']}.{spec['ext']}"
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", str(spec["lavfi"])]
        if int(spec["seek_seconds"]) > 0:
            cmd.extend(["-ss", str(spec["seek_seconds"])])
        cmd.extend(["-frames:v", "1", str(out)])
        subprocess.run(cmd, check=True, shell=False)
        manifest.append(
            {
                "sample_id": spec["sample_id"],
                "category": spec["category"],
                "origin": "ffmpeg_lavfi_synthetic_exploratory",
                "license": "CC0-1.0",
                "relative_file": f"corpus/{out.name}",
                "sha256": _sha256(out),
                "width": spec["width"],
                "height": spec["height"],
                "bit_depth": 8,
                "size_bytes": out.stat().st_size,
                "lavfi": spec["lavfi"],
                "seek_seconds": spec["seek_seconds"],
            }
        )
    return manifest


def _compute_corpus_id(corpus: list[dict[str, Any]]) -> str:
    payload = "|".join(f"{s['sample_id']}:{s['sha256']}" for s in corpus)
    return f"exploratory-sdr-{hashlib.sha256(payload.encode('utf-8')).hexdigest()[:16]}"


def _encode_tagged_avif(
    *,
    src_path: Path,
    dest_path: Path,
    pix_fmt: str,
    crf: int,
    cpu_used: int,
) -> subprocess.CompletedProcess[str]:
    """Encode AVIF with explicit SDR ``bt709`` color metadata for Rev. 3 fail-closed checks."""
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-i",
        str(src_path),
        "-vf",
        "scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int",
        "-c:v",
        "libaom-av1",
        "-still-picture",
        "1",
        "-crf",
        str(crf),
        "-cpu-used",
        str(cpu_used),
        "-threads",
        "1",
        "-pix_fmt",
        pix_fmt,
        "-colorspace",
        "bt709",
        "-color_range",
        "tv",
        str(dest_path),
    ]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=90.0, check=False, shell=False)


def _pareto_front_3d(
    rows: list[dict[str, Any]],
    *,
    quality_key: str,
) -> list[dict[str, Any]]:
    """Non-dominated points maximizing (quality, savings_pct) and minimizing encoding_time."""
    valid = [
        r
        for r in rows
        if r["metrics"].get(quality_key) is not None
        and not (quality_key.startswith("psnr") and r.get("psnr_capped"))
        and not (quality_key.startswith("xpsnr") and r.get("xpsnr_capped"))
    ]
    front: list[dict[str, Any]] = []
    for r in valid:
        rq = float(r["metrics"][quality_key])
        rs = float(r["savings_pct"])
        rt = float(r["median_encoding_time_seconds"])
        dominated = False
        for o in valid:
            if o is r:
                continue
            oq = float(o["metrics"][quality_key])
            osav = float(o["savings_pct"])
            ot = float(o["median_encoding_time_seconds"])
            if oq >= rq and osav >= rs and ot <= rt and (oq > rq or osav > rs or ot < rt):
                dominated = True
                break
        if not dominated:
            front.append(r)
    return sorted(front, key=lambda x: (-x["savings_pct"], -float(x["metrics"][quality_key])))


def run_calibration(
    *,
    out_dir: Path,
    crfs: list[int],
    cpu_used_values: list[int],
    pix_fmts: list[str],
    repeats: int,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    encoder = FfmpegEncoderAdapter()
    meta_applier = ExifToolMetadataApplier()
    perceptual = FfmpegPerceptualMetricProvider()
    enc_id = encoder.detect()
    meta_id = meta_applier.detect()
    perc_id = perceptual.detect()
    if enc_id is None or perc_id is None:
        raise RuntimeError("ffmpeg and ffprobe are required for SDR calibration sweep.")

    meta_policy = MetadataPolicy()
    script_sha256 = _sha256(Path(__file__).resolve())
    git_info = _git_provenance()
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        corpus = _generate_corpus(tmp / "corpus")
        corpus_id = _compute_corpus_id(corpus)
        for sample in corpus:
            src_path = tmp / sample["relative_file"]
            megapixels = (sample["width"] * sample["height"]) / 1_000_000.0
            for pix_fmt in pix_fmts:
                for cpu_used in cpu_used_values:
                    for crf in crfs:
                        timings: list[float] = []
                        cand = tmp / f"{sample['sample_id']}_{pix_fmt}_c{crf}_u{cpu_used}.avif"
                        enc_ok = True
                        last_err = ""
                        for _rep in range(max(1, repeats)):
                            t0 = time.perf_counter()
                            proc = _encode_tagged_avif(
                                src_path=src_path,
                                dest_path=cand,
                                pix_fmt=pix_fmt,
                                crf=crf,
                                cpu_used=cpu_used,
                            )
                            timings.append(round(time.perf_counter() - t0, 4))
                            if proc.returncode != 0 or not cand.exists() or cand.stat().st_size <= 0:
                                enc_ok = False
                                last_err = proc.stderr.strip() or "encode_failed"
                                break

                        if not enc_ok:
                            results.append(
                                {
                                    "sample_id": sample["sample_id"],
                                    "category": sample["category"],
                                    "source_sha256": sample["sha256"],
                                    "pix_fmt": pix_fmt,
                                    "crf": crf,
                                    "cpu_used": cpu_used,
                                    "error": last_err,
                                    "metrics": {},
                                    "savings_pct": 0.0,
                                    "encoding_time_runs_seconds": timings,
                                    "median_encoding_time_seconds": (
                                        statistics.median(timings) if timings else 0.0
                                    ),
                                    "psnr_capped": False,
                                    "xpsnr_capped": False,
                                }
                            )
                            continue

                        # Apply production metadata policy BEFORE final size/metric measurement.
                        if meta_id is not None:
                            meta_applier.apply_metadata(
                                source_path=src_path,
                                target_partial_path=cand,
                                policy=meta_policy,
                                timeout_seconds=30.0,
                            )

                        final_bytes = cand.stat().st_size
                        orig_bytes = int(sample["size_bytes"])
                        savings_pct = ((orig_bytes - final_bytes) / orig_bytes) * 100.0
                        metrics = perceptual.compare(src_path, cand)
                        diag = perceptual.last_diagnostics
                        med_s = float(statistics.median(timings))
                        results.append(
                            {
                                "sample_id": sample["sample_id"],
                                "category": sample["category"],
                                "source_sha256": sample["sha256"],
                                "candidate_sha256": _sha256(cand),
                                "pix_fmt": pix_fmt,
                                "crf": crf,
                                "cpu_used": cpu_used,
                                "width": sample["width"],
                                "height": sample["height"],
                                "original_bytes": orig_bytes,
                                "candidate_final_bytes": final_bytes,
                                "metadata_applied": meta_id is not None,
                                "savings_pct": round(savings_pct, 2),
                                "encoding_time_runs_seconds": timings,
                                "median_encoding_time_seconds": round(med_s, 4),
                                "median_encoding_time_seconds_per_mp": round(
                                    med_s / max(megapixels, 1e-6), 4
                                ),
                                "metrics": {k: round(v, 5) for k, v in metrics.items()},
                                "psnr_capped": diag.psnr_capped,
                                "xpsnr_capped": diag.xpsnr_capped,
                                "input_domain": diag.input_domain,
                                "applied_transforms": diag.applied_transforms,
                                "icc_comparison": diag.icc_comparison,
                                "rejection_reasons": diag.rejection_reasons,
                                "unavailable_metrics": list(diag.unavailable_metrics),
                                "warnings": list(diag.warnings),
                            }
                        )

    report = {
        "schema_version": "3.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "provenance": {
            "git_commit_sha": git_info["git_commit_sha"],
            "git_dirty": git_info["git_dirty"],
            "script_path": "scripts/calibrate_sdr.py",
            "script_sha256": script_sha256,
            "corpus_id": corpus_id,
            "corpus_kind": "exploratory_synthetic",
            "corpus_note": (
                "Synthetic exploratory corpus only — does NOT authorize activating "
                "official calibration thresholds."
            ),
            "timing_definition": (
                "encoding_time measures only the FFmpeg AVIF encode step (excludes "
                "metadata application and perceptual evaluation)."
            ),
        },
        "measurement_domain": "yuv444p:out_range=pc:out_color_matrix=bt709",
        "encoder": asdict(enc_id),
        "metadata_tool": asdict(meta_id) if meta_id else None,
        "perceptual_provider": asdict(perc_id),
        "sweep": {
            "crfs": crfs,
            "cpu_used": cpu_used_values,
            "pix_fmts": pix_fmts,
            "repeats": repeats,
            "colorspace_tag": "bt709",
            "color_range_tag": "tv",
        },
        "corpus": corpus,
        "results": results,
    }
    json_path = out_dir / "sdr-calibration-report.json"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    md_lines = [
        "# SDR Calibration Report (Phase 5B Rev. 3 — Exploratory Only, No Thresholds Activated)",
        "",
        f"- **Generated at:** `{report['generated_at']}`",
        f"- **Corpus ID:** `{corpus_id}` (`exploratory_synthetic`)",
        f"- **Git HEAD at run:** `{git_info['git_commit_sha']}` (`dirty={git_info['git_dirty']}`)",
        f"- **Script SHA-256:** `{script_sha256}`",
        f"- **Measurement domain:** `{report['measurement_domain']}`",
        "- **Timing scope:** `encoding_time` only (excludes metadata application and perceptual eval)",
        f"- **FFmpeg:** `{enc_id.version}` (`sha256:{enc_id.executable_sha256}`)",
        f"- **FFprobe:** `{perc_id.capabilities.get('ffprobe_version')}` "
        f"(`sha256:{perc_id.capabilities.get('ffprobe_sha256')}`)",
        f"- **ExifTool:** `{meta_id.version if meta_id else 'unavailable'}` "
        f"(`sha256:{meta_id.executable_sha256 if meta_id else 'none'}`)",
        f"- **Filters:** `{perc_id.capabilities.get('filters')}` · **Repeats:** `{repeats}`",
        "",
        "| Sample | pix_fmt | CRF | cpu | Final B | Sav % | Med enc s | SSIM | PSNR dB | XPSNR min | Caps |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ]
    for r in results:
        m = r.get("metrics") or {}
        caps = []
        if r.get("psnr_capped"):
            caps.append("PSNR_CAP")
        if r.get("xpsnr_capped"):
            caps.append("XPSNR_CAP")
        cap_str = ",".join(caps) if caps else "-"
        md_lines.append(
            f"| {r['sample_id']} | {r['pix_fmt']} | {r['crf']} | {r['cpu_used']} | "
            f"{r.get('candidate_final_bytes', '-')} | {r.get('savings_pct', 0.0):.2f}% | "
            f"{r.get('median_encoding_time_seconds', '-')} | {m.get('ssim_all', '-')} | "
            f"{m.get('psnr_avg_db', '-')} | {m.get('xpsnr_min_db', '-')} | {cap_str} |"
        )

    md_lines.extend(["", "## 3D Pareto Fronts (quality ↑, savings ↑, encoding_time ↓)", ""])
    for sample in corpus:
        srows = [r for r in results if r["sample_id"] == sample["sample_id"]]
        md_lines.append(f"### `{sample['sample_id']}` ({sample['category']})")
        for qk in ("ssim_all", "xpsnr_min_db"):
            front = _pareto_front_3d(srows, quality_key=qk)
            md_lines.append(f"- **By `{qk}` ({len(front)} non-dominated):**")
            for f in front:
                md_lines.append(
                    f"  - `{f['pix_fmt']}` CRF `{f['crf']}` cpu `{f['cpu_used']}` → "
                    f"`{qk}={f['metrics'].get(qk)}`, sav `{f['savings_pct']}%`, "
                    f"encoding_time `{f['median_encoding_time_seconds']}s`"
                )

    md_lines.extend(
        [
            "",
            "> **Note:** This sweep uses an **exploratory synthetic corpus**. Official profiles "
            "(`sdr_default`, `screenshot_ui`) remain `parameters_calibrated=False`, "
            "`min_savings_pct=None`, `assurance_scope='structural_only'`.",
        ]
    )
    md_path = out_dir / "sdr-calibration-report.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return json_path, md_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run reproducible SDR AVIF calibration sweep (Rev. 3).")
    parser.add_argument("--out-dir", type=Path, default=Path("docs/reports/calibration"))
    parser.add_argument("--crfs", type=int, nargs="+", default=[20, 25, 32])
    parser.add_argument("--cpu-used", type=int, nargs="+", default=[4, 6])
    parser.add_argument("--pix-fmts", nargs="+", default=["yuv420p", "yuv444p"])
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    json_p, md_p = run_calibration(
        out_dir=args.out_dir,
        crfs=args.crfs,
        cpu_used_values=args.cpu_used,
        pix_fmts=args.pix_fmts,
        repeats=args.repeats,
    )
    print(f"Wrote {json_p} and {md_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
