"""
tests/test_phase7_progress_report.py

Comprehensive tests for AceInterview AI Phase 7:
Professional Evaluation Report & Evidence-Based Progress Review.

Covers:
- Data provenance matrix & category labeling
- Fresh session, resume-only, interview-only, coding-practice-only, planner-partial,
  complete assessed session, and expired session
- Score integrity (no fabrication, no zero-fill, no composite readiness score,
  no percentiles, no false historical trends, read-only session guarantee)
- Security & privacy (session isolation, XSS-safe rendering, no raw contact/source/
  code/solution/token leakage, zero AI/LLM calls)
- Export / print markers & preservation of existing `/report` + navbar locks
"""

import time

from services.progress_report import build_progress_report


def _seed_full_session(client):
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "private_user_resume_secretname.pdf"
        sess["analyzed_filename"] = "private_user_resume_secretname.pdf"
        sess["analyzed_role"] = "Backend Developer"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = 84
        sess["rubric_version"] = "role-v1.2"
        sess["scoring_engine_version"] = "ats-det-v1.2"
        sess["technical_skills"] = ["Python", "SQL", "Flask"]
        sess["missing_skills"] = ["Sliding Window", "Caching"]
        sess["strengths"] = ["Clean API modeling"]
        sess["improvements"] = ["Add database indexing details"]
        sess["candidate_profile"] = {
            "email": "PRIVATE_EMAIL@EXAMPLE.COM",
            "phone": "555-999-0000",
            "programming_languages": [{"name": "Python"}, {"name": "SQL"}],
            "frameworks": [{"name": "Flask"}],
            "projects": [{"title": "Ledger API"}],
            "experience": [],
            "education": [{"degree": "B.Tech"}],
            "certifications": [],
        }
        sess["interview_status"] = "completed"
        sess["interview_score"] = 78
        sess["interview_questions"] = [{"id": 1, "category": "Technical", "difficulty": "Medium", "question": "Explain transactions?"}]
        sess["interview_results"] = [
            {
                "question_index": 0,
                "question": "Explain transactions?",
                "answer": "RAW_TRANSCRIPT_SHOULD_NOT_APPEAR",
                "is_fallback": False,
                "score_is_fallback": False,
                "feedback": {
                    "strengths": ["Clear ACID explanation"],
                    "weaknesses": ["Missed isolation levels"],
                    "interview_tip": "Compare Read Committed vs Serializable.",
                },
            }
        ]
        sess["interview_metadata"] = {"completed_at": 1766700000.0}
        sess["coding_status"] = "completed"
        sess["coding_score"] = 82
        sess["last_language"] = "python"
        sess["last_code"] = "SECRET_SUBMITTED_SOURCE_CODE_12345"
        sess["active_problem"] = {"title": "Count Subarrays", "provenance": "curated_verified"}
        sess["coding_metadata"] = {"provenance": "curated_verified", "submitted_at": 1766701000.0}
        sess["last_review"] = {
            "logic_score": 32,
            "syntax_score": 18,
            "readability_score": 12,
            "complexity_score": 12,
            "edge_cases_score": 8,
            "time_complexity": "O(n)",
            "space_complexity": "O(n)",
            "improvements": ["Handle empty input explicitly"],
            "is_fallback": False,
            "score_is_fallback": False,
        }
        sess["planner_state"] = {
            "schema_version": "1.0",
            "profile": {
                "target_track": "backend_engineer",
                "primary_language": "python",
                "experience_level": "intermediate",
                "strengths": ["Arrays"],
                "weak_topics": ["Dynamic Programming"],
                "weekly_hours": 6,
                "intensity": "balanced",
            },
            "progress": {
                "dsa_arrays_strings": {"status": "self_reported_complete", "provenance": "self_reported"},
                "dsa_prefix_sums": {"status": "in_progress", "provenance": "self_reported"},
                "dsa_sliding_window": {"status": "needs_revision", "provenance": "self_reported"},
            },
            "updated_at": "2026-12-26T15:00:00+00:00",
        }


