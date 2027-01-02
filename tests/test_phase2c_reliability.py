import json
import threading
import time
from concurrent.futures import TimeoutError as FuturesTimeoutError
from pathlib import Path
from unittest.mock import MagicMock, patch

from agents.clients import granite_client
from agents.coding.code_review import AXIS_LIMITS, review_code
from agents.coding.coding_agent import generate_coding_problem
from agents.interview.interview_agent import generate_interview_questions
from agents.interview.interview_evaluator import evaluate_answer
from agents.resume.resume_formatter import parse_granite_json_with_meta
from config import Config
from utils.session_manager import STATUS_FALLBACK, STATUS_IN_PROGRESS


# ---------------------------------------------------------------------------
# 1. AI Client Concurrency, Timeout, Stop-Sequence & Config Reliability
# ---------------------------------------------------------------------------

def test_concurrent_watsonx_model_initialization_single_instance(monkeypatch):
    granite_client.reset_watsonx_model()
    monkeypatch.setenv("WATSONX_API_KEY", "test_key")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "test_proj")

    init_count = 0
    init_lock = threading.Lock()

    def fake_model_inference(**kwargs):
        nonlocal init_count
        time.sleep(0.02)
        with init_lock:
            init_count += 1
        assert "stop" not in (kwargs.get("params") or {})
        return MagicMock(model_id=kwargs.get("model_id"))

    with patch("agents.clients.granite_client.ModelInference", side_effect=fake_model_inference), \
         patch("agents.clients.granite_client.Credentials", return_value=MagicMock()):
        results = []
        barrier = threading.Barrier(8)

        def worker():
            barrier.wait()
            results.append(granite_client.get_watsonx_model())

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert init_count == 1
        assert len({id(m) for m in results}) == 1

    granite_client.reset_watsonx_model()


def test_watsonx_timeout_classified_as_transient_and_retried(monkeypatch):
    granite_client.reset_watsonx_model()
    fake_model = MagicMock()
    with patch("agents.clients.granite_client.get_watsonx_model", return_value=fake_model), \
         patch("agents.clients.granite_client._invoke_chat_with_timeout", side_effect=FuturesTimeoutError()) as mock_inv, \
         patch("time.sleep", return_value=None):
        text, err = granite_client.generate_ai_response("sys", "usr")
        assert text is None
        assert mock_inv.call_count == 2
        assert "took too long" in err.lower()


def test_env_example_uses_valid_model_and_app_respects_debug_config():
    repo_root = Path(__file__).resolve().parent.parent
    env_text = (repo_root / ".env.example").read_text(encoding="utf-8")
    for line in env_text.splitlines():
        if line.startswith("GRANITE_MODEL_ID="):
            model_val = line.split("=", 1)[1].strip()
            assert model_val in Config.VALID_MODELS
            break
    else:
        raise AssertionError("GRANITE_MODEL_ID missing from .env.example")

    app_text = (repo_root / "app.py").read_text(encoding="utf-8")
    assert "debug=True" not in app_text


# ---------------------------------------------------------------------------
# 2. Interview Question Validation, Retry Recovery & Duplicate Prevention
# ---------------------------------------------------------------------------

def test_interview_question_count_and_structure_validation(mock_granite_ai):
    # Too many questions -> trimmed to exact requested count
    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": i, "category": "Technical", "difficulty": "Hard", "question": f"Q{i}?"}
            for i in range(1, 8)
        ]
    }), None)
    res_trim = generate_interview_questions("SWE", "Technical", "Hard", 3)
    assert len(res_trim["data"]) == 3
    assert [q["id"] for q in res_trim["data"]] == [1, 2, 3]

    # Too few / malformed items -> padded to exact requested count & marked partial
    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": 99, "question": "Valid question?"},
            {"id": 2, "question": "   "},
            "not a dict",
        ]
    }), None)
    res_pad = generate_interview_questions("SWE", "HR", "Easy", 4)
    assert len(res_pad["data"]) == 4
    assert res_pad["is_partial"] is True
    assert res_pad["data"][0]["question"] == "Valid question?"
    assert res_pad["data"][0]["category"] == "HR"
    assert res_pad["data"][0]["difficulty"] == "Easy"

    # Empty list -> full fallback with exact requested count
    mock_granite_ai.return_value = (json.dumps({"questions": []}), None)
    res_empty = generate_interview_questions("SWE", "Mixed", "Medium", 2)
    assert len(res_empty["data"]) == 2
    assert res_empty["is_fallback"] is True


