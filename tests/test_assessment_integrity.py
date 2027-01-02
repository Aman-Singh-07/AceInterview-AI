import io
import json
import time

from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_FALLBACK,
    STATUS_IN_PROGRESS,
    STATUS_NOT_ATTEMPTED,
    get_assessment_summary,
)


def test_empty_and_partial_assessment_report_states(app, client):
    # Phase 9C-B2: /report is accessible on empty/partial sessions with honest
    # unassessed states and zero fabricated scores or readiness percentages.
    rep = client.get("/report", follow_redirects=False)
    assert rep.status_code == 200
    empty_html = rep.get_data(as_text=True)
    assert "Skipped / Unassessed" in empty_html
    assert "Assessment Average: Unassessed" in empty_html
    with client.session_transaction():
        pass
    with app.test_request_context():
        summary = get_assessment_summary()
        assert summary["resume_status"] == STATUS_NOT_ATTEMPTED
        assert summary["ats_score"] is None
        assert summary["interview_score"] is None
        assert summary["coding_score"] is None
        assert summary["overall_readiness"] is None

    # Partial session with resume baseline only renders honest partial report (no fake scores)
    with client.session_transaction() as sess:
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 72
        sess["resume_predicted_interview_score"] = 64

    rep2 = client.get("/report", follow_redirects=False)
    assert rep2.status_code == 200
    html2 = rep2.get_data(as_text=True)
    assert "72%" in html2
    assert "Partial Assessment Average (1 of 3): 72%" in html2
    assert "Skipped / Unassessed" in html2
    assert "75%" not in html2
    assert "80%" not in html2
    assert "85%" not in html2

    # Full State 6 session renders report cleanly with exact scores
    with client.session_transaction() as sess:
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 70
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 81
        sess["roadmap_status"] = STATUS_COMPLETED
        sess["overall_readiness"] = 74
    rep3 = client.get("/report")
    assert rep3.status_code == 200
    html3 = rep3.get_data(as_text=True)
    assert "72%" in html3
    assert "70%" in html3
    assert "81%" in html3
    assert "74%" in html3


