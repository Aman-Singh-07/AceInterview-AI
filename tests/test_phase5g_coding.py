"""Focused regression tests for Phase 5G/5H Coding Workstation (/coding & /coding/result)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from services.problem_bank import load_catalogue
from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_FALLBACK,
    STATUS_IN_PROGRESS,
)

REPO = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def _node_cmd():
    return shutil.which("node") or shutil.which("node.exe")


def _seed_resume(client, role="Backend Developer", ats=84):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_phase5h.pdf"
        sess["uploaded_filename"] = "resume_phase5h.pdf"
        sess["target_role"] = role
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = ats


def _seed_completed_coding(client, role="Backend Developer", score=78):
    with client.session_transaction() as sess:
        sess["active_problem"] = {
            "problem_id": "p01-running-total",
            "title": "Running Total of an Array",
            "problem": "Compute prefix sums.",
            "difficulty": "Easy",
            "examples": ["Input: 2\\n1 2 -> Output: 1 3"],
            "constraints": ["0 <= n <= 10000"],
        }
        sess["coding_metadata"] = {
            "provenance": "curated_verified",
            "problem_id": "p01-running-total",
            "eligible_for_official_score": True,
        }
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = score
        sess["coding_is_provisional"] = False
        sess["last_code"] = "print('ok')"
        sess["last_language"] = "Python"
        sess["last_review"] = {
            "language": "Python",
            "total_score": score,
            "logic_score": 32,
            "syntax_score": 18,
            "readability_score": 12,
            "complexity_score": 10,
            "edge_cases_score": 6,
            "time_complexity": "O(n)",
            "space_complexity": "O(n)",
            "logic_feedback": "Solid.",
            "syntax_feedback": "Clean.",
            "readability_feedback": "Readable.",
            "bugs": [],
            "improvements": ["Comment edge case."],
            "explanation": "Static review only.",
            "is_fallback": False,
            "is_partial": False,
            "score_is_fallback": False,
            "evaluation_status": "valid",
        }
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 80


# ---------------------------------------------------------------------------
# D3: Preserve prior coding state on failed replacement /api/coding/generate
# ---------------------------------------------------------------------------

def test_d3_failed_replacement_preserves_completed_coding(client, mock_granite_ai):
    _seed_resume(client)
    _seed_completed_coding(client, score=78)
    mock_granite_ai.return_value = (None, "Provider timeout")

    res = client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Medium"})
    assert res.status_code == 503
    assert res.get_json()["status"] == "error"

    with client.session_transaction() as sess:
        assert sess["coding_status"] == STATUS_COMPLETED
        assert sess["coding_score"] == 78
        assert sess["active_problem"]["problem_id"] == "p01-running-total"
        assert sess["last_review"]["total_score"] == 78
        assert sess["last_code"] == "print('ok')"


def test_d3_failed_replacement_preserves_in_progress_coding(client, mock_granite_ai):
    _seed_resume(client)
    with client.session_transaction() as sess:
        sess["active_problem"] = {
            "problem_id": "p02-second-distinct-max",
            "title": "Second Distinct Maximum",
            "problem": "Find second distinct maximum.",
            "difficulty": "Easy",
            "examples": ["Input: 3\\n1 2 3 -> Output: 2"],
            "constraints": ["1 <= n <= 10000"],
        }
        sess["coding_status"] = STATUS_IN_PROGRESS
        sess["coding_score"] = None

    mock_granite_ai.return_value = (None, "Transient 503")
    res = client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Hard"})
    assert res.status_code == 503

    with client.session_transaction() as sess:
        assert sess["coding_status"] == STATUS_IN_PROGRESS
        assert sess["active_problem"]["problem_id"] == "p02-second-distinct-max"


def test_d3_first_ever_generate_failure_still_marks_failed(client, mock_granite_ai):
    _seed_resume(client)
    mock_granite_ai.return_value = (None, "Provider down")

    res = client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Medium"})
    assert res.status_code == 503

    with client.session_transaction() as sess:
        assert sess["coding_status"] == STATUS_FAILED
        assert sess.get("coding_score") is None


def test_d3_successful_replacement_replaces_previous_coding(client, mock_granite_ai):
    _seed_resume(client)
    _seed_completed_coding(client, score=78)
    mock_granite_ai.return_value = (json.dumps({
        "title": "Log Burst Detector",
        "difficulty": "Medium",
        "problem": "Count bursts exceeding threshold K within W seconds.",
        "examples": ["Input: [1,2,3], K=2, W=5 -> Output: 1"],
        "constraints": ["1 <= n <= 10^5", "Target O(n) time"],
        "topics": ["Sliding Window"],
        "expected_time": "25 mins",
        "hints": ["Maintain a sliding queue."],
    }), None)

    res = client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Medium"})
    assert res.status_code == 200
    body = res.get_json()
    assert body["data"]["title"] == "Log Burst Detector"

    with client.session_transaction() as sess:
        assert sess["coding_status"] == STATUS_IN_PROGRESS
        assert sess.get("coding_score") is None
        assert sess["active_problem"]["title"] == "Log Burst Detector"


# ---------------------------------------------------------------------------
# D1: Timer expiry MUST NOT auto-submit code to external AI
# ---------------------------------------------------------------------------

def test_d1_timer_expiry_never_auto_submits():
    js = _read("static/js/coding.js")
    assert "submitSolution(true)" not in js
    assert "Auto-submitting your code" not in js
    assert "Estimated time elapsed — keep practicing or submit for AI review when ready." in js
    assert "timer-elapsed-notice" in js
    # Confirm startTimer body contains no call to submitSolution or /api/coding/submit
    m = re.search(r"function startTimer\(duration\)\s*\{(.*?)\n    \}", js, re.S)
    assert m is not None
    body = m.group(1)
    assert "submitSolution" not in body
    assert "/api/coding/submit" not in body


# ---------------------------------------------------------------------------
# D2: Start Fresh clears ONLY the 4 personal keys (preserves public caches)
# ---------------------------------------------------------------------------

def test_d2_session_lifecycle_clears_only_personal_keys_on_success():
    node = _node_cmd()
    if not node:
        pytest.skip("Node.js unavailable")
    lc_path = str(REPO / "static/js/session_lifecycle.js").replace("\\", "/")
    script = f"""
    const fs = require('fs');
    const vm = require('vm');
    function makeStore(initial) {{
      const m = new Map(Object.entries(initial));
      return {{
        getItem: (k) => m.has(k) ? m.get(k) : null,
        setItem: (k, v) => m.set(k, String(v)),
        removeItem: (k) => m.delete(k),
        keys: () => Array.from(m.keys()),
      }};
    }}
    const ls = makeStore({{
      ace_practice_drafts_v1: 'draft',
      ace_practice_tests_v1: 'tests',
      ace_practice_history_v1: 'hist',
      ace_problem_bank_cache_v1: 'pub_bank',
      ace_problem_detail_cache_v1: 'pub_detail',
    }});
    const ss = makeStore({{
      ace_local_practice_last_run_v1: 'last',
      other_tab_key: 'keep',
    }});
    const sandbox = {{
      window: null,
      localStorage: ls,
      sessionStorage: ss,
      document: {{ querySelector: () => null, addEventListener: () => {{}} }},
      location: {{ assign: () => {{}} }},
      alert: () => {{}},
    }};
    sandbox.window = sandbox;
    vm.runInNewContext(fs.readFileSync({json.dumps(lc_path)}, 'utf8'), sandbox);

    (async () => {{
      // 1. Failed server clear MUST NOT touch localStorage or sessionStorage
      const failRes = await sandbox.AceSessionLifecycle.startFreshOpportunity({{
        skipConfirm: true,
        skipNavigate: true,
        fetchFn: async () => ({{ ok: false, status: 500, json: async () => ({{ status: 'error', message: 'fail' }}) }}),
      }});
      const afterFailLs = ls.keys();
      const afterFailSs = ss.keys();

      // 2. Successful server clear removes ONLY the 4 personal keys, keeping both public caches
      const okRes = await sandbox.AceSessionLifecycle.startFreshOpportunity({{
        skipConfirm: true,
        skipNavigate: true,
        fetchFn: async () => ({{ ok: true, status: 200, json: async () => ({{ status: 'success', redirect_url: '/upload' }}) }}),
      }});
      console.log(JSON.stringify({{
        failOk: failRes.ok,
        afterFailLs,
        afterFailSs,
        okResOk: okRes.ok,
        afterOkLs: ls.keys(),
        afterOkSs: ss.keys(),
      }}));
    }})();
    """
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=15, check=True)
    out = json.loads(proc.stdout.strip())
    assert out["failOk"] is False
    assert "ace_practice_drafts_v1" in out["afterFailLs"]
    assert "ace_local_practice_last_run_v1" in out["afterFailSs"]
    assert out["okResOk"] is True
    assert sorted(out["afterOkLs"]) == ["ace_problem_bank_cache_v1", "ace_problem_detail_cache_v1"]
    assert out["afterOkSs"] == ["other_tab_key"]


# ---------------------------------------------------------------------------
# D4: Honest /coding/result labels, icons, non-blocking View Report, fallback
# ---------------------------------------------------------------------------

def test_d4_coding_result_icons_labels_score_bars_and_unassessed_fallback(client):
    _seed_resume(client)
    _seed_completed_coding(client, score=78)
    # Completed coding, interview NOT complete -> shows Complete Mock Interview with chat icon
    with client.session_transaction() as sess:
        sess["interview_status"] = "not_attempted"
        sess.pop("interview_score", None)
    html_need_int = client.get("/coding/result").get_data(as_text=True)
    assert "bi-chat-left-text" in html_need_int
    assert "bi-mic-fill" not in html_need_int
    assert "bi-file-earmark-pdf-fill" not in html_need_int
    assert "bi-file-earmark-text" in html_need_int
    report_links = re.findall(r'<a\b[^>]*href="/report"[^>]*>', html_need_int)
    assert report_links and all('target="_blank"' not in tag for tag in report_links)
    main_html = html_need_int.split("<main", 1)[1].split("</main>", 1)[0]
    assert 'target="_blank"' not in main_html
    assert "View Report" in html_need_int
    assert "Static AI review only &mdash; your code is not compiled, executed, or tested against hidden server tests." in html_need_int
    assert "ui-score-bar" in html_need_int
    assert "Download Full Interview Report" not in html_need_int
    assert "unlock your report" not in html_need_int.lower()
    # Only Phase 4 ui.score_bar width styles are permitted (no legacy height/layout inline styles)
    inline_styles = re.findall(r'style="([^"]*)"', html_need_int)
    assert all(re.fullmatch(r"width:\s*\d+(?:\.\d+)?%;", s.strip()) for s in inline_styles), inline_styles

    # Both complete -> Open Preparation Workspace
    with client.session_transaction() as sess:
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 80
    html_plan = client.get("/coding/result").get_data(as_text=True)
    assert "Open Preparation Workspace" in html_plan
    assert "Generate Personalized Roadmap" not in html_plan

    # Fallback review -> unassessed bars, never fabricated 55 or 0
    with client.session_transaction() as sess:
        sess["coding_status"] = STATUS_FALLBACK
        sess["last_review"] = {"language": "Python", "is_fallback": True, "score_is_fallback": True, "total_score": 55}
    html_fb = client.get("/coding/result").get_data(as_text=True)
    assert "Fallback Result (Not Scored)" in html_fb
    assert "Unassessed" in html_fb
    assert "55 / 100" not in html_fb


# ---------------------------------------------------------------------------
# D5, D6, Catalogue, Privacy, Evidence Ledger, CSS & Safe-DOM
# ---------------------------------------------------------------------------

def test_catalogue_has_12_verified_problems_with_4_language_starters():
    _, specs = load_catalogue()
    assert len(specs) == 12
    for pid, spec in specs.items():
        assert spec.verification_status == "verified", pid
        assert sorted(spec.starter_code.keys()) == ["cpp", "java", "javascript", "python"], pid
        assert len(spec.public_tests) == 7, pid


def test_coding_templates_css_js_phase5h_contracts(client):
    html_no_resume = client.get("/coding").get_data(as_text=True)
    assert 'data-has-resume="0"' in html_no_resume
    assert html_no_resume.count("<h1 ") == 2  # 1 in #coding-setup, 1 in d-none #coding-workspace
    assert 'id="coding-setup-heading"' in html_no_resume
    assert 'id="problem-title"' in html_no_resume
    assert 'id="coding-live-status"' in html_no_resume
    assert html_no_resume.count('aria-live="polite"') == 1
    assert 'id="editor-tab-indent-toggle"' in html_no_resume
    assert "Tab inserts 4 spaces" in html_no_resume
    assert "checked" not in re.search(r'<input[^>]*id="editor-tab-indent-toggle"[^>]*>', html_no_resume).group(0)
    assert "Sends code to external AI" in html_no_resume
    assert "does not run tests" in html_no_resume
    assert "Server-Verified Assessment: Unavailable" in html_no_resume
    assert "Server-Verified Assessment (Unavailable)" in html_no_resume
    assert "ace_practice_drafts_v1" in html_no_resume
    assert "ace_practice_tests_v1" in html_no_resume
    assert "ace_practice_history_v1" in html_no_resume
    assert "ace_local_practice_last_run_v1" in html_no_resume
    assert "not guaranteed complete anonymization" not in html_no_resume or "Redaction is incomplete" in html_no_resume
    assert "do not promise provider-side deletion or zero retention" in html_no_resume
    assert "coding-mobile-switcher" in html_no_resume
    assert "coding-setup-error" in html_no_resume
    assert "coding-submit-error" in html_no_resume

    _seed_resume(client)
    html_resume = client.get("/coding").get_data(as_text=True)
    assert 'data-has-resume="1"' in html_resume

    html = _read("templates/coding.html")
    res_html = _read("templates/coding_result.html")
    css = _read("static/css/coding.css")
    js = _read("static/js/coding.js")

    # Zero legacy classes in templates
    legacy = ("font-poppins", "font-inter", "bg-dark-slate", "bg-surface", "text-ibm-blue", "btn-ibm-blue", "border-ibm-blue", "btn-outline-light", "text-light", "bg-dark", "form-dark", "rounded-pill", "shadow-lg")
    for tok in legacy:
        assert not re.search(rf"\b{re.escape(tok)}\b", html), f"Legacy {tok} in coding.html"
        assert not re.search(rf"\b{re.escape(tok)}\b", res_html), f"Legacy {tok} in coding_result.html"

    # CSS: bounded editor height, zero raw hex colors, reduced-motion support
    assert "clamp(300px, 44vh, 440px)" in css
    assert "resize: vertical;" in css
    assert "flex: 1 1 auto;" not in css
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", css) is None
    assert "prefers-reduced-motion: reduce" in css

    # JS: D5 Escape/Tab toggle, D6 resume-gated recommendation, honest local badge, safe DOM
    assert "HAS_RESUME_ANALYSIS && p.recommendation_reason" in js
    assert "tabIndentToggleEl && tabIndentToggleEl.checked" in js
    assert 'e.key === "Escape" && tabIndentToggleEl && tabIndentToggleEl.checked' in js
    assert "Browser-local output — Not Server-Verified" in js
    assert "Did not compile — solution was not executed." in js
    assert "innerHTML" not in js
    assert "outerHTML" not in js
    assert "onclick=" not in js.lower()
    assert "onclick=" not in html.lower()
    assert "onclick=" not in res_html.lower()