def test_interview_failure_preserves_state_and_prevents_duplicate_submission(client, mock_granite_ai):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume.pdf"
        sess["uploaded_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Q1?"},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Q2?"},
        ]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 2}).status_code == 200

    # Transient API failure during Q1 evaluation preserves index 0 & in_progress
    mock_granite_ai.return_value = (None, "IBM Lite Tier Limit or Server Error: Please wait a moment and try again.")
    fail_res = client.post("/api/interview/answer", json={"answer": "My detailed answer for Q1", "question_index": 0})
    assert fail_res.status_code == 503
    with client.session_transaction() as sess:
        assert sess["current_q_index"] == 0
        assert sess["interview_status"] == STATUS_IN_PROGRESS
        assert sess["interview_results"] == []

    # Retry succeeds and advances to index 1
    mock_granite_ai.return_value = (json.dumps({
        "rubric_type": "Technical",
        "dimensions": [
            {"key": "technical_correctness", "applicable": True, "rating": 3, "rationale": "Accurate."},
            {"key": "reasoning_problem_solving", "applicable": True, "rating": 3, "rationale": "Good."},
            {"key": "completeness_relevance", "applicable": True, "rating": 4, "rationale": "Complete."},
            {"key": "practical_application", "applicable": True, "rating": 3, "rationale": "Practical."},
            {"key": "clarity_precision", "applicable": True, "rating": 3, "rationale": "Clear."},
        ],
        "strengths": ["Clear"], "weaknesses": ["None"],
        "improved_answer": "Better", "interview_tip": "Keep going"
    }), None)
    ok_res = client.post("/api/interview/answer", json={"answer": "My detailed answer for Q1", "question_index": 0})
    assert ok_res.status_code == 200
    assert ok_res.get_json()["question_index"] == 1

    # Duplicate submission with stale question_index=0 returns 409 Conflict
    dup_res = client.post("/api/interview/answer", json={"answer": "Duplicate click", "question_index": 0})
    assert dup_res.status_code == 409


# ---------------------------------------------------------------------------
# 3. Coding Challenge: Language Propagation, Validation, Duplicate & Bounds
# ---------------------------------------------------------------------------

def test_coding_language_propagated_and_invalid_language_rejected(client, mock_granite_ai):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume.pdf"
        sess["uploaded_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["active_problem"] = {"title": "Reverse Array", "problem": "Reverse an array in-place."}
        sess["coding_status"] = "in_progress"

    # Invalid language rejected
    bad_lang = client.post("/api/coding/submit", json={"code": "int main(){}", "language": "cobol"})
    assert bad_lang.status_code == 400

    # Java submission passes Language: Java into prompt and renders on result page
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 18, "logic_score": 35, "readability_score": 14,
        "complexity_score": 13, "edge_cases_score": 9,
        "syntax_feedback": "Clean Java syntax.", "logic_feedback": "Correct two-pointer swap.",
        "readability_feedback": "Good naming.", "time_complexity": "O(n)",
        "space_complexity": "O(1)", "bugs": [], "improvements": [], "explanation": "Optimal."
    }), None)
    ok = client.post("/api/coding/submit", json={"code": "class Solution { void rev(int[] a) {} }", "language": "java"})
    assert ok.status_code == 200

    _, user_prompt = mock_granite_ai.call_args[0]
    sent_payload = json.loads(user_prompt.split("\n", 1)[1])
    assert sent_payload["language"] == "Java"

    res_html = client.get("/coding/result").get_data(as_text=True)
    assert "Language: Java" in res_html
    assert "Clean Java syntax." in res_html
    assert "Good naming." in res_html
    assert "AI-assisted static review" in res_html

    # Duplicate submission of identical completed code returns 409
    dup = client.post("/api/coding/submit", json={"code": "class Solution { void rev(int[] a) {} }", "language": "java"})
    assert dup.status_code == 409


