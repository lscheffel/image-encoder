"""Real end-to-end integration tests for GUI-7 standalone production serving and lifecycle.

Uses the real compiled ``frontend/dist/`` bundle, a real temporary SQLite catalog, real
authorized roots, and a real ``image-encoder serve`` loopback subprocess (no mocks for
HTTP, DB, PathGuard, JobRegistry, SSE, or handoff).
"""

from __future__ import annotations

import hashlib
import http.cookiejar
import json
import os
import re
import signal
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from image_encoder.api.app import ApiConfig, create_app, resolve_static_dir
from image_encoder.api.security import (
    BOOTSTRAP_INFO_PATH,
    BOOTSTRAP_PATH,
    SESSION_TOKEN_HEADER,
)
from image_encoder.persistence.database import CatalogDatabase

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"


def _make_static_app(tmp_path: Path, static_dir: Path | None = None, **kwargs: Any) -> Any:
    cat = tmp_path / "catalog.sqlite"
    with CatalogDatabase(cat):
        pass
    return create_app(
        ApiConfig(
            catalog_path=cat,
            allowed_roots=(),
            bound_host="127.0.0.1",
            bound_port=8765,
            static_dir=static_dir,
        ),
        **kwargs,
    )


def test_resolve_static_dir_fails_closed_when_missing_or_incomplete(tmp_path: Path) -> None:
    assert resolve_static_dir(None) is None

    missing = tmp_path / "does_not_exist"
    with pytest.raises(ValueError, match="does not exist"):
        resolve_static_dir(missing)

    empty = tmp_path / "empty_dist"
    empty.mkdir()
    with pytest.raises(ValueError, match="missing index.html"):
        resolve_static_dir(empty)

    # CLI exits non-zero with explicit error when --static-dir is missing.
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "image_encoder.cli.main",
            "serve",
            "--catalog",
            str(tmp_path / "c.sqlite"),
            "--static-dir",
            str(missing),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    combined = res.stdout + res.stderr
    assert "index.html" in combined or "does not exist" in combined


