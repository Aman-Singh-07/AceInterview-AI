from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import time

from agents.resume.resume_agent import analyze_resume, resume_cache
from config import Config
from utils.file_validator import (
    RESUME_RETENTION_SECONDS,
    cleanup_abandoned_resumes,
    generate_secure_filename,
    is_valid_resume_filename,
)
from utils.session_manager import STATUS_COMPLETED, STATUS_FAILED


FORBIDDEN_USER_BRANDING = [
    "skillsbuild",
    "built for ibm",
    "ibm bob",
    "ibm granite",
    "watsonx",
    "meta llama",
    "llama 3.3",
    "llama-3-3",
    "ibm cloud",
    "internship project",
    "capstone project",
]


def _upload(client, pdf_bytes, name="Candidate_Sample_CV_2026.pdf", role="Backend Developer"):
    res = client.post(
        "/api/upload",
        data={"role": role, "resume": (io.BytesIO(pdf_bytes), name)},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    return res.get_json()


def _sample_profile_payload():
    quote = "Python Flask Developer with AWS and SQL experience in backend engineering"
    return {
        "experience_level": "entry_level",
        "programming_languages": [
            {"name": "Python", "usage": "listed", "ref": "L1", "q": quote},
            {"name": "SQL", "usage": "listed", "ref": "L1", "q": quote},
        ],
        "frameworks": [
            {"name": "Flask", "usage": "listed", "ref": "L1", "q": quote},
        ],
        "cloud_devops_tools": [
            {"name": "AWS", "usage": "listed", "ref": "L1", "q": quote},
        ],
    }


def _complete_resume(client, mock_granite_ai, pdf_bytes, ats_score=84, role="Backend Developer", name="Candidate_Sample_CV_2026.pdf"):
    mock_granite_ai.return_value = (json.dumps({
        "candidate_summary": "Strong backend engineer.",
        "ats_score": ats_score,  # Ignored by Phase 3C deterministic scoring engine
        "interview_score": 78,
        "technical_skills": ["Python", "Flask"],
        "missing_skills": ["Kubernetes"],
        "strengths": ["API Design"],
        "improvements": ["Testing"],
        "recommended_topics": ["System Design"],
        "suggestions": ["Add integration tests"],
        "profile": _sample_profile_payload(),
    }), None)
    up = _upload(client, pdf_bytes, name=name, role=role)
    start = client.post("/api/dashboard/start", json={"retry": False})
    assert start.status_code == 200
    job_id = start.get_json()["job_id"]
    for _ in range(40):
        st = client.get(f"/api/dashboard/status/{job_id}").get_json()
        if st.get("status") in ("completed", "failed"):
            return up["filename"], job_id, st
        time.sleep(0.05)
    raise AssertionError("Resume analysis job did not finish")


def _assert_no_misleading_branding(html_text):
    lowered = html_text.lower()
    for term in FORBIDDEN_USER_BRANDING:
        assert term not in lowered, f"Unexpected user-facing branding term found: {term!r}"
    assert Config.get_model_display_name().lower() not in lowered


def test_clean_dashboard_url_opaque_filename_and_legacy_redirects(app, client, mock_granite_ai, synthetic_pdf_bytes):
    # Opaque 32-hex ID omits original personal filename completely
    up = _upload(client, synthetic_pdf_bytes, name="John_Doe_Secret_Resume_2026.pdf", role="Frontend Developer")
    fn = up["filename"]
    assert re.fullmatch(r"resume_[0-9a-f]{32}\.pdf", fn)
    for leaked in ("john", "doe", "secret", "2026"):
        assert leaked not in fn.lower()
    assert is_valid_resume_filename(fn)
    assert not is_valid_resume_filename("resume_JohnDoe_1234abcd.pdf")

    # upload.js directs to clean /dashboard with zero query parameters
    repo_root = Path(__file__).resolve().parent.parent
    upload_js = (repo_root / "static" / "js" / "upload.js").read_text(encoding="utf-8")
    assert "analyzeLink.href = '/dashboard';" in upload_js
    assert "?filename=" not in upload_js

    # Owned legacy URL redirects cleanly to /dashboard without trusting tampered role
    redir = client.get(f"/dashboard?filename={fn}&role=Tampered+Role", follow_redirects=False)
    assert redir.status_code == 302
    assert redir.headers.get("Location", "").endswith("/dashboard")

    # Role-only legacy query param redirects cleanly too
    role_redir = client.get("/dashboard?role=Tampered+Role", follow_redirects=False)
    assert role_redir.status_code == 302
    assert role_redir.headers.get("Location", "").endswith("/dashboard")

    # Loading dashboard HTML does NOT expose server temp filename or personal name
    dash_loading = client.get("/dashboard")
    assert dash_loading.status_code == 200
    body = dash_loading.get_data(as_text=True)
    assert fn not in body
    assert "John_Doe" not in body
    assert "Frontend Developer" in body
    assert "Tampered Role" not in body

    # Cross-session legacy URL rejected with 403
    other = app.test_client()
    assert other.get(f"/dashboard?filename={fn}&role=Frontend+Developer").status_code == 403
    assert other.get("/dashboard", follow_redirects=False).status_code == 302

    # Completing via clean POST (no filename in body) succeeds with deterministic backend score
    mock_granite_ai.return_value = (json.dumps({
        "candidate_summary": "UI engineer",
        "ats_score": 88,  # Ignored by Phase 3C deterministic scoring engine
        "strengths": ["CSS"],
        "improvements": ["A11y"],
        "recommended_topics": ["DOM"],
        "suggestions": ["Practice Playwright"],
        "profile": _sample_profile_payload(),
    }), None)
    start_res = client.post("/api/dashboard/start", json={"retry": False})
    assert start_res.status_code == 200
    jid = start_res.get_json()["job_id"]
    for _ in range(40):
        st = client.get(f"/api/dashboard/status/{jid}").get_json()
        if st.get("status") == "completed":
            break
        time.sleep(0.05)

    det_score = st["data"]["ats_score"]
    assert isinstance(det_score, int) and 0 <= det_score <= 100
    assert det_score != 88  # LLM-emitted score never controls official score
    for _ in range(2):
        refreshed = client.get("/dashboard")
        assert refreshed.status_code == 200
        html = refreshed.get_data(as_text=True)
        assert f"{det_score}%" in html
        assert "Estimated ATS Match" in html
        assert "Estimated Role Match" in html
        assert "Mock Interview Performance" in html
        assert "Pending" in html
        assert "Frontend Developer" in html
        assert fn not in html


def test_opaque_filename_cleanup_and_session_scoped_resume_cache(tmp_path, mock_granite_ai, synthetic_pdf_bytes):
    resumes_dir = tmp_path / "resumes"
    resumes_dir.mkdir()
    expired_name = generate_secure_filename("Alice_CV.pdf")
    assert re.fullmatch(r"resume_[0-9a-f]{32}\.pdf", expired_name)
    assert "alice" not in expired_name.lower()

    pdf_path = resumes_dir / expired_name
    pdf_path.write_bytes(synthetic_pdf_bytes)
    old_ts = time.time() - (RESUME_RETENTION_SECONDS + 120)
    os.utime(pdf_path, (old_ts, old_ts))

    # Unrelated file and legacy-pattern file untouched; expired opaque PDF removed
    keep_file = resumes_dir / "keep_notes.txt"
    keep_file.write_text("keep", encoding="utf-8")
    removed = cleanup_abandoned_resumes(str(tmp_path))
    assert removed == 1
    assert not pdf_path.exists()
    assert keep_file.exists()

    # Session-scoped resume_cache MUST NOT return Session A's result to Session B
    pdf_path.write_bytes(synthetic_pdf_bytes)
    resume_cache.clear()
    mock_granite_ai.return_value = ('{"ats_score": 90}', None)

    r_a1 = analyze_resume(str(pdf_path), "Backend Developer", owner_token="session-token-alice")
    assert r_a1["status"] == "success"
    assert r_a1["message"] == "Resume analyzed successfully."
    assert mock_granite_ai.call_count == 1

    # Same owner hits cache (deduplication preserved)
    r_a2 = analyze_resume(str(pdf_path), "Backend Developer", owner_token="session-token-alice")
    assert r_a2["status"] == "success"
    assert mock_granite_ai.call_count == 1

    # Different owner MUST NOT hit Session A's cached output
    r_b = analyze_resume(str(pdf_path), "Backend Developer", owner_token="session-token-bob")
    assert r_b["status"] == "success"
    assert mock_granite_ai.call_count == 2

    # Missing owner skips cache completely
    analyze_resume(str(pdf_path), "Backend Developer", owner_token=None)
    assert mock_granite_ai.call_count == 3


def test_transient_retry_and_replacement_invalidation(app, client, synthetic_pdf_bytes):
    from agents.clients import granite_client as gc
    from unittest.mock import MagicMock, patch
    import httpx
    from ibm_watsonx_ai.wml_client_error import ApiRequestFailure

    up1 = _upload(client, synthetic_pdf_bytes, name="first_private.pdf", role="Backend Developer")
    fn1 = up1["filename"]
    path1 = Path(app.config["UPLOAD_FOLDER"]) / "resumes" / fn1

    req = httpx.Request("POST", "https://us-south.ml.cloud.ibm.com/ml/v1/text/chat")
    resp = httpx.Response(
        429,
        json={"errors": [{"code": "consumption_limit_reached", "message": "concurrent requests limit 10"}]},
        request=req,
    )
    exc = ApiRequestFailure("busy", resp)
    fake_model = MagicMock()

    with patch.object(gc, "get_watsonx_model", return_value=fake_model), \
         patch.object(gc, "_invoke_chat_with_timeout", side_effect=exc):
        jid1 = client.post("/api/dashboard/start", json={"retry": False}).get_json()["job_id"]
        for _ in range(40):
            st1 = client.get(f"/api/dashboard/status/{jid1}").get_json()
            if st1.get("status") == "failed":
                break
            time.sleep(0.05)

    assert st1["retryable"] is True
    assert st1["resume_available"] is True
    assert "watsonx" not in st1["error"].lower()
    assert path1.is_file()

    # Retry succeeds and deletes temporary PDF
    good_json = json.dumps({
        "candidate_summary": "Ready",
        "ats_score": 82,
        "interview_score": 76,
        "technical_skills": ["Python"],
        "missing_skills": ["Docker"],
        "strengths": ["APIs"],
        "improvements": ["Cloud"],
        "recommended_topics": ["Scaling"],
        "suggestions": ["Deploy"],
    })
    with patch.object(gc, "get_watsonx_model", return_value=fake_model), \
         patch.object(gc, "_invoke_chat_with_timeout", return_value={"choices": [{"message": {"content": good_json}}]}):
        jid2 = client.post("/api/dashboard/start", json={"retry": True}).get_json()["job_id"]
        for _ in range(40):
            st2 = client.get(f"/api/dashboard/status/{jid2}").get_json()
            if st2.get("status") == "completed":
                break
            time.sleep(0.05)
    assert st2["status"] == "completed"
    assert not path1.exists()

    # Replacement upload resets prior completed state cleanly
    up2 = _upload(client, synthetic_pdf_bytes, name="second_private.pdf", role="Cloud Engineer")
    assert up2["filename"] != fn1
    assert re.fullmatch(r"resume_[0-9a-f]{32}\.pdf", up2["filename"])
    with client.session_transaction() as sess:
        assert sess.get("ats_score") is None
        assert sess.get("target_role") is None
        assert sess.get("uploaded_role") == "Cloud Engineer"
    # Phase 9C-B2: /interview opens in Role-Only Mode after fresh replacement upload
    assert "Role-Only Mode" in client.get("/interview").get_data(as_text=True)


def test_no_misleading_branding_dynamic_footer_and_accurate_disclosures(client, mock_granite_ai, synthetic_pdf_bytes):
    year = str(datetime.now().year)

    # Landing page
    landing = client.get("/").get_data(as_text=True)
    _assert_no_misleading_branding(landing)
    assert f"&copy; {year} AceInterview AI." in landing
    assert "All rights reserved" not in landing
    assert "AI Static Code Review" in landing
    assert "Your code is reviewed for logic, syntax, readability and complexity without being executed." in landing
    assert "github.com" in landing and "linkedin.com" in landing

    # Upload page + transparent data-processing notice
    upload = client.get("/upload").get_data(as_text=True)
    _assert_no_misleading_branding(upload)
    assert "external AI service" in upload
    assert "15 minutes" in upload
    assert "advisory estimates" in upload
    assert "We parse your PDF locally" not in upload
    assert f"&copy; {year} AceInterview AI." in upload
    assert "All rights reserved" not in upload

    # Complete full pipeline to inspect every rendered screen
    _, _, st_det = _complete_resume(client, mock_granite_ai, synthetic_pdf_bytes, ats_score=86)
    det_ats = st_det["data"]["ats_score"]
    dash = client.get("/dashboard").get_data(as_text=True)
    _assert_no_misleading_branding(dash)
    assert "Key Strengths" in dash and "Skills to Improve" in dash and "Recommended Improvements" in dash
    assert "Start Coding Challenge" in dash

    interview = client.get("/interview").get_data(as_text=True)
    _assert_no_misleading_branding(interview)
    assert "Start Interview" in interview
    assert 'id="chat-composer"' in interview

    # Complete interview & coding
    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "Technical", "difficulty": "Easy", "question": "What is WSGI?"}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Easy", "num_questions": 1}).status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "rubric_type": "Technical",
        "dimensions": [
            {"key": "technical_correctness", "applicable": True, "rating": 3, "rationale": "Accurate WSGI role."},
            {"key": "reasoning_problem_solving", "applicable": True, "rating": 3, "rationale": "Clear reasoning."},
            {"key": "completeness_relevance", "applicable": True, "rating": 4, "rationale": "Directly answered."},
            {"key": "practical_application", "applicable": True, "rating": 3, "rationale": "Good practical tie-in."},
            {"key": "clarity_precision", "applicable": True, "rating": 3, "rationale": "Clear."},
        ],
        "strengths": ["Clear"], "weaknesses": ["Depth"],
        "improved_answer": "Add Gunicorn details.", "interview_tip": "Use examples."
    }), None)
    assert client.post("/api/interview/answer", json={"answer": "WSGI bridges Python web apps and servers."}).status_code == 200

    coding = client.get("/coding").get_data(as_text=True)
    _assert_no_misleading_branding(coding)
    assert "Submit Solution" in coding
    assert "AI-assisted static review" in coding
    assert "Your code is reviewed for logic, syntax, readability and complexity without being executed." in coding

    mock_granite_ai.return_value = (json.dumps({
        "title": "Two Sum", "difficulty": "Easy", "problem": "Find two indices.",
        "examples": ["[2,7,11,15], 9 -> [0,1]"], "constraints": ["2 <= n <= 10^4"],
        "topics": ["Array"], "expected_time": "20 mins", "hints": ["Use hash map"]
    }), None)
    assert client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Easy"}).status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 20, "logic_score": 36, "readability_score": 14,
        "complexity_score": 14, "edge_cases_score": 8,
        "syntax_feedback": "Clean.", "logic_feedback": "Optimal.",
        "readability_feedback": "Clear.", "time_complexity": "O(n)",
        "space_complexity": "O(n)", "bugs": [], "improvements": [], "explanation": "Great work."
    }), None)
    assert client.post("/api/coding/submit", json={"code": "def solve(nums, t): return [0, 1]", "language": "python"}).status_code == 200

    coding_res = client.get("/coding/result").get_data(as_text=True)
    _assert_no_misleading_branding(coding_res)
    assert "AI Static Code Review" in coding_res
    assert "Your code is reviewed for logic, syntax, readability and complexity without being executed." in coding_res
    # Empty valid lists render accurate wording (no blank bullets or dashes)
    assert "No specific issues were identified in this review." in coding_res
    assert "No specific improvements were identified in this review." in coding_res

    roadmap_ready = client.get("/roadmap").get_data(as_text=True)
    _assert_no_misleading_branding(roadmap_ready)
    assert "Creating your personalized career roadmap..." in roadmap_ready
    assert "Days 1&ndash;30" in roadmap_ready and "Foundation and Skill Development" in roadmap_ready
    assert "Days 31&ndash;60" in roadmap_ready and "Practical Projects and Applied Learning" in roadmap_ready
    assert "Days 61&ndash;90" in roadmap_ready and "Interview Preparation and Career Readiness" in roadmap_ready
    assert "Priority Skills" in roadmap_ready and "Learning Resources" in roadmap_ready

    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 87, "summary": "Strong overall readiness.",
        "priority_skills": ["Kubernetes"], "day_30_plan": ["Basics"],
        "day_60_plan": ["Projects"], "day_90_plan": ["Mock interviews"],
        "projects": ["API Service"], "certifications": [], "resources": ["Official Docs"],
        "motivation": "Keep building!"
    }), None)
    assert client.post("/api/roadmap/generate", json={}).status_code == 200

    report = client.get("/report").get_data(as_text=True)
    _assert_no_misleading_branding(report)
    assert "Candidate Evaluation Report" in report
    assert "Generated by AceInterview AI" in report
    assert "Resume Match" in report
    assert "Mock Interview" in report
    assert "Coding Assessment" in report
    assert "Assessment Coverage" in report
    assert "3/3 stages" in report
    assert "AI-Estimated Readiness" not in report
    assert f"{det_ats}%" in report and "80%" in report and "92%" in report
    expected_avg = round((det_ats + 80 + 92) / 3)
    assert f"Assessment Average: {expected_avg}%" in report
    assert "static review without being executed" in report


