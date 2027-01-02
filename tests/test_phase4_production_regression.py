import io
from unittest.mock import patch
from agents.clients.granite_client import _classify_ibm_error, TransientIBMError, PermanentIBMError
from config import Config


def test_invalid_upload_preserves_existing_session_state(client):
    with client.session_transaction() as sess:
        sess["target_role"] = "Backend Engineer"
        sess["ats_score"] = 84
        sess["resume_status"] = "completed"
        sess["interview_score"] = 76
        sess["interview_status"] = "completed"
        sess["coding_score"] = 90
        sess["coding_status"] = "completed"

    bad_res = client.post(
        "/api/upload",
        data={"role": "Data Scientist", "resume": (io.BytesIO(b"not a pdf"), "bad.txt")},
        content_type="multipart/form-data",
    )
    assert bad_res.status_code == 400

    with client.session_transaction() as sess:
        assert sess.get("target_role") == "Backend Engineer"
        assert sess.get("ats_score") == 84
        assert sess.get("interview_score") == 76
        assert sess.get("coding_score") == 90


def test_api_csrf_and_http_errors_return_json(app):
    app.config["WTF_CSRF_ENABLED"] = True
    csrf_client = app.test_client()

    res_csrf = csrf_client.post("/api/roadmap/generate", json={})
    assert res_csrf.status_code == 400
    assert res_csrf.content_type.startswith("application/json")
    assert res_csrf.get_json()["status"] == "error"

    res_404 = csrf_client.get("/api/does-not-exist")
    assert res_404.status_code == 404
    assert res_404.content_type.startswith("application/json")
    assert res_404.get_json()["status"] == "error"


def test_error_classification_is_specific_and_safe():
    class FakeErr(Exception):
        def __init__(self, msg, status_code=None):
            super().__init__(msg)
            self.status_code = status_code

    err_401 = _classify_ibm_error(FakeErr("Unauthorized", status_code=401))
    assert isinstance(err_401, PermanentIBMError)
    assert "authentication" in str(err_401).lower()

    err_404 = _classify_ibm_error(FakeErr("model_not_supported lifecycle_withdrawn", status_code=404))
    assert isinstance(err_404, PermanentIBMError)
    assert "unavailable" in str(err_404).lower()

    err_429 = _classify_ibm_error(FakeErr("Quota exceeded", status_code=429))
    assert isinstance(err_429, TransientIBMError)
    assert "rate or usage limit" in str(err_429).lower()

    err_timeout = _classify_ibm_error(TimeoutError("read timed out"))
    assert isinstance(err_timeout, TransientIBMError)
    assert "took too long" in str(err_timeout).lower()

    err_503 = _classify_ibm_error(FakeErr("Service unavailable", status_code=503))
    assert isinstance(err_503, TransientIBMError)
    assert "temporarily unavailable" in str(err_503).lower()


