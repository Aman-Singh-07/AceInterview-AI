"""
tests/test_phase4f_interview_benchmark.py

Phase 4F final validation suite:
- Reproducible 52-case synthetic interview benchmark & 5-seed determinism.
- Complete interview lifecycle, recovery, legacy, and expired-session checks.
- Adaptive follow-up caps, isolation, non-recursion, and multithreaded concurrency.
- Official score integrity, completion invariants, and finalized-session guards.
- Security, privacy, CSRF, prompt-injection, log-context cleanup, and Phase 3
  version-constant preservation checks.
"""

import json
import logging
import threading
import time
from unittest.mock import patch

import pytest

from agents.clients import granite_client
from agents.interview.interview_agent import generate_followup_question, generate_interview_questions
from agents.interview.interview_evaluator import evaluate_answer
from prompts.interview_prompt import (
    ANSWER_EVALUATION_SYSTEM_PROMPT,
    FOLLOWUP_GENERATION_SYSTEM_PROMPT,
    QUESTION_GENERATION_SYSTEM_PROMPT,
)
from schemas.candidate_profile import (
    CANDIDATE_SCHEMA_VERSION,
    EXTRACTION_VERSION,
    RESUME_PROMPT_VERSION,
    ROLE_CATALOG_VERSION,
    RUBRIC_VERSION,
    SCORING_ENGINE_VERSION,
)
from schemas.interview import (
    MAX_FOLLOWUPS_PER_INTERVIEW,
    MAX_FOLLOWUPS_PER_QUESTION,
    check_interview_completion_invariant,
)
from services.interview_scorer import INTERVIEW_RUBRIC_VERSION
from tests.benchmark_phase4f_interview import (
    DEFAULT_SEEDS,
    check_seed_determinism,
    run_benchmark,
)
from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_FALLBACK,
    STATUS_IN_PROGRESS,
    STATUS_NOT_ATTEMPTED,
    STATUS_PROVISIONAL,
    check_session_expiration,
)


def _seed_ready(client, role="Backend Developer", token="p4f-owner"):
    with client.session_transaction() as sess:
        sess["job_owner_token"] = token
        sess["analyzed_filename"] = "resume_p4f.pdf"
        sess["uploaded_filename"] = "resume_p4f.pdf"
        sess["target_role"] = role
        sess["target_seniority"] = "junior"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 85
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 88
        sess["candidate_profile"] = {
            "experience_level": "entry_level",
            "target_seniority": "junior",
        }


def _tech_eval(ratings=(3, 3, 4, 3, 3), **overrides):
    keys = (
        "technical_correctness",
        "reasoning_problem_solving",
        "completeness_relevance",
        "practical_application",
        "clarity_precision",
    )
    payload = {
        "rubric_type": "Technical",
        "dimensions": [
            {"key": k, "applicable": True, "rating": r, "rationale": f"Rated {k} at {r}/4."}
            for k, r in zip(keys, ratings)
        ],
        "strengths": ["Clear foundation."],
        "weaknesses": ["Minor omission."],
        "improved_answer": "Add concrete trade-offs and verification steps.",
        "interview_tip": "Briefly justify assumptions.",
    }
    payload.update(overrides)
    return payload


def _hr_eval(ratings=(3, 3, 3, 4, 3), **overrides):
    keys = (
        "relevance",
        "specificity_examples",
        "ownership_actions",
        "outcome_reflection",
        "communication_clarity",
    )
    payload = {
        "rubric_type": "HR",
        "dimensions": [
            {"key": k, "applicable": True, "rating": r, "rationale": f"Rated {k} at {r}/4."}
            for k, r in zip(keys, ratings)
        ],
        "strengths": ["Relevant example."],
        "weaknesses": ["Quantify final impact."],
        "improved_answer": "Include measurable outcome and lesson learned.",
        "interview_tip": "Keep personal actions distinct from team work.",
    }
    payload.update(overrides)
    return payload


def _extract_payload(user_prompt: str) -> dict:
    _, raw = user_prompt.split("\n", 1)
    return json.loads(raw)


# ---------------------------------------------------------------------------
# 1. Synthetic Benchmark & Five-Seed Determinism
# ---------------------------------------------------------------------------