def test_static_serving_spa_fallback_api_isolation_and_traversal_defense(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>APP</body></html>", encoding="utf-8")
    (assets / "app-abc.js").write_text("console.log('ok');", encoding="utf-8")
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP_SECRET", encoding="utf-8")
    # Symlink escaping static root MUST be blocked.
    escape = dist / "escape.txt"
    escape.symlink_to(secret)

    app = _make_static_app(tmp_path, static_dir=dist)
    client = TestClient(app, base_url="http://127.0.0.1:8765")

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "APP" in r_root.text
    assert r_root.headers.get("x-content-type-options") == "nosniff"
    assert r_root.headers.get("cache-control") == "no-cache"

    r_js = client.get("/assets/app-abc.js")
    assert r_js.status_code == 200
    assert "console.log('ok');" in r_js.text
    assert "immutable" in r_js.headers.get("cache-control", "")

    # Direct reload on explicitly allowed SPA routes serves index.html.
    for spa_route in ("/acervo", "/operacoes", "/inspecao", "/sistema"):
        r_spa = client.get(spa_route)
        assert r_spa.status_code == 200
        assert "APP" in r_spa.text

    # Unknown extensionless routes MUST return structured JSON 404 (not index.html).
    for unknown_route in ("/unknown", "/foo/bar"):
        r_unk = client.get(unknown_route)
        assert r_unk.status_code == 404
        assert r_unk.json()["errors"][0]["code"] == "not_found"

    # Missing assets under /assets (with OR without extension) MUST return JSON 404.
    for missing_asset in ("/assets/missing.js", "/assets/nonexistent"):
        r_missing = client.get(missing_asset)
        assert r_missing.status_code == 404
        assert r_missing.json()["errors"][0]["code"] == "asset_not_found"

    # Unknown API route returns JSON 404 (requires session cookie; middleware guards /api/v1/*).
    r_api_other = client.get("/api/unknown")
    assert r_api_other.status_code == 404
    assert r_api_other.json()["errors"][0]["code"] == "not_found"

    # Path traversal and escaping symlink MUST never expose secret.txt.
    for bad_path in (
        "/%2e%2e/secret.txt",
        "/assets/%2e%2e/%2e%2e/secret.txt",
        "/escape.txt",
        "/a\\b",
    ):
        resp = client.get(bad_path)
        assert resp.status_code in (400, 403, 404), f"{bad_path} returned {resp.status_code}"
        assert "TOP_SECRET" not in resp.text


def test_session_expiration_and_fresh_bootstrap_recovery(tmp_path: Path) -> None:
    now = [1000.0]
    app = _make_static_app(tmp_path, static_dir=None, clock=lambda: now[0])
    client = TestClient(app, base_url="http://127.0.0.1:8765")

    r_info = client.get(BOOTSTRAP_INFO_PATH, headers={"Sec-Fetch-Site": "same-origin"})
    assert r_info.status_code == 200
    r_ex = client.post(
        BOOTSTRAP_PATH,
        json={"nonce": r_info.json()["nonce"]},
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert r_ex.status_code == 200
    assert client.get("/api/v1/inspection/profiles").status_code == 200

    # Advance clock beyond idle TTL (4h = 14400s).
    now[0] += 15000.0
    r_exp = client.get("/api/v1/inspection/profiles")
    assert r_exp.status_code == 401
    assert r_exp.json()["errors"][0]["code"] == "session_expired"

    # Single-use startup nonce cannot be replayed after exchange (ADR-011 security invariant).
    r_info2 = client.get(BOOTSTRAP_INFO_PATH, headers={"Sec-Fetch-Site": "same-origin"})
    assert r_info2.status_code == 403
    assert r_info2.json()["errors"][0]["code"] == "nonce_already_used"


@pytest.mark.skipif(not (FRONTEND_DIST / "index.html").is_file(), reason="frontend/dist not built")
def test_real_standalone_server_e2e_lifecycle_and_flows(tmp_path: Path) -> None:
    cat = tmp_path / "catalog.sqlite"
    with CatalogDatabase(cat):
        pass
    media = tmp_path / "media"
    media.mkdir()
    sample_file = media / "sample.jpg"
    sample_bytes = b"\xff\xd8\xff\xe0dummy-jpeg-bytes"
    sample_file.write_bytes(sample_bytes)
    sample_sha = hashlib.sha256(sample_bytes).hexdigest()

    handoff_dir = tmp_path / "handoff"
    handoff_dir.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "image_encoder.cli.main",
            "serve",
            "--catalog",
            str(cat),
            "--static-dir",
            str(FRONTEND_DIST),
            "--host",
            "127.0.0.1",
            "--port",
            "0",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline().strip()
        m = re.match(r"^Listening on (http://127\.0\.0\.1:\d+)/$", line)
        assert m is not None, f"Unexpected startup line: {line!r}"
        base_url = m.group(1)

        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

        def _req(
            method: str,
            path: str,
            *,
            body: dict[str, Any] | None = None,
            headers: dict[str, str] | None = None,
        ) -> tuple[int, str, dict[str, str]]:
            data = json.dumps(body).encode("utf-8") if body is not None else None
            hdrs = dict(headers or {})
            if body is not None:
                hdrs["Content-Type"] = "application/json"
            req = urllib.request.Request(f"{base_url}{path}", data=data, headers=hdrs, method=method)
            try:
                with opener.open(req, timeout=10) as resp:
                    return resp.status, resp.read().decode("utf-8"), dict(resp.headers.items())
            except urllib.error.HTTPError as exc:
                return exc.code, exc.read().decode("utf-8"), dict(exc.headers.items())

        # 1. Serve real compiled frontend HTML + JS + CSS + SPA route reload.
        st_html, html, _ = _req("GET", "/")
        assert st_html == 200 and 'id="root"' in html
        js_match = re.search(r'src="(/assets/[^"]+\.js)"', html)
        css_match = re.search(r'href="(/assets/[^"]+\.css)"', html)
        assert js_match and css_match
        st_js, _, _ = _req("GET", js_match.group(1))
        st_css, _, _ = _req("GET", css_match.group(1))
        assert st_js == 200 and st_css == 200
        st_reload, reload_html, _ = _req("GET", "/operacoes")
        assert st_reload == 200 and 'id="root"' in reload_html

        # 2. Same-origin session bootstrap.
        st_bi, bi_txt, _ = _req("GET", BOOTSTRAP_INFO_PATH, headers={"Sec-Fetch-Site": "same-origin"})
        assert st_bi == 200
        nonce = json.loads(bi_txt)["nonce"]
        st_ex, ex_txt, _ = _req(
            "POST",
            BOOTSTRAP_PATH,
            body={"nonce": nonce},
            headers={"Origin": base_url},
        )
        assert st_ex == 200
        csrf = json.loads(ex_txt)["session_token"]
        mut_hdrs = {"Origin": base_url, SESSION_TOKEN_HEADER: csrf}

        # 3. Register media & handoff roots; verify Acervo read endpoints.
        assert _req("POST", "/api/v1/roots", body={"path": str(media)}, headers=mut_hdrs)[0] == 201
        assert _req("POST", "/api/v1/roots", body={"path": str(handoff_dir)}, headers=mut_hdrs)[0] == 201
        assert _req("GET", "/api/v1/catalog/status")[0] == 200
        assert _req("GET", "/api/v1/inspection/review-queue")[0] == 200
        assert _req("GET", "/api/v1/catalog/derivations")[0] == 200

        # 4. PathGuard rejects path outside registered roots (fail-closed 409/400).
        st_bad, bad_txt, _ = _req(
            "POST",
            "/api/v1/operations/scan",
            body={"root_dir": str(outside), "dry_run": True},
            headers=mut_hdrs,
        )
        assert st_bad in (400, 409)
        assert json.loads(bad_txt)["errors"][0]["code"] in (
            "outside_allowed_roots",
            "root_changed_retry",
        )

        # 5. Real scan operation + SSE stream + authoritative status.
        st_op, op_txt, _ = _req(
            "POST",
            "/api/v1/operations/scan",
            body={"root_dir": str(media), "dry_run": True},
            headers=mut_hdrs,
        )
        assert st_op == 202
        op_id = json.loads(op_txt)["operation_id"]
        st_sse, sse_txt, _ = _req(
            "GET",
            f"/api/v1/operations/{op_id}/events",
            headers={"Origin": base_url},
        )
        assert st_sse == 200 and "event: progress" in sse_txt
        st_status, status_txt, _ = _req("GET", f"/api/v1/operations/{op_id}")
        assert st_status == 200 and json.loads(status_txt)["state"] == "completed"

        # 6. Real handoff dry_run=true (not persisted) vs dry_run=false (persisted).
        st_hd, hd_txt, _ = _req(
            "POST",
            "/api/v1/handoff",
            body={
                "handoff_root": str(handoff_dir),
                "image_encoder_asset_id": "asset-e2e",
                "source_path": str(sample_file),
                "source_blob_sha256": sample_sha,
                "requested_ops": ["rotate_check"],
                "dry_run": True,
            },
            headers=mut_hdrs,
        )
        assert st_hd == 200
        dry_rid = json.loads(hd_txt)["summary"]["request_id"]
        qs = urllib.parse.urlencode({"handoff_root": str(handoff_dir)})
        st_dry_get, dry_get_txt, _ = _req("GET", f"/api/v1/handoff/{dry_rid}?{qs}")
        assert st_dry_get != 200
        assert json.loads(dry_get_txt)["errors"][0]["code"] == "handoff_not_found"

        st_hr, hr_txt, _ = _req(
            "POST",
            "/api/v1/handoff",
            body={
                "handoff_root": str(handoff_dir),
                "image_encoder_asset_id": "asset-e2e",
                "source_path": str(sample_file),
                "source_blob_sha256": sample_sha,
                "requested_ops": ["rotate_check"],
                "dry_run": False,
            },
            headers=mut_hdrs,
        )
        assert st_hr == 200
        real_rid = json.loads(hr_txt)["summary"]["request_id"]
        st_real_get, real_get_txt, _ = _req("GET", f"/api/v1/handoff/{real_rid}?{qs}")
        assert st_real_get == 200
        assert json.loads(real_get_txt)["summary"]["state"] == "pending"
    finally:
        if proc.poll() is None:
            os.kill(proc.pid, signal.SIGTERM)
        rc = proc.wait(timeout=10.0)
        assert rc == 0
