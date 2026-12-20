"""Phase 4A acceptance tests: Application Services, CLI envelopes, exit codes, AST boundary."""

from __future__ import annotations

import ast
import io
import json
import tomllib
from pathlib import Path
from typing import Any

import pytest

from image_encoder.application.contracts import ProgressEvent
from image_encoder.cli.main import main
from image_encoder.cli.render import emit_progress
from image_encoder.core.volume import VOLUME_MARKER_FILENAME

EXPECTED_ENVELOPE_KEYS = {
    "schema_version",
    "command",
    "ok",
    "exit_code",
    "dry_run",
    "summary",
    "data",
    "warnings",
    "errors",
}


def _write_marker(root: Path, volume_id: str, provider_kind: str = "local_volume") -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / VOLUME_MARKER_FILENAME).write_text(
        json.dumps({"volume_id": volume_id, "provider_kind": provider_kind}),
        encoding="utf-8",
    )


def _run_json(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict[str, Any]]:
    code = main([*argv, "--format", "json"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert set(payload.keys()) == EXPECTED_ENVELOPE_KEYS
    assert payload["schema_version"] == "1.0"
    assert payload["exit_code"] == code
    return code, payload


def test_cli_ast_boundary_forbids_direct_persistence_or_core_imports() -> None:
    cli_dir = Path(__file__).resolve().parents[1] / "src" / "image_encoder" / "cli"
    forbidden = {
        "sqlite3",
        "image_encoder.persistence",
        "image_encoder.core",
        "LedgerRepository",
        "CatalogDatabase",
    }
    violations: list[str] = []
    for py_file in sorted(cli_dir.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if any(alias.name == f or alias.name.startswith(f"{f}.") for f in forbidden):
                        violations.append(f"{py_file.name}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if any(mod == f or mod.startswith(f"{f}.") for f in forbidden):
                    violations.append(f"{py_file.name}: from {mod} import ...")
                for alias in node.names:
                    if alias.name in forbidden:
                        violations.append(f"{py_file.name}: import {alias.name}")
    assert violations == [], f"CLI boundary violations: {violations}"


def test_zero_runtime_dependencies_in_pyproject() -> None:
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    assert data["project"]["dependencies"] == []
    assert data["project"]["scripts"]["image-encoder"] == "image_encoder.cli.main:main"


def test_doctor_json_and_text_and_stderr_progress(capsys: pytest.CaptureFixture[str]) -> None:
    code, payload = _run_json(capsys, ["doctor"])
    assert code == 0
    assert payload["ok"] is True
    assert payload["command"] == "doctor"
    assert "python_version" in payload["summary"]

    code_text = main(["doctor"])
    text_out = capsys.readouterr().out
    assert code_text == 0
    assert "doctor: OK" in text_out

    err_buf = io.StringIO()
    emit_progress(ProgressEvent("ingest.run", "copying", current=1, total=2), stream=err_buf)
    assert "[ingest.run] 1/2 copying" in err_buf.getvalue()


def test_dry_run_has_zero_side_effects(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    in_dir = tmp_path / "in"
    work_dir = tmp_path / "work"
    out_dir = tmp_path / "out"
    catalog = tmp_path / "db" / "catalog.db"
    _write_marker(in_dir, "src:vol-1", "cloud_virtual")
    (in_dir / "photo.jpg").write_bytes(b"DATA" * 100)

    code, payload = _run_json(
        capsys,
        [
            "ingest", "run",
            "--catalog", str(catalog),
            "--in", str(in_dir),
            "--work", str(work_dir),
            "--out", str(out_dir),
            "--dry-run",
        ],
    )
    assert code == 0
    assert payload["dry_run"] is True
    assert payload["summary"]["files_planned"] == 1
    assert not catalog.exists()
    assert not work_dir.exists()
    assert not out_dir.exists()


def test_end_to_end_cli_pipeline_and_independent_verify(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    in_dir = tmp_path / "in"
    work_dir = tmp_path / "work"
    out_dir = tmp_path / "out"
    archive_dir = tmp_path / "archives"
    sealed_dir = tmp_path / "sealed"
    catalog = tmp_path / "db" / "catalog.db"
    rebuilt_catalog = tmp_path / "rebuilt" / "catalog.db"

    _write_marker(in_dir, "vol:in-1", "cloud_virtual")
    _write_marker(work_dir, "vol:work-1")
    _write_marker(out_dir, "vol:out-1")
    (in_dir / "a.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"A" * 5000)
    (in_dir / "b.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"B" * 3000)

    # 1. ingest run
    c, p = _run_json(
        capsys,
        [
            "ingest", "run",
            "--catalog", str(catalog),
            "--in", str(in_dir),
            "--work", str(work_dir),
            "--out", str(out_dir),
        ],
    )
    assert c == 0 and p["summary"]["completed"] == 2

    # 2. catalog scan / status / reconcile
    c, p = _run_json(capsys, ["catalog", "scan", "--catalog", str(catalog), "--root", str(out_dir)])
    assert c == 0 and p["summary"]["files_found"] == 2
    c, p = _run_json(capsys, ["catalog", "status", "--catalog", str(catalog)])
    assert c == 0 and p["summary"]["blobs"] == 2 and p["summary"]["assets"] == 2
    c, p = _run_json(
        capsys,
        ["catalog", "reconcile", "--catalog", str(catalog), "--root", str(out_dir), "--incomplete"],
    )
    assert c == 0 and p["summary"]["missing_confirmed"] == 0

    # 3. dedup exact / cross-format / perceptual
    c, p = _run_json(capsys, ["dedup", "exact", "--catalog", str(catalog)])
    assert c == 0 and p["summary"]["l1_exact_candidates"] == 0
    c, p = _run_json(
        capsys, ["dedup", "cross-format", "--catalog", str(catalog), "--max-time-delta", "2.0"]
    )
    assert c == 0
    c, p = _run_json(
        capsys,
        [
            "dedup", "perceptual",
            "--catalog", str(catalog),
            "--algorithm", "phash",
            "--algorithm-version", "1.0",
            "--max-hamming", "4",
        ],
    )
    assert c == 0 and p["summary"]["l3_perceptual_candidates"] == 0

    # 4. archive plan / create / verify (WITHOUT --catalog!) / reconcile
    c, p = _run_json(capsys, ["archive", "plan", "--catalog", str(catalog), "--target-bytes", "6000"])
    assert c == 0 and p["summary"]["shards_planned"] >= 1
    c, p = _run_json(
        capsys,
        [
            "archive", "create",
            "--catalog", str(catalog),
            "--archive-dir", str(archive_dir),
            "--target-bytes", "6000",
        ],
    )
    assert c == 0 and p["summary"]["shards_total"] >= 1
    first_shard = Path(str(p["data"]["shards"][0]["shard_path"]))

    c, p = _run_json(capsys, ["archive", "verify", "--shard", str(first_shard)])
    assert c == 0 and p["data"]["receipt_checked"] is True

    c, p = _run_json(
        capsys, ["archive", "reconcile", "--catalog", str(catalog), "--archive-dir", str(archive_dir)]
    )
    assert c == 0 and p["summary"]["shards_reconciled"] >= 1

    # 5. ledger verify / export / rebuild
    c, p = _run_json(capsys, ["ledger", "verify", "--catalog", str(catalog)])
    assert c == 0 and p["summary"]["integrity_ok"] is True

    c, p = _run_json(
        capsys, ["ledger", "export", "--catalog", str(catalog), "--out-dir", str(sealed_dir)]
    )
    assert c == 0 and p["summary"]["exported_manifests"] == 2
    vault_m = Path(str(p["data"]["vault_manifest"]))
    archive_m = Path(str(p["data"]["archive_manifest"]))

    c, p = _run_json(
        capsys,
        [
            "ledger", "rebuild",
            "--vault-manifest", str(vault_m),
            "--archive-manifest", str(archive_m),
            "--catalog", str(rebuilt_catalog),
        ],
    )
    assert c == 0 and p["summary"]["blobs"] == 2 and p["summary"]["assets"] == 2


def test_deterministic_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Exit 2: invalid usage
    c, p = _run_json(capsys, ["unknown-cmd"])
    assert c == 2 and p["ok"] is False

    # Exit 4: missing catalog
    c, p = _run_json(capsys, ["catalog", "status", "--catalog", str(tmp_path / "missing.db")])
    assert c == 4 and p["ok"] is False

    # Exit 3: tampered manifest checksum
    m = tmp_path / "vault-manifest.jsonl"
    s = tmp_path / "vault-manifest.jsonl.sha256"
    m.write_text('{"record_type":"header","schema":"1.0"}\n', encoding="utf-8")
    s.write_text("0" * 64 + "  vault-manifest.jsonl\n", encoding="utf-8")
    c, p = _run_json(
        capsys,
        ["ledger", "rebuild", "--vault-manifest", str(m), "--catalog", str(tmp_path / "out.db")],
    )
    assert c == 3 and p["ok"] is False

    # Exit 1: homonym conflict during ingest
    in_dir = tmp_path / "in_c"
    work_dir = tmp_path / "work_c"
    out_dir = tmp_path / "out_c"
    _write_marker(in_dir, "v:in")
    _write_marker(work_dir, "v:work")
    _write_marker(out_dir, "v:out")
    (in_dir / "x.jpg").write_bytes(b"SOURCE")
    (out_dir / "x.jpg").write_bytes(b"CONFLICT")
    c, p = _run_json(
        capsys,
        [
            "ingest", "run",
            "--catalog", str(tmp_path / "c.db"),
            "--in", str(in_dir),
            "--work", str(work_dir),
            "--out", str(out_dir),
        ],
    )
    assert c == 1 and p["ok"] is False and p["summary"]["conflicts"] == 1

    # Exit 130: KeyboardInterrupt
    def _boom(*_args: object, **_kwargs: object) -> object:
        raise KeyboardInterrupt()

    monkeypatch.setattr("image_encoder.cli.main.run_doctor", _boom)
    c, p = _run_json(capsys, ["doctor"])
    assert c == 130 and p["ok"] is False