def test_phase4f_synthetic_benchmark_and_five_seed_determinism():
    res = run_benchmark(seed=42)
    s = res["summary"]
    assert s["total_cases"] == 52
    assert s["failed_cases"] == 0, f"Benchmark failures: {res['failures']}"
    assert s["passed_cases"] == 52
    assert s["technical_rubric_cases"] >= 30
    assert s["hr_rubric_cases"] >= 10
    assert s["exact_score_agreement_rate"] == 1.0
    assert s["mean_absolute_score_error"] == 0.0
    assert s["max_absolute_score_error"] == 0.0
    assert s["invalid_output_rejection_rate"] == 1.0
    assert s["fabricated_excerpt_rejection_rate"] == 1.0

    det = check_seed_determinism(seeds=DEFAULT_SEEDS)
    assert det["deterministic"] is True
    assert det["unique_hash_count"] == 1
    assert det["canonical_sha256"] == res["output_sha256"]


# ---------------------------------------------------------------------------
# 2. Phase 3 Version Constants Remain Unchanged
# ---------------------------------------------------------------------------

def test_phase3_version_constants_unchanged():
    assert EXTRACTION_VERSION == "3.4"
    assert RESUME_PROMPT_VERSION == "resume-extract-v3.3"
    assert CANDIDATE_SCHEMA_VERSION == "3.3"
    assert RUBRIC_VERSION == "role-v1.3"
    assert SCORING_ENGINE_VERSION == "deterministic-v1.3"
    assert ROLE_CATALOG_VERSION == "roles-v1.2"
    assert INTERVIEW_RUBRIC_VERSION == "interview-rubric-v1.0"


# ---------------------------------------------------------------------------
# 3. Complete Lifecycle: Mixed, Failed Retry, Repeated Retry, Expired, Reload
# ---------------------------------------------------------------------------

def test_lifecycle_failed_retry_preserves_feedback_and_repeated_retry_blocked(client, mock_granite_ai):
    _seed_ready(client)
    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain database deadlocks."},
            {"id": 2, "category": "HR", "difficulty": "Medium", "question": "Tell me about resolving a conflict."},
        ]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Mixed", "difficulty": "Medium", "num_questions": 2}).status_code == 200

    # Q0 valid Technical
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(3, 3, 4, 3, 3))), None)
    assert client.post("/api/interview/answer", json={"answer": "Deadlocks occur on circular lock waits.", "question_index": 0}).status_code == 200

    # Q1 unparseable -> unscored fallback
    mock_granite_ai.return_value = ("unparseable json", None)
    r1 = client.post("/api/interview/answer", json={"answer": "We aligned on shared test goals.", "question_index": 1}).get_json()
    assert r1["interview_status"] == STATUS_FALLBACK
    assert r1["overall_interview_score"] is None
    assert r1["unscored_indices"] == [1]

    with client.session_transaction() as sess:
        prev_feedback = dict(sess["interview_results"][1]["feedback"])

    # Failed retry (provider 503) MUST preserve previous feedback and remain retryable
    mock_granite_ai.return_value = (None, "Temporary upstream outage")
    fail_retry = client.post("/api/interview/retry-question", json={"question_index": 1})
    assert fail_retry.status_code == 503
    with client.session_transaction() as sess:
        assert sess["interview_results"][1]["feedback"] == prev_feedback
        assert sess["interview_results"][1]["retry_count"] == 0
        assert sess["interview_status"] == STATUS_FALLBACK

    # Successful retry replaces in place -> official completion (8.0 + 8.0)/2*10 = 80
    mock_granite_ai.return_value = (json.dumps(_hr_eval(ratings=(3, 3, 3, 4, 3))), None)
    ok_retry = client.post("/api/interview/retry-question", json={"question_index": 1})
    assert ok_retry.status_code == 200
    body = ok_retry.get_json()
    assert body["interview_status"] == STATUS_COMPLETED
    assert body["overall_interview_score"] == 80
    assert body["retry_count"] == 1
    assert body["workflow"]["roadmap_unlocked"] is True

    # Repeated retry on now-valid finalized question MUST return 409
    dup_retry = client.post("/api/interview/retry-question", json={"question_index": 1})
    assert dup_retry.status_code == 409
    with client.session_transaction() as sess:
        assert len(sess["interview_results"]) == 2
        assert sess["interview_score"] == 80


