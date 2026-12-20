"""Reproducible SDR calibration sweep script (Phase 5B — separate from ADR-001).

Generates a deterministic synthetic corpus (zero personal/copyrighted photos), runs
a controlled ``CRF x cpu-used x pix_fmt`` sweep using production ``FfmpegEncoderAdapter``
and ``FfmpegPerceptualMetricProvider``, and emits JSON + Markdown reports with Pareto
candidates and a human A/B review template. Never modifies official profiles or Ledger.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import tempfile
import time
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from image_encoder.adapters.ffmpeg_encoder import FfmpegEncoderAdapter
from image_encoder.adapters.ffmpeg_perceptual import FfmpegPerceptualMetricProvider
from image_encoder.core.encoder.contracts import EncodeProfile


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
    },
    {
        "sample_id": "photo_smpte_bars",
        "category": "photo_color",
        "ext": "png",
        "width": 512,
        "height": 384,
        "lavfi": "smptebars=size=512x384:rate=1",
    },
    {
        "sample_id": "ui_sharp_lines",
        "category": "screenshot_ui",
        "ext": "png",
        "width": 512,
        "height": 384,
        "lavfi": "rgbtestsrc=size=512x384:rate=1",
    },
    {
        "sample_id": "photo_texture_zoneplate",
        "category": "photo_texture",
        "ext": "png",
        "width": 512,
        "height": 384,
        "lavfi": "zoneplate=s=512x384:r=1",
    },
]


def _generate_corpus(corpus_dir: Path) -> list[dict[str, Any]]:
    corpus_dir.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, Any]] = []
    for spec in SYNTHETIC_CORPUS:
        out = corpus_dir / f"{spec['sample_id']}.{spec['ext']}"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                str(spec["lavfi"]),
                "-frames:v",
                "1",
                str(out),
            ],
            check=True,
            shell=False,
        )
        manifest.append(
            {
                "sample_id": spec["sample_id"],
                "category": spec["category"],
                "origin": "ffmpeg_lavfi_synthetic",
                "license": "CC0-1.0",
                "path": str(out),
                "sha256": _sha256(out),
                "width": spec["width"],
                "height": spec["height"],
                "bit_depth": 8,
                "size_bytes": out.stat().st_size,
                "lavfi": spec["lavfi"],
            }
        )
    return manifest


def _pareto_front(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return non-dominated points maximizing (ssim_all, savings_pct)."""
    valid = [r for r in rows if r["metrics"].get("ssim_all") is not None]
    front: list[dict[str, Any]] = []
    for r in valid:
        dominated = False
        for o in valid:
            if o is r:
                continue
            if (
                o["metrics"]["ssim_all"] >= r["metrics"]["ssim_all"]
                and o["savings_pct"] >= r["savings_pct"]
                and (
                    o["metrics"]["ssim_all"] > r["metrics"]["ssim_all"]
                    or o["savings_pct"] > r["savings_pct"]
                )
            ):
                dominated = True
                break
        if not dominated:
            front.append(r)
    return sorted(front, key=lambda x: (-x["savings_pct"], -x["metrics"]["ssim_all"]))


