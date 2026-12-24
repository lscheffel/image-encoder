"""Corpus-aware integrated SDR calibration harness (M1-A.3a).

Features:
- Ingests official corpus manifests (files.csv + licenses.csv) by asset ID and verifies SHA-256.
- Routes through application.encode.plan_encode() + execute_encode() with real CompositeMediaInspector.
- Persists encoded AVIF artifacts in a configurable directory (no sole reliance on TemporaryDirectory).
- Supports metric-only re-evaluation (--recover-metrics-from) without re-encoding.
- Supports configurable perceptual metric timeout for high-megapixel images.
- Refuses to overwrite existing report files unless --overwrite is explicitly specified.
- Never modifies official profiles, manifests, or governance invariants.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import statistics
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from image_encoder.adapters.avifenc_encoder import compute_icc_sha256
from image_encoder.adapters.ffmpeg_perceptual import FfmpegPerceptualMetricProvider
from image_encoder.application.encode import execute_encode, plan_encode
from image_encoder.application.quality_gate import build_default_composite_inspector
from image_encoder.core.encoder.contracts import MetadataPolicy


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git_provenance() -> dict[str, str | None]:
    def _run(args: list[str]) -> str | None:
        proc = subprocess.run(args, capture_output=True, text=True, check=False, shell=False)
        return proc.stdout.strip() or None if proc.returncode == 0 else None

    return {
        "git_branch": _run(["git", "branch", "--show-current"]),
        "git_head": _run(["git", "rev-parse", "HEAD"]),
        "main_head": _run(["git", "rev-parse", "main"]),
    }


def load_and_verify_corpus_selection(
    *,
    corpus_root: Path,
    origin_class: str | None = "CAMERA_ORIGINAL",
    sample_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Load corpus v1.1 manifest rows, filter eligibility, and verify SHA-256 on disk."""
    man_dir = corpus_root / "manifests"
    files_csv = man_dir / "files.csv"
    lic_csv = man_dir / "licenses.csv"
    if not files_csv.is_file() or not lic_csv.is_file():
        raise FileNotFoundError(f"Missing official manifests under {man_dir}")

    frows = list(csv.DictReader(files_csv.read_text(encoding="utf-8").splitlines()))
    lrows = {r["id"]: r for r in csv.DictReader(lic_csv.read_text(encoding="utf-8").splitlines())}
    id_filter = set(sample_ids) if sample_ids else None

    selected: list[dict[str, Any]] = []
    for row in frows:
        rid = row["id"]
        if id_filter is not None and rid not in id_filter:
            continue
        if origin_class is not None and row.get("origin_class") != origin_class:
            continue
        if row.get("test_eligibility") == "EXCLUDED_QUARANTINED":
            continue
        lic = lrows.get(rid)
        if lic is None:
            raise ValueError(f"Missing license record for asset ID {rid}")
        fpath = corpus_root / row["rel_path"]
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing corpus file for {rid}: {fpath}")
        actual_sha = _sha256(fpath)
        if actual_sha != row["sha256"]:
            raise ValueError(
                f"SHA-256 mismatch for {rid}: manifest={row['sha256']}, disk={actual_sha}"
            )
        selected.append({**row, "license": lic, "abs_path": str(fpath)})

    if not selected:
        raise ValueError("No eligible corpus samples matched the supplied selection.")
    return selected