def test_fresh_session_no_zero_fill_no_composite_no_ai(client, mock_granite_ai):
    redir = client.get("/progress-report", follow_redirects=False)
    assert redir.status_code == 302
    assert redir.headers.get("Location", "").endswith("/report")
    page = client.get("/progress-report", follow_redirects=True)
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert "Evidence-Based Preparation Progress Review" in html
    assert "Server-verified DSA assessment: Not available" in html
    assert "Browser-local practice" in html
    assert "print-report-btn" in html
    assert "download-report-btn" in html
    assert "Not calculated" in html

    data = client.get("/api/progress-report").get_json()["data"]
    assert data["ai_provider_called"] is False
    assert data["zero_cost"] is True
    assert data["composite_readiness_score"] is None
    assert data["percentile_ranking"] is None
    assert data["is_certified"] is False
    assert data["is_digitally_signed"] is False
    assert data["freshness"]["persists_historical_trends"] is False
    assert data["resume_evaluation"]["score"] is None
    assert data["interview_evaluation"]["score"] is None
    assert data["coding_and_dsa"]["ai_static_review"]["score"] is None
    assert data["coding_and_dsa"]["server_verified_dsa_assessment"]["available"] is False
    # Missing assessments must be "Not assessed", never claimed weak
    assert any(r["status"] == "Not assessed" for r in data["skill_gap_analysis"])
    mock_granite_ai.assert_not_called()


def test_partial_sessions_resume_only_interview_only_and_planner_partial(client):
    # Resume only (no interview, no coding)
    with client.session_transaction() as sess:
        sess["resume_status"] = "completed"
        sess["ats_score"] = 75
        sess["technical_skills"] = ["Python"]
        sess["missing_skills"] = ["Prefix Sum"]
    r1 = client.get("/api/progress-report").get_json()["data"]
    assert r1["resume_evaluation"]["score"] == 75
    assert r1["interview_evaluation"]["available"] is False
    assert r1["interview_evaluation"]["score"] is None
    assert r1["coding_and_dsa"]["ai_static_review"]["score"] is None

    # Interview only + partial planner (fresh client via new transaction)
    with client.session_transaction() as sess:
        sess.clear()
        sess["interview_status"] = "completed"
        sess["interview_score"] = 68
        sess["planner_state"] = {
            "schema_version": "1.0",
            "profile": {"target_track": "ai_ml_engineer"},
            "progress": {"dsa_hash_maps": {"status": "in_progress", "provenance": "self_reported"}},
        }
    r2 = client.get("/api/progress-report").get_json()["data"]
    assert r2["resume_evaluation"]["available"] is False
    assert r2["interview_evaluation"]["score"] == 68
    assert r2["roadmap_progress"]["track_label"] == "AI/ML Engineer"
    assert "Hash Maps & Frequency Counting" in r2["roadmap_progress"]["dsa_in_progress"]