def test_zero_and_boundary_scores_preserved_across_pipeline(client, mock_granite_ai, synthetic_pdf_bytes):
    # 1. Phase 3C: LLM-emitted ats_score=0 without structured profile is withheld (never blindly copied)
    mock_granite_ai.return_value = (json.dumps({
        "candidate_summary": "Entry candidate",
        "ats_score": 0,
        "interview_score": 100,
        "technical_skills": ["Python"],
        "missing_skills": ["Everything else"],
        "strengths": ["Eagerness"],
        "improvements": ["Core stack"],
        "recommended_topics": ["Algorithms"],
        "suggestions": ["Start fundamentals"],
    }), None)

    up = client.post(
        "/api/upload",
        data={"role": "SWE", "resume": (io.BytesIO(synthetic_pdf_bytes), "zero.pdf")},
        content_type="multipart/form-data",
    )
    fn = up.get_json()["filename"]
    jid = client.post("/api/dashboard/start", json={"filename": fn, "role": "SWE"}).get_json()["job_id"]
    for _ in range(30):
        st = client.get(f"/api/dashboard/status/{jid}").get_json()
        if st.get("status") == "completed":
            break
        time.sleep(0.05)
    assert st["data"]["ats_score"] is None
    assert st["score_is_fallback"] is True

    # Seed genuine completed 0% resume score to verify pipeline/UI zero preservation
    with client.session_transaction() as sess:
        sess["resume_status"] = STATUS_COMPLETED
        sess["assessment_status"] = "completed"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = 0
        sess["resume_predicted_interview_score"] = None

    dash = client.get("/dashboard")
    assert dash.status_code == 200
    assert b"0%" in dash.data
    # Decision 1.B: LLM-predicted interview_score baseline (100) is retired until mock interview completes.
    assert b"Pending" in dash.data
    assert b"100%" not in dash.data

    # 2. Interview with legitimate 0 score (short answer evaluated through rubric)
    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "Technical", "difficulty": "Easy", "question": "What is HTTP?"}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Easy", "num_questions": 1}).status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "rubric_type": "Technical",
        "dimensions": [
            {"key": "technical_correctness", "applicable": True, "rating": 0, "rationale": "Does not answer the question."},
            {"key": "reasoning_problem_solving", "applicable": True, "rating": 0, "rationale": "No reasoning provided."},
            {"key": "completeness_relevance", "applicable": True, "rating": 0, "rationale": "Not relevant."},
            {"key": "practical_application", "applicable": True, "rating": 0, "rationale": "None."},
            {"key": "clarity_precision", "applicable": True, "rating": 0, "rationale": "Does not address HTTP."},
        ],
        "strengths": ["Responded promptly."],
        "weaknesses": ["Did not explain what HTTP is."],
        "improved_answer": "Explain that HTTP is a stateless application-layer protocol.",
        "interview_tip": "Briefly define the protocol and give one example.",
    }), None)
    ans = client.post("/api/interview/answer", json={"answer": "no"})
    assert ans.status_code == 200
    assert ans.get_json()["feedback"]["score"] == 0

    # 3. Coding with legitimate 0 score across all 5 axes
    mock_granite_ai.return_value = (json.dumps({
        "title": "Zero Test", "difficulty": "Easy", "problem": "Solve",
        "examples": [], "constraints": [], "topics": [], "expected_time": "10 mins", "hints": []
    }), None)
    assert client.post("/api/coding/generate", json={"role": "SWE", "difficulty": "Easy"}).status_code == 200

    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 0, "logic_score": 0, "readability_score": 0,
        "complexity_score": 0, "edge_cases_score": 0,
        "syntax_feedback": "Invalid", "logic_feedback": "Empty",
        "readability_feedback": "None", "time_complexity": "N/A",
        "space_complexity": "N/A", "bugs": ["Syntax error"],
        "improvements": ["Implement solution"], "explanation": "No valid logic."
    }), None)
    assert client.post("/api/coding/submit", json={"code": "pass"}).status_code == 200

    # 4. Roadmap with 0 readiness
    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 0, "summary": "Start from scratch",
        "priority_skills": ["Python"], "day_30_plan": ["Basics"],
        "day_60_plan": ["DSA"], "day_90_plan": ["Projects"],
        "projects": ["CLI"], "certifications": [], "resources": [], "motivation": "Begin!"
    }), None)
    rm = client.post("/api/roadmap/generate", json={})
    assert rm.status_code == 200
    assert rm.get_json()["data"]["overall_readiness"] == 0

    rep = client.get("/report").get_data(as_text=True)
    # Phase 1 replaced the 4th AI-Estimated Readiness card with Assessment Coverage (X/3 stages).
    assert rep.count('<div class="pr-metric-val">0%</div>') == 3
    assert "Assessment Coverage" in rep
    assert '<div class="pr-metric-val">3/3 stages</div>' in rep
    assert "AI-Estimated Readiness" not in rep
    assert "Assessment Average: 0%" in rep


