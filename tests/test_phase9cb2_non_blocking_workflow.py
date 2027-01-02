"""
tests/test_phase9cb2_non_blocking_workflow.py

Phase 9C-B2 regression tests for:
- Non-blocking access to /coding, /interview, /roadmap, /report, and navbar links
- Curated DSA problem bank usable without resume or Watsonx credentials
- Honest CODE_RUNNER_ORIGIN unavailable state
- Role-only interview mode (requires explicit role, zero fabricated resume context)
- Resume-grounded interview mode preservation
- Partial/empty /roadmap & /report (zero fabricated scores/readiness; unassessed != gap)
- Real API prerequisites preserved (submit without active problem, roadmap with zero evidence, coach without valid roadmap)
- Distinct AI error classification: ai_not_configured, auth_error, rate_limit, timeout, provider_unavailable, invalid_ai_response
"""

import json
import re
import httpx
import pytest
from unittest.mock import MagicMock, patch

from agents.clients import granite_client as gc
from config import Config
from schemas.candidate_profile import CandidateProfile
from utils.session_manager import get_workflow_state


def _complete_sample_resume(client):
    quote = "Python Flask Developer with AWS and SQL experience in backend engineering"
    profile = {
        "experience_level": "entry_level",
        "programming_languages": [{"name": "Python", "usage": "listed", "ref": "L1", "q": quote}],
        "frameworks": [{"name": "Flask", "usage": "listed", "ref": "L1", "q": quote}],
    }
    with client.session_transaction() as sess:
        sess["target_role"] = "Backend Developer"
        sess["analyzed_role"] = "Backend Developer"
        sess["analyzed_filename"] = "resume_" + ("a" * 32) + ".pdf"
        sess["uploaded_filename"] = sess["analyzed_filename"]
        sess["uploaded_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = 84
        sess["technical_skills"] = ["Python", "Flask"]
        sess["missing_skills"] = ["Docker"]
        sess["candidate_profile"] = {
            "schema_version": "1.0",
            "experience_level": "entry_level",
            "programming_languages": [
                {
                    "name": "Python",
                    "usage": "listed",
                    "evidence": {"source_ref": "L1", "quote": quote, "verification_status": "verified"},
                }
            ],
            "frameworks": [
                {
                    "name": "Flask",
                    "usage": "listed",
                    "evidence": {"source_ref": "L1", "quote": quote, "verification_status": "verified"},
                }
            ],
        }
    return profile


def test_navbar_exposes_free_navigation_and_start_fresh_button(client):
    html = client.get("/upload").get_data(as_text=True)
    nav_html = html.split("</nav>")[0]
    assert 'aria-disabled="true"' not in html
    for href in ('href="/upload"', 'href="/interview"', 'href="/coding"', 'href="/roadmap"', 'href="/report"'):
        assert href in nav_html
    assert 'href="/dashboard"' not in nav_html  # smart-link points to /upload on fresh session
    assert 'href="/planner"' not in nav_html
    assert 'href="/progress-report"' not in nav_html
    assert 'data-action="start-fresh-opportunity"' in html
    assert "nav-section-divider" in html


def test_coding_bank_accessible_without_resume_or_watsonx(app, client):
    app.config["CODE_RUNNER_ORIGIN"] = ""
    page = client.get("/coding")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'id="coding-no-resume-notice"' in html
    assert 'id="coding-runner-unavailable-notice"' in html
    assert 'id="coding-ai-unconfigured-notice"' in html
    assert "ai_not_configured" not in html
    assert "provider credentials are not configured" in html

    listing = client.get("/api/coding/problems")
    assert listing.status_code == 200
    problems = listing.get_json()["problems"]
    assert len(problems) == 12

    pid = problems[0]["problem_id"]
    detail = client.get(f"/api/coding/problems/{pid}")
    assert detail.status_code == 200
    assert detail.get_json()["data"]["problem_id"] == pid

    # Selecting a curated problem works with zero resume and zero Watsonx
    sel = client.post(f"/api/coding/problems/{pid}/select", json={})
    assert sel.status_code == 200
    assert sel.get_json()["provenance"] == "curated_verified"

    # Cannot submit code when no active problem exists in a fresh session
    fresh = app.test_client()
    no_prob = fresh.post("/api/coding/submit", json={"code": "print(1)", "language": "python"})
    assert no_prob.status_code == 409

    # AI generation without credentials returns honest 503 ai_not_configured (no fake problem)
    gen = fresh.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Easy"})
    assert gen.status_code == 503
    g_json = gen.get_json()
    assert g_json["error_category"] == "ai_not_configured"
    assert "authentication failed" not in g_json["message"].lower()


def test_interview_role_only_mode_and_resume_grounded_preservation(app, client):
    page = client.get("/interview")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'id="role-only-notice"' in html
    assert "Role-Only Mode" in html
    assert 'id="interview-ai-unconfigured-notice"' in html
    assert 'data-role-only="1"' in html

    # Read-only state endpoint works without resume
    st = client.get("/api/interview/state")
    assert st.status_code == 200
    assert "no-store" in (st.headers.get("Cache-Control") or "")
    assert st.get_json()["has_active_interview"] is False

    # Missing role in role-only mode triggers minimal setup error (never silently guesses Software Engineer)
    missing_role = client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 2})
    assert missing_role.status_code == 400
    assert missing_role.get_json()["code"] == "role_required"

    # Other / Custom without custom_role rejected
    missing_custom = client.post("/api/interview/start", json={"role": "Other / Custom", "type": "HR", "difficulty": "Easy", "num_questions": 2})
    assert missing_custom.status_code == 400
    assert missing_custom.get_json()["code"] == "role_required"

    # Without credentials, starting role-only interview returns honest ai_not_configured
    unconf = client.post("/api/interview/start", json={"role": "Backend Developer", "type": "Technical", "difficulty": "Easy", "num_questions": 2})
    assert unconf.status_code == 503
    assert unconf.get_json()["error_category"] == "ai_not_configured"