def test_missing_and_fallback_review_findings_never_claim_no_issues(client):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_" + "a" * 32 + ".pdf"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 80
        # Missing bugs & improvements keys -> MUST NOT say "No specific issues were identified"
        sess["last_review"] = {
            "total_score": 70,
            "logic_score": 25,
            "syntax_score": 15,
            "readability_score": 10,
            "complexity_score": 10,
            "edge_cases_score": 10,
            "syntax_feedback": "Ok",
            "logic_feedback": "Ok",
            "readability_feedback": "Ok",
            "time_complexity": "O(n)",
            "space_complexity": "O(1)",
            "explanation": "Partial review.",
            "is_fallback": False,
            "score_is_fallback": False,
        }

    # Note: merge_with_fallback_meta inserts fallback strings for missing keys,
    # and we verify "No specific issues were identified" never appears for missing/fallback.
    res_missing = client.get("/coding/result").get_data(as_text=True)
    assert "No specific issues were identified in this review." not in res_missing

    # Explicit fallback with empty list -> MUST show unavailable wording, not "No specific issues"
    with client.session_transaction() as sess:
        sess["last_review"] = {
            "total_score": 55,
            "logic_score": 20,
            "syntax_score": 10,
            "readability_score": 10,
            "complexity_score": 10,
            "edge_cases_score": 5,
            "syntax_feedback": "Ok",
            "logic_feedback": "Ok",
            "readability_feedback": "Ok",
            "time_complexity": "Unknown",
            "space_complexity": "Unknown",
            "bugs": [],
            "improvements": [],
            "explanation": "Fallback.",
            "is_fallback": True,
            "score_is_fallback": True,
        }
    res_fb = client.get("/coding/result").get_data(as_text=True)
    assert "No specific issues were identified in this review." not in res_fb
    assert "Bug findings were unavailable" in res_fb
    assert "Improvement suggestions were unavailable" in res_fb
    assert "Fallback Code Review:" in res_fb


