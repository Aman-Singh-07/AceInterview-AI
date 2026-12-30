"""
tests/test_phase9cc_interview_guidance.py

Focused tests for Phase 9C-C Workstreams B & C:
- Quick (4 / ~10 min), Standard (7 / ~20 min), Comprehensive (10 / ~35 min) presets
- Mode compatibility (HR, Technical, Mixed), custom override, invalid/conflicting preset errors
- Follow-up & completion invariants unaffected by presets
- Evidence-based per-question Study next guidance (AI-validated + honest local fallback mapping)
- Zero fabricated weaknesses on strong or non-evaluable responses; no cross-question leakage
"""

import json
from pathlib import Path
import pytest

from agents.interview.interview_evaluator import evaluate_answer
from schemas.interview import (
    DEFAULT_INTERVIEW_PRESET,
    INTERVIEW_PRESETS,
    resolve_interview_preset,
)
from services.interview_scorer import TECHNICAL_RUBRIC
from utils.session_manager import STATUS_COMPLETED


def _seed_resume_ready(client, role="Backend Developer"):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_22222222222222222222222222222222.pdf"
        sess["uploaded_filename"] = "resume_22222222222222222222222222222222.pdf"
        sess["target_role"] = role
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 84
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 82


def _make_questions(n: int, mode: str, difficulty: str = "Medium"):
    items = []
    for i in range(n):
        if mode == "HR":
            cat = "HR"
        elif mode == "Technical":
            cat = "Technical"
        else:
            cat = "Technical" if i % 2 == 0 else "HR"
        items.append({
            "id": i + 1,
            "category": cat,
            "difficulty": difficulty,
            "question": f"{cat} question number {i + 1} covering distinct topic {chr(65 + i)}.",
        })
    return {"questions": items}


def _tech_eval(ratings=(3, 3, 4, 3, 3), **extra):
    dims = []
    for i, spec in enumerate(TECHNICAL_RUBRIC):
        dims.append({
            "key": spec["key"],
            "applicable": True,
            "rating": ratings[i],
            "rationale": f"Evaluated {spec['key']} thoroughly.",
        })
    data = {
        "rubric_type": "Technical",
        "dimensions": dims,
        "strengths": ["Clear answer."],
        "weaknesses": ["Minor omission."],
        "improved_answer": "Include concrete edge cases.",
        "interview_tip": "Outline trade-offs first.",
    }
    data.update(extra)
    return data


# ---------------------------------------------------------------------------
# Workstream B: Presets
# ---------------------------------------------------------------------------

def test_preset_registry_values_and_resolution():
    assert DEFAULT_INTERVIEW_PRESET == "standard"
    assert INTERVIEW_PRESETS["quick"]["num_questions"] == 4
    assert INTERVIEW_PRESETS["quick"]["estimated_minutes"] == 10
    assert INTERVIEW_PRESETS["standard"]["num_questions"] == 7
    assert INTERVIEW_PRESETS["standard"]["estimated_minutes"] == 20
    assert INTERVIEW_PRESETS["comprehensive"]["num_questions"] == 10
    assert INTERVIEW_PRESETS["comprehensive"]["estimated_minutes"] == 35

    assert resolve_interview_preset("QUICK")["num_questions"] == 4
    with pytest.raises(ValueError):
        resolve_interview_preset("marathon")


@pytest.mark.parametrize("preset_key,expected_count,expected_mins,mode", [
    ("quick", 4, 10, "HR"),
    ("standard", 7, 20, "Mixed"),
    ("comprehensive", 10, 35, "Technical"),
])
def test_presets_drive_backend_question_count_and_metadata(client, mock_granite_ai, preset_key, expected_count, expected_mins, mode):
    _seed_resume_ready(client)
    mock_granite_ai.return_value = (json.dumps(_make_questions(expected_count, mode)), None)
    res = client.post("/api/interview/start", json={
        "preset": preset_key,
        "type": mode,
        "difficulty": "Medium",
    })
    assert res.status_code == 200
    body = res.get_json()
    assert body["total_questions"] == expected_count
    assert body["interview_metadata"]["preset"] == preset_key
    assert body["interview_metadata"]["estimated_minutes"] == expected_mins
    assert body["interview_metadata"]["configured_num_questions"] == expected_count

    # State recovery endpoint preserves preset & estimated duration
    state = client.get("/api/interview/state").get_json()
    assert state["interview_metadata"]["preset"] == preset_key
    assert state["interview_metadata"]["estimated_minutes"] == expected_mins