def test_coding_score_sync_and_roadmap_invalidation(app, client, mock_granite_ai):
    # Seed completed Resume, Interview, and initial Coding (State 5)
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_sync.pdf"
        sess["uploaded_filename"] = "resume_sync.pdf"
        sess["target_role"] = "SWE"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 80
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 75
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 60

    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 70, "summary": "Initial",
        "priority_skills": ["DSA"], "day_30_plan": ["A"],
        "day_60_plan": ["B"], "day_90_plan": ["C"],
        "projects": ["P"], "certifications": [], "resources": [], "motivation": "Go"
    }), None)
    rm1 = client.post("/api/roadmap/generate", json={})
    assert rm1.status_code == 200
    assert rm1.get_json()["report_unlocked"] is True

    # Starting a new coding challenge clears coding score, invalidates roadmap, and re-locks /report
    mock_granite_ai.return_value = (json.dumps({
        "title": "Two Sum", "difficulty": "Medium", "problem": "Find pair",
        "examples": [], "constraints": [], "topics": [], "expected_time": "20 mins", "hints": []
    }), None)
    assert client.post("/api/coding/generate", json={"role": "SWE", "difficulty": "Medium"}).status_code == 200
    with client.session_transaction() as sess:
        assert sess.get("coding_status") == STATUS_IN_PROGRESS
        assert sess.get("coding_score") is None
        assert sess.get("roadmap_stale") is True
        assert sess.get("overall_readiness") is None
    # Phase 9C-B2: /report stays viewable showing Outdated readiness when roadmap is invalidated
    stale_rep = client.get("/report", follow_redirects=False)
    assert stale_rep.status_code == 200
    assert "Outdated (Re-generate Roadmap)" in stale_rep.get_data(as_text=True)

    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 10, "logic_score": 10, "readability_score": 10,
        "complexity_score": 5, "edge_cases_score": 5,
        "syntax_feedback": "ok", "logic_feedback": "ok", "readability_feedback": "ok",
        "time_complexity": "O(n^2)", "space_complexity": "O(1)",
        "bugs": [], "improvements": ["Hash map"], "explanation": "Brute force"
    }), None)
    assert client.post("/api/coding/submit", json={"code": "def solve(): return []"}).status_code == 200

    # Phase 9C-B2: /report stays accessible after coding retake, but hides stale readiness
    partial_rep = client.get("/report", follow_redirects=False)
    assert partial_rep.status_code == 200
    partial_html = partial_rep.get_data(as_text=True)
    assert "Outdated (Re-generate Roadmap)" in partial_html
    assert "40%" in partial_html

    # Regenerating roadmap recalculates with updated coding score (40%) and unlocks report
    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 52, "summary": "Updated with coding",
        "priority_skills": ["Algorithms"], "day_30_plan": ["A"],
        "day_60_plan": ["B"], "day_90_plan": ["C"],
        "projects": ["P"], "certifications": [], "resources": [], "motivation": "Keep going"
    }), None)
    rm2 = client.post("/api/roadmap/generate", json={})
    assert rm2.status_code == 200
    assert rm2.get_json()["data"]["overall_readiness"] == 52
    assert rm2.get_json()["report_unlocked"] is True

    rep = client.get("/report").get_data(as_text=True)
    assert "40%" in rep
    assert "85%" not in rep
    # Deterministic Assessment Average for (80, 75, 40) is round(195 / 3) = 65%.
    assert "Assessment Coverage" in rep
    assert '<div class="pr-metric-val">3/3 stages</div>' in rep
    assert "Assessment Average: 65%" in rep
    assert "52%" not in rep
    assert "AI-Estimated Readiness" not in rep

    # Second call with unchanged upstream scores hits cache without calling AI again
    call_count_before = mock_granite_ai.call_count
    rm3 = client.post("/api/roadmap/generate", json={})
    assert rm3.status_code == 200
    assert rm3.get_json().get("cached") is True
    assert mock_granite_ai.call_count == call_count_before


def test_interview_retake_clears_old_score_and_invalidates_roadmap(client, mock_granite_ai):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_retake.pdf"
        sess["uploaded_filename"] = "resume_retake.pdf"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 80
        sess["interview_score"] = 90
        sess["interview_status"] = STATUS_COMPLETED
        sess["coding_score"] = 85
        sess["coding_status"] = STATUS_COMPLETED
        sess["overall_readiness"] = 85
        sess["roadmap_status"] = STATUS_COMPLETED

    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "HR", "difficulty": "Easy", "question": "Tell me about yourself."}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "HR", "difficulty": "Easy", "num_questions": 1}).status_code == 200

    with client.session_transaction() as sess:
        assert sess.get("interview_status") == STATUS_IN_PROGRESS
        assert sess.get("interview_score") is None
        assert sess.get("overall_readiness") is None
        assert sess.get("roadmap_stale") is True


