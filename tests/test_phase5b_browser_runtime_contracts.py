"""
tests/test_phase5b_browser_runtime_contracts.py

Phase 5D-B contract, security-header, origin-validation, score-separation,
and static-bundle integrity tests for the standalone cross-origin browser
execution runner (`browser_runner/`).

Zero live IBM watsonx.ai calls, zero server-side code execution, zero
compilation subprocesses.
"""

import hashlib
import json
import os
import re

import pytest

from config import (
    CODE_RUNNER_LIMITS,
    CODE_RUNNER_PROTOCOL_VERSION,
    Config,
    validate_code_runner_origin,
)
from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_IN_PROGRESS,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER_DIR = os.path.join(REPO_ROOT, "browser_runner")


def _seed_resume_ready(client, role="Backend Developer"):
    with client.session_transaction() as sess:
        sess["job_owner_token"] = "p5db-owner"
        sess["analyzed_filename"] = "resume_p5db.pdf"
        sess["uploaded_filename"] = "resume_p5db.pdf"
        sess["target_role"] = role
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 85


def _seed_active_problem(client):
    with client.session_transaction() as sess:
        sess["active_problem"] = {
            "problem_id": "prob_p5db0001",
            "schema_version": "1.0",
            "title": "Valid Parentheses",
            "difficulty": "Easy",
            "problem": "Determine whether a bracket string is balanced.",
            "examples": ["Input: s='()[]{}' -> true"],
            "constraints": ["1 <= len(s) <= 10^4"],
            "topics": ["Stack"],
            "expected_time": "20 mins",
            "hints": ["Use a stack."],
            "is_fallback": False,
            "is_partial": False,
            "provenance": "ai_generated",
        }
        sess["coding_status"] = STATUS_IN_PROGRESS


# ---------------------------------------------------------------------------
# 1. CODE_RUNNER_ORIGIN validation & CSP frame-src
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw,is_prod,expected",
    [
        (None, False, ""),
        ("", False, ""),
        ("   ", True, ""),
        ("http://localhost:8766", False, "http://localhost:8766"),
        ("http://localhost:8766/", False, "http://localhost:8766"),
        ("http://127.0.0.1:9000", False, "http://127.0.0.1:9000"),
        ("https://runner.example.com", True, "https://runner.example.com"),
        ("https://runner.example.com:443", True, "https://runner.example.com"),
    ],
)
def test_validate_code_runner_origin_valid(raw, is_prod, expected):
    assert validate_code_runner_origin(raw, is_production=is_prod) == expected


@pytest.mark.parametrize(
    "bad,is_prod",
    [
        ("*", False),
        ("null", False),
        ("http://localhost:8766/js.html", False),
        ("http://localhost:8766?x=1", False),
        ("http://localhost:8766#frag", False),
        ("https://user:pass@runner.example.com", True),
        ("http://runner.example.com", True),
        ("http://evil.example.com", False),
        ("javascript:alert(1)", False),
        ("http://localhost:99999", False),
    ],
)
def test_validate_code_runner_origin_rejects_unsafe(bad, is_prod):
    with pytest.raises(ValueError):
        validate_code_runner_origin(bad, is_production=is_prod, raise_on_invalid=True)
    assert validate_code_runner_origin(bad, is_production=is_prod, raise_on_invalid=False) == ""


def test_production_config_rejects_http_runner_origin():
    with pytest.raises(ValueError, match="HTTPS"):
        Config.validate_for_runtime(
            {
                "TESTING": False,
                "DEBUG": False,
                "SECRET_KEY": "a" * 32,
                "GRANITE_MODEL_ID": Config.ACTIVE_MODELS[0],
                "SESSION_COOKIE_SECURE": True,
                "CODE_RUNNER_ORIGIN": "http://localhost:8766",
            },
            env={"FLASK_ENV": "production"},
        )