def _aggregate(recs: list[dict[str, Any]]) -> dict[str, Any]:
    savs = [float(x["savings_pct"]) for x in recs if x.get("savings_pct") is not None]
    ssims = [
        float(x["metrics"]["ssim_all"])
        for x in recs
        if x.get("metrics", {}).get("ssim_all") is not None
    ]
    psnrs = [
        float(x["metrics"]["psnr_avg_db"])
        for x in recs
        if x.get("metrics", {}).get("psnr_avg_db") is not None
    ]
    xpsnrs = [
        float(x["metrics"]["xpsnr_min_db"])
        for x in recs
        if x.get("metrics", {}).get("xpsnr_min_db") is not None
    ]
    verdicts: dict[str, int] = defaultdict(int)
    for x in recs:
        verdicts[str(x.get("integrity_verdict"))] += 1
    return {
        "total": len(recs),
        "integrity_verdicts": dict(sorted(verdicts.items())),
        "icc_exact_match": sum(1 for x in recs if x.get("icc_exact_match") is True),
        "ssim_present": len(ssims),
        "psnr_present": len(psnrs),
        "xpsnr_present": len(xpsnrs),
        "median_savings_pct": round(statistics.median(savs), 2) if savs else None,
        "median_ssim_all": round(statistics.median(ssims), 5) if ssims else None,
        "median_psnr_avg_db": round(statistics.median(psnrs), 2) if psnrs else None,
        "median_xpsnr_min_db": round(statistics.median(xpsnrs), 2) if xpsnrs else None,
    }


def _write_report_safe(path: Path, payload: dict[str, Any], *, overwrite: bool) -> str:
    if path.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite existing report: {path} (use --overwrite to replace).")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return _sha256(path)