def run_calibration(
    *,
    out_dir: Path,
    crfs: list[int],
    cpu_used_values: list[int],
    pix_fmts: list[str],
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    encoder = FfmpegEncoderAdapter()
    perceptual = FfmpegPerceptualMetricProvider()
    enc_id = encoder.detect()
    perc_id = perceptual.detect()
    if enc_id is None or perc_id is None:
        raise RuntimeError("ffmpeg/ffprobe required to run SDR calibration sweep.")

    results: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        corpus = _generate_corpus(tmp / "corpus")
        for sample in corpus:
            src_path = Path(sample["path"])
            megapixels = (sample["width"] * sample["height"]) / 1_000_000.0
            for pix_fmt in pix_fmts:
                for cpu_used in cpu_used_values:
                    for crf in crfs:
                        prof = EncodeProfile(
                            profile_id="calib_sweep",
                            profile_version="1.0",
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
                        cand = tmp / f"{sample['sample_id']}_{pix_fmt}_c{crf}_u{cpu_used}.avif"
                        t0 = time.perf_counter()
                        enc_res = encoder.encode(
                            source_path=src_path,
                            dest_partial_path=cand,
                            profile=prof,
                            timeout_seconds=60.0,
                        )
                        elapsed = time.perf_counter() - t0
                        if enc_res.exit_code != 0 or enc_res.output_bytes <= 0:
                            results.append(
                                {
                                    "sample_id": sample["sample_id"],
                                    "category": sample["category"],
                                    "source_sha256": sample["sha256"],
                                    "pix_fmt": pix_fmt,
                                    "crf": crf,
                                    "cpu_used": cpu_used,
                                    "error": enc_res.stderr or "encode_failed",
                                    "metrics": {},
                                    "savings_pct": 0.0,
                                }
                            )
                            continue
                        metrics = perceptual.compare(src_path, cand)
                        orig_bytes = int(sample["size_bytes"])
                        cand_bytes = int(enc_res.output_bytes)
                        savings_pct = ((orig_bytes - cand_bytes) / orig_bytes) * 100.0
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
                                "candidate_bytes": cand_bytes,
                                "savings_pct": round(savings_pct, 2),
                                "encode_seconds": round(elapsed, 3),
                                "seconds_per_mp": round(elapsed / max(megapixels, 1e-6), 3),
                                "metrics": {k: round(v, 5) for k, v in metrics.items()},
                                "unavailable_metrics": list(
                                    perceptual.last_diagnostics.unavailable_metrics
                                ),
                                "warnings": list(perceptual.last_diagnostics.warnings),
                            }
                        )

    report = {
        "schema_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "encoder": asdict(enc_id),
        "perceptual_provider": asdict(perc_id),
        "sweep": {"crfs": crfs, "cpu_used": cpu_used_values, "pix_fmts": pix_fmts},
        "corpus": corpus,
        "results": results,
    }
    json_path = out_dir / "sdr-calibration-report.json"
    json_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    md_lines = [
        "# SDR Calibration Report (Phase 5B — Provisional, No Thresholds Activated)",
        "",
        f"- **Generated at:** `{report['generated_at']}`",
        f"- **FFmpeg:** `{enc_id.version}` (`sha256:{(enc_id.executable_sha256 or '')[:16]}...`)",
        f"- **Filters:** `{perc_id.capabilities.get('filters')}`",
        f"- **Measurement domain:** `{perc_id.capabilities.get('measurement_domain')}`",
        "",
        (
            "| Sample | pix_fmt | CRF | cpu-used | Orig B | Cand B | Savings % "
            "| s | SSIM | PSNR dB | XPSNR avg dB |"
        ),
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in results:
        m = r.get("metrics") or {}
        md_lines.append(
            f"| {r['sample_id']} | {r['pix_fmt']} | {r['crf']} | {r['cpu_used']} | "
            f"{r.get('original_bytes', '-')} | {r.get('candidate_bytes', '-')} | "
            f"{r.get('savings_pct', 0.0):.2f}% | {r.get('encode_seconds', '-')} | "
            f"{m.get('ssim_all', '-')} | {m.get('psnr_avg_db', '-')} | {m.get('xpsnr_avg_db', '-')} |"
        )

    md_lines.extend(["", "## Pareto Front (per sample)", ""])
    for sample in corpus:
        sample_rows = [r for r in results if r["sample_id"] == sample["sample_id"]]
        front = _pareto_front(sample_rows)
        md_lines.append(f"### `{sample['sample_id']}` ({sample['category']})")
        for f in front:
            md_lines.append(
                f"- `{f['pix_fmt']}` CRF `{f['crf']}` cpu-used `{f['cpu_used']}` → "
                f"savings `{f['savings_pct']}%`, SSIM `{f['metrics'].get('ssim_all')}`, "
                f"PSNR `{f['metrics'].get('psnr_avg_db')} dB`, XPSNR `{f['metrics'].get('xpsnr_avg_db')} dB`"
            )

    md_lines.extend(
        [
            "",
            "## Human A/B Review Checklist (Pending Adjudication)",
            "- [ ] Small text legibility & chroma bleed (`4:2:0` vs `4:4:4` on `ui_sharp_lines`)",
            "- [ ] Gradient banding (`photo_gradient_noise`)",
            "- [ ] Fine texture retention (`photo_texture_zoneplate`)",
            "- [ ] Color bar accuracy (`photo_smpte_bars`)",
            "",
            (
                "> **Note:** Official profiles (`sdr_default`, `screenshot_ui`) "
                "remain `parameters_calibrated=False`."
            ),
        ]
    )
    md_path = out_dir / "sdr-calibration-report.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    return json_path, md_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Run reproducible SDR AVIF calibration sweep.")
    parser.add_argument("--out-dir", type=Path, default=Path("docs/reports/calibration"))
    parser.add_argument("--crfs", type=int, nargs="+", default=[20, 25, 32])
    parser.add_argument("--cpu-used", type=int, nargs="+", default=[6])
    parser.add_argument("--pix-fmts", nargs="+", default=["yuv420p", "yuv444p"])
    args = parser.parse_args()
    json_p, md_p = run_calibration(
        out_dir=args.out_dir,
        crfs=args.crfs,
        cpu_used_values=args.cpu_used,
        pix_fmts=args.pix_fmts,
    )
    print(f"Wrote {json_p} and {md_p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
