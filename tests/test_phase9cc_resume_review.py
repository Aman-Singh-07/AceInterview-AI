"""
tests/test_phase9cc_resume_review.py

Focused tests for Phase 9C-C Workstream A:
- Session-scoped resume fact review & correction
- Explicit provenance separation (`resume_extracted`, `user_corrected`, `ai_inferred`)
- Original value preservation without mutating deterministic ATS score or claiming verification
- Downstream InterviewContext, skills summary, and Roadmap prompt/cache integration
- Strict validation, XSS safety, session isolation, CSRF, and cleanup on clear/fresh upload
"""

import io
import json
from pathlib import Path

from schemas.candidate_profile import (
    AchievementEntry,
    CandidateProfile,
    EducationEntry,
    EvidenceReference,
    ExperienceEntry,
    ExtractionQuality,
    ProjectEntry,
    SkillClaim,
)
from schemas.resume_review import (
    PROVENANCE_AI_INFERRED,
    PROVENANCE_RESUME_EXTRACTED,
    PROVENANCE_USER_CORRECTED,
    build_reviewed_facts_snapshot,
    format_reviewed_facts_for_prompt,
)
from services.ats_scorer import score_resume_assessment
from services.interview_context import build_context_snapshot, build_interview_context_from_session
from services.role_matcher import resolve_role_spec
from utils.session_manager import STATUS_COMPLETED, clear_pipeline_state, get_skills_summary


def _ev(ref: str, section: str, excerpt: str) -> EvidenceReference:
    return EvidenceReference(
        source_ref=ref,
        source_section=section,
        excerpt=excerpt,
        verification_status="verified",
    )


def _sample_profile() -> CandidateProfile:
    return CandidateProfile(
        target_role="Backend Developer",
        target_seniority="entry_level",
        education=[
            EducationEntry(
                degree="B.Tech",
                field="Computer Science",
                status="current",
                graduation_year=2027,
                evidence=_ev("L1", "education", "B.Tech Computer Science, 2027"),
            )
        ],
        programming_languages=[
            SkillClaim(name="Python", usage="demonstrated", evidence=_ev("L2", "projects", "Built Python FastAPI API")),
        ],
        frameworks=[
            SkillClaim(name="FastAPI", usage="demonstrated", evidence=_ev("L2", "projects", "Built Python FastAPI API")),
        ],
        projects=[
            ProjectEntry(
                title="Order API",
                technologies=["Python", "FastAPI"],
                summary="Built Python FastAPI API",
                summary_verified=True,
                evidence=_ev("L2", "projects", "Built Python FastAPI API"),
            )
        ],
        internships=[
            ExperienceEntry(
                title="Backend Intern",
                organization="Acme Corp",
                duration_hint="2025",
                technologies=["Python"],
                evidence=_ev("L3", "internships", "Backend Intern at Acme Corp using Python"),
            )
        ],
        certifications=[
            AchievementEntry(
                description="AWS Cloud Practitioner",
                category="certification",
                evidence=_ev("L4", "certifications", "AWS Cloud Practitioner"),
            )
        ],
        extraction_quality=ExtractionQuality(
            page_count=1,
            pages_processed=1,
            original_char_count=600,
            processed_char_count=600,
            word_count=100,
            extraction_quality="good",
        ),
        extraction_confidence="high",
    )


def _seed_completed_session(client, filename="resume_11111111111111111111111111111111.pdf"):
    profile = _sample_profile()
    assessment = score_resume_assessment(profile, resolve_role_spec("Backend Developer"))
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = filename
        sess["analyzed_filename"] = filename
        sess["uploaded_role"] = "Backend Developer"
        sess["analyzed_role"] = "Backend Developer"
        sess["target_role"] = "Backend Developer"
        sess["target_seniority"] = "entry_level"
        sess["resume_status"] = STATUS_COMPLETED
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = assessment.overall_score
        sess["technical_skills"] = ["Python", "FastAPI"]
        sess["missing_skills"] = ["Docker"]
        sess["strengths"] = ["Clean API project"]
        sess["recommended_topics"] = ["Caching"]
        sess["candidate_profile"] = profile.model_dump(mode="json")
        sess["extraction_quality"] = profile.extraction_quality.model_dump(mode="json")
        sess["resume_assessment"] = assessment.model_dump(mode="json")
        sess["assessment_status"] = "completed"
        sess["assessment_confidence"] = assessment.assessment_confidence
        # Also mark interview/coding/roadmap complete to verify roadmap invalidation.
        sess["interview_status"] = STATUS_COMPLETED
        sess["interview_score"] = 80
        sess["coding_status"] = STATUS_COMPLETED
        sess["coding_score"] = 85
        sess["roadmap_status"] = STATUS_COMPLETED
        sess["overall_readiness"] = 82
        sess["roadmap_data"] = {"summary": "old"}
        sess["roadmap_cache_key"] = "old"
    return assessment.overall_score


