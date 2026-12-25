"""Official ``image-encoder`` CLI entrypoint (ADR-007).

Architectural boundary: this module MUST NOT import ``sqlite3``, ``LedgerRepository``,
or any persistence module directly. All operations delegate to ``image_encoder.application``.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from image_encoder.application.archive import (
    create_archive_shards,
    plan_archive_shards,
    reconcile_archive_dir,
    verify_archive_shard,
)
from image_encoder.application.catalog import catalog_status, reconcile_catalog_root, scan_root
from image_encoder.application.contracts import CommandResult, ExitCode, error_result
from image_encoder.application.dedup import (
    run_dedup_cross_format,
    run_dedup_exact,
    run_dedup_perceptual,
)
from image_encoder.application.doctor import run_doctor
from image_encoder.application.encode import execute_encode, plan_encode
from image_encoder.application.handoff import (
    cancel_handoff,
    create_handoff,
    dispatch_handoff,
    get_handoff_status,
    reconcile_handoff_return,
)
from image_encoder.application.ingest import run_ingest
from image_encoder.application.ledger import export_manifests, rebuild_ledger, verify_ledger
from image_encoder.application.quality_gate import evaluate_from_cli_request
from image_encoder.application.quality_gate import history as gate_history
from image_encoder.application.quality_gate import list_profiles as gate_list_profiles
from image_encoder.cli.render import OutputFormat, render_result


class _CLIUsageError(Exception):
    """Raised by custom parser error handling to emit structured JSON exit code 2."""


class _StructuredArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise _CLIUsageError(message)


def _add_common_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--format",
        dest="output_format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate operation without modifying files or SQLite.",
    )


def build_parser() -> _StructuredArgumentParser:
    parser = _StructuredArgumentParser(
        prog="image-encoder",
        description="Local-first multimedia archive lifecycle manager (CLI).",
    )
    sub = parser.add_subparsers(dest="group", required=True)

    # doctor
    p_doc = sub.add_parser("doctor", help="Inspect Python, SQLite, tools, and optional catalog.")
    p_doc.add_argument("--catalog", type=Path, default=None, help="Optional local catalog.db path.")
    _add_common_flags(p_doc)

    # catalog
    p_cat = sub.add_parser("catalog", help="Catalog inventory, status, and reconciliation.")
    cat_sub = p_cat.add_subparsers(dest="action", required=True)

    p_cat_scan = cat_sub.add_parser("scan", help="Read-only inventory of a storage root.")
    p_cat_scan.add_argument("--catalog", type=Path, required=True)
    p_cat_scan.add_argument("--root", type=Path, required=True)
    p_cat_scan.add_argument("--volume-id", default=None)
    _add_common_flags(p_cat_scan)

    p_cat_status = cat_sub.add_parser("status", help="Read-only summary of catalog state.")
    p_cat_status.add_argument("--catalog", type=Path, required=True)
    _add_common_flags(p_cat_status)

    p_cat_rec = cat_sub.add_parser("reconcile", help="Reconcile root locations against Ledger.")
    p_cat_rec.add_argument("--catalog", type=Path, required=True)
    p_cat_rec.add_argument("--root", type=Path, required=True)
    p_cat_rec.add_argument("--volume-id", default=None)
    p_cat_rec.add_argument(
        "--incomplete",
        action="store_true",
        help="Mark scan as incomplete (never declares missing locations).",
    )
    _add_common_flags(p_cat_rec)

    # ingest
    p_ing = sub.add_parser("ingest", help="Defensive IN -> WORK -> OUT ingestion.")
    ing_sub = p_ing.add_subparsers(dest="action", required=True)
    for act in ("run", "resume"):
        p_ia = ing_sub.add_parser(act, help=f"Execute ingest.{act} (IN -> WORK -> OUT).")
        p_ia.add_argument("--catalog", type=Path, required=True)
        p_ia.add_argument("--in", dest="in_dir", type=Path, required=True)
        p_ia.add_argument("--work", dest="work_dir", type=Path, required=True)
        p_ia.add_argument("--out", dest="out_dir", type=Path, required=True)
        p_ia.add_argument("--in-volume-id", default=None)
        p_ia.add_argument("--work-volume-id", default=None)
        p_ia.add_argument("--out-volume-id", default=None)
        _add_common_flags(p_ia)

    # dedup
    p_ded = sub.add_parser("dedup", help="Non-destructive L1/L2/L3 deduplication evidence.")
    ded_sub = p_ded.add_subparsers(dest="action", required=True)

    p_d1 = ded_sub.add_parser("exact", help="L1 exact SHA-256 duplicate detection.")
    p_d1.add_argument("--catalog", type=Path, required=True)
    _add_common_flags(p_d1)

    p_d2 = ded_sub.add_parser("cross-format", help="L2 cross-format sibling candidates.")
    p_d2.add_argument("--catalog", type=Path, required=True)
    p_d2.add_argument("--max-time-delta", type=float, default=2.0)
    _add_common_flags(p_d2)

    p_d3 = ded_sub.add_parser("perceptual", help="L3 pairwise perceptual similarity scan.")
    p_d3.add_argument("--catalog", type=Path, required=True)
    p_d3.add_argument("--algorithm", required=True)
    p_d3.add_argument("--algorithm-version", required=True)
    p_d3.add_argument("--max-hamming", type=int, required=True)
    _add_common_flags(p_d3)

    # archive
    p_arc = sub.add_parser("archive", help="ZIP STORE shard planning, creation, and verification.")
    arc_sub = p_arc.add_subparsers(dest="action", required=True)

    p_ap = arc_sub.add_parser("plan", help="Plan shards without writing files.")
    p_ap.add_argument("--catalog", type=Path, required=True)
    p_ap.add_argument("--target-bytes", type=int, default=300 * 1024 * 1024)
    _add_common_flags(p_ap)

    p_ac = arc_sub.add_parser("create", help="Build, verify, and record ZIP STORE shards.")
    p_ac.add_argument("--catalog", type=Path, required=True)
    p_ac.add_argument("--archive-dir", type=Path, required=True)
    p_ac.add_argument("--target-bytes", type=int, default=300 * 1024 * 1024)
    p_ac.add_argument("--destination", default="terabox")
    _add_common_flags(p_ac)

    p_av = arc_sub.add_parser("verify", help="Verify shard independently (no SQLite required).")
    p_av.add_argument("--shard", type=Path, required=True)
    _add_common_flags(p_av)

    p_ar = arc_sub.add_parser("reconcile", help="Reconcile promoted shards with Ledger.")
    p_ar.add_argument("--catalog", type=Path, required=True)
    p_ar.add_argument("--archive-dir", type=Path, required=True)
    p_ar.add_argument("--destination", default="terabox")
    _add_common_flags(p_ar)

    # ledger
    p_led = sub.add_parser("ledger", help="SQLite ledger verification, export, and rebuild.")
    led_sub = p_led.add_subparsers(dest="action", required=True)

    p_lv = led_sub.add_parser("verify", help="Run SQLite integrity_check and foreign_key_check.")
    p_lv.add_argument("--catalog", type=Path, required=True)
    _add_common_flags(p_lv)

    p_le = led_sub.add_parser("export", help="Export sealed vault/archive JSONL manifests.")
    p_le.add_argument("--catalog", type=Path, required=True)
    p_le.add_argument("--out-dir", type=Path, required=True)
    _add_common_flags(p_le)

    p_lr = led_sub.add_parser("rebuild", help="Rebuild catalog.db from sealed manifests.")
    p_lr.add_argument("--vault-manifest", type=Path, required=True)
    p_lr.add_argument("--archive-manifest", type=Path, default=None)
    p_lr.add_argument("--catalog", type=Path, required=True)
    _add_common_flags(p_lr)

    # gate (ADR-008 additive extension)
    p_gate = sub.add_parser("gate", help="Operational Quality Gate evaluation and history.")
    gate_sub = p_gate.add_subparsers(dest="action", required=True)

    p_gp = gate_sub.add_parser("profiles", help="List built-in immutable Quality Gate profiles.")
    _add_common_flags(p_gp)

    p_gh = gate_sub.add_parser("history", help="List historical Quality Gate evaluations.")
    p_gh.add_argument("--catalog", type=Path, required=True)
    p_gh.add_argument("--asset-id", default=None)
    _add_common_flags(p_gh)

    p_ge = gate_sub.add_parser("evaluate", help="Evaluate a transformation (fail-closed without adapter).")
    p_ge.add_argument("--catalog", type=Path, required=True)
    p_ge.add_argument("--journal-dir", type=Path, required=True)
    p_ge.add_argument("--asset-id", required=True)
    p_ge.add_argument("--original-sha256", required=True)
    p_ge.add_argument("--candidate-sha256", required=True)
    p_ge.add_argument("--profile", required=True)
    p_ge.add_argument("--profile-version", default="1.0")
    p_ge.add_argument("--derivation-id", default=None)
    p_ge.add_argument("--original-bytes", type=int, default=None)
    p_ge.add_argument("--candidate-bytes", type=int, default=None)
    p_ge.add_argument("--original-path", type=Path, default=None)
    p_ge.add_argument("--candidate-path", type=Path, default=None)
    p_ge.add_argument(
        "--inspect",
        action="store_true",
        help="Run real read-only inspection via CompositeMediaInspector.",
    )
    p_ge.add_argument(
        "--stay-open",
        action="store_true",
        help="Use persistent ExifTool -stay_open mode (operational only).",
    )
    p_ge.add_argument(
        "--perceptual",
        action="store_true",
        help="Compute complementary FFmpeg SSIM/PSNR/XPSNR metrics (requires both paths).",
    )
    _add_common_flags(p_ge)

    # handoff (ADR-009)
    p_ho = sub.add_parser("handoff", help="Decoupled handoff lifecycle with image-rotation.")
    ho_sub = p_ho.add_subparsers(dest="action", required=True)

    p_hc = ho_sub.add_parser("create", help="Create exclusive staging and handoff.json.")
    p_hc.add_argument("--handoff-root", type=Path, required=True)
    p_hc.add_argument("--request-id", default=None)
    p_hc.add_argument("--asset-id", required=True)
    p_hc.add_argument("--source-path", type=Path, required=True)
    p_hc.add_argument("--source-sha256", required=True)
    p_hc.add_argument("--op", dest="ops", action="append", default=["rotate_check"])
    _add_common_flags(p_hc)

    p_hd = ho_sub.add_parser("dispatch", help="Mark handoff request as dispatched.")
    p_hd.add_argument("--handoff-root", type=Path, required=True)
    p_hd.add_argument("--request-id", required=True)
    _add_common_flags(p_hd)

    p_hs = ho_sub.add_parser("status", help="Inspect handoff status and provenance.")
    p_hs.add_argument("--handoff-root", type=Path, required=True)
    p_hs.add_argument("--request-id", required=True)
    _add_common_flags(p_hs)

    p_hr = ho_sub.add_parser("reconcile", help="Verify returned edit, record derivation, run Gate.")
    p_hr.add_argument("--catalog", type=Path, required=True)
    p_hr.add_argument("--journal-dir", type=Path, required=True)
    p_hr.add_argument("--handoff-root", type=Path, required=True)
    p_hr.add_argument("--request-id", required=True)
    p_hr.add_argument("--result-path", type=Path, required=True)
    p_hr.add_argument("--profile", default="sdr_default")
    p_hr.add_argument("--source-sha256-echo", default=None)
    p_hr.add_argument("--fallback-reason", default=None)
    p_hr.add_argument("--mark-stale", action="store_true")
    _add_common_flags(p_hr)

    p_hx = ho_sub.add_parser("cancel", help="Cancel an active handoff request.")
    p_hx.add_argument("--handoff-root", type=Path, required=True)
    p_hx.add_argument("--request-id", required=True)
    p_hx.add_argument("--reason", default=None)
    _add_common_flags(p_hx)

    # encode (ADR-010)
    p_enc = sub.add_parser("encode", help="Declarative batch encoding and No-Worse-Off (ADR-010).")
    enc_sub = p_enc.add_subparsers(dest="action", required=True)

    p_ep = enc_sub.add_parser("plan", help="Create deterministic immutable encode-plan.json.")
    p_ep.add_argument("--source-root", type=Path, required=True)
    p_ep.add_argument("--dest-root", type=Path, required=True)
    p_ep.add_argument("--plan-path", type=Path, required=True)
    p_ep.add_argument("--profile", default="sdr_default")
    p_ep.add_argument("--allow-uncalibrated-perceptual", action="store_true")
    p_ep.add_argument(
        "--perceptual-metrics",
        action="store_true",
        help="Record complementary FFmpeg SSIM/PSNR/XPSNR metrics during evaluation.",
    )
    _add_common_flags(p_ep)

    for enc_act in ("run", "resume"):
        p_er = enc_sub.add_parser(enc_act, help=f"Execute encode.{enc_act} on a validated plan.")
        p_er.add_argument("--plan-path", type=Path, required=True)
        p_er.add_argument("--source-root", type=Path, required=True)
        p_er.add_argument("--work-root", type=Path, required=True)
        p_er.add_argument("--dest-root", type=Path, required=True)
        p_er.add_argument("--catalog", type=Path, required=True)
        p_er.add_argument("--journal-dir", type=Path, required=True)
        p_er.add_argument("--timeout", type=float, default=120.0)
        _add_common_flags(p_er)

    # serve (optional [web] extra — ADR-011)
    p_srv = sub.add_parser("serve", help="Start standalone loopback HTTP API (requires [web] extra).")
    p_srv.add_argument("--catalog", type=Path, required=True, help="Path to local catalog SQLite file.")
    p_srv.add_argument(
        "--root",
        dest="roots",
        type=Path,
        action="append",
        default=[],
        help="Optional allowed root directory for PathGuard (repeatable; may be added via GUI).",
    )
    p_srv.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Loopback bind host only (127.0.0.1 or localhost; default: 127.0.0.1).",
    )
    p_srv.add_argument(
        "--port",
        type=int,
        default=0,
        help="Bind port (default: 0 for OS-assigned ephemeral port).",
    )
    p_srv.add_argument(
        "--dev-origin",
        dest="dev_origins",
        type=str,
        action="append",
        default=[],
        help="Opt-in exact loopback dev origin for same-origin Vite proxy (e.g. http://127.0.0.1:5173).",
    )
    p_srv.add_argument(
        "--static-dir",
        dest="static_dir",
        type=Path,
        default=None,
        help="Optional path to compiled frontend dist directory (serves SPA same-origin).",
    )
    _add_common_flags(p_srv)

    return parser


def _dispatch(args: argparse.Namespace) -> CommandResult:
    group: str = args.group
    if group == "doctor":
        return run_doctor(catalog_path=args.catalog)

    if group == "serve":
        from image_encoder.api import WebDependencyError
        from image_encoder.api.security import validate_bind_host
        from image_encoder.api.server import serve_loopback

        try:
            validate_bind_host(str(args.host))
        except ValueError as exc:
            return error_result(
                "serve",
                exit_code=ExitCode.INVALID_USAGE,
                code="invalid_host",
                message=str(exc),
            )
        try:
            serve_loopback(
                catalog_path=args.catalog,
                allowed_roots=list(args.roots),
                host=str(args.host),
                port=int(args.port),
                dev_allowed_origins=list(args.dev_origins or []),
                static_dir=args.static_dir,
            )
        except WebDependencyError as exc:
            return error_result(
                "serve",
                exit_code=ExitCode.ENVIRONMENT_ERROR,
                code="missing_web_dependencies",
                message=str(exc),
            )
        except ValueError as exc:
            return error_result(
                "serve",
                exit_code=ExitCode.INVALID_USAGE,
                code="invalid_serve_config",
                message=str(exc),
            )
        return CommandResult(
            command="serve",
            ok=True,
            exit_code=ExitCode.OK,
            summary={"status": "stopped"},
        )

    action: str = args.action
    if group == "catalog":
        if action == "scan":
            return scan_root(
                catalog_path=args.catalog,
                root_dir=args.root,
                volume_id=args.volume_id,
                dry_run=args.dry_run,
            )
        if action == "status":
            return catalog_status(catalog_path=args.catalog)
        if action == "reconcile":
            return reconcile_catalog_root(
                catalog_path=args.catalog,
                root_dir=args.root,
                volume_id=args.volume_id,
                scan_complete=not args.incomplete,
                dry_run=args.dry_run,
            )

    if group == "ingest" and action in ("run", "resume"):
        return run_ingest(
            command=f"ingest.{action}",
            catalog_path=args.catalog,
            in_dir=args.in_dir,
            work_dir=args.work_dir,
            out_dir=args.out_dir,
            in_volume_id=args.in_volume_id,
            work_volume_id=args.work_volume_id,
            out_volume_id=args.out_volume_id,
            dry_run=args.dry_run,
        )

    if group == "dedup":
        if action == "exact":
            return run_dedup_exact(catalog_path=args.catalog, dry_run=args.dry_run)
        if action == "cross-format":
            return run_dedup_cross_format(
                catalog_path=args.catalog,
                max_time_delta_s=args.max_time_delta,
                dry_run=args.dry_run,
            )
        if action == "perceptual":
            return run_dedup_perceptual(
                catalog_path=args.catalog,
                algorithm=args.algorithm,
                algorithm_version=args.algorithm_version,
                max_hamming_distance=args.max_hamming,
                dry_run=args.dry_run,
            )

    if group == "archive":
        if action == "plan":
            return plan_archive_shards(catalog_path=args.catalog, target_bytes=args.target_bytes)
        if action == "create":
            return create_archive_shards(
                catalog_path=args.catalog,
                archive_dir=args.archive_dir,
                target_bytes=args.target_bytes,
                destination=args.destination,
                dry_run=args.dry_run,
            )
        if action == "verify":
            return verify_archive_shard(shard_path=args.shard)
        if action == "reconcile":
            return reconcile_archive_dir(
                catalog_path=args.catalog,
                archive_dir=args.archive_dir,
                destination=args.destination,
                dry_run=args.dry_run,
            )

    if group == "ledger":
        if action == "verify":
            return verify_ledger(catalog_path=args.catalog)
        if action == "export":
            return export_manifests(
                catalog_path=args.catalog,
                out_dir=args.out_dir,
                dry_run=args.dry_run,
            )
        if action == "rebuild":
            return rebuild_ledger(
                vault_manifest=args.vault_manifest,
                archive_manifest=args.archive_manifest,
                catalog_path=args.catalog,
                dry_run=args.dry_run,
            )

    if group == "gate":
        if action == "profiles":
            return gate_list_profiles()
        if action == "history":
            return gate_history(catalog_path=args.catalog, asset_id=args.asset_id)
        if action == "evaluate":
            return evaluate_from_cli_request(
                catalog_path=args.catalog,
                journal_dir=args.journal_dir,
                asset_id=args.asset_id,
                original_blob_sha256=args.original_sha256,
                candidate_blob_sha256=args.candidate_sha256,
                profile_id=args.profile,
                profile_version=args.profile_version,
                derivation_id=args.derivation_id,
                original_bytes=args.original_bytes,
                candidate_bytes=args.candidate_bytes,
                original_path=args.original_path,
                candidate_path=args.candidate_path,
                inspect=args.inspect,
                stay_open=args.stay_open,
                perceptual=args.perceptual,
                dry_run=args.dry_run,
            )

    if group == "handoff":
        if action == "create":
            return create_handoff(
                handoff_root=args.handoff_root,
                request_id=args.request_id,
                image_encoder_asset_id=args.asset_id,
                source_path=args.source_path,
                source_blob_sha256=args.source_sha256,
                requested_ops=args.ops,
                dry_run=args.dry_run,
            )
        if action == "dispatch":
            return dispatch_handoff(handoff_root=args.handoff_root, request_id=args.request_id)
        if action == "status":
            return get_handoff_status(handoff_root=args.handoff_root, request_id=args.request_id)
        if action == "reconcile":
            return reconcile_handoff_return(
                catalog_path=args.catalog,
                journal_dir=args.journal_dir,
                handoff_root=args.handoff_root,
                request_id=args.request_id,
                result_path=args.result_path,
                profile_id=args.profile,
                source_blob_sha256_echo=args.source_sha256_echo,
                fallback_reason=args.fallback_reason,
                mark_stale=args.mark_stale,
            )
        if action == "cancel":
            return cancel_handoff(
                handoff_root=args.handoff_root,
                request_id=args.request_id,
                reason=args.reason,
            )

    if group == "encode":
        if action == "plan":
            return plan_encode(
                source_root=args.source_root,
                dest_root=args.dest_root,
                plan_path=args.plan_path,
                profile_id=args.profile,
                uncalibrated_perceptual_opt_in=bool(args.allow_uncalibrated_perceptual),
                perceptual_metrics_enabled=bool(args.perceptual_metrics),
                dry_run=bool(args.dry_run),
            )
        if action in ("run", "resume"):
            return execute_encode(
                plan_path=args.plan_path,
                source_root=args.source_root,
                work_root=args.work_root,
                dest_root=args.dest_root,
                catalog_path=args.catalog,
                journal_dir=args.journal_dir,
                timeout_seconds=float(args.timeout),
                is_resume=(action == "resume"),
            )

    return error_result(
        f"{group}.{action}",
        exit_code=ExitCode.INVALID_USAGE,
        code="unknown_command",
        message=f"Unsupported command: {group} {action}",
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Parse CLI arguments, delegate to Application Services, and return deterministic exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except _CLIUsageError as exc:
        want_json = argv is not None and "json" in argv
        res = error_result(
            "cli",
            exit_code=ExitCode.INVALID_USAGE,
            code="invalid_usage",
            message=str(exc),
        )
        render_result(res, output_format="json" if want_json else "text")
        return int(ExitCode.INVALID_USAGE)

    output_format: OutputFormat = args.output_format
    try:
        result = _dispatch(args)
    except KeyboardInterrupt:
        interrupted = error_result(
            args.group,
            exit_code=ExitCode.INTERRUPTED,
            code="interrupted",
            message="Operation interrupted by user.",
        )
        render_result(interrupted, output_format=output_format)
        return int(ExitCode.INTERRUPTED)

    render_result(result, output_format=output_format)
    return int(result.exit_code)


if __name__ == "__main__":
    raise SystemExit(main())