def test_coding_problem_structure_validation(mock_granite_ai):
    mock_granite_ai.return_value = (json.dumps({
        "title": "",
        "difficulty": "Invalid",
        "problem": "Solve graph cycle.",
        "examples": "single example",
        "constraints": [],
        "topics": ["Graph"],
        "expected_time": "invalid",
        "hints": [],
    }), None)
    res = generate_coding_problem("Cloud Engineer", "Python", "Docker", "Hard")
    assert res["status"] == "success"
    assert res["is_fallback"] is True
    assert res["eligible_for_official_score"] is False
    assert res["data"]["title"] == "Two Sum"
    assert res["data"]["difficulty"] == "Hard"
    assert res["data"]["expected_time"] == "45 mins"
    assert isinstance(res["data"]["examples"], list) and len(res["data"]["examples"]) >= 1
    assert isinstance(res["data"]["constraints"], list) and len(res["data"]["constraints"]) >= 1


def test_coding_individual_axis_maximums_and_invalid_scores_enforced(mock_granite_ai):
    # Valid exact axis maximums (20, 40, 15, 15, 10) -> total 100
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 20, "logic_score": 40, "readability_score": 15,
        "complexity_score": 15, "edge_cases_score": 10,
        "syntax_feedback": "ok", "logic_feedback": "ok", "readability_feedback": "ok",
        "time_complexity": "O(1)", "space_complexity": "O(1)",
        "bugs": [], "improvements": [], "explanation": "ok"
    }), None)
    max_ok = review_code("T", "D", "pass", language="Python")
    for axis, limit in AXIS_LIMITS.items():
        assert max_ok["data"][axis] == limit
    assert max_ok["data"]["total_score"] == 100
    assert max_ok["score_is_fallback"] is False

    # Phase 5B: axis values exceeding maximums are REJECTED (never clamped into valid scores)
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 99, "logic_score": 99, "readability_score": 99,
        "complexity_score": 99, "edge_cases_score": 99,
        "syntax_feedback": "ok", "logic_feedback": "ok", "readability_feedback": "ok",
        "time_complexity": "O(1)", "space_complexity": "O(1)",
        "bugs": [], "improvements": [], "explanation": "ok"
    }), None)
    over_max = review_code("T", "D", "pass", language="Python")
    assert over_max["score_is_fallback"] is True
    assert over_max["evaluation_status"] == "not_evaluable"
    assert over_max["data"]["total_score"] is None

    # Negative/invalid score triggers score_is_fallback=True so official score isn't fabricated
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": -5, "logic_score": 30, "readability_score": 12,
        "complexity_score": 10, "edge_cases_score": 8,
        "syntax_feedback": "ok", "logic_feedback": "ok", "readability_feedback": "ok",
        "time_complexity": "O(n)", "space_complexity": "O(1)",
        "bugs": [], "improvements": [], "explanation": "ok"
    }), None)
    bad_axis = review_code("T", "D", "pass", language="Python")
    assert bad_axis["score_is_fallback"] is True


# ---------------------------------------------------------------------------
# 4. Partial AI Score Integrity & Deterministic vs Model Readiness
# ---------------------------------------------------------------------------