def test_routes_surface_sanitized_provider_error(client, mock_granite_ai):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume.pdf"
        sess["uploaded_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
    mock_granite_ai.return_value = (None, "IBM Watsonx request timed out. Please try again.")
    r_int = client.post("/api/interview/start", json={"role": "Backend Engineer", "type": "Technical", "difficulty": "Easy", "num_questions": 2})
    assert r_int.status_code == 503
    assert "timed out" in r_int.get_json()["message"].lower()

    r_code = client.post("/api/coding/generate", json={"role": "Backend Engineer", "difficulty": "Easy"})
    assert r_code.status_code == 503
    assert "timed out" in r_code.get_json()["message"].lower()

    with client.session_transaction() as sess:
        sess["interview_status"] = "completed"
        sess["interview_score"] = 75
        sess["coding_status"] = "completed"
        sess["coding_score"] = 82
    r_rm = client.post("/api/roadmap/generate", json={})
    assert r_rm.status_code == 503
    assert "timed out" in r_rm.get_json()["message"].lower()

    with client.session_transaction() as sess:
        sess["roadmap_status"] = "completed"
        sess["roadmap_stale"] = False
        sess["overall_readiness"] = 78
    r_chat = client.post("/api/roadmap/chat", json={"message": "hello"})
    assert r_chat.status_code == 503
    assert "timed out" in r_chat.get_json()["message"].lower()


def test_invalid_credentials_exception_classified_as_auth_error():
    class InvalidCredentialsError(Exception):
        pass

    err = _classify_ibm_error(InvalidCredentialsError("BXNIM0415E Provided API key could not be found."))
    assert isinstance(err, PermanentIBMError)
    assert "authentication" in str(err).lower()


def test_missing_dashboard_resume_returns_styled_404_page(client):
    missing_fn = "resume_" + "9" * 32 + ".pdf"
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = missing_fn
    res = client.get("/dashboard")
    assert res.status_code == 404
    html = res.get_data(as_text=True)
    assert "Resume Expired or Missing" in html
    assert "Upload Resume" in html


def test_design_recovery_single_nav_and_accurate_model_copy(client):
    landing = client.get("/").get_data(as_text=True)
    assert "Get Started" in landing
    assert "Workstation overview" in landing
    assert "Example workflow structure" in landing
    assert "AI Evaluation Matrix" not in landing
    assert "Core Platform Capabilities" not in landing
    assert "Plan" in landing and "Report" in landing
    assert "workflow-stepper" not in landing
    assert Config.get_model_display_name() not in landing
    assert "IBM Granite" not in landing
    assert "IBM Watsonx" not in landing
    assert "IBM BOB" not in landing

    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume.pdf"
        sess["target_role"] = "Software Engineer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["interview_status"] = "completed"
        sess["interview_score"] = 75
        sess["coding_status"] = "completed"
        sess["coding_score"] = 85
        sess["roadmap_status"] = "completed"
        sess["roadmap_stale"] = False
        sess["overall_readiness"] = 80
        sess["roadmap_status"] = "completed"
        sess["overall_readiness"] = 80

    report = client.get("/report").get_data(as_text=True)
    assert "IBM Granite" not in report
    assert "IBM Watsonx" not in report
    assert "IBM BOB" not in report
    assert Config.get_model_display_name() not in report

    roadmap = client.get("/roadmap").get_data(as_text=True)
    assert '<span id="rm-readiness">3/3 stages</span>' in roadmap
    assert "AI-Estimated Readiness" not in roadmap
    assert "workflow-stepper" not in roadmap
    assert "IBM Granite" not in roadmap
    assert "IBM Watsonx" not in roadmap


def test_coding_agent_rejects_non_algorithmic_prompt_and_clamps_time():
    import json
    from agents.coding.coding_agent import generate_coding_problem

    bad_rest = json.dumps({
        "title": "Design a Simple RESTful API",
        "difficulty": "Easy",
        "problem": "Build a Flask CRUD API with SQLite supporting GET /books and POST /books.",
        "examples": ["GET /books returns JSON list"],
        "constraints": ["Use SQLite database"],
        "topics": ["Flask", "REST"],
        "expected_time": "60 mins",
        "hints": ["Use Flask routes"],
    })
    good_algo = json.dumps({
        "title": "Log Deduplication Window",
        "difficulty": "Easy",
        "problem": "Given request IDs and window size W, return whether each ID is unique in the last W requests.",
        "examples": ["Input: ids=['a','b','a'], W=2 -> Output: [true, true, true]"],
        "constraints": ["1 <= len(ids) <= 10^5", "Target O(n) time"],
        "topics": ["Hash Map", "Sliding Window"],
        "expected_time": "45 mins",
        "hints": ["Store last seen index per ID."],
    })
    with patch("agents.clients.granite_helper.generate_ai_response", side_effect=[(bad_rest, None), (good_algo, None)]):
        res = generate_coding_problem("Backend Developer", "Python, Flask", "Docker", "Easy")
        assert res["status"] == "success"
        assert res["is_fallback"] is False
        assert res["data"]["title"] == "Log Deduplication Window"
        assert res["data"]["expected_time"] == "30 mins"

    # If retry is also non-algorithmic, fallback algorithmic challenge is returned honestly
    with patch("agents.clients.granite_helper.generate_ai_response", side_effect=[(bad_rest, None), (bad_rest, None)]):
        fb_res = generate_coding_problem("Backend Developer", "Python", "Docker", "Easy")
        assert fb_res["status"] == "success"
        assert fb_res["is_fallback"] is True
        assert fb_res["data"]["title"] == "Two Sum"


def test_coding_submit_passes_full_problem_context_to_review(client):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["active_problem"] = {
            "title": "Rate Limiter",
            "problem": "Check if requests fit limit K in W seconds.",
            "examples": ["Input: [1,2,2], K=2, W=5 -> [True, True, False]"],
            "constraints": ["O(n) time complexity"],
        }
        sess["coding_status"] = "in_progress"
    fake_review = {
        "status": "success",
        "data": {
            "syntax_score": 20, "logic_score": 35, "readability_score": 14,
            "complexity_score": 14, "edge_cases_score": 9, "total_score": 92,
            "syntax_feedback": "ok", "logic_feedback": "ok", "readability_feedback": "ok",
            "time_complexity": "O(n)", "space_complexity": "O(n)",
            "bugs": [], "improvements": [], "explanation": "ok",
        },
        "is_fallback": False, "is_partial": False, "score_is_fallback": False, "quality": "valid",
    }
    with patch("routes.coding_routes.review_code", return_value=fake_review) as mock_rev:
        res = client.post("/api/coding/submit", json={"code": "def f():\n    return []\n", "language": "python"})
        assert res.status_code == 200
        title_arg, desc_arg, code_arg = mock_rev.call_args.args[:3]
        assert title_arg == "Rate Limiter"
        assert "Check if requests fit limit K" in desc_arg
        assert "Examples:" in desc_arg
        assert "Constraints:" in desc_arg
        assert "O(n) time complexity" in desc_arg
        assert "def f():" in code_arg


def test_shared_deadline_skips_json_retry_when_budget_exhausted():
    import time
    from agents.clients.granite_helper import call_granite_with_fallback

    calls = []
    def fake_gen(sys_p, usr_p, deadline=None):
        calls.append(deadline)
        return "not json at all", None

    expired_deadline = time.monotonic() + 1.0
    with patch("agents.clients.granite_helper.generate_ai_response", side_effect=fake_gen):
        res = call_granite_with_fallback("sys", "usr", {"a": 1}, ["a"], deadline=expired_deadline)
    assert len(calls) == 1
    assert res["is_fallback"] is True


def test_retired_legacy_model_fails_fast_with_actionable_error(monkeypatch, caplog):
    import logging
    from agents.clients import granite_client as gc
    caplog.set_level(logging.ERROR)
    gc.reset_watsonx_model()
    monkeypatch.setenv("WATSONX_API_KEY", "fake_key")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "fake_proj")
    monkeypatch.setattr(Config, "GRANITE_MODEL_ID", "ibm/granite-13b-chat-v2")
    text, err = gc.generate_ai_response("sys", "usr")
    assert text is None
    assert "currently unavailable" in err.lower()
    assert "ibm/granite-13b-chat-v2" not in err
    logged = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "ibm/granite-13b-chat-v2" in logged
    assert "meta-llama/llama-3-3-70b-instruct" in logged
    gc.reset_watsonx_model()