def test_csp_frame_src_follows_validated_runner_origin(client, app):
    _seed_resume_ready(client)

    # Unset -> frame-src 'none'
    app.config["CODE_RUNNER_ORIGIN"] = ""
    res_off = client.get("/coding")
    assert res_off.status_code == 200
    assert "frame-src 'none'" in res_off.headers["Content-Security-Policy"]
    html_off = res_off.get_data(as_text=True)
    assert 'data-runner-origin=""' in html_off
    assert "Browser Local Execution" in html_off
    assert "AI Static Code Review" in html_off
    assert "Server-Verified Assessment: Unavailable" in html_off

    # Valid distinct origin -> exact origin in frame-src
    app.config["CODE_RUNNER_ORIGIN"] = "http://localhost:8766"
    res_on = client.get("/coding")
    assert res_on.status_code == 200
    csp = res_on.headers["Content-Security-Policy"]
    assert "frame-src http://localhost:8766" in csp
    assert "frame-src *" not in csp
    html_on = res_on.get_data(as_text=True)
    assert 'data-runner-origin="http://localhost:8766"' in html_on
    assert f'data-protocol-version="{CODE_RUNNER_PROTOCOL_VERSION}"' in html_on
    assert f'data-max-stdout-bytes="{CODE_RUNNER_LIMITS["max_stdout_bytes"]}"' in html_on
    assert f'data-cpp-max-memory-bytes="{CODE_RUNNER_LIMITS["cpp_max_wasm_memory_bytes"]}"' in html_on
    assert "Run Code" in html_on
    assert "Submit Solution for AI Review" in html_on
    assert "AI-assisted static review" in html_on
    assert "configured external AI provider" in html_on

    # Same-origin misconfiguration -> fail closed to disabled / frame-src 'none'
    app.config["CODE_RUNNER_ORIGIN"] = "http://localhost"
    res_same = client.get("/coding", base_url="http://localhost")
    assert res_same.status_code == 200
    assert "frame-src 'none'" in res_same.headers["Content-Security-Policy"]
    assert 'data-runner-origin=""' in res_same.get_data(as_text=True)

    # Invalid URL -> fail closed
    app.config["CODE_RUNNER_ORIGIN"] = "https://evil.example.com/path"
    res_bad = client.get("/coding")
    assert res_bad.status_code == 200
    assert "frame-src 'none'" in res_bad.headers["Content-Security-Policy"]


# ---------------------------------------------------------------------------
# 2. Score separation & forged browser payload resistance
# ---------------------------------------------------------------------------

