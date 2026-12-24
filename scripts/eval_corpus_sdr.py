"""Corpus-aware integrated SDR calibration harness (M1-A.3a / hardened R1).

Features:
- Ingests official corpus manifests (files.csv + licenses.csv) with strict C1-C6 validation:
  - C1: Fail-closed test_eligibility, SPDX license, distribution_status, and 1:1 ID checks.
  - C2: Isolated per-execution artifact directory (refuses reuse of non-empty dirs) + execution_id.
  - C3: Metric recovery validates both source_sha256 and artifact_sha256 (missing/changed fail closed).
  - C4: Strict path confinement inside corpus_root (blocks traversal, absolute paths, symlink escape).
  - C5: Strict selection integrity (all requested IDs resolved exactly once; no duplicates/missing).
  - C6: Explicit origin_class filtering (synthetic fixtures cannot enter CAMERA_ORIGINAL default).
- Routes through application.encode.plan_encode() + execute_encode() with real CompositeMediaInspector.
- Persists encoded AVIF artifacts atomically without touching prior runs or official manifests.
- Never modifies official profiles, manifests, encoder routing, CICP policy, or governance invariants.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import statistics
import subprocess
import tempfile
import time
import uuid
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from image_encoder.adapters.avifenc_encoder import compute_icc_sha256
from image_encoder.adapters.ffmpeg_perceptual import FfmpegPerceptualMetricProvider
from image_encoder.application.encode import execute_encode, plan_encode
from image_encoder.application.quality_gate import build_default_composite_inspector
from image_encoder.core.encoder.contracts import MetadataPolicy

APPROVED_TEST_ELIGIBILITY: frozenset[str] = frozenset({"AUTOMATED_TEST_ELIGIBLE"})
APPROVED_LICENSE_SPDX: frozenset[str] = frozenset(
    {
        "CC0-1.0",
        "CC-BY-2.0",
        "CC-BY-4.0",
        "CC-BY-SA-4.0",
        "BSD-2-Clause",
        "MIT",
    }
)
APPROVED_DISTRIBUTION_STATUSES: frozenset[str] = frozenset(
    {
        "DISTRIBUTABLE",
        "CONDITIONAL_ATTRIBUTION",
        "CONDITIONAL_SHARE_ALIKE",
    }
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _new_execution_id() -> str:
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"m1a3a-{ts}-{uuid.uuid4().hex[:12]}"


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


def _resolve_confined_path(corpus_root: Path, rel_path: str, *, asset_id: str) -> Path:
    """Resolve a manifest rel_path and enforce strict confinement inside corpus_root (C4)."""
    if not rel_path or "\x00" in rel_path:
        raise ValueError(f"Invalid empty or NUL-containing rel_path for {asset_id}")
    if rel_path.startswith(("/", "\\")):
        raise ValueError(f"Absolute rel_path rejected for {asset_id}: {rel_path!r}")
    p = Path(rel_path)
    if p.is_absolute():
        raise ValueError(f"Absolute rel_path rejected for {asset_id}: {rel_path!r}")
    if ".." in p.parts:
        raise ValueError(f"Path traversal rejected for {asset_id}: {rel_path!r}")

    root_resolved = corpus_root.resolve(strict=True)
    candidate = root_resolved / p
    resolved = candidate.resolve(strict=False)
    if not resolved.is_relative_to(root_resolved) or resolved == root_resolved:
        raise ValueError(f"Path escapes corpus_root for {asset_id}: {rel_path!r} -> {resolved}")
    return resolved


def _validate_unique_ids(rows: list[dict[str, str]], *, manifest_name: str) -> dict[str, dict[str, str]]:
    """Validate non-empty unique asset IDs within a manifest CSV (C1/C5)."""
    by_id: dict[str, dict[str, str]] = {}
    duplicates: list[str] = []
    for idx, row in enumerate(rows, start=1):
        rid = (row.get("id") or "").strip()
        if not rid:
            raise ValueError(f"Missing/empty asset id in {manifest_name} at row {idx}")
        if rid in by_id:
            duplicates.append(rid)
        by_id[rid] = row
    if duplicates:
        raise ValueError(f"Duplicate asset IDs in {manifest_name}: {sorted(set(duplicates))}")
    return by_id


def _validate_row_policy(row: dict[str, str], lic: dict[str, str]) -> None:
    """Fail closed on eligibility, SPDX license, and distribution_status policy (C1)."""
    rid = row["id"]
    elig = (row.get("test_eligibility") or "").strip()
    if elig not in APPROVED_TEST_ELIGIBILITY:
        raise ValueError(
            f"Asset {rid} rejected: test_eligibility={elig!r} is not in "
            f"{sorted(APPROVED_TEST_ELIGIBILITY)}"
        )

    spdx = (lic.get("license_spdx") or "").strip()
    if spdx not in APPROVED_LICENSE_SPDX:
        raise ValueError(
            f"Asset {rid} rejected: license_spdx={spdx!r} is not in "
            f"{sorted(APPROVED_LICENSE_SPDX)}"
        )

    dist = (lic.get("distribution_status") or "").strip()
    if dist not in APPROVED_DISTRIBUTION_STATUSES:
        raise ValueError(
            f"Asset {rid} rejected: distribution_status={dist!r} is not in "
            f"{sorted(APPROVED_DISTRIBUTION_STATUSES)}"
        )


def _validate_requested_ids(sample_ids: list[str] | None, *, label: str) -> list[str] | None:
    if sample_ids is None:
        return None
    if not sample_ids:
        raise ValueError(f"Explicit {label} list must not be empty.")
    seen: set[str] = set()
    dups: list[str] = []
    cleaned: list[str] = []
    for raw in sample_ids:
        rid = raw.strip()
        if not rid:
            raise ValueError(f"Blank ID in {label}.")
        if rid in seen:
            dups.append(rid)
        seen.add(rid)
        cleaned.append(rid)
    if dups:
        raise ValueError(f"Duplicate IDs in {label}: {sorted(set(dups))}")
    return cleaned


def load_and_verify_corpus_selection(
    *,
    corpus_root: Path,
    origin_class: str | None = "CAMERA_ORIGINAL",
    sample_ids: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Load corpus manifest rows, enforce C1/C4/C5/C6 policies, and verify SHA-256 on disk."""
    man_dir = corpus_root / "manifests"
    files_csv = man_dir / "files.csv"
    lic_csv = man_dir / "licenses.csv"
    if not files_csv.is_file() or not lic_csv.is_file():
        raise FileNotFoundError(f"Missing official manifests under {man_dir}")

    frows = list(csv.DictReader(files_csv.read_text(encoding="utf-8").splitlines()))
    lrows_raw = list(csv.DictReader(lic_csv.read_text(encoding="utf-8").splitlines()))

    f_by_id = _validate_unique_ids(frows, manifest_name="files.csv")
    l_by_id = _validate_unique_ids(lrows_raw, manifest_name="licenses.csv")

    missing_lic = sorted(set(f_by_id) - set(l_by_id))
    if missing_lic:
        raise ValueError(f"Missing license record(s) in licenses.csv: {missing_lic}")
    orphan_lic = sorted(set(l_by_id) - set(f_by_id))
    if orphan_lic:
        raise ValueError(f"Orphan license record(s) not in files.csv: {orphan_lic}")

    requested = _validate_requested_ids(sample_ids, label="sample_ids")
    if requested is not None:
        missing_req = sorted(set(requested) - set(f_by_id))
        if missing_req:
            raise ValueError(f"Requested sample ID(s) not found in files.csv: {missing_req}")
        candidate_rows = [f_by_id[rid] for rid in requested]
    else:
        candidate_rows = frows

    selected: list[dict[str, Any]] = []
    for row in candidate_rows:
        rid = row["id"]
        row_origin = (row.get("origin_class") or "").strip()
        if origin_class is not None and row_origin != origin_class:
            if requested is not None:
                raise ValueError(
                    f"Requested asset {rid} has origin_class={row_origin!r}, "
                    f"expected {origin_class!r}"
                )
            continue

        lic = l_by_id[rid]
        _validate_row_policy(row, lic)

        fpath = _resolve_confined_path(corpus_root, row.get("rel_path", ""), asset_id=rid)
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing corpus file for {rid}: {fpath}")
        expected_sha = (row.get("sha256") or "").strip()
        if not expected_sha:
            raise ValueError(f"Missing manifest sha256 for {rid}")
        actual_sha = _sha256(fpath)
        if actual_sha != expected_sha:
            raise ValueError(
                f"SHA-256 mismatch for {rid}: manifest={expected_sha}, disk={actual_sha}"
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
    exec_statuses: dict[str, int] = defaultdict(int)
    for x in recs:
        verdicts[str(x.get("integrity_verdict"))] += 1
        exec_statuses[str(x.get("execution_status"))] += 1
    return {
        "total": len(recs),
        "execution_statuses": dict(sorted(exec_statuses.items())),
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


def _write_report_atomic_safe(path: Path, payload: dict[str, Any], *, overwrite: bool) -> str:
    """Atomically write JSON report via sibling temp file + fsync + os.replace."""
    if path.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing report: {path} (use --overwrite to replace)."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    return _sha256(path)


def _prepare_isolated_artifact_dir(artifact_dir: Path) -> None:
    """Require an empty or non-existent directory for each harness run (C2)."""
    if artifact_dir.exists():
        if not artifact_dir.is_dir():
            raise FileExistsError(
                f"Execution artifact path exists and is not a directory: {artifact_dir}"
            )
        if any(artifact_dir.iterdir()):
            raise FileExistsError(
                f"Refusing to reuse non-empty execution artifact directory: {artifact_dir}. "
                "Specify a new empty directory for each run."
            )
    else:
        artifact_dir.mkdir(parents=True, exist_ok=False)


def _validate_run_report_path(report_path: Path, artifact_dir: Path) -> None:
    """Reject report_path resolving to or inside the reserved artifact_dir namespace (R2)."""
    art_resolved = artifact_dir.resolve(strict=False)
    rep_resolved = report_path.resolve(strict=False)
    if rep_resolved == art_resolved or rep_resolved.is_relative_to(art_resolved):
        raise ValueError(
            f"Report path {rep_resolved} collides with reserved execution artifact namespace "
            f"{art_resolved}. Place the report outside artifact_dir."
        )


def _validate_recovery_report_paths(source_report_path: Path, output_report_path: Path) -> None:
    """Reject source and output report paths resolving to the same location (R1)."""
    src_resolved = source_report_path.resolve(strict=False)
    out_resolved = output_report_path.resolve(strict=False)
    same = src_resolved == out_resolved
    if not same and source_report_path.exists() and output_report_path.exists():
        same = os.path.samefile(source_report_path, output_report_path)
    if same:
        raise ValueError(
            f"Refusing recovery overwrite: source_report_path and output_report_path "
            f"resolve to the same location ({src_resolved})."
        )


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
    """Run the integrated corpus-aware SDR harness in an isolated execution directory."""
    _validate_run_report_path(report_path, artifact_dir)
    if report_path.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing report: {report_path} (use --overwrite to replace)."
        )

    selected = load_and_verify_corpus_selection(
        corpus_root=corpus_root,
        origin_class=origin_class,
        sample_ids=sample_ids,
    )
    _prepare_isolated_artifact_dir(artifact_dir)

    execution_id = _new_execution_id()
    started_at_utc = _utc_now_iso()

    src_dir = artifact_dir / "inputs"
    dst_dir = artifact_dir / "encoded"
    work_dir = artifact_dir / "work"
    jdir = artifact_dir / "journal"
    cat_path = artifact_dir / "catalog.sqlite"
    plan_path = artifact_dir / "encode-plan.json"
    src_dir.mkdir(parents=True, exist_ok=False)
    for item in selected:
        link = src_dir / f"{item['id']}{Path(item['rel_path']).suffix}"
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
    finished_at_utc = _utc_now_iso()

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
        outcome = comp.get("outcome")
        dest_avif = dst_dir / pit["target_rel_path"]
        artifact_exists = dest_avif.is_file()
        encode_succeeded = bool(comp) and outcome == "optimized" and artifact_exists
        artifact_sha = _sha256(dest_avif) if encode_succeeded else None
        indep_icc, indep_ok = compute_icc_sha256(dest_avif) if encode_succeeded else (None, None)
        icc_match = (
            bool(cp.get("source_icc_sha256")) and indep_icc == cp.get("source_icc_sha256")
            if row.get("icc_sha256") and encode_succeeded
            else None
        )
        if not comp:
            execution_status = "EXECUTION_MISSING"
            metrics_status = "EXECUTION_MISSING"
        elif not encode_succeeded:
            execution_status = "FAILED_OR_INCOMPLETE"
            metrics_status = "NO_SUCCESSFUL_ARTIFACT"
        elif pm:
            execution_status = "COMPLETED"
            metrics_status = "PRESENT"
        else:
            execution_status = "COMPLETED"
            metrics_status = "EMPTY"

        lic = row["license"]
        items_out.append(
            {
                "id": row["id"],
                "rel_path": row["rel_path"],
                "origin_class": row["origin_class"],
                "test_eligibility": row["test_eligibility"],
                "license_spdx": lic["license_spdx"],
                "distribution_status": lic["distribution_status"],
                "src_pix_fmt": row["ffprobe_pix_fmt"],
                "src_has_icc": bool(row.get("icc_sha256")),
                "source_path": row["abs_path"],
                "source_sha256": row["sha256"],
                "execution_status": execution_status,
                "metrics_status": metrics_status,
                "artifact_path": str(dest_avif) if encode_succeeded else None,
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
                "outcome": outcome,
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

    selected_ids = [r["id"] for r in selected]
    report: dict[str, Any] = {
        "schema_version": "m1-a-3a-harness-1.1",
        "execution_id": execution_id,
        "started_at_utc": started_at_utc,
        "finished_at_utc": finished_at_utc,
        "report_sha256_scope": "returned_by_harness_over_persisted_json_bytes_not_embedded",
        "provenance": {
            "execution_id": execution_id,
            "started_at_utc": started_at_utc,
            "finished_at_utc": finished_at_utc,
            **_git_provenance(),
        },
        "corpus_root": str(corpus_root),
        "artifact_dir": str(artifact_dir),
        "origin_class_filter": origin_class,
        "selected_ids": selected_ids,
        "selected_count": len(selected_ids),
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
    report_sha = _write_report_atomic_safe(report_path, report, overwrite=overwrite)
    return {**report, "report_sha256": report_sha}


def recover_metrics_only(
    *,
    source_report_path: Path,
    output_report_path: Path,
    perceptual_timeout_s: float = 300.0,
    target_ids: list[str] | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Re-evaluate perceptual metrics on persisted artifacts WITHOUT re-encoding (C3)."""
    _validate_recovery_report_paths(source_report_path, output_report_path)
    if output_report_path.exists() and not overwrite:
        raise FileExistsError(
            f"Refusing to overwrite existing report: {output_report_path} (use --overwrite to replace)."
        )
    if not source_report_path.is_file():
        raise FileNotFoundError(f"Source report not found: {source_report_path}")

    execution_id = _new_execution_id()
    started_at_utc = _utc_now_iso()
    src_report_sha = _sha256(source_report_path)
    src_report = json.loads(source_report_path.read_text(encoding="utf-8"))
    report_items: list[dict[str, Any]] = src_report.get("items", [])

    items_by_id: dict[str, dict[str, Any]] = {}
    dup_ids: list[str] = []
    for item in report_items:
        rid = str(item.get("id") or "").strip()
        if not rid:
            raise ValueError("Source report contains item with missing/empty id.")
        if rid in items_by_id:
            dup_ids.append(rid)
        items_by_id[rid] = item
    if dup_ids:
        raise ValueError(f"Duplicate item IDs in source report: {sorted(set(dup_ids))}")

    requested = _validate_requested_ids(target_ids, label="target_ids")
    if requested is not None:
        missing = sorted(set(requested) - set(items_by_id))
        if missing:
            raise ValueError(f"Requested target_ids not found in source report: {missing}")
        items_to_recover = [items_by_id[rid] for rid in requested]
    else:
        items_to_recover = report_items

    provider = FfmpegPerceptualMetricProvider(timeout_seconds=perceptual_timeout_s)
    recovered: list[dict[str, Any]] = []
    for item in items_to_recover:
        rid = item["id"]
        expected_src_sha = str(item.get("source_sha256") or "").strip()
        expected_art_sha = str(item.get("artifact_sha256") or "").strip()
        if not expected_src_sha:
            raise ValueError(f"Missing source_sha256 in source report for {rid}")
        if not expected_art_sha:
            raise ValueError(f"Missing artifact_sha256 in source report for {rid}")

        src_p = Path(item["source_path"]) if item.get("source_path") else None
        art_p = Path(item["artifact_path"]) if item.get("artifact_path") else None
        if src_p is None or not src_p.is_file():
            raise FileNotFoundError(f"Original source file missing for {rid}: {src_p}")
        if art_p is None or not art_p.is_file():
            raise FileNotFoundError(f"Persisted artifact file missing for {rid}: {art_p}")

        actual_src_sha = _sha256(src_p)
        if actual_src_sha != expected_src_sha:
            raise ValueError(
                f"Original source SHA-256 mismatch for {rid}: "
                f"expected={expected_src_sha}, disk={actual_src_sha}"
            )
        actual_art_sha = _sha256(art_p)
        if actual_art_sha != expected_art_sha:
            raise ValueError(
                f"Persisted artifact SHA-256 mismatch for {rid}: "
                f"expected={expected_art_sha}, disk={actual_art_sha}"
            )

        t0 = time.perf_counter()
        metrics = provider.compare(src_p, art_p)
        elapsed_s = round(time.perf_counter() - t0, 3)
        diag = provider.last_diagnostics
        recovered.append(
            {
                "id": rid,
                "status": "RECOVERED" if metrics else "UNAVAILABLE",
                "source_sha256_verified": True,
                "artifact_sha256_verified": True,
                "elapsed_seconds": elapsed_s,
                "original_metrics": item.get("metrics", {}),
                "recovered_metrics": metrics,
                "warnings": list(diag.warnings),
                "rejection_reasons": list(diag.rejection_reasons),
            }
        )

    out_payload: dict[str, Any] = {
        "schema_version": "m1-a-3a-metric-recovery-1.1",
        "execution_id": execution_id,
        "started_at_utc": started_at_utc,
        "finished_at_utc": _utc_now_iso(),
        "report_sha256_scope": "returned_by_harness_over_persisted_json_bytes_not_embedded",
        "source_report_path": str(source_report_path),
        "source_report_sha256": src_report_sha,
        "selected_ids": [r["id"] for r in items_to_recover],
        "selected_count": len(items_to_recover),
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
    out_sha = _write_report_atomic_safe(output_report_path, out_payload, overwrite=overwrite)
    return {**out_payload, "report_sha256": out_sha}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Corpus-aware integrated SDR calibration harness (M1-A.3a / R1 hardened)."
    )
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
