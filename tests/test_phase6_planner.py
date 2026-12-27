"""
tests/test_phase6_planner.py

Comprehensive tests for AceInterview AI Phase 6:
Personalized DSA Roadmap & Career Guidance.

Covers:
- Profile (complete, partial, missing optional fields, track/availability changes, reset)
- Recommendation engine (determinism, missing-data honesty, prerequisite ordering,
  weak-topic priority, completed exclusion, no unsupported/job-ready claims)
- Roadmap & career tracks (real problem-bank linkage, honest 0-coverage future topics,
  editable tracks, weekly budget hard cap, missed-task recovery, manual progress)
- Evidence integrity (browser-local results cannot mutate server state; provenance forced
  to self_reported; AI-generated & static-review separation preserved)
- Privacy & security (per-session isolation, CSRF enforcement, extra="forbid" injection
  rejection, >24h expiration cleanup, zero AI/LLM calls, zero reference-solution leak)
"""

from datetime import date
import json
import time

from services.roadmap_planner import CAREER_TRACKS, build_planner_state


def _seed_assessed_session(client, *, role="Backend Developer", ats=82, interview=76, coding=84):
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "resume_abc.pdf"
        sess["analyzed_filename"] = "resume_abc.pdf"
        sess["analyzed_role"] = role
        sess["target_role"] = role
        sess["resume_status"] = "completed"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = ats
        sess["technical_skills"] = ["Python", "SQL"]
        sess["missing_skills"] = ["Sliding Window", "Caching"]
        sess["interview_status"] = "completed"
        sess["interview_score"] = interview
        sess["coding_status"] = "completed"
        sess["coding_score"] = coding
        sess["roadmap_status"] = "completed"
        sess["roadmap_stale"] = False
        sess["overall_readiness"] = 81


def test_fresh_session_gets_useful_planner_without_resume_or_ai(client, mock_granite_ai):
    redir = client.get("/planner", follow_redirects=False)
    assert redir.status_code == 302
    assert redir.headers.get("Location", "").endswith("/roadmap#study-planner")
    page = client.get("/planner", follow_redirects=True)
    assert page.status_code == 200
    assert b"Preparation Workspace" in page.data
    assert b"Study Schedule" in page.data

    res = client.get("/api/planner/state")
    assert res.status_code == 200
    body = res.get_json()
    assert body["status"] == "success"
    data = body["data"]
    assert data["ai_provider_called"] is False
    assert data["zero_cost"] is True
    assert data["recommendations"]["readiness_score"] is None
    assert data["recommendations"]["claims_job_ready"] is False
    assert len(data["recommendations"]["top_next_actions"]) == 3
    assert len(data["recommendations"]["missing_inputs"]) >= 3
    assert data["problem_bank_summary"]["total_verified"] == 12
    assert data["evidence_summary"]["server_verified_dsa_grading"]["available"] is False
    mock_granite_ai.assert_not_called()


def test_profile_complete_partial_change_track_availability_and_reset(client, mock_granite_ai):
    # Partial profile (only weekly hours)
    r1 = client.post("/api/planner/profile", json={"weekly_hours": 4})
    assert r1.status_code == 200
    d1 = r1.get_json()["data"]
    assert d1["profile"]["weekly_hours"] == 4
    assert d1["profile"]["field_provenance"]["weekly_hours"] == "user_provided"
    assert d1["weekly_plan"]["allocated_minutes"] <= 240

    # Complete profile update
    r2 = client.post("/api/planner/profile", json={
        "target_track": "quantitative_developer",
        "primary_language": "cpp",
        "experience_level": "beginner",
        "strengths": ["Arrays"],
        "weak_topics": ["Dynamic Programming"],
        "weekly_hours": 10,
        "intensity": "focused",
        "target_date": "2027-01-20",
    })
    assert r2.status_code == 200
    d2 = r2.get_json()["data"]
    assert d2["profile"]["target_track"] == "quantitative_developer"
    assert d2["career_track"]["label"] == "Quantitative Developer"
    assert d2["profile"]["primary_language"] == "cpp"
    assert d2["profile"]["experience_level"] == "beginner"
    assert d2["weekly_plan"]["within_budget"] is True
    assert d2["weekly_plan"]["allocated_minutes"] <= 600

    # Reset preferences only
    r3 = client.post("/api/planner/reset", json={"scope": "profile"})
    assert r3.status_code == 200
    d3 = r3.get_json()["data"]
    assert d3["profile"]["target_track"] == "software_engineer"
    assert d3["profile"]["field_provenance"]["weekly_hours"] == "default_assumption"
    mock_granite_ai.assert_not_called()


