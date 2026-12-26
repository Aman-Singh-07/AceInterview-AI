import io
import json
import time
from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_FALLBACK,
    STATUS_IN_PROGRESS,
    get_workflow_state,
)


def _upload_pdf(client, pdf_bytes, name="candidate.pdf", role="Backend Developer"):
    res = client.post(
        "/api/upload",
        data={"role": role, "resume": (io.BytesIO(pdf_bytes), name)},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    return res.get_json()["filename"]


def _sample_profile():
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


def _complete_resume_via_job(client, mock_granite_ai, pdf_bytes, ats_score=82, role="Backend Developer", quality_override=None):
    if quality_override == "fallback":
        mock_granite_ai.return_value = ("unparseable output", None)
    elif quality_override == "partial_missing_score":
        mock_granite_ai.return_value = (json.dumps({
            "candidate_summary": "Partial dev without structured profile",
            "interview_score": 70,
            "technical_skills": ["Python"],
            "missing_skills": ["Docker"],
            "strengths": ["APIs"],
            "improvements": ["Testing"],
            "recommended_topics": ["CI/CD"],
            "suggestions": ["Add tests"],
        }), None)
    elif quality_override == "error":
        mock_granite_ai.return_value = (None, "IBM Watsonx temporarily unavailable.")
    else:
        mock_granite_ai.return_value = (json.dumps({
            "candidate_summary": "Strong backend engineer",
            "ats_score": ats_score,  # Ignored by Phase 3C deterministic scoring engine
            "interview_score": 76,
            "technical_skills": ["Python", "Flask"],
            "missing_skills": ["Docker"],
            "strengths": ["APIs"],
            "improvements": ["Containers"],
            "recommended_topics": ["System Design"],
            "suggestions": ["Practice DSA"],
            "profile": _sample_profile(),
        }), None)

    filename = _upload_pdf(client, pdf_bytes, role=role)
    start_res = client.post("/api/dashboard/start", json={"filename": filename, "role": role})
    assert start_res.status_code == 200
    job_id = start_res.get_json()["job_id"]

    status_data = None
    for _ in range(40):
        poll = client.get(f"/api/dashboard/status/{job_id}")
        assert poll.status_code == 200
        status_data = poll.get_json()
        if status_data.get("status") in ("completed", "failed"):
            break
        time.sleep(0.05)
    assert status_data is not None
    return filename, job_id, status_data


def _complete_interview(client, mock_granite_ai, score=8.0):
    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain HTTP?"}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 1}).status_code == 200

    _ratings_by_score = {
        0: (0, 0, 0, 0, 0),
        7.0: (3, 3, 2, 3, 3),
        8.0: (3, 3, 4, 3, 3),
        9.0: (3, 4, 4, 4, 4),
    }
    r_vals = _ratings_by_score.get(score, (3, 3, 3, 3, 3))
    mock_granite_ai.return_value = (json.dumps({
        "rubric_type": "Technical",
        "dimensions": [
            {"key": "technical_correctness", "applicable": True, "rating": r_vals[0], "rationale": "Checked correctness."},
            {"key": "reasoning_problem_solving", "applicable": True, "rating": r_vals[1], "rationale": "Checked reasoning."},
            {"key": "completeness_relevance", "applicable": True, "rating": r_vals[2], "rationale": "Checked completeness."},
            {"key": "practical_application", "applicable": True, "rating": r_vals[3], "rationale": "Checked practical use."},
            {"key": "clarity_precision", "applicable": True, "rating": r_vals[4], "rationale": "Checked clarity."},
        ],
        "strengths": ["Clear"],
        "weaknesses": ["Depth"],
        "improved_answer": "Mention statelessness and methods.",
        "interview_tip": "Use concrete examples.",
    }), None)
    res = client.post("/api/interview/answer", json={"answer": "HTTP is a stateless request-response protocol.", "question_index": 0})
    assert res.status_code == 200
    return res.get_json()


def _complete_coding(client, mock_granite_ai, total_per_axis=(30, 16, 12, 12, 8)):
    mock_granite_ai.return_value = (json.dumps({
        "title": "Two Sum",
        "difficulty": "Easy",
        "problem": "Find two indices summing to target.",
        "examples": ["Input: [2,7,11,15], target=9 -> [0,1]"],
        "constraints": ["2 <= n <= 10^4"],
        "topics": ["Hash Map"],
        "expected_time": "20 mins",
        "hints": ["Use a dict."],
    }), None)
    assert client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Easy"}).status_code == 200

    logic, syntax, read, comp, edge = total_per_axis
    mock_granite_ai.return_value = (json.dumps({
        "logic_score": logic,
        "syntax_score": syntax,
        "readability_score": read,
        "complexity_score": comp,
        "edge_cases_score": edge,
        "logic_feedback": "Ok",
        "syntax_feedback": "Ok",
        "readability_feedback": "Ok",
        "time_complexity": "O(n)",
        "space_complexity": "O(n)",
        "bugs": [],
        "improvements": [],
        "explanation": "Good.",
    }), None)
    res = client.post("/api/coding/submit", json={"code": "def solve(a, t): return [0, 1]", "language": "python"})
    assert res.status_code == 200
    return res.get_json()


def _complete_roadmap(client, mock_granite_ai, readiness=80):
    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": readiness,
        "summary": "Solid progression.",
        "priority_skills": ["Docker"],
        "day_30_plan": ["Review fundamentals"],
        "day_60_plan": ["Build API project"],
        "day_90_plan": ["Run mock loops"],
        "projects": ["Task API"],
        "certifications": [],
        "resources": ["Docs"],
        "motivation": "Keep pushing!",
    }), None)
    res = client.post("/api/roadmap/generate", json={})
    assert res.status_code == 200
    return res.get_json()