def test_preset_validation_defaults_custom_and_interview_html(client, mock_granite_ai):
    _seed_resume_ready(client)
    html = client.get("/interview").get_data(as_text=True)
    for label in ("Quick", "Standard", "Comprehensive", "Approximately 10 minutes", "Approximately 20 minutes", "Approximately 35 minutes", "(estimate)"):
        assert label in html
    assert 'for="int-count"' in html

    # Invalid preset rejected
    assert client.post("/api/interview/start", json={"preset": "ultra"}).status_code == 400
    # Conflicting preset + manual count rejected
    assert client.post("/api/interview/start", json={"preset": "quick", "num_questions": 8}).status_code == 400
    # Custom preset without num_questions rejected
    assert client.post("/api/interview/start", json={"preset": "custom"}).status_code == 400

    # Omitted preset & count defaults to standard (7)
    mock_granite_ai.return_value = (json.dumps(_make_questions(7, "Technical")), None)
    r_def = client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium"})
    assert r_def.status_code == 200
    assert r_def.get_json()["total_questions"] == 7
    assert r_def.get_json()["interview_metadata"]["preset"] == "standard"

    # Custom preset uses explicit manual count cleanly
    mock_granite_ai.return_value = (json.dumps(_make_questions(3, "Technical")), None)
    r_cust = client.post("/api/interview/start", json={"preset": "custom", "num_questions": 3, "type": "Technical", "difficulty": "Medium"})
    assert r_cust.status_code == 200
    assert r_cust.get_json()["total_questions"] == 3


def test_followup_does_not_corrupt_preset_base_count_or_completion(client, mock_granite_ai):
    _seed_resume_ready(client)
    mock_granite_ai.return_value = (json.dumps(_make_questions(4, "Technical")), None)
    start = client.post("/api/interview/start", json={"preset": "quick", "type": "Technical", "difficulty": "Medium"})
    assert start.status_code == 200

    # Weak answer on Q0 triggers eligible follow-up without changing base count=4
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(2, 2, 3, 2, 3))), None)
    a0 = client.post("/api/interview/answer", json={"question_index": 0, "answer": "Partial answer."}).get_json()
    assert a0["followup_eligible"] is True
    assert a0["is_complete"] is False

    mock_granite_ai.return_value = (json.dumps({
        "target_dimension": "technical_correctness",
        "question": "How would you handle lock contention under concurrent writes?",
    }), None)
    fu = client.post("/api/interview/followup/generate", json={"question_index": 0})
    assert fu.status_code == 200

    # Answer remaining 3 base questions -> completes strictly on 4 base questions
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(3, 3, 3, 3, 3))), None)
    for idx in (1, 2, 3):
        res = client.post("/api/interview/answer", json={"question_index": idx, "answer": f"Solid answer {idx}."}).get_json()
    assert res["is_complete"] is True
    assert res["interview_scored_count"] == 4
    state = client.get("/api/interview/state").get_json()
    assert state["interview_metadata"]["preset"] == "quick"
    assert state["interview_metadata"]["configured_num_questions"] == 4


# ---------------------------------------------------------------------------
# Workstream C: Study Next Guidance
# ---------------------------------------------------------------------------

