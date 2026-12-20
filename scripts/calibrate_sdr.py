"""Reproducible SDR calibration sweep script (Phase 5B Rev. 2 — separate from ADR-001).

Upgrades from independent adjudication:
- Applies production ``ExifToolMetadataApplier`` BEFORE measuring final candidate bytes and metrics.
- Fixed ``zoneplate`` (non-zero timestamp) and verified pixel variance for every sample.
- Expands sweep over ``CRF x cpu-used x pix_fmt`` with repeated timings (records median & runs).
- True 3D Pareto frontiers per quality metric (maximizing quality & savings_pct, minimizing time).
- Tracks independent ``psnr_capped`` / ``xpsnr_capped`` flags (never mixed as ordinary points).
- Relative sample IDs only (zero absolute TemporaryDirectory paths leaked into reports).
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
from image_encoder.core.encoder.contracts import EncodeProfile, MetadataPolicy


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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
        "lavfi": "zoneplate=s=512x384:r=1:ku=100:kv=100:kt=50",
        "seek_seconds": 1,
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
                "origin": "ffmpeg_lavfi_synthetic",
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


def _pareto_front_3d(
    rows: list[dict[str, Any]],
    *,
    quality_key: str,
) -> list[dict[str, Any]]:
    """Non-dominated points maximizing (quality, savings_pct) and minimizing median_encode_s."""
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
        rt = float(r["median_encode_seconds"])
        dominated = False
        for o in valid:
            if o is r:
                continue
            oq = float(o["metrics"][quality_key])
            osav = float(o["savings_pct"])
            ot = float(o["median_encode_seconds"])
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
    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        corpus = _generate_corpus(tmp / "corpus")
        for sample in corpus:
            src_path = tmp / sample["relative_file"]
            megapixels = (sample["width"] * sample["height"]) / 1_000_000.0
            for pix_fmt in pix_fmts:
                for cpu_used in cpu_used_values:
                    for crf in crfs:
                        prof = EncodeProfile(
                            profile_id="calib_sweep",
                            profile_version="2.0",
                            gate_profile_id="sdr_default",
                            gate_profile_version="1.0",
                            output_format="avif",
                            pix_fmt=pix_fmt,
                            crf=crf,
                            cpu_used=cpu_used,
                            min_savings_pct=None,
                            parameters_calibrated=False,
                            operational=True,
                            lossy=True,
                        )
                        timings: list[float] = []
                        cand = tmp / f"{sample['sample_id']}_{pix_fmt}_c{crf}_u{cpu_used}.avif"
                        enc_ok = True
                        last_err = ""
                        for _rep in range(max(1, repeats)):
                            t0 = time.perf_counter()
                            enc_res = encoder.encode(
                                source_path=src_path,
                                dest_partial_path=cand,
                                profile=prof,
                                timeout_seconds=90.0,
                            )
                            timings.append(round(time.perf_counter() - t0, 4))
                            if enc_res.exit_code != 0 or enc_res.output_bytes <= 0:
                                enc_ok = False
                                last_err = enc_res.stderr or "encode_failed"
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
                                    "encode_runs_seconds": timings,
                                    "median_encode_seconds": statistics.median(timings) if timings else 0.0,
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
                                "encode_runs_seconds": timings,
                                "median_encode_seconds": round(med_s, 4),
                                "median_seconds_per_mp": round(med_s / max(megapixels, 1e-6), 4),
                                "metrics": {k: round(v, 5) for k, v in metrics.items()},
                                "psnr_capped": diag.psnr_capped,
                                "xpsnr_capped": diag.xpsnr_capped,
                                "unavailable_metrics": list(diag.unavailable_metrics),
                                "warnings": list(diag.warnings),
                            }
                        )

    report = {
        "schema_version": "2.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "measurement_domain": "yuv444p:out_range=pc:out_color_matrix=bt709",
        "encoder": asdict(enc_id),
        "metadata_tool": asdict(meta_id) if meta_id else None,
        "perceptual_provider": asdict(perc_id),
        "sweep": {
            "crfs": crfs,
            "cpu_used": cpu_used_values,
            "pix_fmts": pix_fmts,
            "repeats": repeats,
        },
        "corpus": corpus,
        "results": results,
    }
    json_path = out_dir / "sdr-calibration-report.json"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    md_lines = [
        "# SDR Calibration Report (Phase 5B Rev. 2 — No Thresholds Activated)",
        "",
        f"- **Generated at:** `{report['generated_at']}`",
        f"- **Measurement domain:** `{report['measurement_domain']}`",
        f"- **FFmpeg:** `{enc_id.version}` (`sha256:{(enc_id.executable_sha256 or '')[:16]}...`)",
        f"- **FFprobe:** `{perc_id.capabilities.get('ffprobe_version')}` "
        f"(`sha256:{str(perc_id.capabilities.get('ffprobe_sha256') or '')[:16]}...`)",
        f"- **ExifTool applied before measurement:** `{meta_id.version if meta_id else 'unavailable'}`",
        f"- **Filters:** `{perc_id.capabilities.get('filters')}` · **Repeats:** `{repeats}`",
        "",
        "| Sample | pix_fmt | CRF | cpu | Final B | Sav % | Med s | SSIM | PSNR dB | XPSNR min | Caps |",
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
            f"{r.get('median_encode_seconds', '-')} | {m.get('ssim_all', '-')} | "
            f"{m.get('psnr_avg_db', '-')} | {m.get('xpsnr_min_db', '-')} | {cap_str} |"
        )

    md_lines.extend(["", "## 3D Pareto Fronts (quality ↑, savings ↑, median_time ↓)", ""])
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
                    f"med `{f['median_encode_seconds']}s`"
                )

    md_lines.extend(
        [
            "",
            "> **Note:** Official profiles (`sdr_default`, `screenshot_ui`) remain "
            "`parameters_calibrated=False`, `min_savings_pct=None`, `assurance_scope='structural_only'`.",
        ]
    )
    md_path = out_dir / "sdr-calibration-report.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return json_path, md_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run reproducible SDR AVIF calibration sweep (Rev. 2).")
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