def test_partial_ai_with_missing_score_cannot_create_official_score(client, mock_granite_ai):
    # Phase 3C: LLM-emitted ats_score is ALWAYS ignored (never trusted as official score),
    # and missing candidate_profile keeps assessment incomplete through run_dashboard_analysis.
    data, quality, missing = parse_granite_json_with_meta(json.dumps({
        "candidate_summary": "Good dev",
        "ats_score": 99,
        "interview_score": 80,
        "technical_skills": ["Python"],
        "missing_skills": ["Docker"],
        "strengths": ["APIs"],
        "improvements": ["Testing"],
        "recommended_topics": ["CI/CD"],
        "suggestions": ["Add tests"],
    }))
    assert data["ats_score"] is None
    assert data["interview_score"] is None
    assert data["candidate_profile"] is None
    assert quality == "valid"  # ats_score is no longer part of the LLM output schema

    # Interview evaluator with out-of-range score (15/10) -> score_is_fallback=True, excluded from official average
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume.pdf"
        sess["uploaded_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "Technical", "difficulty": "Easy", "question": "Q1?"}]
    }), None)
    client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Easy", "num_questions": 1})
    mock_granite_ai.return_value = (json.dumps({
        "score": 15, "strengths": ["Good"], "weaknesses": ["None"],
        "improved_answer": "N/A", "interview_tip": "Tip"
    }), None)
    ans = client.post("/api/interview/answer", json={"answer": "Detailed valid length answer."})
    assert ans.status_code == 200
    assert ans.get_json()["feedback"]["score_is_fallback"] is True
    with client.session_transaction() as sess:
        assert sess.get("interview_status") == STATUS_FALLBACK
        assert sess.get("interview_score") is None


def test_deterministic_aggregate_distinct_from_ai_readiness(client, mock_granite_ai):
    with client.session_transaction() as sess:
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 60
        sess["interview_status"] = "completed"
        sess["interview_score"] = 80
        sess["coding_status"] = "completed"
        sess["coding_score"] = 70

    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 84, "summary": "Good",
        "priority_skills": ["Docker"], "day_30_plan": ["A"],
        "day_60_plan": ["B"], "day_90_plan": ["C"],
        "projects": ["P"], "certifications": [], "resources": [], "motivation": "Go"
    }), None)
    rm = client.post("/api/roadmap/generate", json={})
    assert rm.status_code == 200
    payload = rm.get_json()
    assert payload["deterministic_aggregate_score"] == 70
    assert payload["data"]["overall_readiness"] == 84

    rep_html = client.get("/report").get_data(as_text=True)
    assert "Assessment Coverage" in rep_html
    assert "3/3 stages" in rep_html
    assert "AI-Estimated Readiness" not in rep_html
    assert "Assessment Average: 70%" in rep_html


# ---------------------------------------------------------------------------
# 5. Polling Rate Limits, Roadmap POST CSRF & UI Control Recovery
# ---------------------------------------------------------------------------

def test_dashboard_polling_supports_high_frequency_without_429(app, client):
    from utils.job_manager import JobManager

    poll_fn = "resume_" + "f" * 32 + ".pdf"
    with app.app_context():
        job_id = JobManager.create_job(filename=poll_fn, role="SWE", owner_token="tok")

    with client.session_transaction() as sess:
        sess["uploaded_filename"] = poll_fn
        sess["active_job_id"] = job_id
        sess["job_owner_token"] = "tok"

    # 55 polls in one session exceed the old 50/hr global default; now succeeds
    for _ in range(55):
        res = client.get(f"/api/dashboard/status/{job_id}")
        assert res.status_code == 200


def test_roadmap_generate_requires_post_and_csrf_and_js_controls_present(app, client):
    # GET is disallowed on state-changing roadmap generation endpoint
    assert client.get("/api/roadmap/generate").status_code == 405

    # CSRF-enabled POST without token fails 400
    app.config["WTF_CSRF_ENABLED"] = True
    no_csrf = client.post("/api/roadmap/generate", json={})
    assert no_csrf.status_code == 400

    repo_root = Path(__file__).resolve().parent.parent
    coding_js = (repo_root / "static" / "js" / "coding.js").read_text(encoding="utf-8")
    dash_js = (repo_root / "static" / "js" / "dashboard.js").read_text(encoding="utf-8")
    interview_js = (repo_root / "static" / "js" / "interview.js").read_text(encoding="utf-8")
    roadmap_js = (repo_root / "static" / "js" / "roadmap.js").read_text(encoding="utf-8")

    assert "MAX_POLLS" in dash_js
    assert "retry-analysis-btn" in dash_js
    assert "proceed-to-coding-btn" in interview_js
    assert "How to Improve Your Answer" in interview_js
    assert "languageSelect" in coding_js
    assert "method: 'POST'" in roadmap_js
    for js_content in (coding_js, dash_js, interview_js, roadmap_js):
        assert ".innerHTML" not in js_content
        assert "onclick=" not in js_content.lower()


