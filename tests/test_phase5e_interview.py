"""Focused regression tests for Phase 5E/5F Mock Interview Workstation (/interview)."""

import json
import re
from pathlib import Path

from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_FALLBACK,
    STATUS_IN_PROGRESS,
    STATUS_PROVISIONAL,
)

REPO = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def _seed_resume_completed(client, role="Backend Developer", ats=84):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_phase5f.pdf"
        sess["uploaded_filename"] = "resume_phase5f.pdf"
        sess["target_role"] = role
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = ats


def _seed_completed_interview(client, role="Backend Developer", score=78):
    with client.session_transaction() as sess:
        sess["interview_questions"] = [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain PostgreSQL indexing."}
        ]
        sess["interview_results"] = [
            {
                "question_index": 0,
                "question": "Explain PostgreSQL indexing.",
                "answer": "Use B-tree indexes for equality and range predicates.",
                "feedback": {
                    "score": 7.8,
                    "rubric_type": "Technical",
                    "dimensions": [
                        {
                            "key": "technical_correctness",
                            "label": "Technical Correctness",
                            "weight": 40,
                            "applicable": True,
                            "rating": 3,
                            "rationale": "Accurate summary.",
                            "supporting_excerpt": "B-tree indexes",
                        }
                    ],
                    "strengths": ["Clear indexing mention."],
                    "weaknesses": ["Missing write overhead."],
                    "improved_answer": "Discuss write amplification.",
                    "interview_tip": "Verify with EXPLAIN ANALYZE.",
                },
            }
        ]
        sess["interview_followups"] = {}
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = score
        sess["interview_scored_count"] = 1
        sess["interview_unscored_count"] = 0
        sess["interview_is_provisional"] = False
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 85


# ---------------------------------------------------------------------------
# D1: Preserve previous interview state on failed replacement generation
# ---------------------------------------------------------------------------

def test_d1_failed_replacement_preserves_completed_interview(client, mock_granite_ai):
    _seed_resume_completed(client)
    _seed_completed_interview(client, score=78)
    mock_granite_ai.return_value = (None, "Provider timeout")

    res = client.post("/api/interview/start", json={
        "type": "Technical",
        "difficulty": "Medium",
        "preset": "quick",
    })
    assert res.status_code == 503
    body = res.get_json()
    assert body["status"] == "error"

    with client.session_transaction() as sess:
        assert sess["interview_status"] == STATUS_COMPLETED
        assert sess["interview_score"] == 78
        assert len(sess["interview_questions"]) == 1
        assert len(sess["interview_results"]) == 1
        assert sess["interview_results"][0]["answer"] == "Use B-tree indexes for equality and range predicates."

    state = client.get("/api/interview/state").get_json()
    assert state["interview_status"] == STATUS_COMPLETED
    assert state["overall_interview_score"] == 78
    assert state["workflow"]["roadmap_unlocked"] is True


def test_d1_failed_replacement_preserves_in_progress_interview(client, mock_granite_ai):
    _seed_resume_completed(client)
    with client.session_transaction() as sess:
        sess["interview_questions"] = [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Q1?"},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Q2?"},
        ]
        sess["interview_results"] = [
            {
                "question_index": 0,
                "question": "Q1?",
                "answer": "Saved answer for Q1.",
                "feedback": {
                    "score": 8.0,
                    "strengths": ["Clear."],
                    "weaknesses": ["Brief."],
                    "improved_answer": "Expand.",
                    "interview_tip": "Tip.",
                },
            }
        ]
        sess["current_q_index"] = 1
        sess["interview_status"] = STATUS_IN_PROGRESS

    mock_granite_ai.return_value = (None, "Transient 503")
    res = client.post("/api/interview/start", json={
        "type": "Technical",
        "difficulty": "Hard",
        "preset": "quick",
    })
    assert res.status_code == 503

    with client.session_transaction() as sess:
        assert sess["interview_status"] == STATUS_IN_PROGRESS
        assert sess["current_q_index"] == 1
        assert len(sess["interview_questions"]) == 2
        assert sess["interview_results"][0]["answer"] == "Saved answer for Q1."


def test_d1_first_ever_interview_failure_still_marks_failed(client, mock_granite_ai):
    _seed_resume_completed(client)
    mock_granite_ai.return_value = (None, "Provider down")

    res = client.post("/api/interview/start", json={
        "type": "Technical",
        "difficulty": "Medium",
        "preset": "quick",
    })
    assert res.status_code == 503

    with client.session_transaction() as sess:
        assert sess["interview_status"] == STATUS_FAILED
        assert sess.get("interview_score") is None


