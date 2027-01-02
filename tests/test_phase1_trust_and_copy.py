"""
Phase 1 regression tests: trust, honesty, internal-code removal, footer copy,
readiness-estimate removal, and browser-local schedule date computation.
"""

import json
import subprocess
from pathlib import Path

from services.roadmap_planner import build_planner_state

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_no_internal_codes_or_all_rights_reserved_in_visible_html(app, client, monkeypatch):
    monkeypatch.delenv("WATSONX_API_KEY", raising=False)
    monkeypatch.delenv("WATSONX_PROJECT_ID", raising=False)
    app.config["CODE_RUNNER_ORIGIN"] = ""

    # Landing, upload, interview, coding, roadmap, report, download
    for route in ("/", "/upload", "/interview", "/coding", "/roadmap", "/report", "/report/download"):
        resp = client.get(route)
        assert resp.status_code == 200, route
        html = resp.get_data(as_text=True)
        for forbidden in (
            "All rights reserved",
            "CODE_RUNNER_ORIGIN",
            "ai_not_configured",
            "AI-Estimated Readiness",
            "AI-estimated readiness",
            "Interview Readiness Estimate",
            "Resume Baseline:",
        ):
            assert forbidden not in html, f"{forbidden!r} leaked on {route}"

    # Verify exact plain-language runner-unavailable wording on /coding
    coding_html = client.get("/coding").get_data(as_text=True)
    assert "Browser code execution is currently unavailable. You can still explore problems and hints." in coding_html
    assert "curated_verified" not in coding_html
    assert "user_defined" not in coding_html


def test_dashboard_hides_legacy_resume_predicted_interview_score(client):
    safe_fn = "resume_" + "1" * 32 + ".pdf"
    with client.session_transaction() as sess:
        sess["analyzed_filename"] = safe_fn
        sess["uploaded_filename"] = safe_fn
        sess["analyzed_role"] = "Backend Developer"
        sess["uploaded_role"] = "Backend Developer"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 78
        # Legacy resume-predicted interview estimate (no real interview completed)
        sess["resume_predicted_interview_score"] = 66
        sess["interview_score"] = None
        sess["interview_status"] = "not_attempted"

    dash_resp = client.get("/dashboard")
    assert dash_resp.status_code == 200
    dash = dash_resp.get_data(as_text=True)
    assert "Mock Interview Performance" in dash
    assert "Interview Readiness Estimate" not in dash
    assert "Legacy resume estimate" not in dash
    assert "Pending" in dash

    rep = client.get("/report").get_data(as_text=True)
    assert "Resume Baseline:" not in rep
    assert "Assessment Coverage" in rep
    assert "1/3 stages" in rep


def test_roadmap_and_report_show_coverage_not_llm_readiness(client):
    with client.session_transaction() as sess:
        sess["target_role"] = "Software Engineer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 80
        sess["interview_status"] = "completed"
        sess["interview_score"] = 70
        sess["coding_status"] = "not_attempted"
        sess["coding_score"] = None
        sess["roadmap_status"] = "completed"
        sess["roadmap_stale"] = False
        sess["overall_readiness"] = 99  # LLM-invented value must NOT be shown

    rm = client.get("/roadmap").get_data(as_text=True)
    assert "Assessment Coverage" in rm
    assert '<span id="rm-readiness">2/3 stages</span>' in rm
    assert "99%" not in rm

    rep = client.get("/report").get_data(as_text=True)
    assert "Assessment Coverage" in rep
    assert "2/3 stages" in rep
    assert "99%" not in rep
    assert "Assessment Average" in rep and "75%" in rep

    dl = client.get("/report/download").get_data(as_text=True)
    assert "Assessment Coverage" in dl
    assert "2/3 stages" in dl
    assert "99%" not in dl
    assert "AI-Estimated Readiness" not in dl


def test_planner_backend_removes_hardcoded_monday_and_ui_leak_text():
    state = build_planner_state({}, {"target_role": "Software Engineer"})
    goals = state["weekly_plan"]["this_week_goals"]
    assert goals
    for idx, g in enumerate(goals):
        assert g["session_index"] == idx
        assert g["day"] == f"Session {idx + 1}"
        assert g["day"] not in ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

    for item in state["dsa_roadmap"]:
        assert "user_defined" not in item["suggested_practice"]
        assert "curated_verified" not in item["suggested_practice"]
        assert "p01-" not in item["recommended_next_action"]
        # Backend JSON provenance contract stays intact
        for prob in item["recommended_problems"]:
            assert prob["provenance"] == "curated_verified"
            assert prob["problem_id"]


def test_planner_local_schedule_dates_and_labels_node():
    planner_local = (REPO_ROOT / "static" / "js" / "planner_local.js").resolve().as_uri()
    recovery = (REPO_ROOT / "static" / "js" / "practice_recovery.js").resolve().as_uri()
    script = f"""
import {{ buildLocalScheduleDates, formatProvenanceLabel }} from {json.dumps(planner_local)};
import {{ buildRecoveryGuidance }} from {json.dumps(recovery)};

const thursday = new Date(2026, 11, 31, 14, 0, 0); // Thu Dec 31, 2026 local
const thuSlots = buildLocalScheduleDates(5, thursday, 'balanced', 'en-US');

const sunday = new Date(2027, 0, 3, 9, 0, 0); // Sun Jan 3, 2027 local
const sunSlots = buildLocalScheduleDates(4, sunday, 'light', 'en-US');

const dstDay = new Date(2026, 2, 7, 23, 30, 0); // Sat Mar 7, 2026 local
const dstSlots = buildLocalScheduleDates(3, dstDay, 'focused', 'en-US');

const recMissing = buildRecoveryGuidance('origin_missing', {{ language: 'python' }});

console.log(JSON.stringify({{
  currLabel: formatProvenanceLabel('curriculum_graph'),
  thuSlots,
  sunSlots,
  dstSlots,
  zero: buildLocalScheduleDates(0, thursday, 'balanced', 'en-US'),
  recMessage: recMissing.message,
}}));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    out = json.loads(proc.stdout)
    assert out["currLabel"] == "Skill prerequisite order"
    assert out["zero"] == []
    assert "CODE_RUNNER_ORIGIN" not in out["recMessage"]
    assert "Browser code execution is currently unavailable." in out["recMessage"]

    # Thursday Dec 31, 2026 -> slot 0 is Thu (Today), slot 1 rolls over to Fri Jan 1, 2027
    thu = out["thuSlots"]
    assert len(thu) == 5
    assert thu[0]["weekday"] == "Thu"
    assert thu[0]["isToday"] is True
    assert thu[0]["localDateKey"] == "2026-12-31"
    assert thu[1]["weekday"] == "Fri"
    assert thu[1]["isToday"] is False
    assert thu[1]["localDateKey"] == "2027-01-01"
    assert all(not s["isToday"] for s in thu[1:])

    # Sunday Jan 3, 2027 -> slot 0 is Sun (Today), light offsets [0, 2, 4, 5]
    sun = out["sunSlots"]
    assert [s["localDateKey"] for s in sun] == [
        "2027-01-03",
        "2027-01-05",
        "2027-01-07",
        "2027-01-08",
    ]
    assert sun[0]["weekday"] == "Sun" and sun[0]["isToday"] is True

    # Local calendar arithmetic stays exact across DST boundary date
    assert [s["localDateKey"] for s in out["dstSlots"]] == [
        "2026-03-07",
        "2026-03-08",
        "2026-03-09",
    ]