def test_provenance_edit_add_remove_preserves_originals_and_ats_score(client):
    original_ats = _seed_completed_session(client)

    # Initial dashboard shows review UI with all provenance labels and no forbidden |safe
    dash_html = client.get("/dashboard").get_data(as_text=True)
    assert "Review &amp; Correct Extracted Facts" in dash_html
    assert "Extracted from resume" in dash_html
    assert "Edited by you" in dash_html
    assert "AI assessment" in dash_html
    assert "Not independently verified" in dash_html
    assert "Contact details are intentionally excluded." in dash_html

    # Edit extracted project, add a skill, remove extracted certification, and confirm
    res = client.post("/api/dashboard/facts/review", json={
        "action": "confirm",
        "edits": [
            {
                "section": "projects",
                "op": "edit",
                "fact_id": "proj:0",
                "value": {
                    "title": "Distributed Order API",
                    "technologies": ["Python", "FastAPI", "PostgreSQL"],
                    "summary": "Added idempotent retries and PostgreSQL storage.",
                },
            },
            {
                "section": "databases",
                "op": "add",
                "value": {"name": "PostgreSQL"},
            },
            {
                "section": "certifications",
                "op": "remove",
                "fact_id": "cert:0",
            },
        ],
    })
    assert res.status_code == 200
    body = res.get_json()
    assert body["status"] == "success"
    assert body["score_recalculated"] is False

    snap = body["fact_review"]
    assert snap["confirmed"] is True
    assert snap["counts"]["edited"] == 1
    assert snap["counts"]["added"] == 1
    assert snap["counts"]["removed"] == 1

    # Edited project keeps original extracted title AND server-assigned user_corrected provenance
    proj_item = snap["sections"]["projects"][0]
    assert proj_item["provenance"] == PROVENANCE_USER_CORRECTED
    assert proj_item["provenance_label"] == "Edited by you"
    assert proj_item["verification_label"] == "Not independently verified"
    assert proj_item["original"]["title"] == "Order API"
    assert proj_item["current"]["title"] == "Distributed Order API"

    # Unedited extracted skill keeps resume_extracted provenance
    lang_item = snap["sections"]["programming_languages"][0]
    assert lang_item["provenance"] == PROVENANCE_RESUME_EXTRACTED
    assert lang_item["provenance_label"] == "Extracted from resume"
    assert lang_item["verification_label"] == "Not independently verified"

    # AI-inferred observations stay separated from source facts
    assert all(g["provenance"] == PROVENANCE_AI_INFERRED for g in snap["ai_inferred"])

    # ATS score & original candidate_profile untouched; stale roadmap invalidated!
    with client.session_transaction() as sess:
        assert sess["ats_score"] == original_ats
        assert sess["candidate_profile"]["projects"][0]["title"] == "Order API"
        assert sess["roadmap_stale"] is True
        assert "roadmap_data" not in sess

    # Refresh persists confirmed edits cleanly
    refreshed = client.get("/dashboard").get_data(as_text=True)
    assert "Reviewed &amp; Confirmed" in refreshed
    assert "Distributed Order API" in refreshed