def test_https_csrf_enforced_and_valid_referer_accepted(app):
    import re
    app.config["WTF_CSRF_ENABLED"] = True
    app.config["SESSION_COOKIE_SECURE"] = True
    c = app.test_client()

    with c.session_transaction(base_url="https://aceinterview-ai.example") as sess:
        sess["analyzed_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["interview_status"] = "completed"
        sess["interview_score"] = 75
        sess["coding_status"] = "completed"
        sess["coding_score"] = 85
        sess["roadmap_status"] = "completed"
        sess["roadmap_stale"] = False
        sess["overall_readiness"] = 80

    # Fetch page over simulated HTTPS to obtain CSRF token
    pg = c.get("/roadmap", base_url="https://aceinterview-ai.example")
    assert pg.status_code == 200
    m = re.search(r'name="csrf-token"\s+content="([^"]+)"', pg.get_data(as_text=True))
    assert m is not None
    token = m.group(1)

    # Missing Referer over HTTPS must still be rejected as JSON 400 (CSRF intact)
    no_ref = c.post(
        "/api/roadmap/chat",
        base_url="https://aceinterview-ai.example",
        json={"message": "hi"},
        headers={"X-CSRFToken": token},
    )
    assert no_ref.status_code == 400
    assert no_ref.content_type.startswith("application/json")

    # Valid CSRF + matching HTTPS Referer succeeds
    with patch("agents.clients.granite_client.generate_ai_response", return_value=("Focus on Python fundamentals.", None)):
        ok = c.post(
            "/api/roadmap/chat",
            base_url="https://aceinterview-ai.example",
            json={"message": "hi"},
            headers={"X-CSRFToken": token, "Referer": "https://aceinterview-ai.example/roadmap"},
        )
    assert ok.status_code == 200
    assert ok.get_json()["status"] == "success"


def test_report_states_fresh_incomplete_failed_and_completed(app, client):
    from utils.session_manager import get_assessment_summary, get_workflow_state

    # Phase 9C-B2: /report renders honest partial/unassessed states at every stage
    # while keeping workflow['report_unlocked'] strictly False until State 6.
    # 1. Fresh session: unassessed states & zero fabricated scores
    rep1 = client.get("/report", follow_redirects=False)
    assert rep1.status_code == 200
    assert "Skipped / Unassessed" in rep1.get_data(as_text=True)
    with app.test_request_context():
        fresh_summary = get_assessment_summary()
        assert fresh_summary["ats_score"] is None
        assert fresh_summary["deterministic_aggregate_score"] is None
        assert get_workflow_state()["report_unlocked"] is False

    # 2. Incomplete (resume only): partial average only, unassessed interview/coding/readiness
    with client.session_transaction() as sess:
        sess["target_role"] = "Backend Engineer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 78
        sess["resume_predicted_interview_score"] = 72
        sess["interview_status"] = "in_progress"
    rep2 = client.get("/report", follow_redirects=False)
    assert rep2.status_code == 200
    assert "Partial Assessment Average (1 of 3): 78%" in rep2.get_data(as_text=True)

    # 3. Failed coding & fallback roadmap: honest labels, zero fake readiness
    with client.session_transaction() as sess:
        sess["coding_status"] = "failed"
        sess["roadmap_status"] = "fallback"
    rep3 = client.get("/report", follow_redirects=False)
    assert rep3.status_code == 200
    assert "Fallback Result (Not Scored)" in rep3.get_data(as_text=True)

    # 4. Fully completed (State 6): report unlocked with exact scores
    with client.session_transaction() as sess:
        sess["interview_status"] = "completed"
        sess["interview_score"] = 60
        sess["coding_status"] = "completed"
        sess["coding_score"] = 90
        sess["roadmap_status"] = "completed"
        sess["roadmap_stale"] = False
        sess["overall_readiness"] = 81
    done = client.get("/report").get_data(as_text=True)
    assert 'id="partial-report-notice"' not in done
    assert "Skipped / Unassessed" not in done
    assert "78%" in done and "60%" in done and "90%" in done
    assert "81%" not in done
    assert "3/3 stages" in done
    assert "Assessment Average: 76%" in done