def test_state1_fresh_session_locks_all_pages_and_apis_without_ai_calls(client, mock_granite_ai):
    # Landing and Upload are accessible; Upload navbar locks all 5 downstream stages
    assert client.get("/").status_code == 200
    upload_html = client.get("/upload").get_data(as_text=True)
    assert upload_html.count('aria-disabled="true"') == 5
    for locked_href in ('href="/dashboard"', 'href="/interview"', 'href="/coding"', 'href="/roadmap"', 'href="/report"'):
        assert locked_href not in upload_html

    # Direct page visits redirect to /upload with explanatory flash message
    for path in ("/dashboard", "/interview", "/coding", "/coding/result", "/roadmap", "/report"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 302, f"Expected 302 for {path}, got {r.status_code}"
        assert "/upload" in r.headers.get("Location", "")

    followed = client.get("/report", follow_redirects=True)
    assert followed.status_code == 200
    assert "Upload and analyze your resume" in followed.get_data(as_text=True)

    # Direct API calls return structured 403 and NEVER call AI
    api_calls = [
        ("/api/interview/start", {"type": "Technical", "difficulty": "Easy", "num_questions": 1}),
        ("/api/interview/answer", {"answer": "spoof"}),
        ("/api/coding/generate", {"role": "SWE", "difficulty": "Easy"}),
        ("/api/coding/submit", {"code": "print(1)", "language": "python"}),
        ("/api/roadmap/generate", {}),
        ("/api/roadmap/chat", {"message": "help"}),
    ]
    for endpoint, payload in api_calls:
        res = client.post(endpoint, json=payload)
        assert res.status_code == 403, f"Expected 403 for {endpoint}, got {res.status_code}"
        data = res.get_json()
        assert data["status"] == "error"
        assert data["code"] == "prerequisite_required"
        assert data["redirect"] == "/upload"

    # Spoofed completion flags/scores in request JSON are ignored
    spoof = client.post("/api/roadmap/generate", json={
        "resume_status": "completed",
        "ats_score": 100,
        "interview_status": "completed",
        "interview_score": 100,
        "coding_status": "completed",
        "coding_score": 100,
        "report_unlocked": True,
    })
    assert spoof.status_code == 403
    mock_granite_ai.assert_not_called()


def test_state2_uploaded_pending_failed_and_fallback_keep_downstream_locked(app, client, mock_granite_ai, synthetic_pdf_bytes):
    # Pending (uploaded, analysis not completed yet)
    _upload_pdf(client, synthetic_pdf_bytes)
    with client.session_transaction() as sess:
        assert sess["resume_status"] == STATUS_IN_PROGRESS

    for path in ("/interview", "/coding", "/roadmap", "/report"):
        res = client.get(path, follow_redirects=False)
        assert res.status_code == 302
        assert "/dashboard" in res.headers.get("Location", "")

    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Easy", "num_questions": 1}).status_code == 403
    assert client.post("/api/coding/generate", json={"role": "SWE", "difficulty": "Easy"}).status_code == 403
    mock_granite_ai.assert_not_called()

    # Failed analysis -> State 2 stays locked
    _, _, fail_st = _complete_resume_via_job(client, mock_granite_ai, synthetic_pdf_bytes, quality_override="error")
    assert fail_st["status"] == "failed"
    assert client.get("/interview", follow_redirects=False).status_code == 302
    assert client.get("/coding", follow_redirects=False).status_code == 302

    # Full fallback resume -> State 2 stays locked & dashboard hides assessment CTAs
    fn, _, fb_st = _complete_resume_via_job(client, mock_granite_ai, synthetic_pdf_bytes, quality_override="fallback")
    assert fb_st["is_fallback"] is True
    dash_html = client.get("/dashboard").get_data(as_text=True)
    assert "Re-upload Resume to Unlock Assessments" in dash_html
    assert 'href="/interview"' not in dash_html
    assert 'href="/coding"' not in dash_html
    assert client.post("/api/interview/start", json={"type": "HR", "difficulty": "Easy", "num_questions": 1}).status_code == 403

    # Partial resume missing ats_score -> score_is_fallback stays State 2 locked
    fn_p, _, _ = _complete_resume_via_job(client, mock_granite_ai, synthetic_pdf_bytes, quality_override="partial_missing_score")
    with client.session_transaction() as sess:
        assert sess["resume_status"] == STATUS_FALLBACK
        assert sess["ats_score"] is None
    assert client.get("/interview", follow_redirects=False).status_code == 302
    assert client.get("/coding", follow_redirects=False).status_code == 302
    dash_p = client.get("/dashboard").get_data(as_text=True)
    assert 'href="/interview"' not in dash_p


def test_interview_first_full_six_state_progression(app, client, mock_granite_ai, synthetic_pdf_bytes):
    # State 3: Resume completed -> Interview & Coding unlocked; Roadmap & Report locked
    _complete_resume_via_job(client, mock_granite_ai, synthetic_pdf_bytes, ats_score=82)
    assert client.get("/interview").status_code == 200
    assert client.get("/coding").status_code == 200
    assert client.get("/roadmap", follow_redirects=False).status_code == 302
    assert client.get("/report", follow_redirects=False).status_code == 302
    assert client.post("/api/roadmap/generate", json={}).status_code == 403

    # State 4a: Interview completed first -> Coding encouraged; Roadmap & Report still locked
    int_res = _complete_interview(client, mock_granite_ai, score=8.0)
    assert int_res["workflow"]["coding_completed"] is False
    assert int_res["workflow"]["roadmap_unlocked"] is False
    assert int_res["workflow"]["report_unlocked"] is False

    rm_lock = client.get("/roadmap", follow_redirects=False)
    assert rm_lock.status_code == 302
    assert "/coding" in rm_lock.headers.get("Location", "")
    assert client.post("/api/roadmap/chat", json={"message": "hi"}).status_code == 403

    # State 5: Coding completed -> Roadmap unlocked; Report still locked until roadmap succeeds
    _complete_coding(client, mock_granite_ai)
    coding_res_html = client.get("/coding/result").get_data(as_text=True)
    assert "Generate Personalized Roadmap" in coding_res_html
    assert 'href="/report"' not in coding_res_html
    assert client.get("/roadmap").status_code == 200
    rep_lock = client.get("/report", follow_redirects=False)
    assert rep_lock.status_code == 302
    assert "/roadmap" in rep_lock.headers.get("Location", "")

    # Roadmap failure keeps Report locked; retry succeeds -> State 6 unlocks Report
    mock_granite_ai.return_value = (None, "Temporary timeout")
    assert client.post("/api/roadmap/generate", json={}).status_code == 503
    assert client.get("/report", follow_redirects=False).status_code == 302

    rm_ok = _complete_roadmap(client, mock_granite_ai, readiness=81)
    assert rm_ok["report_unlocked"] is True
    assert client.get("/report").status_code == 200

    # Ordinary refresh on /roadmap hits cache (no duplicate AI call)
    calls_before = mock_granite_ai.call_count
    cached = client.post("/api/roadmap/generate", json={})
    assert cached.status_code == 200
    assert cached.get_json()["cached"] is True
    assert cached.get_json()["report_unlocked"] is True
    assert mock_granite_ai.call_count == calls_before


def test_coding_first_workflow_progression(client, mock_granite_ai, synthetic_pdf_bytes):
    _complete_resume_via_job(client, mock_granite_ai, synthetic_pdf_bytes, ats_score=79)

    # State 4b: Coding completed BEFORE Interview
    _complete_coding(client, mock_granite_ai)
    coding_res_html = client.get("/coding/result").get_data(as_text=True)
    assert "Complete Mock Interview" in coding_res_html
    assert 'href="/roadmap"' not in coding_res_html
    assert 'href="/report"' not in coding_res_html

    rm_lock = client.get("/roadmap", follow_redirects=False)
    assert rm_lock.status_code == 302
    assert "/interview" in rm_lock.headers.get("Location", "")

    # Completing Interview now unlocks Roadmap directly
    int_res = _complete_interview(client, mock_granite_ai, score=7.0)
    assert int_res["workflow"]["coding_completed"] is True
    assert int_res["workflow"]["roadmap_unlocked"] is True
    assert int_res["workflow"]["report_unlocked"] is False

    assert client.get("/roadmap").status_code == 200
    assert client.get("/report", follow_redirects=False).status_code == 302

    # Generate roadmap -> Report unlocked
    rm_ok = _complete_roadmap(client, mock_granite_ai, readiness=76)
    assert rm_ok["report_unlocked"] is True
    assert client.get("/report").status_code == 200


def test_genuine_zero_scores_count_as_completed_while_unscored_fallback_does_not(client, mock_granite_ai, synthetic_pdf_bytes):
    # Genuine 0 across all 4 stages unlocks full State 6
    _upload_pdf(client, synthetic_pdf_bytes, role="Backend Developer")
    with client.session_transaction() as sess:
        sess["resume_status"] = STATUS_COMPLETED
        sess["assessment_status"] = "completed"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = 0
        sess["analyzed_filename"] = sess["uploaded_filename"]
        sess["analyzed_role"] = "Backend Developer"
    assert client.get("/interview").status_code == 200
    assert client.get("/coding").status_code == 200

    _complete_interview(client, mock_granite_ai, score=0)
    _complete_coding(client, mock_granite_ai, total_per_axis=(0, 0, 0, 0, 0))
    assert client.get("/roadmap").status_code == 200

    rm_zero = _complete_roadmap(client, mock_granite_ai, readiness=0)
    assert rm_zero["report_unlocked"] is True
    rep = client.get("/report")
    assert rep.status_code == 200
    assert rep.get_data(as_text=True).count('<div class="score-value">0%</div>') == 4

    # Fallback roadmap result must re-lock Report
    with client.session_transaction() as sess:
        sess["roadmap_stale"] = True
    mock_granite_ai.return_value = ("not json", None)
    rm_fb = client.post("/api/roadmap/generate", json={})
    assert rm_fb.status_code == 200
    assert rm_fb.get_json()["is_fallback"] is True
    assert rm_fb.get_json()["report_unlocked"] is False
    assert client.get("/report", follow_redirects=False).status_code == 302

    # Unscored fallback coding retake re-locks Roadmap & Report
    mock_granite_ai.return_value = (json.dumps({
        "title": "Retake Check", "difficulty": "Easy", "problem": "Return 42.",
        "examples": ["-> 42"], "constraints": ["O(1)"], "topics": ["Basics"],
        "expected_time": "15 mins", "hints": ["Constant return"],
    }), None)
    assert client.post("/api/coding/generate", json={"role": "Backend Developer", "difficulty": "Easy"}).status_code == 200
    mock_granite_ai.return_value = ("not json", None)
    client.post("/api/coding/submit", json={"code": "def f(): return 42", "language": "python"})
    with client.session_transaction() as sess:
        assert sess["coding_status"] == STATUS_FALLBACK
    assert client.get("/roadmap", follow_redirects=False).status_code == 302


def test_assessment_restart_resume_replacement_and_invalid_replacement(client, mock_granite_ai, synthetic_pdf_bytes):
    # Reach State 6
    _complete_resume_via_job(client, mock_granite_ai, synthetic_pdf_bytes, ats_score=85)
    _complete_interview(client, mock_granite_ai, score=8.0)
    _complete_coding(client, mock_granite_ai)
    _complete_roadmap(client, mock_granite_ai, readiness=82)
    assert client.get("/report").status_code == 200

    # Invalid replacement upload preserves State 6 completely
    bad_up = client.post(
        "/api/upload",
        data={"role": "Data Scientist", "resume": (io.BytesIO(b"corrupt"), "bad.txt")},
        content_type="multipart/form-data",
    )
    assert bad_up.status_code == 400
    assert client.get("/report").status_code == 200

    # Restarting Interview invalidates Roadmap & re-locks both Roadmap and Report
    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "HR", "difficulty": "Easy", "question": "Why this role?"}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "HR", "difficulty": "Easy", "num_questions": 1}).status_code == 200
    assert client.get("/roadmap", follow_redirects=False).status_code == 302
    assert client.get("/report", follow_redirects=False).status_code == 302

    # Valid replacement resume resets everything back to State 2
    import re
    new_fn = _upload_pdf(client, synthetic_pdf_bytes, name="v2.pdf", role="Cloud Engineer")
    assert re.fullmatch(r"resume_[0-9a-f]{32}\.pdf", new_fn)
    assert "v2" not in new_fn
    with client.session_transaction() as sess:
        assert sess.get("resume_status") == STATUS_IN_PROGRESS
        assert sess.get("ats_score") is None
        assert sess.get("interview_score") is None
        assert sess.get("coding_score") is None
        assert sess.get("overall_readiness") is None
    assert client.get("/interview", follow_redirects=False).status_code == 302
    assert client.get("/coding", follow_redirects=False).status_code == 302
    assert client.get("/roadmap", follow_redirects=False).status_code == 302
    assert client.get("/report", follow_redirects=False).status_code == 302