def test_d1_successful_replacement_replaces_previous_interview(client, mock_granite_ai):
    _seed_resume_completed(client)
    _seed_completed_interview(client, score=78)
    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": 1, "category": "Technical", "difficulty": "Hard", "question": "New Q1?"},
            {"id": 2, "category": "Technical", "difficulty": "Hard", "question": "New Q2?"},
            {"id": 3, "category": "Technical", "difficulty": "Hard", "question": "New Q3?"},
            {"id": 4, "category": "Technical", "difficulty": "Hard", "question": "New Q4?"},
        ]
    }), None)

    res = client.post("/api/interview/start", json={
        "type": "Technical",
        "difficulty": "Hard",
        "preset": "quick",
    })
    assert res.status_code == 200
    body = res.get_json()
    assert body["first_question"] == "New Q1?"
    assert body["total_questions"] == 4

    with client.session_transaction() as sess:
        assert sess["interview_status"] == STATUS_IN_PROGRESS
        assert sess.get("interview_score") is None
        assert len(sess["interview_questions"]) == 4
        assert sess["interview_results"] == []


# ---------------------------------------------------------------------------
# D6: Resume-grounded role restriction remains enforced server-side & in UI
# ---------------------------------------------------------------------------

def test_d6_resume_grounded_role_lock_and_ui_disclosure(client):
    _seed_resume_completed(client, role="Backend Developer")
    html = client.get("/interview").get_data(as_text=True)
    assert "Resume-Grounded Mode" in html
    assert "Backend Developer" in html
    assert 'id="resume-role-lock-notice"' in html
    assert 'href="/upload"' in html
    assert 'id="int-role"' not in html

    res = client.post("/api/interview/start", json={
        "role": "Frontend Developer",
        "type": "Technical",
        "difficulty": "Medium",
        "preset": "quick",
    })
    assert res.status_code == 400
    assert "must match the analyzed target role" in res.get_json()["message"]


# ---------------------------------------------------------------------------
# D3: /report works across completed, provisional, incomplete, and role-only
# ---------------------------------------------------------------------------

def test_d3_report_accessible_for_all_interview_states(client):
    # Role-only without resume
    r_ro = client.get("/report")
    assert r_ro.status_code == 200
    assert "no-store" in r_ro.headers.get("Cache-Control", "")

    # Completed
    _seed_resume_completed(client)
    _seed_completed_interview(client, score=78)
    r_comp = client.get("/report")
    assert r_comp.status_code == 200
    assert "78" in r_comp.get_data(as_text=True)

    # Provisional
    with client.session_transaction() as sess:
        sess["interview_status"] = STATUS_PROVISIONAL
        sess["interview_score"] = None
        sess["interview_is_provisional"] = True
        sess["interview_practice_score"] = 75
    r_prov = client.get("/report")
    assert r_prov.status_code == 200
    assert "provisional" in r_prov.get_data(as_text=True).lower()

    # Fallback / incomplete
    with client.session_transaction() as sess:
        sess["interview_status"] = STATUS_FALLBACK
        sess["interview_score"] = None
        sess["interview_is_provisional"] = False
        sess["interview_results"][0]["is_fallback"] = True
        sess["interview_results"][0]["score_is_fallback"] = True
    r_fb = client.get("/report")
    assert r_fb.status_code == 200
    assert "fallback" in r_fb.get_data(as_text=True).lower()


# ---------------------------------------------------------------------------
# Template, Privacy, Evidence Ledger, Presets, Accessibility & Safe-DOM
# ---------------------------------------------------------------------------