def test_recommendation_determinism_prerequisites_weak_priority_and_exclusion():
    stored = {
        "profile": {
            "target_track": "backend_engineer",
            "weak_topics": ["Dynamic Programming", "Hash Maps"],
            "strengths": ["Arrays"],
            "weekly_hours": 6,
            "intensity": "balanced",
            "target_date": "2027-01-10",
        },
        "progress": {},
        "recommendation_actions": {},
    }
    summary = {
        "resume_status": "completed",
        "resume_is_fallback": False,
        "resume_score_is_fallback": False,
        "ats_score": 80,
        "target_role": "Backend Engineer",
        "technical_skills": ["Python"],
        "missing_skills": ["Sliding Window"],
    }
    a = build_planner_state(stored, summary, today=date(2026, 12, 26))
    b = build_planner_state(stored, summary, today=date(2026, 12, 26))
    assert a == b  # Byte-for-byte deterministic

    # Unmet prerequisite penalty keeps DP behind ready foundations
    dp_node = next(x for x in a["dsa_roadmap"] if x["id"] == "dsa_dynamic_programming")
    assert "dsa_binary_search" in dp_node["prerequisites"]
    top_ids = [x["id"] for x in a["recommendations"]["top_next_actions"]]
    assert "dsa_dynamic_programming" not in top_ids
    # Arrays was declared as a strength (-15), so ready track items (+45) rank ahead of it (+40)
    assert top_ids == ["track_be_apis", "track_be_db", "track_be_dsa"]

    # Without declaring Arrays as a strength, urgent foundational Arrays & Strings (+55) rises to #1
    stored_no_strength = {**stored, "profile": {**stored["profile"], "strengths": []}}
    ns = build_planner_state(stored_no_strength, summary, today=date(2026, 12, 26))
    assert ns["recommendations"]["top_next_actions"][0]["id"] == "dsa_arrays_strings"

    # Complete Arrays & Binary Search -> DP prerequisites now satisfied, completed excluded!
    stored["progress"] = {
        "dsa_arrays_strings": {"status": "self_reported_complete", "provenance": "self_reported"},
        "dsa_binary_search": {"status": "self_reported_complete", "provenance": "self_reported"},
    }
    c = build_planner_state(stored, summary, today=date(2026, 12, 26))
    top_c = [x["id"] for x in c["recommendations"]["top_next_actions"]]
    assert "dsa_arrays_strings" not in top_c
    assert "dsa_binary_search" not in top_c
    assert "dsa_dynamic_programming" in top_c
    dp_rec = next(x for x in c["recommendations"]["top_next_actions"] if x["id"] == "dsa_dynamic_programming")
    assert "Dynamic Programming" in dp_rec["reason"]
    assert any(s["source"] == "user_provided" for s in dp_rec["signals"])


def test_dsa_honest_bank_coverage_and_no_reference_solution_leak(client):
    res = client.get("/api/planner/state")
    assert res.status_code == 200
    raw_text = res.get_data(as_text=True)
    assert "reference_solution" not in raw_text
    assert "hidden_tests" not in raw_text
    assert "solution.py" not in raw_text

    dsa = res.get_json()["data"]["dsa_roadmap"]
    # Stage 5 future topics explicitly have 0 curated problems (never fabricated)
    trees = next(x for x in dsa if x["id"] == "dsa_trees_recursion")
    assert trees["coverage_status"] == "insufficient_bank_coverage"
    assert trees["recommended_problems"] == []
    assert "0 exercises" in trees["coverage_note"]

    # Verified topics reference only real curated_verified bank problems
    sw = next(x for x in dsa if x["id"] == "dsa_sliding_window")
    sw_ids = {p["problem_id"] for p in sw["recommended_problems"]}
    assert sw_ids == {"p06-longest-distinct-segment", "p10-min-covering-window"}
    assert all(p["provenance"] == "curated_verified" for p in sw["recommended_problems"])


