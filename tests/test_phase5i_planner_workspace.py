"""Comprehensive regression tests for Phase 5I/5J Preparation Plan (/roadmap)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

from services.roadmap_planner import CAREER_TRACKS
from utils.session_manager import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    STATUS_FALLBACK,
)

REPO = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO / rel).read_text(encoding="utf-8")


def _node_cmd():
    return shutil.which("node") or shutil.which("node.exe")


def _seed_stages(client, *, ats=82, interview=74, coding=80):
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "resume_5j.pdf"
        sess["analyzed_filename"] = "resume_5j.pdf"
        sess["analyzed_role"] = "Backend Developer"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = STATUS_COMPLETED if ats is not None else "not_attempted"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = ats
        sess["technical_skills"] = ["Python", "SQL"] if ats is not None else []
        sess["missing_skills"] = ["Sliding Window", "Caching"] if ats is not None else []
        sess["interview_status"] = STATUS_COMPLETED if interview is not None else "not_attempted"
        sess["interview_score"] = interview
        sess["coding_status"] = STATUS_COMPLETED if coding is not None else "not_attempted"
        sess["coding_score"] = coding


def _seed_valid_roadmap(client, *, stale=False, readiness=79, summary="Valid prior roadmap.", cache_key="old-key"):
    with client.session_transaction() as sess:
        sess["roadmap_status"] = STATUS_COMPLETED
        sess["roadmap_stale"] = stale
        sess["roadmap_is_fallback"] = False
        sess["roadmap_is_partial"] = False
        sess["overall_readiness"] = readiness
        sess["roadmap_cache_key"] = cache_key
        sess["roadmap_data"] = {
            "overall_readiness": readiness,
            "summary": summary,
            "priority_skills": ["Caching"],
            "day_30_plan": ["Review TTL"],
            "day_60_plan": ["Add Redis"],
            "day_90_plan": ["Mock interviews"],
            "projects": ["Rate-limited API"],
            "certifications": [],
            "resources": ["DDIA"],
            "motivation": "Keep steady.",
        }


# ---------------------------------------------------------------------------
# D1: Partial stage average presentation & zero invented readiness
# ---------------------------------------------------------------------------

def test_d1_partial_stage_avg_and_full_avg_labels(client):
    # 0/3 stages -> Stage Avg / Unassessed
    html_empty = client.get("/roadmap").get_data(as_text=True)
    assert html_empty.count("<h1 ") == 1
    assert "Stage Avg" in html_empty
    assert "Partial Stage Avg" not in html_empty
    assert "Unassessed" in html_empty

    # 1/3 stages -> Partial Stage Avg (1/3)
    _seed_stages(client, ats=78, interview=None, coding=None)
    html_1 = client.get("/roadmap").get_data(as_text=True)
    assert "Partial Stage Avg (1/3)" in html_1
    assert "78%" in html_1
    assert "Partial Assessment Average (1/3):" in html_1

    # 2/3 stages -> Partial Stage Avg (2/3)
    _seed_stages(client, ats=80, interview=70, coding=None)
    html_2 = client.get("/roadmap").get_data(as_text=True)
    assert "Partial Stage Avg (2/3)" in html_2
    assert "75%" in html_2

    # 3/3 stages -> Assessment Average (ordinary wording)
    _seed_stages(client, ats=82, interview=74, coding=80)
    html_3 = client.get("/roadmap").get_data(as_text=True)
    assert "Partial Stage Avg" not in html_3
    assert "Assessment Average" in html_3
    assert "include official readiness" not in html_3


# ---------------------------------------------------------------------------
# D2: Preserve prior valid AI roadmap on failed / fallback / malformed regen
# ---------------------------------------------------------------------------

def test_d2_provider_error_preserves_valid_roadmap(client, mock_granite_ai):
    _seed_stages(client)
    _seed_valid_roadmap(client, stale=False, readiness=79, summary="Valid prior roadmap.", cache_key="stale-cache-key")
    mock_granite_ai.return_value = (None, "Provider timeout")

    res = client.post("/api/roadmap/generate", json={})
    assert res.status_code == 503
    with client.session_transaction() as sess:
        assert sess["roadmap_status"] == STATUS_COMPLETED
        assert sess["roadmap_stale"] is False
        assert sess["roadmap_is_fallback"] is False
        assert sess["overall_readiness"] == 79
        assert sess["roadmap_data"]["summary"] == "Valid prior roadmap."
        assert sess["roadmap_cache_key"] == "stale-cache-key"


def test_d2_fallback_and_malformed_preserve_valid_roadmap(client, mock_granite_ai):
    _seed_stages(client)
    _seed_valid_roadmap(client, stale=False, readiness=79, summary="Valid prior roadmap.", cache_key="old-key")

    # Malformed non-JSON AI output produces fallback -> prior valid roadmap retained
    mock_granite_ai.return_value = ("NOT VALID JSON AT ALL {{{", None)
    res_bad = client.post("/api/roadmap/generate", json={})
    assert res_bad.status_code == 200
    assert res_bad.get_json()["is_fallback"] is True

    with client.session_transaction() as sess:
        assert sess["roadmap_status"] == STATUS_COMPLETED
        assert sess["roadmap_is_fallback"] is False
        assert sess["overall_readiness"] == 79
        assert sess["roadmap_data"]["summary"] == "Valid prior roadmap."

    # Empty JSON object missing required fields -> fallback also preserves prior valid roadmap
    mock_granite_ai.return_value = ("{}", None)
    res_fb = client.post("/api/roadmap/generate", json={})
    assert res_fb.status_code == 200
    with client.session_transaction() as sess:
        assert sess["roadmap_status"] == STATUS_COMPLETED
        assert sess["overall_readiness"] == 79
        assert sess["roadmap_data"]["summary"] == "Valid prior roadmap."


def test_d2_stale_roadmap_remains_stale_on_failed_or_fallback_replacement(client, mock_granite_ai):
    _seed_stages(client)
    _seed_valid_roadmap(client, stale=True, readiness=79, summary="Outdated roadmap.", cache_key="old-key")
    mock_granite_ai.return_value = (None, "Provider down")

    res = client.post("/api/roadmap/generate", json={})
    assert res.status_code == 503
    with client.session_transaction() as sess:
        assert sess["roadmap_status"] == STATUS_FAILED
        assert sess["roadmap_stale"] is True
        assert sess.get("overall_readiness") is None

    # Fallback against stale roadmap also keeps roadmap_stale=True
    _seed_valid_roadmap(client, stale=True, readiness=79, summary="Outdated roadmap.", cache_key="old-key")
    mock_granite_ai.return_value = ("not json", None)
    res2 = client.post("/api/roadmap/generate", json={})
    assert res2.status_code == 200
    with client.session_transaction() as sess:
        assert sess["roadmap_status"] == STATUS_FALLBACK
        assert sess["roadmap_stale"] is True
        assert sess.get("overall_readiness") is None


def test_d2_first_failure_and_successful_replacement(client, mock_granite_ai):
    _seed_stages(client)
    mock_granite_ai.return_value = (None, "Initial failure")
    r1 = client.post("/api/roadmap/generate", json={})
    assert r1.status_code == 503
    with client.session_transaction() as sess:
        assert sess["roadmap_status"] == STATUS_FAILED
        assert sess.get("overall_readiness") is None

    # Successful replacement replaces previous valid roadmap cleanly
    _seed_valid_roadmap(client, stale=False, readiness=70, summary="Old plan.", cache_key="older-key")
    mock_granite_ai.return_value = (
        json.dumps({
            "overall_readiness": 88,
            "summary": "New updated plan.",
            "priority_skills": ["Indexing"],
            "day_30_plan": ["SQL plans"],
            "day_60_plan": ["Caching"],
            "day_90_plan": ["Drills"],
            "projects": ["API"],
            "certifications": [],
            "resources": ["Docs"],
            "motivation": "Keep going.",
        }),
        None,
    )
    r2 = client.post("/api/roadmap/generate", json={})
    assert r2.status_code == 200
    with client.session_transaction() as sess:
        assert sess["roadmap_status"] == STATUS_COMPLETED
        assert sess["roadmap_stale"] is False
        assert sess["overall_readiness"] == 88
        assert sess["roadmap_data"]["summary"] == "New updated plan."


# ---------------------------------------------------------------------------
# D4: Note persistence, 200-char limit & planner_state independence
# ---------------------------------------------------------------------------

def test_d4_note_save_reload_and_200_char_limit(client):
    r_ok = client.post("/api/planner/progress", json={
        "item_id": "dsa_arrays_strings",
        "status": "in_progress",
        "note": "Revisit empty-array boundary case.",
    })
    assert r_ok.status_code == 200
    node = next(x for x in r_ok.get_json()["data"]["dsa_roadmap"] if x["id"] == "dsa_arrays_strings")
    assert node["note"] == "Revisit empty-array boundary case."

    # Reload via GET /roadmap embeds persisted note
    html = client.get("/roadmap").get_data(as_text=True)
    assert "Revisit empty-array boundary case." in html

    # >200 chars rejected with 400 and leaves prior note intact
    r_bad = client.post("/api/planner/progress", json={
        "item_id": "dsa_arrays_strings",
        "status": "in_progress",
        "note": "a" * 201,
    })
    assert r_bad.status_code == 400
    state = client.get("/api/planner/state").get_json()["data"]
    node_after = next(x for x in state["dsa_roadmap"] if x["id"] == "dsa_arrays_strings")
    assert node_after["note"] == "Revisit empty-array boundary case."

    # 200 chars accepted
    r_200 = client.post("/api/planner/progress", json={
        "item_id": "dsa_arrays_strings",
        "status": "in_progress",
        "note": "b" * 200,
    })
    assert r_200.status_code == 200


# ---------------------------------------------------------------------------
# UI Contracts, Terminology, D3/D4/D5, Navbar, Legacy Cleanup, Safe DOM, Privacy
# ---------------------------------------------------------------------------

def test_roadmap_phase5j_templates_css_js_contracts(client):
    html_res = client.get("/roadmap")
    assert html_res.status_code == 200
    rendered = html_res.get_data(as_text=True)

    # All required anchors & IDs preserved
    for marker in (
        'id="workspace-overview"',
        'id="workspace-roadmap"',
        'id="tab-ai"',
        'id="tab-dsa"',
        'id="tab-track"',
        'id="study-planner"',
        'id="pl-preferences-details"',
        'id="workspace-tasks"',
        'id="pl-unified-tasks"',
        'id="pl-completed-list"',
        'id="pl-deferred-list"',
        'id="pl-milestones-list"',
        'id="roadmap-ai-unconfigured-notice"',
        'id="initial-planner-state"',
        'id="planner-live-status"',
        'id="pl-track-reset-confirm"',
        'id="pl-prefs-confirm"',
        'id="roadmap-regen-notice"',
        'id="pl-add-skill-error"',
    ):
        assert marker in rendered, marker

    # Corrected terminology & removed duplicate Today block
    assert "Verified Local Track" not in rendered
    assert "Editable Track Template" in rendered
    assert "pl-today-tasks" not in rendered
    assert "24-hour lifetime" in rendered
    assert "activity does not extend" in rendered
    assert len(CAREER_TRACKS) == 5

    # Zero legacy classes or inline styles in roadmap template & CSS
    tpl = _read("templates/roadmap.html")
    rm_css = _read("static/css/roadmap.css")
    pl_css = _read("static/css/planner.css")
    rm_js = _read("static/js/roadmap.js")
    pl_js = _read("static/js/planner.js")

    legacy = (
        "font-poppins", "font-inter", "bg-dark-slate", "bg-surface",
        "text-ibm-blue", "btn-ibm-blue", "border-ibm-blue",
        "btn-outline-light", "text-light", "bg-dark", "form-dark",
        "rounded-pill", "shadow-lg",
    )
    for tok in legacy:
        assert not re.search(rf"\b{re.escape(tok)}\b", tpl), f"Legacy {tok} in roadmap.html"

    assert 'style="' not in tpl
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", rm_css) is None
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", pl_css) is None
    assert "prefers-reduced-motion: reduce" in rm_css
    assert "prefers-reduced-motion: reduce" in pl_css
    assert "planner-wrap-badge" in pl_css and "white-space: normal;" in pl_css

    # JS guarantees: no innerHTML/outerHTML, Spec Verified, no doubled label, no raw (postpone),
    # navbar Report item preserved, D3 confirm hooks, D4 note editor, form retained on error
    for name, src in (("roadmap.js", rm_js), ("planner.js", pl_js)):
        assert re.search(r"\.innerHTML\b", src) is None, name
        assert re.search(r"\.outerHTML\b", src) is None, name
        assert "onclick=" not in src.lower(), name

    assert "Spec Verified" in pl_js
    assert "Self-reported: ${" not in pl_js
    assert "Updated recommendation (${" not in pl_js
    assert "formatPrereqNames" in pl_js
    assert "buildInlineConfirm" in pl_js
    assert "buildNoteControl" in pl_js
    assert "MAX_NOTE_LEN = 200" in pl_js
    assert "noteDrafts" in pl_js
    assert "tabMap[rawTab]" in pl_js and "rawTab === 'overview'" in pl_js
    assert "if (ok) {\n      e.target.reset();" in pl_js

    # roadmap.js must NOT wipe [data-nav-stage="report"] or destroy view-report-btn icon
    assert "data-nav-stage=\"report\"" not in rm_js
    assert "reportBtn.textContent" not in rm_js
    assert "hasValidDisplayedRoadmap" in rm_js
    assert "previous valid roadmap was retained" in rm_js

    # /report & /report/download remain intact with planner state reflected
    client.post("/api/planner/progress", json={
        "item_id": "dsa_hash_maps",
        "status": "self_reported_complete",
    })
    rep = client.get("/report")
    dl = client.get("/report/download")
    assert rep.status_code == 200
    assert dl.status_code == 200
    assert "no-store" in dl.headers.get("Cache-Control", "")
    assert "<script" not in dl.get_data(as_text=True).lower()
    assert "self-reported" in rep.get_data(as_text=True).lower()


def test_dead_planner_template_preserved_and_planner_local_format():
    assert (REPO / "templates" / "planner.html").exists()
    node = _node_cmd()
    assert node is not None
    planner_local = (REPO / "static" / "js" / "planner_local.js").resolve().as_uri()
    script = f"""
import {{ buildLocalScheduleDates }} from {json.dumps(planner_local)};
const slots = buildLocalScheduleDates(5, new Date(2027, 0, 1, 10, 0, 0), 'balanced', 'en-US');
console.log(JSON.stringify({{ todayCount: slots.filter(s => s.isToday).length, count: slots.length }}));
"""
    proc = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, check=True)
    out = json.loads(proc.stdout.strip())
    assert out == {"todayCount": 1, "count": 5}
