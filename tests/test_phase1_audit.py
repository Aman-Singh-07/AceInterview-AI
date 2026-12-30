import io
import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

from schemas.fallback_defaults import FALLBACK_ROADMAP
from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_FALLBACK,
    get_skills_summary,
)


def _seed_state5(client, role="Backend Developer", strengths=None, missing=None):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_p1.pdf"
        sess["uploaded_filename"] = "resume_p1.pdf"
        sess["target_role"] = role
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 80
        sess["strengths"] = [] if strengths is None else strengths
        sess["missing_skills"] = [] if missing is None else missing
        sess["technical_skills"] = []
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 75
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 85


def _seed_state6(client, readiness=81):
    _seed_state5(client)
    with client.session_transaction() as sess:
        sess["roadmap_status"] = STATUS_COMPLETED
        sess["roadmap_stale"] = False
        sess["roadmap_is_fallback"] = False
        sess["overall_readiness"] = readiness
        sess["roadmap_cache_key"] = "Backend Developer|80|75|85"
        sess["roadmap_data"] = {
            "overall_readiness": readiness,
            "summary": "Cached valid roadmap.",
            "priority_skills": ["API Design"],
            "day_30_plan": ["Plan 30"],
            "day_60_plan": ["Plan 60"],
            "day_90_plan": ["Plan 90"],
            "projects": ["Project A"],
            "certifications": [],
            "resources": [],
            "motivation": "Keep going.",
        }


# ---------------------------------------------------------------------------
# 1. No Fabricated Candidate Information
# ---------------------------------------------------------------------------

def test_roadmap_prompt_never_fabricates_candidate_skills(app, client, mock_granite_ai):
    # Empty strengths/missing_skills AND placeholder "Not found" must NOT invent skills
    _seed_state5(client, strengths=["", "Not found"], missing=["Not found", "  "])
    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 79,
        "summary": "Based on numeric assessment scores.",
        "priority_skills": [],
        "day_30_plan": ["Practice coding"],
        "day_60_plan": ["Build API"],
        "day_90_plan": ["Mock loops"],
        "projects": [],
        "certifications": [],
        "resources": [],
        "motivation": "Stay consistent.",
    }), None)

    res = client.post("/api/roadmap/generate", json={})
    assert res.status_code == 200
    _, user_prompt = mock_granite_ai.call_args[0]
    for fabricated in ("Docker, CI/CD, System Design", "Python, Java, Data Structures"):
        assert fabricated not in user_prompt
    assert "Not identified from resume analysis" in user_prompt

    # FALLBACK_ROADMAP itself must contain no invented candidate skills
    assert FALLBACK_ROADMAP["priority_skills"] == []
    assert FALLBACK_ROADMAP["certifications"] == []
    assert FALLBACK_ROADMAP["resources"] == []

    # get_skills_summary() must not invent "General programming and problem-solving skills"
    with app.test_request_context():
        skills, missing = get_skills_summary()
        assert "General programming" not in skills
        assert "Not identified" in skills
        assert "Not yet identified" in missing


# ---------------------------------------------------------------------------
# 2. Mixed Interview Evaluation Integrity (9/10 + Fallback) & Retry Path
# ---------------------------------------------------------------------------