def test_forged_browser_execution_fields_cannot_affect_official_score(client, mock_granite_ai):
    _seed_resume_ready(client)
    _seed_active_problem(client)

    mock_granite_ai.return_value = (
        json.dumps(
            {
                "syntax_score": 10,
                "logic_score": 20,
                "readability_score": 10,
                "complexity_score": 8,
                "edge_cases_score": 4,
                "total_score": 100,  # Ignored
                "syntax_feedback": "Basic syntax.",
                "logic_feedback": "Incomplete logic.",
                "readability_feedback": "Adequate naming.",
                "time_complexity": "O(n)",
                "space_complexity": "O(1)",
                "bugs": ["Does not match bracket pairs."],
                "improvements": ["Use a stack."],
                "explanation": "Incomplete static review submission.",
            }
        ),
        None,
    )

    resp = client.post(
        "/api/coding/submit",
        json={
            "code": "def is_valid(s):\n    return True\n",
            "language": "python",
            # Forged browser-local execution claims MUST be completely ignored
            "passed_tests": 10,
            "total_tests": 10,
            "browser_result": {"status": "OK", "stdout": "ALL PASS", "score": 100},
            "server_verified": True,
            "coding_score": 100,
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "success"
    with client.session_transaction() as sess:
        assert sess["coding_score"] == 52  # 10+20+10+8+4 ONLY
        assert sess["last_review"]["total_score"] == 52
        assert sess["last_review"]["review_mode"] == "static_review"
        assert "passed_tests" not in sess["last_review"]
        assert "browser_result" not in sess["last_review"]


def test_coding_result_preserves_mode_separation(client):
    _seed_resume_ready(client)
    with client.session_transaction() as sess:
        sess["last_review"] = {
            "language": "Python",
            "syntax_score": 18,
            "logic_score": 32,
            "readability_score": 12,
            "complexity_score": 12,
            "edge_cases_score": 8,
            "total_score": 82,
            "syntax_feedback": "Clean.",
            "logic_feedback": "Sound.",
            "readability_feedback": "Readable.",
            "time_complexity": "O(n)",
            "space_complexity": "O(n)",
            "bugs": [],
            "improvements": [],
            "explanation": "Good.",
        }
        sess["active_problem"] = {"title": "Two Sum"}
    resp = client.get("/coding/result")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Browser Local Execution (Practice Only)" in html
    assert "AI Static Code Review (This Report)" in html
    assert "Server-Verified Assessment (Unavailable)" in html
    assert "configured external AI provider" in html


def test_invalid_active_problem_still_rejected_without_touching_score(client, mock_granite_ai):
    _seed_resume_ready(client)
    resp = client.post(
        "/api/coding/submit",
        json={
            "code": "print('hello')",
            "language": "python",
            "browser_result": {"status": "OK"},
            "passed_tests": 5,
        },
    )
    assert resp.status_code == 409
    assert mock_granite_ai.call_count == 0
    with client.session_transaction() as sess:
        assert sess.get("coding_score") is None
        assert sess.get("coding_status") != STATUS_COMPLETED


# ---------------------------------------------------------------------------
# 3. Standalone browser_runner/ bundle integrity, licenses & security hygiene
# ---------------------------------------------------------------------------

def test_browser_runner_structure_and_licenses():
    required_files = [
        "index.html",
        "js.html",
        "py.html",
        "cpp.html",
        "java.html",
        "runner.css",
        "runner.js",
        "_headers",
        "serve_local.mjs",
        "THIRD_PARTY_NOTICES.md",
        "README.md",
        "compat/ace_java_compat.js",
        "workers/js-worker.js",
        "workers/py-worker.js",
        "workers/cpp-worker.js",
        "workers/teavm-worker.js",
        "workers/teavm-exec-worker.js",
        "assets/pyodide/LICENSE",
        "assets/pyodide/pyodide.js",
        "assets/pyodide/pyodide.asm.js",
        "assets/pyodide/pyodide.asm.wasm",
        "assets/pyodide/pyodide-lock.json",
        "assets/pyodide/python_stdlib.zip",
        "assets/clang/LICENSE",
        "assets/clang/THIRD-PARTY-NOTICES.md",
        "assets/clang/asset-receipts.json",
        "assets/clang/runtime-manifest.v1.json",
        "assets/clang/bin/clang.wasm.gz",
        "assets/clang/bin/lld.wasm.gz",
        "assets/clang/bin/memfs.wasm.gz",
        "assets/clang/bin/sysroot.tar.gz",
        "assets/clang-js/clang-wasm-toolchain.global.js",
        "assets/teavm/compiler.wasm",
        "assets/teavm/compiler.wasm-runtime.js",
        "assets/teavm/compile-classlib-teavm.bin",
        "assets/teavm/runtime-classlib-teavm.bin",
        "assets/teavm/licenses/openjdk_jdk25u_LICENSE.txt",
        "assets/teavm/licenses/openjdk_jdk25u_ASSEMBLY_EXCEPTION.txt",
        "assets/teavm/licenses/openjdk_jdk25u_ADDITIONAL_LICENSE_INFO.txt",
        "assets/teavm/licenses/teavm_LICENSE.txt",
        "assets/teavm/licenses/asm_LICENSE.txt",
        "assets/teavm/licenses/jzlib_LICENSE.txt",
    ]
    for rel in required_files:
        assert os.path.isfile(os.path.join(RUNNER_DIR, rel)), f"Missing {rel}"

    # Verify Cloudflare Pages 25 MiB per-file limit across all assets
    assets_root = os.path.join(RUNNER_DIR, "assets")
    for root, _, files in os.walk(assets_root):
        for fn in files:
            p = os.path.join(root, fn)
            assert os.path.getsize(p) < 25 * 1024 * 1024, f"{fn} exceeds 25 MiB"

    # Verify Clang asset receipts SHA-256 match
    with open(os.path.join(RUNNER_DIR, "assets/clang/asset-receipts.json"), encoding="utf-8") as fh:
        receipts = json.load(fh)
    for rel in ("bin/clang.wasm.gz", "bin/lld.wasm.gz", "bin/memfs.wasm.gz", "bin/sysroot.tar.gz"):
        full = os.path.join(RUNNER_DIR, "assets/clang", rel)
        digest = hashlib.sha256(open(full, "rb").read()).hexdigest()
        assert digest == receipts[rel]["sha256"]

    # Verify THIRD_PARTY_NOTICES preserves separate licenses & does not mislabel Java bundle
    notices = open(os.path.join(RUNNER_DIR, "THIRD_PARTY_NOTICES.md"), encoding="utf-8").read()
    for token in ("GPLv2 with the Classpath Exception", "MPL-2.0", "Apache-2.0 WITH LLVM-exception", "BSD-3-Clause", "AceCompat", "memfs"):
        assert token in notices

    # Verify zero CheerpJ references in runner code or workers
    for rel in ("runner.js", "js.html", "py.html", "cpp.html", "java.html", "workers/js-worker.js", "workers/py-worker.js", "workers/cpp-worker.js", "workers/teavm-worker.js", "workers/teavm-exec-worker.js"):
        txt = open(os.path.join(RUNNER_DIR, rel), encoding="utf-8").read().lower()
        assert "cheerpj" not in txt
        assert "leaningtech" not in txt
        assert "gyanpark" not in txt

    # Verify zero wildcard postMessage(..., '*') in runner.js and static/js/coding.js
    for p in (os.path.join(RUNNER_DIR, "runner.js"), os.path.join(REPO_ROOT, "static/js/coding.js")):
        txt = open(p, encoding="utf-8").read()
        assert not re.search(r"postMessage\([^)]*,\s*['\"]\*['\"]\s*\)", txt)

    # Verify C++ worker retains mandatory --max-memory injection & fail-closed section check
    cpp_worker = open(os.path.join(RUNNER_DIR, "workers/cpp-worker.js"), encoding="utf-8").read()
    assert "--max-memory=${memoryLimit}" in cpp_worker
    assert "inspectWasmMemoryDeclaration" in cpp_worker
    assert "failed memory-ceiling check" in cpp_worker

    # Verify .dockerignore excludes browser_runner/
    dockerignore = open(os.path.join(REPO_ROOT, ".dockerignore"), encoding="utf-8").read()
    assert "browser_runner/" in dockerignore