def test_downstream_interview_and_roadmap_consume_corrections_with_provenance(app, client, mock_granite_ai):
    _seed_completed_session(client)
    res = client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [
            {
                "section": "projects",
                "op": "edit",
                "fact_id": "proj:0",
                "value": {
                    "title": "Corrected Billing Service",
                    "technologies": ["Python", "Redis"],
                    "summary": "Handles invoicing workflows.",
                },
            },
            {"section": "databases", "op": "add", "value": {"name": "Redis"}},
            {"section": "certifications", "op": "remove", "fact_id": "cert:0"},
        ],
    })
    assert res.status_code == 200

    with client.session_transaction() as sess:
        sess_dict = dict(sess)
    ctx = build_interview_context_from_session(
        sess_dict,
        interview_role="Backend Developer",
        interview_type="Technical",
        difficulty="Medium",
    )
    assert ctx.resume_facts_edited is True
    assert ctx.projects[0].title == "Corrected Billing Service"
    assert ctx.projects[0].provenance == PROVENANCE_USER_CORRECTED
    assert ctx.projects[0].evidence_refs == []
    assert "USER_EDIT" not in ctx.allowed_evidence_refs
    redis_skills = [s for s in ctx.databases if s.name == "Redis"]
    assert len(redis_skills) == 1
    assert redis_skills[0].provenance == PROVENANCE_USER_CORRECTED
    assert redis_skills[0].usage == "listed"
    assert redis_skills[0].source_ref == "USER_EDIT"
    # Extracted untouched skill remains resume_extracted
    assert ctx.programming_languages[0].provenance == PROVENANCE_RESUME_EXTRACTED
    assert build_context_snapshot(ctx)["user_corrected_count"] >= 2

    # Format prompt separates extracted vs user-corrected cleanly and omits removed cert
    ext_txt, cor_txt = format_reviewed_facts_for_prompt(
        sess_dict["candidate_profile"],
        sess_dict["resume_fact_corrections"],
    )
    assert "Python" in ext_txt
    assert "AWS Cloud Practitioner" not in ext_txt
    assert "Corrected Billing Service" in cor_txt
    assert "Redis" in cor_txt

    # Roadmap generation receives separated provenance blocks
    mock_granite_ai.return_value = (json.dumps({
        "overall_readiness": 81,
        "summary": "Solid backend base.",
        "priority_skills": ["Docker"],
        "day_30_plan": ["Learn Docker"],
        "day_60_plan": ["Build API"],
        "day_90_plan": ["Mock interviews"],
        "projects": ["Billing API"],
        "certifications": [],
        "resources": [],
        "motivation": "Keep going.",
    }), None)
    rm_res = client.post("/api/roadmap/generate", json={})
    assert rm_res.status_code == 200
    usr_prompt = mock_granite_ai.call_args[0][1]
    assert 'provenance="resume_extracted"' in usr_prompt
    assert 'provenance="user_corrected"' in usr_prompt
    assert "Corrected Billing Service" in usr_prompt

    # get_skills_summary includes corrected skills without mutating original profile
    with app.test_request_context():
        from flask import session as flask_sess
        for k, v in sess_dict.items():
            flask_sess[k] = v
        skills_str, _ = get_skills_summary()
        assert "Redis" in skills_str
        assert "Python" in skills_str


def test_validation_rejects_spoofed_provenance_pii_fields_and_oversized_inputs(client):
    _seed_completed_session(client)

    # Attempt to spoof provenance or verification_status -> 400
    r_prov = client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{
            "section": "databases",
            "op": "add",
            "provenance": "resume_extracted",
            "value": {"name": "Redis"},
        }],
    })
    assert r_prov.status_code == 400

    # Attempt to inject contact info field -> 400
    r_pii = client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{
            "section": "projects",
            "op": "add",
            "value": {"title": "Site", "email": "alice@example.com"},
        }],
    })
    assert r_pii.status_code == 400

    # Oversized field & invalid graduation year -> 400
    r_big = client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{"section": "databases", "op": "add", "value": {"name": "X" * 120}}],
    })
    assert r_big.status_code == 400

    r_yr = client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{"section": "education", "op": "edit", "fact_id": "edu:0", "value": {"degree": "B.Tech", "graduation_year": 1800}}],
    })
    assert r_yr.status_code == 400

    # Unknown fact_id / section mismatch -> 400
    r_bad_id = client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{"section": "projects", "op": "edit", "fact_id": "proj:99", "value": {"title": "Nope"}}],
    })
    assert r_bad_id.status_code == 400

    # Control characters rejected
    r_ctrl = client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{"section": "databases", "op": "add", "value": {"name": "Bad\x00Name"}}],
    })
    assert r_ctrl.status_code == 400

    # XSS string stored as plain text stays escaped in HTML & harmless in JS (no innerHTML)
    xss_title = '<script>alert("xss")</script> Safe Project'
    r_xss = client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{"section": "projects", "op": "add", "value": {"title": xss_title, "summary": "<img src=x onerror=alert(1)>"}}],
    })
    assert r_xss.status_code == 200
    html = client.get("/dashboard").get_data(as_text=True)
    assert '<script>alert("xss")</script>' not in html
    assert '<img src=x onerror=alert(1)>' not in html
    dash_js = (Path(__file__).resolve().parent.parent / "static" / "js" / "dashboard.js").read_text(encoding="utf-8")
    assert ".innerHTML" not in dash_js