def test_mixed_interview_stays_incomplete_preserves_valid_score_and_recovers_via_retry(client, mock_granite_ai):
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_mix.pdf"
        sess["uploaded_filename"] = "resume_mix.pdf"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 82
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 84

    mock_granite_ai.return_value = (json.dumps({
        "questions": [
            {"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain REST."},
            {"id": 2, "category": "Technical", "difficulty": "Medium", "question": "Explain indexing."},
        ]
    }), None)
    assert client.post("/api/interview/start", json={"type": "Technical", "difficulty": "Medium", "num_questions": 2}).status_code == 200

    # Q1: genuine 9/10 (ratings [3,4,4,4,4] => 360/400*10 = 9.00)
    mock_granite_ai.return_value = (json.dumps({
        "rubric_type": "Technical",
        "dimensions": [
            {"key": "technical_correctness", "applicable": True, "rating": 3, "rationale": "Accurate HTTP basics."},
            {"key": "reasoning_problem_solving", "applicable": True, "rating": 4, "rationale": "Sound reasoning."},
            {"key": "completeness_relevance", "applicable": True, "rating": 4, "rationale": "Complete and relevant."},
            {"key": "practical_application", "applicable": True, "rating": 4, "rationale": "Good practical context."},
            {"key": "clarity_precision", "applicable": True, "rating": 4, "rationale": "Clear and concise."},
        ],
        "strengths": ["Strong HTTP fundamentals"],
        "weaknesses": ["Mention idempotency"],
        "improved_answer": "Detail safe and idempotent methods.",
        "interview_tip": "Give concrete examples.",
    }), None)
    q1 = client.post("/api/interview/answer", json={"answer": "REST models stateless resources over HTTP verbs.", "question_index": 0})
    assert q1.status_code == 200
    assert q1.get_json()["is_complete"] is False

    # Q2: unscored fallback response
    mock_granite_ai.return_value = ("unparseable non-json reply", None)
    q2 = client.post("/api/interview/answer", json={"answer": "Indexes speed up lookups using B-trees.", "question_index": 1})
    assert q2.status_code == 200
    body = q2.get_json()
    assert body["is_complete"] is True
    assert body["is_fallback"] is True
    assert body["interview_status"] == STATUS_FALLBACK
    assert body["overall_interview_score"] is None
    assert body["interview_scored_count"] == 1
    assert body["interview_unscored_count"] == 1
    assert body["interview_partial_average"] == 90
    assert body["unscored_indices"] == [1]
    assert body["workflow"]["roadmap_unlocked"] is False

    # Q1 valid feedback & score preserved; Roadmap, Coach, and Report remain locked
    with client.session_transaction() as sess:
        assert sess["interview_results"][0]["feedback"]["score"] == 9.0
        assert sess["interview_score"] is None
    # Phase 9C-B2: /roadmap renders honestly showing unassessed interview while official
    # workflow['roadmap_unlocked'] stays False and interview_score stays None.
    rm_mix = client.get("/roadmap", follow_redirects=False)
    assert rm_mix.status_code == 200
    assert "Unassessed" in rm_mix.get_data(as_text=True)
    # Career Coach stays locked (403); /report renders honest partial state (no fake readiness).
    assert client.post("/api/roadmap/chat", json={"message": "hi"}).status_code == 403
    rep_mix = client.get("/report", follow_redirects=False)
    assert rep_mix.status_code == 200
    assert 'id="partial-report-notice"' in rep_mix.get_data(as_text=True)

    # Retrying Q1 (already validly scored) must be rejected with 409
    assert client.post("/api/interview/retry-question", json={"question_index": 0}).status_code == 409

    # Retry Q2 succeeds with genuine 7/10 (ratings [3,3,2,3,3] => 280/400*10 = 7.00) -> official average 80%
    mock_granite_ai.return_value = (json.dumps({
        "rubric_type": "Technical",
        "dimensions": [
            {"key": "technical_correctness", "applicable": True, "rating": 3, "rationale": "Accurate index lookup concept."},
            {"key": "reasoning_problem_solving", "applicable": True, "rating": 3, "rationale": "Solid B-tree rationale."},
            {"key": "completeness_relevance", "applicable": True, "rating": 2, "rationale": "Omitted write overhead."},
            {"key": "practical_application", "applicable": True, "rating": 3, "rationale": "Good lookup use case."},
            {"key": "clarity_precision", "applicable": True, "rating": 3, "rationale": "Clear phrasing."},
        ],
        "strengths": ["Mentions B-trees"],
        "weaknesses": ["Discuss write overhead"],
        "improved_answer": "Explain read/write trade-offs.",
        "interview_tip": "Contrast clustered vs secondary indexes.",
    }), None)
    retry = client.post("/api/interview/retry-question", json={"question_index": 1})
    assert retry.status_code == 200
    rbody = retry.get_json()
    assert rbody["interview_status"] == STATUS_COMPLETED
    assert rbody["overall_interview_score"] == 80
    assert rbody["interview_scored_count"] == 2
    assert rbody["interview_unscored_count"] == 0
    assert rbody["unscored_indices"] == []
    assert rbody["workflow"]["roadmap_unlocked"] is True
    assert client.get("/roadmap").status_code == 200