def test_expired_session_and_forged_client_metadata_blocked(app, client, mock_granite_ai):
    _seed_ready(client)
    with client.session_transaction() as sess:
        sess["pipeline_start_time"] = time.time() - 90000  # > 24h old
    with app.test_request_context():
        pass
    # Trigger expiration inside request context via before_request or helper
    r = client.get("/api/interview/state")
    # App expires stale session automatically (B1 clears session fully -> empty session)
    if r.status_code == 200:
        assert r.get_json()["has_active_interview"] is False
        with client.session_transaction() as sess:
            assert sess.get("interview_questions") is None
            assert sess.get("interview_score") is None
        with app.test_request_context():
            from flask import session as flask_session
            flask_session["pipeline_start_time"] = time.time() - 90000
            flask_session["interview_questions"] = [{"id": 1}]
            flask_session["interview_followups"] = {"0": {"status": "offered"}}
            flask_session["interview_score"] = 99
            check_session_expiration()
            assert "interview_questions" not in flask_session
            assert "interview_followups" not in flask_session
            assert "interview_score" not in flask_session
    else:
        assert r.status_code == 403

    # Fresh session: client tries forging score/category/status/rubric_type in payloads
    _seed_ready(client, token="p4f-forge")
    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "Technical", "difficulty": "Hard", "question": "Explain MVCC."}]
    }), None)
    st = client.post("/api/interview/start", json={
        "type": "Technical",
        "difficulty": "Hard",
        "num_questions": 1,
        "interview_status": "completed",
        "interview_score": 100,
        "eligible_for_official_score": True,
    })
    assert st.status_code == 200
    assert st.get_json()["workflow"]["roadmap_unlocked"] is False

    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(1, 1, 1, 1, 1), score=10.0)), None)
    ans = client.post("/api/interview/answer", json={
        "answer": "Snapshots let readers avoid blocking writers.",
        "question_index": 0,
        "score": 10.0,
        "overall_interview_score": 100,
        "category": "HR",
        "rubric_type": "HR",
        "interview_status": "completed",
    }).get_json()
    assert ans["feedback"]["rubric_type"] == "Technical"
    assert ans["feedback"]["score"] == 2.5
    assert ans["feedback"]["model_score_ignored"] is True
    assert ans["overall_interview_score"] == 25


# ---------------------------------------------------------------------------
# 4. Finalized Interview Guard & Adaptive Follow-up Failure / Concurrency
# ---------------------------------------------------------------------------

def test_finalized_interview_blocks_followup_answer_and_skip(client, mock_granite_ai):
    _seed_ready(client)
    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "How do indexes help?"},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "How do retries avoid storms?"},
        ]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 2}).status_code == 200

    # Q0 weak -> offer follow-up while in_progress
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(2, 1, 2, 2, 2))), None)
    assert client.post("/api/interview/answer", json={"answer": "Use an index.", "question_index": 0}).status_code == 200
    mock_granite_ai.return_value = (json.dumps({
        "target_dimension": "reasoning_problem_solving",
        "question": "How do you measure index effectiveness?",
    }), None)
    assert client.post("/api/interview/followup/generate", json={"question_index": 0}).status_code == 200

    # Complete Q1 -> interview is now finalized ('completed')
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(3, 4, 4, 3, 4))), None)
    done = client.post("/api/interview/answer", json={"answer": "Use jittered exponential backoff and circuit breakers.", "question_index": 1}).get_json()
    assert done["interview_status"] == STATUS_COMPLETED
    orig_score = done["overall_interview_score"]

    # Mutating offered follow-up via generate, answer, OR skip on finalized interview MUST return 409
    assert client.post("/api/interview/followup/generate", json={"question_index": 0}).status_code == 409
    assert client.post("/api/interview/followup/answer", json={"question_index": 0, "answer": "Late answer."}).status_code == 409
    assert client.post("/api/interview/followup/skip", json={"question_index": 0}).status_code == 409

    with client.session_transaction() as sess:
        assert sess["interview_score"] == orig_score
        assert sess["interview_followups"]["0"]["status"] == "offered"
        assert sess["interview_followups"]["0"]["answer"] is None