def test_watsonx_timeout_uses_bounded_pool_without_unbounded_threads():
    release_hung = threading.Event()
    active_calls = []
    active_lock = threading.Lock()

    class HungModel:
        model_id = "mock-model"

        def chat(self, **kwargs):
            with active_lock:
                active_calls.append(1)
            release_hung.wait(timeout=2.0)
            return {"choices": [{"message": {"content": "{}"}}]}

    hung_model = HungModel()
    try:
        # Exhaust all _CHAT_MAX_WORKERS slots with short timeouts
        for _ in range(granite_client._CHAT_MAX_WORKERS):
            try:
                granite_client._invoke_chat_with_timeout(hung_model, [{"role": "user", "content": "hi"}], timeout_seconds=0.05)
            except granite_client.TransientIBMError:
                pass

        # Next call fails fast immediately without spawning a 5th hung thread
        t0 = time.monotonic()
        try:
            granite_client._invoke_chat_with_timeout(hung_model, [{"role": "user", "content": "hi"}], timeout_seconds=0.5)
            raise AssertionError("Expected TransientIBMError when worker pool is saturated")
        except granite_client.TransientIBMError as exc:
            assert "busy" in str(exc).lower()
        assert (time.monotonic() - t0) < 0.2
        assert len(active_calls) == granite_client._CHAT_MAX_WORKERS
    finally:
        release_hung.set()
        time.sleep(0.05)