def test_career_tracks_all_five_exist_and_are_editable(client):
    assert set(CAREER_TRACKS.keys()) == {
        "software_engineer",
        "backend_engineer",
        "ai_ml_engineer",
        "quantitative_developer",
        "swe_internship",
    }

    # Add custom skill
    add_res = client.post("/api/planner/track/skill", json={
        "track_id": "backend_engineer",
        "action": "add",
        "title": "Message Queues & Event Streams",
        "why_it_matters": "Decouples background jobs cleanly.",
        "estimated_hours": 4,
    })
    assert add_res.status_code == 200
    client.post("/api/planner/profile", json={"target_track": "backend_engineer"})
    state = client.get("/api/planner/state").get_json()["data"]
    assert any(s["title"] == "Message Queues & Event Streams" and s["is_custom"] for s in state["career_track"]["skills"])

    # Hide default skill & restore it
    h = client.post("/api/planner/track/skill", json={
        "track_id": "backend_engineer",
        "action": "hide_default",
        "skill_id": "track_be_caching",
    })
    assert h.status_code == 200
    st_h = h.get_json()["data"]
    assert not any(s["id"] == "track_be_caching" for s in st_h["career_track"]["skills"])
    assert any(x["id"] == "track_be_caching" for x in st_h["career_track"]["hidden_defaults"])

    rst = client.post("/api/planner/track/skill", json={"track_id": "backend_engineer", "action": "reset_track"})
    assert rst.status_code == 200
    st_r = rst.get_json()["data"]
    assert any(s["id"] == "track_be_caching" for s in st_r["career_track"]["skills"])
    assert not any(s["is_custom"] for s in st_r["career_track"]["skills"])


def test_weekly_planner_budget_and_missed_task_recovery(client):
    client.post("/api/planner/profile", json={"weekly_hours": 4, "intensity": "light"})
    client.post("/api/planner/progress", json={"item_id": "dsa_arrays_strings", "status": "self_reported_complete"})
    client.post("/api/planner/recommendation/action", json={"item_id": "dsa_hash_maps", "action": "postpone", "reason": "Busy week"})

    light_res = client.post("/api/planner/plan/regenerate", json={"strategy": "keep_light"})
    assert light_res.status_code == 200
    wp = light_res.get_json()["data"]["weekly_plan"]
    assert wp["within_budget"] is True
    assert wp["budget_minutes"] == 180  # 75% of 240 min
    assert wp["allocated_minutes"] <= 180
    assert any(x["id"] == "dsa_arrays_strings" for x in wp["completed_tasks"])
    assert any(x["id"] == "dsa_hash_maps" for x in wp["missed_or_postponed_tasks"])
    assert not any(x["id"] == "dsa_hash_maps" for x in wp["this_week_goals"])

    # Restoring postponed items moves them back without erasing completed tasks
    restore_res = client.post("/api/planner/plan/regenerate", json={"strategy": "restore_postponed"})
    assert restore_res.status_code == 200
    wp2 = restore_res.get_json()["data"]["weekly_plan"]
    assert any(x["id"] == "dsa_arrays_strings" for x in wp2["completed_tasks"])
    assert wp2["missed_or_postponed_tasks"] == []