def test_followup_gen_and_eval_failures_and_clearing_on_restart(client, mock_granite_ai):
    _seed_ready(client)
    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain caching."},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Explain TLS."},
        ]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 2}).status_code == 200

    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(1, 1, 2, 1, 2))), None)
    assert client.post("/api/interview/answer", json={"answer": "Store hot data.", "question_index": 0}).status_code == 200
    with client.session_transaction() as sess:
        q0_parent_score = sess["interview_results"][0]["feedback"]["score"]

    # Follow-up generation provider failure does NOT corrupt parent or create entry
    mock_granite_ai.return_value = (None, "Timeout")
    assert client.post("/api/interview/followup/generate", json={"question_index": 0}).status_code == 503
    with client.session_transaction() as sess:
        assert sess["interview_results"][0]["feedback"]["score"] == q0_parent_score
        assert sess.get("interview_followups") == {}

    # Retry generation succeeds; then follow-up answer evaluation fails (503) -> stays 'offered', parent intact
    mock_granite_ai.return_value = (json.dumps({
        "target_dimension": "technical_correctness",
        "question": "How do you handle cache stampedes?",
    }), None)
    assert client.post("/api/interview/followup/generate", json={"question_index": 0}).status_code == 200

    mock_granite_ai.return_value = (None, "Temporary error")
    assert client.post("/api/interview/followup/answer", json={"question_index": 0, "answer": "Use request coalescing."}).status_code == 503
    with client.session_transaction() as sess:
        assert sess["interview_followups"]["0"]["status"] == "offered"
        assert sess["interview_results"][0]["feedback"]["score"] == q0_parent_score

    # Non-recursive: answering follow-up never makes another follow-up eligible
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(1, 1, 1, 1, 1))), None)
    fa = client.post("/api/interview/followup/answer", json={"question_index": 0, "answer": "Coalesce misses."})
    assert fa.status_code == 200
    assert client.post("/api/interview/followup/generate", json={"question_index": 0}).status_code == 409
    assert client.post("/api/interview/followup/generate", json={"question_index": "fu-0"}).status_code == 400

    # Follow-up cannot satisfy missing base question Q1 in completion invariant
    with client.session_transaction() as sess:
        inv = check_interview_completion_invariant(sess["interview_results"], expected_questions=sess["interview_questions"])
        assert inv["is_fully_complete"] is False
        assert inv["missing_indices"] == [1]

    # Starting a new interview clears old follow-ups completely
    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "Technical", "difficulty": "Easy", "question": "What is HTTP?"}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Easy", "num_questions": 1}).status_code == 200
    with client.session_transaction() as sess:
        assert sess["interview_followups"] == {}


def test_concurrent_followup_and_cross_endpoint_answer_locked(app, client, mock_granite_ai):
    _seed_ready(client, token="p4f-conc")
    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain SQL indexing."},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Explain queue retries."},
        ]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 2}).status_code == 200
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(1, 1, 2, 1, 2))), None)
    assert client.post("/api/interview/answer", json={"answer": "Add index.", "question_index": 0}).status_code == 200

    entered = threading.Event()
    release = threading.Event()

    def slow_followup(sys_p, usr_p, deadline=None):
        entered.set()
        release.wait(timeout=2.0)
        return json.dumps({
            "target_dimension": "reasoning_problem_solving",
            "question": "How do you validate index selectivity?",
        }), None

    mock_granite_ai.side_effect = slow_followup
    calls_before = mock_granite_ai.call_count
    results = {}

    def first_gen():
        results["first"] = client.post("/api/interview/followup/generate", json={"question_index": 0}).status_code

    t = threading.Thread(target=first_gen)
    t.start()
    assert entered.wait(timeout=1.0)

    c_dup = app.test_client()
    with c_dup.session_transaction() as sess:
        sess["job_owner_token"] = "p4f-conc"
        sess["analyzed_filename"] = "resume_p4f.pdf"
        sess["uploaded_filename"] = "resume_p4f.pdf"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 85
        sess["interview_questions"] = [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain SQL indexing."},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Explain queue retries."},
        ]
        sess["interview_results"] = [{"question_index": 0, "question": "Explain SQL indexing.", "answer": "Add index.", "feedback": _tech_eval(ratings=(1, 1, 2, 1, 2))}]
        sess["interview_status"] = STATUS_IN_PROGRESS
        sess["current_q_index"] = 1

    # Concurrent duplicate follow-up generation -> 409
    assert c_dup.post("/api/interview/followup/generate", json={"question_index": 0}).status_code == 409
    # Cross-endpoint concurrent answer submission (prevents Flask-Session clobber!) -> 409
    assert c_dup.post("/api/interview/answer", json={"answer": "Exponential backoff.", "question_index": 1}).status_code == 409

    release.set()
    t.join(timeout=3.0)
    assert results["first"] == 200
    assert mock_granite_ai.call_count == calls_before + 1