def run_harness(
    *,
    corpus_root: Path,
    artifact_dir: Path,
    report_path: Path,
    origin_class: str | None = "CAMERA_ORIGINAL",
    sample_ids: list[str] | None = None,
    profile_id: str = "sdr_default",
    perceptual_timeout_s: float = 120.0,
    encode_timeout_s: float = 300.0,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Run the integrated corpus-aware SDR harness preserving encoded AVIF artifacts."""
    if report_path.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing report: {report_path} (use --overwrite to replace)."
        )

    selected = load_and_verify_corpus_selection(
        corpus_root=corpus_root,
        origin_class=origin_class,
        sample_ids=sample_ids,
    )
    artifact_dir.mkdir(parents=True, exist_ok=True)
    src_dir = artifact_dir / "inputs"
    dst_dir = artifact_dir / "encoded"
    work_dir = artifact_dir / "work"
    jdir = artifact_dir / "journal"
    cat_path = artifact_dir / "catalog.sqlite"
    plan_path = artifact_dir / "encode-plan.json"
    src_dir.mkdir(parents=True, exist_ok=True)
    for item in selected:
        link = src_dir / f"{item['id']}{Path(item['rel_path']).suffix}"
        if link.exists() or link.is_symlink():
            link.unlink()
        os.symlink(item["abs_path"], link)

    t0 = time.perf_counter()
    inspector = build_default_composite_inspector()
    perceptual = FfmpegPerceptualMetricProvider(timeout_seconds=perceptual_timeout_s)
    plan_res = plan_encode(
        source_root=src_dir,
        dest_root=dst_dir,
        plan_path=plan_path,
        profile_id=profile_id,
        uncalibrated_perceptual_opt_in=True,
        perceptual_metrics_enabled=True,
        metadata_policy=MetadataPolicy(),
        perceptual_provider=perceptual,
    )
    if not plan_res.ok:
        raise RuntimeError(f"plan_encode failed: {plan_res.errors}")

    exec_res = execute_encode(
        plan_path=plan_path,
        source_root=src_dir,
        work_root=work_dir,
        dest_root=dst_dir,
        catalog_path=cat_path,
        journal_dir=jdir,
        inspector=inspector,
        perceptual_provider=perceptual,
        timeout_seconds=encode_timeout_s,
    )
    wall_s = round(time.perf_counter() - t0, 2)

    eval_by_asset: dict[str, dict[str, Any]] = {}
    for jf in sorted(jdir.glob("*.jsonl")):
        for line in jf.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("event_type") == "gate_evaluation":
                p = ev.get("payload") or {}
                eval_by_asset[str(p["asset_id"])] = p

    completed_by_key: dict[str, dict[str, Any]] = {}
    for jf in sorted((jdir / "encode").rglob("*.jsonl")):
        for line in jf.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("event_type") == "completed":
                completed_by_key[str(ev["item_key"])] = ev

    plan_items = plan_res.data["items"]
    items_out: list[dict[str, Any]] = []
    for row in selected:
        pit = next(it for it in plan_items if it["source_blob_sha256"] == row["sha256"])
        ev = eval_by_asset.get(pit["asset_id"], {})
        comp = completed_by_key.get(pit["item_key"], {})
        cp = comp.get("payload") or {}
        sm = ev.get("soft_metrics") or {}
        pm = sm.get("perceptual") or {}
        dest_avif = dst_dir / pit["target_rel_path"]
        artifact_exists = dest_avif.is_file()
        artifact_sha = _sha256(dest_avif) if artifact_exists else None
        indep_icc, indep_ok = compute_icc_sha256(dest_avif) if artifact_exists else (None, None)
        icc_match = (
            bool(cp.get("source_icc_sha256")) and indep_icc == cp.get("source_icc_sha256")
            if row.get("icc_sha256")
            else None
        )
        items_out.append(
            {
                "id": row["id"],
                "rel_path": row["rel_path"],
                "origin_class": row["origin_class"],
                "src_pix_fmt": row["ffprobe_pix_fmt"],
                "src_has_icc": bool(row.get("icc_sha256")),
                "source_path": row["abs_path"],
                "source_sha256": row["sha256"],
                "artifact_path": str(dest_avif) if artifact_exists else None,
                "artifact_sha256": artifact_sha,
                "original_bytes": int(sm.get("original_bytes", row["size_bytes"])),
                "candidate_bytes": sm.get("candidate_bytes"),
                "savings_pct": sm.get("savings_pct"),
                "encoder_id": cp.get("encoder_id"),
                "encoder_version": cp.get("encoder_version"),
                "effective_quality_parameter": cp.get("effective_quality_parameter"),
                "quality_parameter_name": cp.get("quality_parameter_name"),
                "source_icc_sha256": cp.get("source_icc_sha256"),
                "output_icc_sha256": cp.get("output_icc_sha256"),
                "independent_out_icc_sha256": indep_icc,
                "independent_out_icc_ok": indep_ok,
                "icc_exact_match": icc_match,
                "outcome": comp.get("outcome"),
                "integrity_verdict": ev.get("integrity_verdict"),
                "reason_codes": ev.get("reason_codes", []),
                "metrics": pm,
                "warnings": ev.get("warnings", []),
            }
        )

    by_encoder: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_stratum: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for rec in items_out:
        by_encoder[str(rec["encoder_id"])].append(rec)
        by_stratum[f"{rec['origin_class']}|{rec['src_pix_fmt']}|icc={rec['src_has_icc']}"].append(rec)

    report: dict[str, Any] = {
        "schema_version": "m1-a-3a-harness-1.0",
        "provenance": _git_provenance(),
        "corpus_root": str(corpus_root),
        "artifact_dir": str(artifact_dir),
        "profile_id": profile_id,
        "perceptual_timeout_s": perceptual_timeout_s,
        "encode_timeout_s": encode_timeout_s,
        "total_wall_seconds": wall_s,
        "execute_summary": exec_res.summary,
        "by_encoder": {k: _aggregate(v) for k, v in sorted(by_encoder.items())},
        "by_stratum": {k: _aggregate(v) for k, v in sorted(by_stratum.items())},
        "items": items_out,
        "invariants": {
            "parameters_calibrated": False,
            "min_savings_pct": None,
            "assurance_scope": "structural_only",
            "hdr_strict_operational": False,
        },
    }
    report_sha = _write_report_safe(report_path, report, overwrite=overwrite)
    report["report_sha256"] = report_sha
    return report


def recover_metrics_only(
    *,
    source_report_path: Path,
    output_report_path: Path,
    perceptual_timeout_s: float = 300.0,
    target_ids: list[str] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Re-evaluate perceptual metrics on persisted artifacts WITHOUT re-encoding."""
    if output_report_path.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing report: {output_report_path} (use --overwrite to replace)."
        )
    src_report_sha = _sha256(source_report_path)
    src_report = json.loads(source_report_path.read_text(encoding="utf-8"))
    provider = FfmpegPerceptualMetricProvider(timeout_seconds=perceptual_timeout_s)
    id_filter = set(target_ids) if target_ids else None

    recovered: list[dict[str, Any]] = []
    for item in src_report.get("items", []):
        if id_filter is not None and item["id"] not in id_filter:
            continue
        src_p = Path(item["source_path"]) if item.get("source_path") else None
        art_p = Path(item["artifact_path"]) if item.get("artifact_path") else None
        if src_p is None or not src_p.is_file() or art_p is None or not art_p.is_file():
            recovered.append(
                {
                    "id": item["id"],
                    "status": "MISSING_ARTIFACT",
                    "original_metrics": item.get("metrics", {}),
                    "recovered_metrics": {},
                }
            )
            continue
        if item.get("artifact_sha256") and _sha256(art_p) != item["artifact_sha256"]:
            raise ValueError(f"Persisted artifact SHA-256 mismatch for {item['id']}: {art_p}")
        t0 = time.perf_counter()
        metrics = provider.compare(src_p, art_p)
        elapsed_s = round(time.perf_counter() - t0, 3)
        diag = provider.last_diagnostics
        recovered.append(
            {
                "id": item["id"],
                "status": "RECOVERED" if metrics else "UNAVAILABLE",
                "elapsed_seconds": elapsed_s,
                "original_metrics": item.get("metrics", {}),
                "recovered_metrics": metrics,
                "warnings": list(diag.warnings),
                "rejection_reasons": list(diag.rejection_reasons),
            }
        )

    out_payload: dict[str, Any] = {
        "schema_version": "m1-a-3a-metric-recovery-1.0",
        "source_report_path": str(source_report_path),
        "source_report_sha256": src_report_sha,
        "perceptual_timeout_s": perceptual_timeout_s,
        "re_encoded": False,
        "results": recovered,
        "invariants": {
            "parameters_calibrated": False,
            "min_savings_pct": None,
            "assurance_scope": "structural_only",
            "hdr_strict_operational": False,
        },
    }
    out_sha = _write_report_safe(output_report_path, out_payload, overwrite=overwrite)
    out_payload["report_sha256"] = out_sha
    return out_payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Corpus-aware integrated SDR calibration harness (M1-A.3a).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="Run integrated encode + inspector + perceptual evaluation.")
    p_run.add_argument("--corpus-root", type=Path, required=True)
    p_run.add_argument("--artifact-dir", type=Path, required=True)
    p_run.add_argument("--report", type=Path, required=True)
    p_run.add_argument("--origin-class", type=str, default="CAMERA_ORIGINAL")
    p_run.add_argument("--ids", nargs="+", default=None)
    p_run.add_argument("--profile", type=str, default="sdr_default")
    p_run.add_argument("--perceptual-timeout", type=float, default=120.0)
    p_run.add_argument("--encode-timeout", type=float, default=300.0)
    p_run.add_argument("--overwrite", action="store_true")

    p_rec = sub.add_parser("recover-metrics", help="Re-evaluate metrics on persisted artifacts only.")
    p_rec.add_argument("--source-report", type=Path, required=True)
    p_rec.add_argument("--output-report", type=Path, required=True)
    p_rec.add_argument("--perceptual-timeout", type=float, default=300.0)
    p_rec.add_argument("--ids", nargs="+", default=None)
    p_rec.add_argument("--overwrite", action="store_true")

    args = parser.parse_args()
    if args.cmd == "run":
        rep = run_harness(
            corpus_root=args.corpus_root,
            artifact_dir=args.artifact_dir,
            report_path=args.report,
            origin_class=args.origin_class,
            sample_ids=args.ids,
            profile_id=args.profile,
            perceptual_timeout_s=args.perceptual_timeout,
            encode_timeout_s=args.encode_timeout,
            overwrite=args.overwrite,
        )
        print(f"Wrote {args.report} (sha256={rep['report_sha256']})")
    else:
        rep = recover_metrics_only(
            source_report_path=args.source_report,
            output_report_path=args.output_report,
            perceptual_timeout_s=args.perceptual_timeout,
            target_ids=args.ids,
            overwrite=args.overwrite,
        )
        print(f"Wrote {args.output_report} (sha256={rep['report_sha256']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