def test_interview_role_only_and_resume_grounded_mocked_contexts(app, client):
    # With mocked AI, role-only interview passes NO fabricated resume context and leaves target_role unset
    captured = {}

    def _capture_gen(job_role, interview_type, difficulty, num_questions, skills="None", missing_skills="None", interview_context=None):
        captured["role"] = job_role
        captured["skills"] = skills
        captured["missing_skills"] = missing_skills
        captured["context"] = interview_context
        return {
            "status": "success",
            "data": [{"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain REST pagination trade-offs."}],
            "is_fallback": False,
            "is_partial": False,
            "valid_ai_count": 1,
            "fallback_count": 0,
            "rejected_count": 0,
            "requested_count": 1,
        }

    with patch("routes.interview_routes.generate_interview_questions", side_effect=_capture_gen):
        ok = client.post("/api/interview/start", json={
            "role": "Backend Developer",
            "seniority": "junior",
            "type": "Technical",
            "difficulty": "Medium",
            "num_questions": 1,
        })
    assert ok.status_code == 200
    body = ok.get_json()
    assert body["context_mode"] == "role_only"
    assert body["personalization_available"] is False
    assert captured["role"] == "Backend Developer"
    assert "role-only" in captured["skills"].lower()
    assert captured["context"].context_mode == "role_only"
    assert captured["context"].personalization_available is False
    assert captured["context"].projects == []
    with client.session_transaction() as sess:
        assert "target_role" not in sess

    # Resume-grounded interview preserves confirmed profile and role match check
    grounded = app.test_client()
    _complete_sample_resume(grounded)
    mismatch = grounded.post("/api/interview/start", json={"role": "Data Scientist", "type": "Technical", "difficulty": "Medium", "num_questions": 1})
    assert mismatch.status_code == 400
    with patch("routes.interview_routes.generate_interview_questions", side_effect=_capture_gen):
        g_ok = grounded.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 1})
    assert g_ok.status_code == 200
    assert g_ok.get_json()["context_mode"] == "profile_grounded"
    assert g_ok.get_json()["personalization_available"] is True
    assert captured["context"].context_mode == "profile_grounded"