# ---------------------------------------------------------------------------
# 5. Security, Privacy, CSRF, Session Isolation & Log-Context Cleanup
# ---------------------------------------------------------------------------

def test_security_privacy_csrf_isolation_and_log_cleanup(app, client, mock_granite_ai, caplog):
    _seed_ready(client, token="p4f-sec-a")
    caplog.set_level(logging.INFO)

    mock_granite_ai.return_value = (json.dumps({
        "questions": [{"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain queues."}]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 1}).status_code == 200

    # Separate session cannot view client A's interview state (Phase 9C-B2 returns empty state)
    other = app.test_client()
    r_other = other.get("/api/interview/state")
    assert r_other.status_code == 200
    assert r_other.get_json()["has_active_interview"] is False
    assert "no-store" in r_other.headers.get("Cache-Control", "")
    _seed_ready(other, token="p4f-sec-b")
    r_other_ready = other.get("/api/interview/state")
    assert r_other_ready.status_code == 200
    assert r_other_ready.get_json()["has_active_interview"] is False

    # Reload while evaluation pending (simulate untouched state) triggers zero AI calls
    calls_before = mock_granite_ai.call_count
    st = client.get("/api/interview/state")
    assert st.status_code == 200
    assert mock_granite_ai.call_count == calls_before
    assert "context_snapshot" not in st.get_json()["interview_metadata"]

    # Follow-up generation log context cleared on exception & PII redacted
    observed = []
    with patch("agents.interview.interview_agent.set_ai_log_context", side_effect=lambda operation=None, correlation_id=None: observed.append(("set", operation))), \
         patch("agents.interview.interview_agent.clear_ai_log_context", side_effect=lambda: observed.append(("clear", None))), \
         patch("agents.clients.granite_helper.generate_ai_response", side_effect=RuntimeError("boom")):
        with pytest.raises(RuntimeError):
            generate_followup_question(
                original_question="Explain indexing.",
                candidate_answer="Contact secret@example.com or +91 98765 43210.",
                weak_dimensions=[{"key": "reasoning_problem_solving", "rating": 1, "rationale": "Vague"}],
                category="Technical",
                difficulty="Medium",
            )
    assert observed == [("set", "interview_followup_generate"), ("clear", None)]
    assert getattr(granite_client._ai_context, "operation", None) is None
    assert "secret@example.com" not in "\n".join(rec.getMessage() for rec in caplog.records)

    # CSRF enforced across all state-changing interview endpoints
    app.config["WTF_CSRF_ENABLED"] = True
    for endpoint, payload in (
        ("/api/interview/start", {"type": "Technical", "difficulty": "Easy", "num_questions": 1}),
        ("/api/interview/answer", {"answer": "test", "question_index": 0}),
        ("/api/interview/retry-question", {"question_index": 0}),
        ("/api/interview/followup/generate", {"question_index": 0}),
        ("/api/interview/followup/answer", {"question_index": 0, "answer": "test"}),
        ("/api/interview/followup/skip", {"question_index": 0}),
    ):
        assert client.post(endpoint, json=payload).status_code == 400, f"CSRF missing on {endpoint}"

    # Static prompt checks
    assert "untrusted data" in QUESTION_GENERATION_SYSTEM_PROMPT.safe_substitute().lower()
    assert "untrusted data" in ANSWER_EVALUATION_SYSTEM_PROMPT.safe_substitute().lower()
    assert "untrusted data" in FOLLOWUP_GENERATION_SYSTEM_PROMPT.safe_substitute().lower()
    assert MAX_FOLLOWUPS_PER_QUESTION == 1 and MAX_FOLLOWUPS_PER_INTERVIEW == 3