def test_full_session_read_only_provenance_and_no_sensitive_leaks(client, mock_granite_ai):
    _seed_full_session(client)
    res = client.get("/api/progress-report")
    assert res.status_code == 200
    raw = res.get_data(as_text=True)
    data = res.get_json()["data"]

    # Zero leakage of PII, raw transcript, raw source code, uploaded filename, hidden tests, or ref solutions
    for forbidden in (
        "PRIVATE_EMAIL@EXAMPLE.COM",
        "555-999-0000",
        "RAW_TRANSCRIPT_SHOULD_NOT_APPEAR",
        "SECRET_SUBMITTED_SOURCE_CODE_12345",
        "private_user_resume_secretname.pdf",
        "reference_solution",
        "hidden_tests",
        "solution.py",
    ):
        assert forbidden not in raw, f"Sensitive data leaked: {forbidden}"

    # Verify exact provenance labels preserved
    assert data["resume_evaluation"]["score"] == 84
    assert data["resume_evaluation"]["rubric_version"] == "role-v1.2"
    assert data["resume_evaluation"]["coverage_counts"]["Projects"] == 1
    assert data["interview_evaluation"]["score"] == 78
    assert data["interview_evaluation"]["score_provenance"] == "ai_evaluated"
    assert "Missed isolation levels" in data["interview_evaluation"]["weaknesses"]
    assert data["coding_and_dsa"]["ai_static_review"]["score"] == 82
    assert data["coding_and_dsa"]["ai_static_review"]["score_provenance"] == "ai_static_review"
    assert data["coding_and_dsa"]["browser_local_practice"]["server_trusted"] is False
    assert data["coding_and_dsa"]["server_verified_dsa_assessment"]["available"] is False
    assert data["roadmap_progress"]["provenance"] == "self_reported"
    assert data["roadmap_progress"]["dsa_self_reported_complete"] == 1
    assert data["composite_readiness_score"] is None
    assert len(data["provenance_matrix"]) == 8

    # Strictly read-only: official scores & states remain unchanged
    with client.session_transaction() as sess:
        assert sess["ats_score"] == 84
        assert sess["interview_score"] == 78
        assert sess["coding_score"] == 82
        assert sess["coding_status"] == "completed"
    mock_granite_ai.assert_not_called()


def test_session_isolation_expiration_and_xss_escaping(app, client):
    with client.session_transaction() as sess:
        sess["planner_state"] = {
            "schema_version": "1.0",
            "profile": {
                "target_track": "software_engineer",
                "strengths": ["<script>alert('xss')</script>"],
            },
            "progress": {},
        }
    html = client.get("/progress-report", follow_redirects=True).get_data(as_text=True)
    assert "<script>alert('xss')</script>" not in html
    assert "&lt;script&gt;" in html

    # Second session sees clean empty state (no cross-user leak)
    client_b = app.test_client()
    b_data = client_b.get("/api/progress-report").get_json()["data"]
    assert b_data["executive_summary"]["strengths"] == []

    # Expired session (>24h) resets cleanly
    with client.session_transaction() as sess:
        sess["pipeline_start_time"] = time.time() - (25 * 3600)
    exp = client.get("/api/progress-report").get_json()["data"]
    assert exp["executive_summary"]["strengths"] == []


def test_existing_report_and_navbar_locks_preserved(client):
    # Phase 9D: Fresh /upload navbar exposes consolidated non-blocking navigation links (zero lock spans)
    upload_html = client.get("/upload").get_data(as_text=True)
    nav_html = upload_html.split("</nav>")[0]
    assert upload_html.count('aria-disabled="true"') == 0
    assert 'href="/report"' in nav_html
    assert 'href="/progress-report"' not in nav_html

    # Consolidated /report is accessible on fresh session with honest unassessed states
    fresh_rep = client.get("/report", follow_redirects=False)
    assert fresh_rep.status_code == 200
    assert "Skipped / Unassessed" in fresh_rep.get_data(as_text=True)

    # Consolidated /report renders cleanly with print button and direct HTML download link
    with client.session_transaction() as sess:
        sess["target_role"] = "Software Engineer"
        sess["ats_score"] = 85
        sess["interview_score"] = 80
        sess["coding_score"] = 90
        sess["overall_readiness"] = 85
    rep = client.get("/report")
    assert rep.status_code == 200
    rep_html = rep.get_data(as_text=True)
    assert 'id="print-report-btn"' in rep_html
    assert 'id="download-report-btn"' in rep_html
    assert 'href="/report/download"' in rep_html
    assert "Assessment Coverage" in rep_html
    assert "3/3 stages" in rep_html
    assert "AI-Estimated Readiness" not in rep_html


def test_report_builder_deterministic_unit():
    from datetime import datetime, timezone
    now = datetime(2026, 12, 26, 15, 30, 0, tzinfo=timezone.utc)
    a = build_progress_report({}, {}, now_utc=now)
    b = build_progress_report({}, {}, now_utc=now)
    assert a == b