def test_roadmap_and_report_non_blocking_honest_partial_states(app, client):
    # Legacy /planner redirects cleanly into the unified workspace without AI or resume
    planner_redir = client.get("/planner", follow_redirects=False)
    assert planner_redir.status_code == 302
    assert planner_redir.headers.get("Location", "").endswith("/roadmap#study-planner")
    assert client.get("/api/planner/state").status_code == 200

    # Fresh /roadmap opens without forcing interview+coding
    rm_page = client.get("/roadmap")
    assert rm_page.status_code == 200
    rm_html = rm_page.get_data(as_text=True)
    assert "Unassessed" in rm_html
    assert 'id="roadmap-ai-unconfigured-notice"' in rm_html
    assert 'id="study-planner"' in rm_html
    assert 'href="/report"' in rm_html

    # Cannot generate AI roadmap with zero assessment evidence
    rm_empty = client.post("/api/roadmap/generate", json={})
    assert rm_empty.status_code == 400
    assert rm_empty.get_json()["code"] == "insufficient_context"

    # Career Coach stays gated until a valid generated roadmap exists
    coach_locked = client.post("/api/roadmap/chat", json={"message": "Help me prepare"})
    assert coach_locked.status_code == 403
    assert coach_locked.get_json()["code"] == "prerequisite_required"

    # Fresh /report opens with zero completed stages and NO fake scores or readiness
    rep_empty = client.get("/report")
    assert rep_empty.status_code == 200
    rep_html = rep_empty.get_data(as_text=True)
    assert 'id="partial-report-notice"' in rep_html
    assert "Skipped / Unassessed" in rep_html
    assert "Assessment Average: Unassessed" in rep_html
    assert re.search(r"(?<!\d)0%", rep_html) is None

    # Partial session (only resume completed): /report shows real ATS + Partial Average (1 of 3), NO fake readiness
    _complete_sample_resume(client)
    rep_partial = client.get("/report")
    assert rep_partial.status_code == 200
    rp_html = rep_partial.get_data(as_text=True)
    assert "84%" in rp_html
    assert "Partial Assessment Average (1 of 3): 84%" in rp_html
    assert "Skipped / Unassessed" in rp_html

    # Stale roadmap never leaks stale readiness percentage onto /report
    with client.session_transaction() as sess:
        sess["roadmap_status"] = "completed"
        sess["overall_readiness"] = 92
        sess["roadmap_stale"] = True
    rep_stale = client.get("/report").get_data(as_text=True)
    assert "Outdated (Re-generate Roadmap)" in rep_stale
    assert "92%" not in rep_stale

    # Partial-context AI roadmap generation works once >=1 stage exists (labels skipped stages honestly)
    seen = {}

    def _fake_rm(role, ats, interview, coding, missing, strengths, **_kwargs):
        seen["args"] = (role, ats, interview, coding, missing, strengths)
        return {"status": "error", "message": "AI service is not configured.", "error_category": "ai_not_configured"}

    with patch("routes.roadmap_routes.generate_personalized_roadmap", side_effect=_fake_rm):
        rm_part = client.post("/api/roadmap/generate", json={})
    assert rm_part.status_code == 503
    assert rm_part.get_json()["error_category"] == "ai_not_configured"
    assert seen["args"][1] == 84
    assert seen["args"][2] is None
    assert seen["args"][3] is None


def test_ai_error_classification_all_categories(monkeypatch):
    # 1. Missing credentials -> ai_not_configured (NOT auth_error)
    monkeypatch.delenv("WATSONX_API_KEY", raising=False)
    monkeypatch.delenv("WATSONX_PROJECT_ID", raising=False)
    gc.reset_watsonx_model()
    text, err = gc.generate_ai_response("sys", "usr")
    assert text is None
    assert err is not None
    assert "not configured" in err.lower()
    assert "authentication failed" not in err.lower()
    assert gc.get_last_ai_error_meta()["category"] == "ai_not_configured"

    # 2. Invalid credentials -> auth_error
    class _FakeRespErr(Exception):
        def __init__(self, status_code, body=None, headers=None):
            super().__init__(f"status={status_code}")
            self.response = MagicMock()
            self.response.status_code = status_code
            self.response.headers = headers or {}
            self.response.json.return_value = body or {}
            self.response.text = json.dumps(body or {})

    auth_err = gc._classify_ibm_error(_FakeRespErr(401, {"errors": [{"code": "unauthorized", "message": "bad key"}]}))
    assert auth_err.category == "auth_error"
    assert "authentication failed" in str(auth_err).lower()
    assert "bad key" not in str(auth_err).lower()

    # 3. Rate limit -> rate_limit
    rl_err = gc._classify_ibm_error(_FakeRespErr(429, {"errors": [{"code": "rate_limit_exceeded", "message": "rate limit"}]}))
    assert rl_err.category == "rate_limit"
    assert rl_err.retryable is True

    # 4. Timeout -> timeout
    to_err = gc._classify_ibm_error(httpx.ReadTimeout("timed out"))
    assert to_err.category == "timeout"
    assert to_err.retryable is True

    # 5. Provider outage -> provider_unavailable
    out_err = gc._classify_ibm_error(_FakeRespErr(503, {"errors": [{"code": "service_unavailable", "message": "down"}]}))
    assert out_err.category == "provider_unavailable"
    assert out_err.retryable is True

    # 6. Empty / invalid AI response -> invalid_ai_response
    fake_model = MagicMock()
    fake_model.chat.return_value = {"choices": [{"message": {"content": "   "}}]}
    with patch("agents.clients.granite_client.get_watsonx_model", return_value=fake_model):
        out, err_msg = gc.generate_ai_response("sys", "usr")
    assert out is None
    assert err_msg is not None
    assert gc.get_last_ai_error_meta()["category"] == "invalid_ai_response"


def test_workflow_state_preserves_truthful_completion_flags(client):
    with client.app_context() if hasattr(client, "app_context") else client.application.app_context():
        pass
    with client.application.test_request_context():
        wf = get_workflow_state()
        assert wf["resume_completed"] is False
        assert wf["interview_completed"] is False
        assert wf["coding_completed"] is False
        assert wf["roadmap_completed"] is False
        assert wf["report_unlocked"] is False
        assert wf["coach_unlocked"] is False
