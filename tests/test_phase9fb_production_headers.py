"""
Regression tests for Phase 9F-B:
  A. Security headers, hardened CSP, conditional HSTS, deprecated X-XSS-Protection removal
  B. Centralized Cache-Control: no-store on sensitive dynamic routes & error responses
  C. CDN Subresource Integrity (SRI) on every cdn.jsdelivr.net resource
  D. Browser-runner _headers fail-closed default & build_headers.mjs validator/generator
  E. Least-privilege Dockerfile permissions, reproducible pip, and split runtime/dev dependencies
"""

import os
from pathlib import Path
import re
import subprocess

import pytest

from config import validate_code_runner_origin

REPO_ROOT = Path(__file__).resolve().parents[1]

EXPECTED_SRI = {
    "https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css": (
        "sha384-T3c6CoIi6uLrA9TneNEoa7RxnatzjcDSCmG1MXxSR1GAsXEV/Dwwykc2MPK8M2HN"
    ),
    "https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css": (
        "sha384-4LISF5TTJX/fLmGSxO53rV4miRxdg84mZsxmO8Rx5jGtp/LbrixFETvWa5a6sESd"
    ),
    "https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/js/bootstrap.bundle.min.js": (
        "sha384-C6RzsynM9kWDrMNeT87bh95OGNyZPhcTNXj1NW7RuBCsyN/o0jlpcV8Qyq46cDfL"
    ),
}


def _assert_base_security_headers(headers):
    assert headers.get("X-Content-Type-Options") == "nosniff"
    assert headers.get("X-Frame-Options") == "DENY"
    assert headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert headers.get("Permissions-Policy") == (
        "camera=(), microphone=(), geolocation=(), payment=(), usb=()"
    )
    assert "X-XSS-Protection" not in headers
    csp = headers.get("Content-Security-Policy", "")
    for directive in (
        "default-src 'self'",
        "base-uri 'self'",
        "object-src 'none'",
        "frame-ancestors 'none'",
        "form-action 'self'",
        "script-src 'self' https://cdn.jsdelivr.net",
        "img-src 'self' data:",
    ):
        assert directive in csp, f"Missing CSP directive {directive!r} in {csp!r}"
    assert "unsafe-eval" not in csp


def _assert_no_store(headers):
    cc_list = headers.getlist("Cache-Control")
    assert len(cc_list) == 1, f"Expected single Cache-Control header, got {cc_list}"
    tokens = {t.strip().lower() for t in cc_list[0].split(",")}
    assert "no-store" in tokens
    assert all(not t.startswith("max-age") and t != "public" for t in tokens)
    assert headers.get("Pragma") == "no-cache"
    assert headers.get("Expires") == "0"


# ---------------------------------------------------------------------------
# Workstream A & B — Security headers, CSP, conditional HSTS, Cache-Control
# ---------------------------------------------------------------------------