def test_study_next_ai_guidance_sanitization_and_server_source(mock_granite_ai):
    mock_granite_ai.return_value = (json.dumps(_tech_eval(
        ratings=(2, 3, 3, 2, 3),
        study_next=[
            {
                "topic": "Database indexing B-trees",
                "reason": "Answer skipped composite index column ordering. dev@example.com",
                "kind": "demonstrated_gap",
                "source": "deterministic_fallback",  # Model tries to spoof source -> server overrides!
            },
            {
                "topic": "Bad\x00Topic",
                "reason": "Should be filtered out.",
                "kind": "not_demonstrated",
            },
            {
                "topic": "Query execution plans",
                "reason": "Practice reading EXPLAIN output.",
                "kind": "additional_practice",
            },
        ],
    )), None)
    ev = evaluate_answer("How do SQL indexes work?", "They speed up lookups.", question_category="Technical")
    assert ev["data"]["study_next_status"] == "available"
    topics = ev["data"]["study_next"]
    assert len(topics) == 2
    assert topics[0]["topic"] == "Database indexing B-trees"
    assert topics[0]["source"] == "ai_evaluation"
    assert "dev@example.com" not in topics[0]["reason"]
    assert topics[0]["kind"] == "demonstrated_gap"


def test_study_next_deterministic_fallback_strong_answer_and_unavailable(mock_granite_ai):
    # Weak dimensions + omitted study_next -> deterministic local fallback mapping
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(1, 2, 4, 3, 4))), None)
    weak_ev = evaluate_answer("Explain hash collisions.", "They happen sometimes.", question_category="Technical")
    assert weak_ev["data"]["study_next_status"] == "deterministic_fallback"
    assert len(weak_ev["data"]["study_next"]) == 2
    assert all(item["source"] == "deterministic_fallback" for item in weak_ev["data"]["study_next"])

    # Strong answer + omitted study_next -> not_needed, ZERO fabricated weaknesses!
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(4, 4, 4, 4, 4))), None)
    strong_ev = evaluate_answer("Explain ACID.", "Atomicity, Consistency, Isolation, Durability.", question_category="Technical")
    assert strong_ev["data"]["study_next_status"] == "not_needed"
    assert strong_ev["data"]["study_next"] == []

    # Unparseable/fallback response -> unavailable, ZERO fabricated recommendations!
    mock_granite_ai.return_value = ("invalid json", None)
    fb_ev = evaluate_answer("Explain TCP.", "Ordered stream.", question_category="Technical")
    assert fb_ev["data"]["study_next_status"] == "unavailable"
    assert fb_ev["data"]["study_next"] == []


def test_study_next_scoped_per_question_and_safe_dom_frontend(client, mock_granite_ai):
    _seed_resume_ready(client)
    mock_granite_ai.return_value = (json.dumps(_make_questions(2, "Technical")), None)
    assert client.post("/api/interview/start", json={"preset": "custom", "num_questions": 2, "type": "Technical", "difficulty": "Medium"}).status_code == 200

    # Q0 has weak topic "LRU Cache"
    mock_granite_ai.return_value = (json.dumps(_tech_eval(
        ratings=(2, 3, 3, 3, 3),
        study_next=[{"topic": "LRU Cache eviction", "reason": "Missed eviction complexity.", "kind": "demonstrated_gap"}],
    )), None)
    r0 = client.post("/api/interview/answer", json={"question_index": 0, "answer": "Use a map."}).get_json()
    # Q1 is strong -> empty study_next (no leakage from Q0!)
    mock_granite_ai.return_value = (json.dumps(_tech_eval(ratings=(4, 4, 4, 4, 4), study_next=[])), None)
    r1 = client.post("/api/interview/answer", json={"question_index": 1, "answer": "Complete explanation."}).get_json()

    assert [t["topic"] for t in r0["feedback"]["study_next"]] == ["LRU Cache eviction"]
    assert r1["feedback"]["study_next"] == []
    assert r1["feedback"]["study_next_status"] == "not_needed"

    js = (Path(__file__).resolve().parent.parent / "static" / "js" / "interview.js").read_text(encoding="utf-8")
    assert "Study next:" in js
    assert "Local fallback mapping" in js
    assert "Demonstrated gap" in js
    assert "Not demonstrated in this answer" in js
    assert "Additional practice" in js
    assert ".innerHTML" not in js
    assert "onclick=" not in js.lower()