# ---------------------------------------------------------------------------
# 3. Career Coach Strictly Requires State 6 (Current Valid Non-Fallback Roadmap)
# ---------------------------------------------------------------------------

def test_career_coach_locked_in_state5_stale_failed_and_fallback(client, mock_granite_ai):
    # State 5: Roadmap unlocked, but not generated yet -> Coach MUST be locked (403, zero AI call)
    _seed_state5(client)
    rm_html = client.get("/roadmap").get_data(as_text=True)
    assert 'id="coach-locked-note"' in rm_html
    assert 'id="coach-input"' in rm_html and "disabled" in rm_html.split('id="coach-input"')[1].split(">")[0]
    chat_s5 = client.post("/api/roadmap/chat", json={"message": "Should I learn Redis?"})
    assert chat_s5.status_code == 403
    assert chat_s5.get_json()["code"] == "prerequisite_required"
    mock_granite_ai.assert_not_called()

    # Stale, failed, and fallback roadmaps all keep Coach locked
    for status, stale, is_fb in (
        (STATUS_COMPLETED, True, False),
        (STATUS_FAILED, False, False),
        (STATUS_FALLBACK, False, True),
    ):
        with client.session_transaction() as sess:
            sess["roadmap_status"] = status
            sess["roadmap_stale"] = stale
            sess["roadmap_is_fallback"] = is_fb
            sess["overall_readiness"] = 80 if not is_fb else None
        assert client.post("/api/roadmap/chat", json={"message": "Help?"}).status_code == 403
    mock_granite_ai.assert_not_called()

    # State 6: current valid non-fallback roadmap -> Coach unlocked
    _seed_state6(client, readiness=81)
    rm_s6 = client.get("/roadmap").get_data(as_text=True)
    coach_tag = rm_s6.split('id="coach-input"')[1].split(">")[0]
    assert "disabled" not in coach_tag
    mock_granite_ai.return_value = ("Start with Redis caching basics.", None)
    chat_ok = client.post("/api/roadmap/chat", json={"message": "Should I learn Redis?"})
    assert chat_ok.status_code == 200
    assert chat_ok.get_json()["reply"] == "Start with Redis caching basics."


# ---------------------------------------------------------------------------
# 4. Safe Resume Replacement (Valid PDF + Storage Failure Preserves Progress)
# ---------------------------------------------------------------------------

def test_valid_pdf_storage_failure_preserves_all_existing_progress(client, synthetic_pdf_bytes):
    _seed_state6(client, readiness=81)
    assert client.get("/report").status_code == 200

    with patch("werkzeug.datastructures.FileStorage.save", side_effect=OSError("disk full")):
        res = client.post(
            "/api/upload",
            data={"role": "Data Scientist", "resume": (io.BytesIO(synthetic_pdf_bytes), "replacement.pdf")},
            content_type="multipart/form-data",
        )
    assert res.status_code == 500
    assert res.get_json()["status"] == "error"

    # Full previous State 6 session must remain completely intact
    with client.session_transaction() as sess:
        assert sess["target_role"] == "Backend Developer"
        assert sess["analyzed_filename"] == "resume_p1.pdf"
        assert sess["ats_score"] == 80
        assert sess["interview_score"] == 75
        assert sess["coding_score"] == 85
        assert sess["overall_readiness"] == 81
        assert sess["roadmap_status"] == STATUS_COMPLETED
    assert client.get("/report").status_code == 200


# ---------------------------------------------------------------------------
# 5. Explicit Roadmap Generation, Caching, Failure Recovery & Duplicate Guard
# ---------------------------------------------------------------------------