def test_fallback_partial_and_failed_ai_responses_handled_explicitly(client, mock_granite_ai, synthetic_pdf_bytes):
    # 1. Resume unparseable JSON -> marked fallback, ats_score not recorded
    mock_granite_ai.return_value = ("Sorry, I cannot output JSON right now.", None)
    up = client.post(
        "/api/upload",
        data={"role": "SWE", "resume": (io.BytesIO(synthetic_pdf_bytes), "fb.pdf")},
        content_type="multipart/form-data",
    )
    fn = up.get_json()["filename"]
    jid = client.post("/api/dashboard/start", json={"filename": fn, "role": "SWE"}).get_json()["job_id"]
    for _ in range(30):
        st = client.get(f"/api/dashboard/status/{jid}").get_json()
        if st.get("status") == "completed":
            break
        time.sleep(0.05)
    assert st["is_fallback"] is True
    assert st["quality"] == "fallback"

    dash_html = client.get("/dashboard").get_data(as_text=True)
    assert '<p class="ui-alert-title">Fallback Result</p>' in dash_html
    assert "official ATS scores were not recorded" in dash_html
    assert "N/A" in dash_html
    # Phase 9C-B2: fallback resume enables role-only interview (requires explicit role)
    # and curated coding practice without fabricating resume context or official scores.
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 1}).status_code == 400
    assert client.get("/api/coding/problems").status_code == 200
    with client.session_transaction() as sess:
        assert sess.get("resume_status") == STATUS_FALLBACK

    # Seed valid completed resume for interview/coding fallback checks
    with client.session_transaction() as sess:
        sess["resume_status"] = STATUS_COMPLETED
        sess["assessment_status"] = "completed"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = 75

    # 2. Interview evaluator unparseable JSON -> fallback excluded from official score
    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain REST."}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 1}).status_code == 200
    mock_granite_ai.return_value = ("Not valid JSON at all", None)
    ans = client.post("/api/interview/answer", json={"answer": "REST uses stateless HTTP resources and standard verbs."})
    assert ans.status_code == 200
    assert ans.get_json()["is_fallback"] is True
    with client.session_transaction() as sess:
        assert sess.get("interview_status") == STATUS_FALLBACK
        assert sess.get("interview_score") is None

    # 3. Coding partial response -> partial flag exposed, real parsed scores kept
    mock_granite_ai.return_value = (json.dumps({
        "title": "Valid Sum", "difficulty": "Easy", "problem": "Add",
        "examples": [], "constraints": [], "topics": [], "expected_time": "10 mins", "hints": []
    }), None)
    assert client.post("/api/coding/generate", json={"role": "SWE", "difficulty": "Easy"}).status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 18, "logic_score": 32, "readability_score": 12,
        "complexity_score": 12, "edge_cases_score": 6,
        # omit explanation/bugs/improvements to trigger partial backfill
    }), None)
    sub = client.post("/api/coding/submit", json={"code": "def add(a, b): return a + b"})
    assert sub.status_code == 200
    res_html = client.get("/coding/result").get_data(as_text=True)
    assert "Partial Code Review:" in res_html
    assert "80 / 100" in res_html

    # 4. Coding genuine API failure -> HTTP 503 and failed status
    mock_granite_ai.return_value = (json.dumps({
        "title": "Valid Sum", "difficulty": "Easy", "problem": "Add two numbers.",
        "examples": ["1, 2 -> 3"], "constraints": ["O(1)"], "topics": ["Math"],
        "expected_time": "15 mins", "hints": ["Use +"],
    }), None)
    assert client.post("/api/coding/generate", json={"role": "SWE", "difficulty": "Easy"}).status_code == 200
    mock_granite_ai.return_value = (None, "IBM Watsonx Auth Error: Check your API Key.")
    sub_err = client.post("/api/coding/submit", json={"code": "def add(a, b): return a + b"})
    assert sub_err.status_code == 503
    with client.session_transaction() as sess:
        assert sess.get("coding_status") == STATUS_FAILED

    # 5. Roadmap genuine API failure -> HTTP 503 and failed status (when assessments complete)
    with client.session_transaction() as sess:
        sess["interview_questions"] = [{"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain REST."}]
        sess["interview_results"] = [{
            "question_index": 0,
            "question": "Explain REST.",
            "answer": "REST uses stateless HTTP resources and standard verbs.",
            "feedback": {"score": 7.0, "is_fallback": False, "score_is_fallback": False},
            "is_fallback": False,
            "score_is_fallback": False,
        }]
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 70
        sess["interview_unscored_count"] = 0
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 80
    rm_err = client.post("/api/roadmap/generate", json={})
    assert rm_err.status_code == 503
    with client.session_transaction() as sess:
        assert sess.get("roadmap_status") == STATUS_FAILED


def test_cross_route_assessment_consistency(app, client, mock_granite_ai):
    with client.session_transaction() as sess:
        sess["target_role"] = "Cloud Engineer"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 77
        sess["resume_predicted_interview_score"] = 71
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 83
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 66
        sess["roadmap_status"] = STATUS_COMPLETED
        sess["overall_readiness"] = 75

    rep_html = client.get("/report").get_data(as_text=True)
    for expected in ("Cloud Engineer", "77%", "83%", "66%", "75%"):
        assert expected in rep_html

    # Career coach chat reads identical readiness & role from centralized summary
    mock_granite_ai.return_value = ("Focus on Kubernetes.", None)
    chat = client.post("/api/roadmap/chat", json={"message": "What next?"})
    assert chat.status_code == 200
    assert chat.get_json()["reply"] == "Focus on Kubernetes."
    _, user_prompt = mock_granite_ai.call_args[0]
    assert "Cloud Engineer" in user_prompt
    assert "75%" in user_prompt