def test_template_structure_presets_h1_privacy_and_rubric_disclosures(client):
    # Role-only setup view
    html_ro = client.get("/interview").get_data(as_text=True)
    assert html_ro.count("<h1 ") == 2  # Exactly 1 in #setup-section, 1 in d-none #chat-section
    assert 'id="setup-heading"' in html_ro
    assert 'id="session-heading"' in html_ro
    assert 'id="interview-mode-badge"' in html_ro
    assert "Role-Only Mode" in html_ro
    assert 'id="role-only-notice"' in html_ro
    assert 'id="int-role"' in html_ro
    assert 'id="int-custom-role"' in html_ro
    assert 'id="int-seniority"' in html_ro
    assert 'id="interview-ai-unconfigured-notice"' in html_ro
    assert 'id="composer-ai-notice"' in html_ro
    assert 'href="/coding"' in html_ro
    assert 'href="/roadmap"' in html_ro

    # Default preset count matches Standard (7), fixing stale hardcoded 5
    assert 'id="total-q-num">7</span>' in html_ro
    assert 'id="int-count" value="7"' in html_ro
    for term in (
        "Quick",
        "Standard",
        "Comprehensive",
        "Approximately 10 minutes",
        "Approximately 20 minutes",
        "Approximately 35 minutes",
        "(estimate)",
        "No audio recording or hard countdown timer",
    ):
        assert term in html_ro

    # Privacy & redaction limitations
    for term in (
        "configured external AI provider",
        "Heuristic contact-information redaction",
        "not guaranteed complete anonymization",
        "personal names and unstructured addresses",
        "Original unredacted candidate answers remain in the server-side session",
        "24-hour absolute lifetime",
        "do not claim provider-side deletion or zero retention",
    ):
        assert term in html_ro

    # Rubric weights & deterministic Python calculation disclosure
    for weight in ("40%", "25%", "20%", "10%", "5%"):
        assert weight in html_ro
    assert "Python computes weighted per-answer scores" in html_ro

    # Phase 4 controls, inline errors, dedicated live status, visible Submit Answer
    for required_id in (
        'id="existing-session-banner"',
        'id="return-to-session-btn"',
        'id="header-restart-btn"',
        'id="setup-error-alert"',
        'id="composer-error-alert"',
        'id="interview-live-status"',
        'id="chat-composer"',
        'id="chat-form"',
        'id="user-answer"',
        'id="answer-char-counter"',
        'id="send-btn"',
    ):
        assert required_id in html_ro
    assert "Submit Answer" in html_ro
    assert "Ctrl+Enter or Cmd+Enter" in html_ro
    assert 'maxlength="10000"' in html_ro
    assert 'aria-live="polite"' in html_ro
    # Broad aria-live must NOT wrap the full #chat-history container
    assert not re.search(r'id="chat-history"[^>]*aria-live=', html_ro)


def test_zero_legacy_classes_misleading_copy_unsafe_dom_or_nested_scroll():
    html = _read("templates/interview.html")
    js = _read("static/js/interview.js")
    css = _read("static/css/interview.css")

    legacy_tokens = (
        "font-poppins",
        "font-inter",
        "bg-dark-slate",
        "bg-surface",
        "text-ibm-blue",
        "btn-ibm-blue",
        "border-ibm-blue",
        "btn-outline-light",
        "text-light",
        "text-white",
        "bg-dark",
        "form-dark",
        "rounded-pill",
        "shadow-lg",
        "min-vh-75",
    )
    for tok in legacy_tokens:
        assert not re.search(rf"\b{re.escape(tok)}\b", html), f"Legacy token {tok} in interview.html"
        assert not re.search(rf"\b{re.escape(tok)}\b", js), f"Legacy token {tok} in interview.js"

    # Zero misleading wording / outdated 90-day roadmap / fabricated features
    combined = (html + "\n" + js).lower()
    assert "verified resume profile" not in combined
    assert "90-day roadmap" not in combined
    assert "not guaranteed complete anonymization" in combined
    assert "is guaranteed complete anonymization" not in combined
    assert "is guaranteed anonymization" not in combined
    assert "microphone" not in combined
    assert "webrtc" not in combined
    assert "alert-success" not in js  # No green banner for AI-generated questions

    # Safe DOM & zero client-side answer storage
    assert ".innerHTML" not in js
    assert "onclick=" not in js.lower()
    assert "onclick=" not in html.lower()
    assert "localStorage" not in js
    assert "sessionStorage" not in js
    assert "setTimeout(" not in js
    assert "window.syncNavbarWorkflow" in js

    # JS implements D2, D3, D4, D5, Ctrl+Enter, Evidence Ledger, h2 completion heading
    for marker in (
        "returnToCurrentSession",
        "Start Replacement Interview",
        "Your previous interview session was preserved.",
        "view-report-btn",
        "View Report (Partial)",
        "Open Preparation Workspace",
        "Candidate-provided — excerpt from your answer",
        "syncRubricDisclosures",
        "rubric-disclosure",
        "interview-score-chip",
        "interview-completion-heading",
        "document.createElement(\"h2\")",
        "requestSubmit",
        "e.ctrlKey || e.metaKey",
        "data-followup-error-for",
        "data-retry-error-for",
        "ui-evidence-ai",
        "ui-evidence-candidate",
        "ui-evidence-unassessed",
        "announceStatus(",
    ):
        assert marker in js, f"Missing marker in interview.js: {marker}"
    assert "createElement(\"h5\")" not in js
    assert "showToast(" not in js

    # CSS removes fixed-height nested scroll trap, avoids overlapping sticky composer, & uses semantic tokens only
    assert "height: clamp(" not in css
    assert "position: sticky;" not in css
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", css) is None
    assert "prefers-reduced-motion: reduce" in css
    assert ".interview-score-chip" in css