def test_both_assessment_orders_and_interview_composer_collapse(client, mock_granite_ai, synthetic_pdf_bytes):
    # Static check: interview.js collapses chatComposer on completion
    repo_root = Path(__file__).resolve().parent.parent
    interview_js = (repo_root / "static" / "js" / "interview.js").read_text(encoding="utf-8")
    assert 'chatComposer.classList.add("d-none")' in interview_js

    # Order A: Upload -> Dashboard -> Interview -> Coding -> Roadmap -> Report
    _complete_resume(client, mock_granite_ai, synthetic_pdf_bytes, ats_score=80)
    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "HR", "difficulty": "Easy", "question": "Tell me about a challenge."}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "HR", "difficulty": "Easy", "num_questions": 1}).status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "rubric_type": "HR",
        "dimensions": [
            {"key": "relevance", "applicable": True, "rating": 3, "rationale": "Relevant."},
            {"key": "specificity_examples", "applicable": True, "rating": 3, "rationale": "Good example."},
            {"key": "ownership_actions", "applicable": True, "rating": 2, "rationale": "Limited detail on actions."},
            {"key": "outcome_reflection", "applicable": True, "rating": 3, "rationale": "Clear outcome."},
            {"key": "communication_clarity", "applicable": True, "rating": 3, "rationale": "Clear."},
        ],
        "strengths": ["S"], "weaknesses": ["W"],
        "improved_answer": "I", "interview_tip": "T"
    }), None)
    assert client.post("/api/interview/answer", json={"answer": "Handled an outage calmly with rollback."}).status_code == 200
    # Phase 9C-B2: /roadmap stays viewable showing honest unassessed Coding state
    assert "Unassessed" in client.get("/roadmap", follow_redirects=False).get_data(as_text=True)

    mock_granite_ai.return_value = (json.dumps({
        "title": "Valid Anagram", "difficulty": "Easy", "problem": "Check anagram.",
        "examples": ["s='anagram', t='nagaram' -> true"], "constraints": ["O(n)"],
        "topics": ["String"], "expected_time": "20 mins", "hints": ["Count chars"]
    }), None)
    assert client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Easy"}).status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 16, "logic_score": 32, "readability_score": 12,
        "complexity_score": 12, "edge_cases_score": 8,
        "syntax_feedback": "Ok", "logic_feedback": "Ok", "readability_feedback": "Ok",
        "time_complexity": "O(n)", "space_complexity": "O(1)",
        "bugs": [], "improvements": [], "explanation": "Ok"
    }), None)
    assert client.post("/api/coding/submit", json={"code": "def f(a, b): return sorted(a) == sorted(b)", "language": "python"}).status_code == 200
    assert client.get("/roadmap").status_code == 200
    # Phase 9C-B2: /report renders partial report without fake readiness prior to roadmap
    assert 'id="partial-report-notice"' in client.get("/report", follow_redirects=False).get_data(as_text=True)

    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 79, "summary": "Good",
        "priority_skills": ["Testing"], "day_30_plan": ["A"],
        "day_60_plan": ["B"], "day_90_plan": ["C"],
        "projects": ["P"], "certifications": [], "resources": [], "motivation": "Go"
    }), None)
    assert client.post("/api/roadmap/generate", json={}).status_code == 200
    assert client.get("/report").status_code == 200

    # Order B (fresh replacement resume): Upload -> Dashboard -> Coding -> Interview -> Roadmap -> Report
    _, _, st_b = _complete_resume(client, mock_granite_ai, synthetic_pdf_bytes, ats_score=75)
    det_ats_b = st_b["data"]["ats_score"]
    assert client.get("/coding").status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "title": "Two Sum", "difficulty": "Easy", "problem": "Find indices.",
        "examples": ["[2,7], 9 -> [0,1]"], "constraints": ["O(n)"],
        "topics": ["Array"], "expected_time": "20 mins", "hints": ["Hash map"]
    }), None)
    assert client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Easy"}).status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 18, "logic_score": 34, "readability_score": 13,
        "complexity_score": 13, "edge_cases_score": 8,
        "syntax_feedback": "Ok", "logic_feedback": "Ok", "readability_feedback": "Ok",
        "time_complexity": "O(n)", "space_complexity": "O(n)",
        "bugs": [], "improvements": [], "explanation": "Ok"
    }), None)
    assert client.post("/api/coding/submit", json={"code": "def f(a, t): return [0, 1]", "language": "python"}).status_code == 200
    # Phase 9C-B2: /roadmap stays viewable showing honest unassessed Interview state
    assert "Unassessed" in client.get("/roadmap", follow_redirects=False).get_data(as_text=True)

    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "Technical", "difficulty": "Easy", "question": "What is REST?"}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Easy", "num_questions": 1}).status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "rubric_type": "Technical",
        "dimensions": [
            {"key": "technical_correctness", "applicable": True, "rating": 3, "rationale": "Accurate."},
            {"key": "reasoning_problem_solving", "applicable": True, "rating": 4, "rationale": "Strong."},
            {"key": "completeness_relevance", "applicable": True, "rating": 4, "rationale": "Complete."},
            {"key": "practical_application", "applicable": True, "rating": 4, "rationale": "Practical."},
            {"key": "clarity_precision", "applicable": True, "rating": 4, "rationale": "Clear."},
        ],
        "strengths": ["Clear"], "weaknesses": ["Minor"],
        "improved_answer": "Mention caching.", "interview_tip": "Be concise."
    }), None)
    assert client.post("/api/interview/answer", json={"answer": "REST is stateless resource oriented HTTP."}).status_code == 200
    assert client.get("/roadmap").status_code == 200
    # Phase 9C-B2: /report renders partial report without fake readiness prior to roadmap
    assert 'id="partial-report-notice"' in client.get("/report", follow_redirects=False).get_data(as_text=True)

    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 84, "summary": "Solid",
        "priority_skills": ["Docker"], "day_30_plan": ["A"],
        "day_60_plan": ["B"], "day_90_plan": ["C"],
        "projects": ["P"], "certifications": [], "resources": [], "motivation": "Go"
    }), None)
    assert client.post("/api/roadmap/generate", json={}).status_code == 200
    rep_b = client.get("/report")
    assert rep_b.status_code == 200
    expected_avg_b = round((det_ats_b + 86 + 90) / 3)
    assert f"Assessment Average: {expected_avg_b}%" in rep_b.get_data(as_text=True)