def test_explicit_roadmap_generation_no_auto_ai_and_duplicate_guard(app, client, mock_granite_ai):
    _seed_state5(client)

    # Opening /roadmap must NOT trigger AI generation; shows Generate My Roadmap CTA
    page = client.get("/roadmap")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'id="generate-roadmap-btn"' in html
    assert "Generate My Roadmap" in html
    assert 'id="cached-roadmap-data"' not in html
    mock_granite_ai.assert_not_called()

    # Transient failure preserves all assessments and lets user retry cleanly
    mock_granite_ai.return_value = (None, "Service temporarily unavailable.")
    fail = client.post("/api/roadmap/generate", json={})
    assert fail.status_code == 503
    retry_page = client.get("/roadmap").get_data(as_text=True)
    assert "Retry Roadmap Generation" in retry_page
    with client.session_transaction() as sess:
        assert sess["ats_score"] == 80
        assert sess["interview_score"] == 75
        assert sess["coding_score"] == 85

    # Concurrent duplicate generation returns 409 Conflict
    with client.session_transaction() as sess:
        sess["job_owner_token"] = "rm-dup-tok"
    entered = threading.Event()
    release = threading.Event()

    def slow_rm(sys_p, usr_p, **kwargs):
        entered.set()
        release.wait(timeout=2.0)
        return json.dumps({
            "overall_readiness": 83,
            "summary": "Generated once.",
            "priority_skills": ["Caching"],
            "day_30_plan": ["A"],
            "day_60_plan": ["B"],
            "day_90_plan": ["C"],
            "projects": ["P"],
            "certifications": [],
            "resources": [],
            "motivation": "Go!",
        }), None

    mock_granite_ai.side_effect = slow_rm
    out = {}

    def first_gen():
        out["first"] = client.post("/api/roadmap/generate", json={}).status_code

    t = threading.Thread(target=first_gen)
    t.start()
    assert entered.wait(timeout=1.0)

    c2 = app.test_client()
    with c2.session_transaction() as sess:
        sess["job_owner_token"] = "rm-dup-tok"
        sess["analyzed_filename"] = "resume_p1.pdf"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = STATUS_COMPLETED
        sess["ats_score"] = 80
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 75
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 85
    dup = c2.post("/api/roadmap/generate", json={})
    assert dup.status_code == 409

    release.set()
    t.join(timeout=3.0)
    assert out["first"] == 200

    # Subsequent GET /roadmap embeds cached JSON and makes ZERO extra AI calls
    calls_before = mock_granite_ai.call_count
    cached_page = client.get("/roadmap").get_data(as_text=True)
    assert 'id="cached-roadmap-data"' in cached_page
    assert "Generated once." in cached_page
    assert mock_granite_ai.call_count == calls_before


# ---------------------------------------------------------------------------
# 6. Stale Prerequisite Warning Cleanup
# ---------------------------------------------------------------------------

def test_stale_prerequisite_warning_tagged_and_suppressed_when_resolved(client):
    # Phase 9C-B2: /report is now directly accessible with honest partial state;
    # /dashboard still redirects to /upload with prereq_dashboard flash when no resume exists.
    redir = client.get("/dashboard", follow_redirects=False)
    assert redir.status_code == 302
    assert "/upload" in redir.headers.get("Location", "")

    upload_html = client.get("/upload").get_data(as_text=True)
    assert 'data-flash-prereq="dashboard"' in upload_html

    # Partial State 5 /report renders cleanly with Outdated/Unassessed readiness (no redirect)
    _seed_state5(client)
    rep_s5 = client.get("/report", follow_redirects=False)
    assert rep_s5.status_code == 200
    assert 'id="partial-report-notice"' in rep_s5.get_data(as_text=True)

    # If prerequisite is resolved (uploaded resume) before rendering /upload, stale flash is suppressed
    client.get("/dashboard", follow_redirects=False)
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "resume_" + ("a" * 32) + ".pdf"
        sess["resume_status"] = STATUS_COMPLETED
    clean_html = client.get("/upload").get_data(as_text=True)
    assert 'data-flash-prereq="dashboard"' not in clean_html

    # Frontend JS removes resolved prerequisite alerts dynamically without innerHTML
    repo_root = Path(__file__).resolve().parent.parent
    for js_file in ("roadmap.js", "interview.js", "upload.js"):
        src = (repo_root / "static" / "js" / js_file).read_text(encoding="utf-8")
        assert "data-flash-prereq" in src
        assert ".innerHTML" not in src