def test_session_isolation_csrf_reset_and_clear_delete_corrections(app, client, synthetic_pdf_bytes):
    _seed_completed_session(client)
    assert client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{"section": "databases", "op": "add", "value": {"name": "DuckDB"}}],
    }).status_code == 200

    # Another anonymous session cannot see or modify session A's corrections
    other = app.test_client()
    assert other.post("/api/dashboard/facts/review", json={"action": "confirm", "edits": []}).status_code == 400
    with other.session_transaction() as sess_b:
        assert "resume_fact_corrections" not in sess_b

    # clear_item and clear_all revert cleanly
    r_reset = client.post("/api/dashboard/facts/review", json={"action": "clear_all"})
    assert r_reset.status_code == 200
    assert r_reset.get_json()["fact_review"]["counts"]["added"] == 0

    # Re-add and verify explicit /api/session/clear wipes corrections
    assert client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{"section": "databases", "op": "add", "value": {"name": "ClickHouse"}}],
    }).status_code == 200
    assert client.post("/api/session/clear").status_code == 200
    with client.session_transaction() as sess:
        assert "resume_fact_corrections" not in sess
        assert "resume_facts_confirmed" not in sess

    # Fresh upload clears prior corrections as well
    _seed_completed_session(client)
    assert client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [{"section": "databases", "op": "add", "value": {"name": "SQLite"}}],
    }).status_code == 200
    up = client.post(
        "/api/upload",
        data={"role": "Backend Developer", "resume": (io.BytesIO(synthetic_pdf_bytes), "fresh.pdf")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 200
    with client.session_transaction() as sess:
        assert "resume_fact_corrections" not in sess

    # Explicit CSRF enforcement on the isolated app instance
    prev_csrf = app.config.get("WTF_CSRF_ENABLED", False)
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        csrf_client = app.test_client()
        assert csrf_client.post("/api/dashboard/facts/review", json={"action": "confirm", "edits": []}).status_code == 400
    finally:
        app.config["WTF_CSRF_ENABLED"] = prev_csrf


def test_clear_item_reverts_single_edit_and_legacy_snapshot_compat(client):
    _seed_completed_session(client)
    client.post("/api/dashboard/facts/review", json={
        "action": "save",
        "edits": [
            {"section": "projects", "op": "edit", "fact_id": "proj:0", "value": {"title": "Temp Name"}},
            {"section": "databases", "op": "add", "value": {"name": "MongoDB"}},
        ],
    })
    res = client.post("/api/dashboard/facts/review", json={"action": "clear_item", "fact_id": "proj:0"})
    assert res.status_code == 200
    snap = res.get_json()["fact_review"]
    assert snap["sections"]["projects"][0]["provenance"] == PROVENANCE_RESUME_EXTRACTED
    assert snap["sections"]["projects"][0]["current"]["title"] == "Order API"
    assert snap["counts"]["added"] == 1

    # Snapshot with None profile degrades cleanly
    empty_snap = build_reviewed_facts_snapshot(None, None)
    assert empty_snap["has_profile"] is False
    assert empty_snap["counts"]["total_active"] == 0