def test_evidence_integrity_rejects_spoofed_provenance_and_never_mutates_scores(client):
    _seed_assessed_session(client, role="Backend Developer", ats=82, interview=76, coding=84)

    # Attempt to spoof server_verified provenance or inject score fields
    bad1 = client.post("/api/planner/progress", json={
        "item_id": "dsa_arrays_strings",
        "status": "self_reported_complete",
        "provenance": "server_verified",
    })
    assert bad1.status_code == 400

    bad2 = client.post("/api/planner/progress", json={
        "item_id": "dsa_arrays_strings",
        "status": "self_reported_complete",
        "coding_score": 100,
    })
    assert bad2.status_code == 400

    bad3 = client.post("/api/planner/profile", json={
        "ats_score": 100,
        "browser_local_passed": 7,
    })
    assert bad3.status_code == 400

    # Valid self-reported completion keeps provenance='self_reported' and leaves official scores intact
    ok = client.post("/api/planner/progress", json={"item_id": "dsa_arrays_strings", "status": "self_reported_complete"})
    assert ok.status_code == 200
    data = ok.get_json()["data"]
    node = next(x for x in data["dsa_roadmap"] if x["id"] == "dsa_arrays_strings")
    assert node["status"] == "self_reported_complete"
    assert node["status_provenance"] == "self_reported"
    assert data["evidence_summary"]["coding_static_review"]["score"] == 84
    assert "NOT hidden-test execution" in data["evidence_summary"]["coding_static_review"]["label"]
    assert data["evidence_summary"]["browser_local_practice"]["server_trusted"] is False

    # Resetting all planner data does NOT touch official assessment scores
    client.post("/api/planner/reset", json={"scope": "all"})
    with client.session_transaction() as sess:
        assert sess["ats_score"] == 82
        assert sess["interview_score"] == 76
        assert sess["coding_score"] == 84
        assert sess["overall_readiness"] == 81


def test_session_isolation_expiration_and_csrf_protection(app, client):
    client_b = app.test_client()

    client.post("/api/planner/profile", json={"target_track": "ai_ml_engineer", "weak_topics": ["BFS"]})
    client.post("/api/planner/progress", json={"item_id": "dsa_arrays_strings", "status": "in_progress"})

    # Client B must NOT see Client A's planner data
    b_state = client_b.get("/api/planner/state").get_json()["data"]
    assert b_state["profile"]["target_track"] == "software_engineer"
    assert b_state["profile"]["user_weak_topics"] == []
    assert b_state["progress_summary"]["dsa_self_reported_complete"] == 0
    b_arrays = next(x for x in b_state["dsa_roadmap"] if x["id"] == "dsa_arrays_strings")
    assert b_arrays["status"] == "not_started"

    # Session expiration (>24h) clears planner_state
    with client.session_transaction() as sess:
        sess["pipeline_start_time"] = time.time() - (25 * 3600)
    expired = client.get("/api/planner/state").get_json()["data"]
    assert expired["profile"]["target_track"] == "software_engineer"
    assert expired["profile"]["user_weak_topics"] == []

    # CSRF protection enforced when WTF_CSRF_ENABLED=True
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        csrf_client = app.test_client()
        blocked = csrf_client.post("/api/planner/profile", json={"weekly_hours": 8})
        assert blocked.status_code == 400
    finally:
        app.config["WTF_CSRF_ENABLED"] = False


def test_invalid_inputs_and_existing_navbar_lock_count_preserved(client):
    assert client.post("/api/planner/progress", json={"item_id": "does_not_exist", "status": "in_progress"}).status_code == 404
    assert client.post("/api/planner/profile", json={"weekly_hours": 99}).status_code == 400
    assert client.post("/api/planner/profile", json={"target_date": "not-a-date"}).status_code == 400
    assert client.post("/api/planner/profile", data="bad", content_type="application/json").status_code == 400
    assert client.post("/api/planner/recommendation/action", json={"item_id": "unknown_id", "action": "dismiss"}).status_code == 404

    # Phase 9D: Fresh /upload navbar exposes free non-blocking links (zero locked spans)
    # and routes Study Planner into the unified Preparation Workspace (/roadmap).
    upload_html = client.get("/upload").get_data(as_text=True)
    nav_html = upload_html.split("</nav>")[0]
    assert upload_html.count('aria-disabled="true"') == 0
    assert 'href="/roadmap"' in nav_html
    assert 'href="/planner"' not in nav_html
    assert 'data-action="start-fresh-opportunity"' in upload_html