class TestSecurityHeadersAndCaching:
    @pytest.mark.parametrize(
        "path",
        ["/", "/upload", "/coding", "/roadmap", "/report", "/interview", "/health"],
    )
    def test_core_routes_emit_hardened_headers_and_no_store(self, client, path):
        res = client.get(path)
        assert res.status_code == 200
        _assert_base_security_headers(res.headers)
        _assert_no_store(res.headers)

    def test_dashboard_and_coding_result_emit_headers_and_no_store(self, client):
        # Unseeded requests redirect safely without losing security or cache protections
        for path in ("/dashboard", "/coding/result"):
            res = client.get(path, follow_redirects=False)
            assert res.status_code in (200, 302)
            _assert_base_security_headers(res.headers)
            _assert_no_store(res.headers)

    def test_api_routes_and_error_responses_enforce_no_store(self, client):
        cases = [
            ("GET", "/api/coding/problems", None),
            ("GET", "/api/coding/problems/does-not-exist", None),
            ("GET", "/api/interview/state", None),
            ("GET", "/api/planner/state", None),
            ("GET", "/api/progress-report", None),
            ("GET", "/api/dashboard/status/not-a-uuid", None),
            ("POST", "/api/coding/submit", {}),
            ("POST", "/api/coding/generate", {}),
            ("POST", "/api/roadmap/generate", {}),
            ("POST", "/api/roadmap/chat", {}),
            ("POST", "/api/interview/start", {}),
            ("GET", "/api/does-not-exist", None),
            ("GET", "/page-does-not-exist", None),
        ]
        for method, path, payload in cases:
            if method == "GET":
                res = client.get(path)
            else:
                res = client.post(path, json=payload)
            _assert_base_security_headers(res.headers)
            _assert_no_store(res.headers)

    def test_report_download_remains_no_store_and_hardened(self, client):
        res = client.get("/report/download")
        assert res.status_code == 200
        assert "attachment" in res.headers.get("Content-Disposition", "")
        _assert_base_security_headers(res.headers)
        _assert_no_store(res.headers)

    def test_public_problem_detail_keeps_cache_while_list_is_no_store(self, client):
        detail = client.get("/api/coding/problems/p01-running-total")
        assert detail.status_code == 200
        assert "private, max-age=300" in detail.headers.get("Cache-Control", "")
        assert "ETag" in detail.headers
        _assert_base_security_headers(detail.headers)

        listing = client.get("/api/coding/problems")
        assert listing.status_code == 200
        assert "ETag" in listing.headers
        _assert_no_store(listing.headers)

        # Conditional 304 still functions cleanly with no-store
        listing_304 = client.get("/api/coding/problems", headers={"If-None-Match": listing.headers["ETag"]})
        assert listing_304.status_code == 304
        _assert_no_store(listing_304.headers)

    def test_static_assets_not_forced_no_store(self, client):
        res = client.get("/static/css/main.css")
        assert res.status_code == 200
        assert "no-store" not in res.headers.get("Cache-Control", "")

    def test_hsts_only_emitted_in_production_opt_in_over_https(self, app, client):
        orig_prod = app.config.get("IS_PRODUCTION")
        orig_hsts = app.config.get("ENABLE_HSTS")
        try:
            # Dev HTTP -> never
            app.config["IS_PRODUCTION"] = False
            app.config["ENABLE_HSTS"] = False
            assert "Strict-Transport-Security" not in client.get("/").headers

            # Prod HTTP without opt-in -> never
            app.config["IS_PRODUCTION"] = True
            app.config["ENABLE_HSTS"] = False
            assert "Strict-Transport-Security" not in client.get("/", base_url="http://app.test").headers

            # Prod HTTPS without opt-in -> never
            assert "Strict-Transport-Security" not in client.get("/", base_url="https://app.test").headers

            # Prod HTTP even with opt-in -> never
            app.config["ENABLE_HSTS"] = True
            assert "Strict-Transport-Security" not in client.get("/", base_url="http://app.test").headers

            # Prod HTTPS with explicit opt-in -> exact max-age only (no includeSubDomains/preload)
            res = client.get("/", base_url="https://app.test")
            hsts = res.headers.get("Strict-Transport-Security")
            assert hsts == "max-age=31536000"
            assert "includeSubDomains" not in hsts
            assert "preload" not in hsts
        finally:
            app.config["IS_PRODUCTION"] = orig_prod
            app.config["ENABLE_HSTS"] = orig_hsts


# ---------------------------------------------------------------------------
# Workstream C — CDN Subresource Integrity (SRI)
# ---------------------------------------------------------------------------

class TestCdnSubresourceIntegrity:
    @pytest.mark.parametrize("rel_path", ["templates/base.html", "templates/progress_report.html"])
    def test_templates_pin_verified_sri_for_jsdelivr_assets(self, rel_path):
        html = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        tags = re.findall(r"<(?:link|script)\b[^>]*cdn\.jsdelivr\.net[^>]*>", html)
        assert tags, f"Expected cdn.jsdelivr.net assets in {rel_path}"
        for tag in tags:
            url_match = re.search(r'(?:href|src)="([^"]+)"', tag)
            assert url_match, f"Missing URL in tag: {tag}"
            url = url_match.group(1)
            assert url in EXPECTED_SRI, f"Unverified CDN asset URL: {url}"
            assert f'integrity="{EXPECTED_SRI[url]}"' in tag, f"Missing/mismatched SRI in: {tag}"
            assert 'crossorigin="anonymous"' in tag, f"Missing crossorigin in: {tag}"

    @pytest.mark.parametrize("route", ["/", "/upload", "/coding", "/roadmap", "/report"])
    def test_rendered_pages_have_zero_unprotected_script_or_jsdelivr_tags(self, client, route):
        html = client.get(route).get_data(as_text=True)
        jsdelivr_tags = re.findall(r"<(?:link|script)\b[^>]*cdn\.jsdelivr\.net[^>]*>", html)
        assert len(jsdelivr_tags) == 3
        for tag in jsdelivr_tags:
            assert 'integrity="sha384-' in tag
            assert 'crossorigin="anonymous"' in tag
        ext_scripts = re.findall(r'<script\b[^>]*src="https?://[^"]+"[^>]*>', html)
        assert ext_scripts
        for tag in ext_scripts:
            assert 'integrity="sha384-' in tag
            assert 'crossorigin="anonymous"' in tag


# ---------------------------------------------------------------------------
# Workstream D — Browser-runner _headers & build_headers.mjs
# ---------------------------------------------------------------------------