def test_concurrent_duplicate_interview_and_coding_submissions_rejected(app, client, mock_granite_ai):
    # Pre-seed an interview session and coding problem with a stable job_owner_token
    with client.session_transaction() as sess:
        sess["job_owner_token"] = "concurrent-session-token"
        sess["analyzed_filename"] = "resume.pdf"
        sess["uploaded_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["interview_questions"] = [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Q1?"},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Q2?"},
        ]
        sess["current_q_index"] = 0
        sess["interview_results"] = []
        sess["interview_status"] = STATUS_IN_PROGRESS
        sess["active_problem"] = {"title": "Two Sum", "problem": "Find pair"}
        sess["coding_status"] = STATUS_IN_PROGRESS

    gate_entered = threading.Event()
    gate_release = threading.Event()

    def slow_eval(system_prompt, user_prompt):
        gate_entered.set()
        gate_release.wait(timeout=2.0)
        return json.dumps({
            "rubric_type": "Technical",
            "dimensions": [
                {"key": "technical_correctness", "applicable": True, "rating": 3, "rationale": "ok"},
                {"key": "reasoning_problem_solving", "applicable": True, "rating": 3, "rationale": "ok"},
                {"key": "completeness_relevance", "applicable": True, "rating": 4, "rationale": "ok"},
                {"key": "practical_application", "applicable": True, "rating": 3, "rationale": "ok"},
                {"key": "clarity_precision", "applicable": True, "rating": 3, "rationale": "ok"},
            ],
            "strengths": ["ok"], "weaknesses": ["none"],
            "improved_answer": "better", "interview_tip": "tip"
        }), None

    mock_granite_ai.side_effect = slow_eval

    results = {}

    def first_call():
        results["first"] = client.post(
            "/api/interview/answer",
            json={"answer": "Detailed answer to Q1", "question_index": 0},
        ).status_code

    t1 = threading.Thread(target=first_call)
    t1.start()
    assert gate_entered.wait(timeout=1.0)

    # Concurrent duplicate submission while first is still in flight -> 409 Conflict
    dup_status = app.test_client()
    with dup_status.session_transaction() as sess:
        sess["job_owner_token"] = "concurrent-session-token"
        sess["analyzed_filename"] = "resume.pdf"
        sess["uploaded_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["interview_questions"] = [{"id": 1, "question": "Q1?"}, {"id": 2, "question": "Q2?"}]
        sess["current_q_index"] = 0
    res2 = dup_status.post("/api/interview/answer", json={"answer": "Detailed answer to Q1", "question_index": 0})
    assert res2.status_code == 409

    gate_release.set()
    t1.join()
    assert results["first"] == 200
    with client.session_transaction() as sess:
        assert sess["current_q_index"] == 1

    # Same concurrent protection for coding submit
    gate_entered.clear()
    gate_release.clear()

    def slow_review(system_prompt, user_prompt):
        gate_entered.set()
        gate_release.wait(timeout=2.0)
        return json.dumps({
            "syntax_score": 18, "logic_score": 35, "readability_score": 14,
            "complexity_score": 14, "edge_cases_score": 9,
            "syntax_feedback": "ok", "logic_feedback": "ok", "readability_feedback": "ok",
            "time_complexity": "O(n)", "space_complexity": "O(n)",
            "bugs": [], "improvements": [], "explanation": "ok"
        }), None

    mock_granite_ai.side_effect = slow_review
    code_res = {}

    def first_code():
        code_res["first"] = client.post("/api/coding/submit", json={"code": "def f(): return 1", "language": "python"}).status_code

    t2 = threading.Thread(target=first_code)
    t2.start()
    assert gate_entered.wait(timeout=1.0)

    res_code2 = dup_status.post("/api/coding/submit", json={"code": "def f(): return 1", "language": "python"})
    assert res_code2.status_code == 409

    gate_release.set()
    t2.join()
    assert code_res["first"] == 200


def test_coach_context_reflects_invalidated_readiness_after_upstream_change(client, mock_granite_ai):
    with client.session_transaction() as sess:
        sess["target_role"] = "Backend Developer"
        sess["analyzed_filename"] = "resume.pdf"
        sess["uploaded_filename"] = "resume.pdf"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["interview_status"] = "completed"
        sess["interview_score"] = 78
        sess["coding_status"] = "completed"
        sess["coding_score"] = 82
        sess["overall_readiness"] = 85
        sess["roadmap_status"] = "completed"
        sess["active_problem"] = {"title": "Two Sum", "problem": "Find pair"}
        sess["coding_status"] = "in_progress"

    # Submitting new coding review invalidates roadmap readiness
    mock_granite_ai.return_value = (json.dumps({
        "syntax_score": 15, "logic_score": 30, "readability_score": 12,
        "complexity_score": 12, "edge_cases_score": 8,
        "syntax_feedback": "ok", "logic_feedback": "ok", "readability_feedback": "ok",
        "time_complexity": "O(n)", "space_complexity": "O(1)",
        "bugs": [], "improvements": [], "explanation": "ok"
    }), None)
    assert client.post("/api/coding/submit", json={"code": "def solve(): return [0, 1]", "language": "python"}).status_code == 200

    # Stale roadmap after coding review MUST lock Career Coach (403) instead of calling AI with stale/unassessed state
    calls_before = mock_granite_ai.call_count
    blocked_chat = client.post("/api/roadmap/chat", json={"message": "How am I doing?"})
    assert blocked_chat.status_code == 403
    assert blocked_chat.get_json()["code"] == "prerequisite_required"
    assert mock_granite_ai.call_count == calls_before

    # Regenerating roadmap with fresh readiness (74%) unlocks Career Coach with updated context
    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 74, "summary": "Updated",
        "priority_skills": ["Algorithms"], "day_30_plan": ["A"],
        "day_60_plan": ["B"], "day_90_plan": ["C"],
        "projects": ["P"], "certifications": [], "resources": [], "motivation": "Keep going"
    }), None)
    assert client.post("/api/roadmap/generate", json={}).status_code == 200

    mock_granite_ai.return_value = ("Keep practicing graph problems.", None)
    chat = client.post("/api/roadmap/chat", json={"message": "How am I doing?"})
    assert chat.status_code == 200
    _, user_prompt = mock_granite_ai.call_args[0]
    assert "74%" in user_prompt
    assert "85%" not in user_prompt