def test_session_expiration_isolation_and_stale_job_protection(app, client, mock_granite_ai, synthetic_pdf_bytes):
    # Client A reaches State 6; Client B remains completely isolated in State 1
    _complete_resume_via_job(client, mock_granite_ai, synthetic_pdf_bytes, ats_score=88)
    _complete_interview(client, mock_granite_ai, score=9.0)
    _complete_coding(client, mock_granite_ai)
    _complete_roadmap(client, mock_granite_ai, readiness=89)

    client_b = app.test_client()
    assert client_b.get("/dashboard", follow_redirects=False).status_code == 302
    assert client_b.get("/interview", follow_redirects=False).status_code == 302
    assert client_b.get("/report", follow_redirects=False).status_code == 302
    assert client.get("/report").status_code == 200

    # Stale job with mismatched role is rejected and cannot overwrite session
    with client.session_transaction() as sess:
        old_token = sess.get("job_owner_token")
        old_fn = sess.get("uploaded_filename")
        sess["active_job_role"] = "Backend Developer"
    from utils.job_manager import JobManager
    with app.app_context():
        mismatch_job = JobManager.create_job(filename=old_fn, role="Different Role", owner_token=old_token)
        JobManager.update_job(mismatch_job, "failed", error="Should not clobber")
    with client.session_transaction() as sess:
        sess["active_job_id"] = mismatch_job
    mismatch_res = client.get(f"/api/dashboard/status/{mismatch_job}")
    assert mismatch_res.status_code == 403
    with client.session_transaction() as sess:
        assert sess.get("resume_status") == STATUS_COMPLETED

    # Expired session (>24h) resets cleanly to State 1 across routes via before_request
    with client.session_transaction() as sess:
        sess["pipeline_start_time"] = time.time() - (25 * 3600)
    expired_rep = client.get("/report", follow_redirects=False)
    assert expired_rep.status_code == 302
    assert "/upload" in expired_rep.headers.get("Location", "")
    with client.session_transaction() as sess:
        assert sess.get("ats_score") is None
        assert sess.get("coding_score") is None
        assert sess.get("overall_readiness") is None


def test_refresh_and_back_navigation_preserve_completed_state(client, mock_granite_ai, synthetic_pdf_bytes):
    fn, _, _ = _complete_resume_via_job(client, mock_granite_ai, synthetic_pdf_bytes, ats_score=84)
    _complete_interview(client, mock_granite_ai, score=8.0)
    _complete_coding(client, mock_granite_ai)
    _complete_roadmap(client, mock_granite_ai, readiness=80)

    calls_before = mock_granite_ai.call_count
    # Legacy owned query URL safely redirects to clean /dashboard
    legacy = client.get(f"/dashboard?filename={fn}&role=Backend+Developer", follow_redirects=False)
    assert legacy.status_code == 302
    assert legacy.headers.get("Location", "").endswith("/dashboard")

    # Visiting/refreshing Dashboard, Interview, Coding Result, Roadmap, and Report keeps State 6 with zero extra AI calls
    for url in ("/dashboard", "/interview", "/coding/result", "/roadmap", "/report"):
        res = client.get(url)
        assert res.status_code == 200, f"Unexpected status on {url}: {res.status_code}"
    assert mock_granite_ai.call_count == calls_before