class TestBrowserRunnerHeadersConfig:
    def test_checked_in_headers_fail_closed_with_no_placeholder_or_wildcard(self):
        headers_path = REPO_ROOT / "browser_runner" / "_headers"
        content = headers_path.read_text(encoding="utf-8")
        assert "YOUR-ACEINTERVIEW-APP-ORIGIN" not in content
        assert "frame-ancestors *" not in content
        assert "frame-ancestors 'none'" in content
        assert "connect-src 'none'" in content

        res_check = subprocess.run(
            ["node", "browser_runner/build_headers.mjs", "--check"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        assert res_check.returncode == 0, res_check.stderr

        # Must fail when requiring a configured production origin
        res_req = subprocess.run(
            ["node", "browser_runner/build_headers.mjs", "--check", "--require-origin"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        assert res_req.returncode != 0

    @pytest.mark.parametrize(
        "bad_origin",
        [
            "",
            "*",
            "null",
            "http://example.org",
            "https://YOUR-ACEINTERVIEW-APP-ORIGIN",
            "https://ace.example.com",
            "https://user:pass@ace.onrender.com",
            "https://ace.onrender.com/path",
            "https://ace.onrender.com?x=1",
            "https://ace.onrender.com#frag",
        ],
    )
    def test_build_headers_rejects_invalid_origins(self, bad_origin):
        env = dict(os.environ)
        env["ACE_APP_ORIGIN"] = bad_origin
        res = subprocess.run(
            ["node", "browser_runner/build_headers.mjs", "--stdout"],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        assert res.returncode != 0, f"Should have rejected {bad_origin!r}"

    def test_build_headers_generates_valid_production_headers_and_checks_worker_isolation(self, tmp_path):
        out_file = tmp_path / "_headers"
        env = dict(os.environ)
        env["ACE_APP_ORIGIN"] = "https://ace-staging.onrender.com"
        gen = subprocess.run(
            ["node", "browser_runner/build_headers.mjs", "--out", str(out_file)],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        assert gen.returncode == 0, gen.stderr
        text = out_file.read_text(encoding="utf-8")
        assert "frame-ancestors https://ace-staging.onrender.com" in text

        chk = subprocess.run(
            ["node", "browser_runner/build_headers.mjs", "--check", str(out_file), "--require-origin"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        assert chk.returncode == 0, chk.stderr

        # Tampering teavm-exec-worker.js connect-src must fail validation
        tampered = tmp_path / "_headers_bad"
        tampered.write_text(
            text.replace(
                "/workers/teavm-exec-worker.js\n  Content-Security-Policy: default-src 'none'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'none'",
                "/workers/teavm-exec-worker.js\n  Content-Security-Policy: default-src 'none'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'self'",
            ),
            encoding="utf-8",
        )
        bad_chk = subprocess.run(
            ["node", "browser_runner/build_headers.mjs", "--check", str(tampered)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        assert bad_chk.returncode != 0

    def test_validate_code_runner_origin_cases(self):
        assert validate_code_runner_origin("", is_production=True) == ""
        assert validate_code_runner_origin(None, is_production=True) == ""
        assert validate_code_runner_origin("https://runner.pages.dev", is_production=True) == "https://runner.pages.dev"
        for bad in ("*", "http://localhost:8766", "https://runner.pages.dev/sub"):
            with pytest.raises(ValueError):
                validate_code_runner_origin(bad, is_production=True, raise_on_invalid=True)


# ---------------------------------------------------------------------------
# Workstream E — Container permissions, reproducible pip, dependency split
# ---------------------------------------------------------------------------

class TestContainerAndDependencyHygiene:
    def test_dockerfile_least_privilege_and_reproducible_pip(self):
        df = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
        df_code = "\n".join(
            ln for ln in df.splitlines() if ln.strip() and not ln.strip().startswith("#")
        )
        assert "chown -R myuser:myuser /app\n" not in df_code
        assert "chown -R myuser:myuser /app " not in df_code
        assert not re.search(r"chown\s+-R\s+myuser:myuser\s+/app(?:\s|$)", df_code)
        assert "chown -R myuser:myuser /app/uploads /app/flask_session" in df_code
        assert "chmod -R a+rX,go-w /app" in df_code
        assert "chmod 700 /app/uploads /app/flask_session" in df_code
        assert "mkdir -p /app/uploads/resumes /app/uploads/jobs /app/flask_session" in df_code
        assert "pip install --upgrade pip" not in df_code
        assert "requirements-dev.txt" not in df_code.split("RUN pip install")[1]
        assert "USER myuser" in df_code

    def test_runtime_and_dev_requirements_split_cleanly(self):
        runtime_lines = [
            ln.strip()
            for ln in (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        runtime_names = {re.split(r"[=<>!~]", ln)[0].strip().lower() for ln in runtime_lines}
        for excluded in ("pytest", "pytest-flask", "sqlalchemy", "pypdf2", "markdown", "aiohttp"):
            assert excluded not in runtime_names, f"{excluded} should not be in runtime requirements.txt"
        for required in ("flask", "flask-session", "flask-wtf", "flask-limiter", "gunicorn", "ibm_watsonx_ai", "pdfplumber", "pydantic", "httpx", "cachetools"):
            assert required in runtime_names, f"{required} missing from requirements.txt"

        dev_text = (REPO_ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
        assert "-r requirements.txt" in dev_text
        assert "pytest==9.0.3" in dev_text
        assert "pytest-flask==1.3.0" in dev_text

        ci_text = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        assert "-r requirements-dev.txt" in ci_text
        assert "python -m pip install --no-cache-dir -r requirements-dev.txt" in ci_text
        assert "pip install --upgrade pip" not in ci_text
