"""
tests/test_phase5d_dashboard.py

Comprehensive regression tests for AceInterview AI Phase 5D:
Dashboard (/dashboard) Graphite + Deep Teal workstation redesign,
Evidence Ledger semantics (D2), non-blocking navigation (D1),
fact-review empty states & density (D3), AI configuration disclosure (D4),
and scoring helper preservation (D5).
"""

from pathlib import Path
import re

from schemas.candidate_profile import (
    CANDIDATE_SCHEMA_VERSION,
    CandidateProfile,
    CompetencyClaim,
    EducationEntry,
    EvidenceReference,
    ExtractionQuality,
    ProjectEntry,
    SkillClaim,
)
from services.ats_scorer import score_resume_assessment
from services.role_matcher import (
    extract_deterministic_jd_requirements,
    prepare_jd_lines,
    resolve_role_spec,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def _ev(ref: str, section: str, excerpt: str) -> EvidenceReference:
    return EvidenceReference(
        source_ref=ref,
        source_section=section,
        excerpt=excerpt,
        verification_status="verified",
    )


def _sample_profile() -> CandidateProfile:
    ex = "Built Python FastAPI and PostgreSQL REST API reducing latency by 35% with Docker."
    return CandidateProfile(
        target_role="Backend Developer",
        target_seniority="entry_level",
        education=[
            EducationEntry(degree="B.Tech", field="Computer Science", graduation_year=2027, evidence=_ev("L1", "education", "B.Tech Computer Science, 2027")),
        ],
        programming_languages=[
            SkillClaim(name="Python", usage="demonstrated", evidence=_ev("L2", "projects", ex)),
        ],
        frameworks=[
            SkillClaim(name="FastAPI", usage="demonstrated", evidence=_ev("L2", "projects", ex)),
        ],
        databases=[
            SkillClaim(name="PostgreSQL", usage="demonstrated", evidence=_ev("L2", "projects", ex)),
        ],
        projects=[
            ProjectEntry(
                title="FastAPI Service",
                technologies=["Python", "FastAPI", "PostgreSQL"],
                has_quantified_impact=True,
                verified_metric="35%",
                evidence=_ev("L2", "projects", ex),
            ),
        ],
        demonstrated_competencies=[
            CompetencyClaim(competency="api_design", evidence=_ev("L2", "projects", ex)),
        ],
        extraction_quality=ExtractionQuality(
            page_count=1,
            pages_processed=1,
            original_char_count=900,
            processed_char_count=900,
            word_count=160,
            section_headers_found=["education", "skills", "projects"],
            extraction_quality="good",
        ),
        extraction_confidence="high",
    )


def _seed_completed(client, *, profile=None, assessment=None, fn="resume_5d000000000000000000000000000001.pdf", role="Backend Developer", extra=None):
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = fn
        sess["analyzed_filename"] = fn
        sess["uploaded_role"] = role
        sess["analyzed_role"] = role
        sess["target_role"] = role
        sess["target_seniority"] = assessment.target_seniority if assessment else "entry_level"
        sess["jd_provided"] = bool(assessment.jd_provided) if assessment else False
        sess["resume_status"] = "completed" if (assessment is None or assessment.overall_score is not None) else "fallback"
        sess["resume_is_fallback"] = False
        sess["resume_is_partial"] = False
        sess["resume_score_is_fallback"] = bool(assessment and assessment.overall_score is None)
        sess["ats_score"] = assessment.overall_score if assessment else 74
        sess["candidate_summary"] = "Concise AI-extracted candidate summary."
        sess["technical_skills"] = profile.all_verified_skill_names() if profile else ["Python"]
        sess["missing_skills"] = [r.label for r in assessment.unsupported_requirements] if assessment else []
        sess["strengths"] = ["Structured backend project work"]
        sess["improvements"] = list(assessment.actionable_improvements) if assessment else []
        sess["recommended_topics"] = ["API Design"]
        sess["suggestions"] = ["Quantify throughput where applicable."]
        sess["candidate_profile"] = profile.model_dump(mode="json") if profile else None
        sess["extraction_quality"] = profile.extraction_quality.model_dump(mode="json") if profile else None
        sess["resume_assessment"] = assessment.model_dump(mode="json") if assessment else None
        sess["assessment_status"] = assessment.assessment_status if assessment else "completed"
        sess["assessment_confidence"] = assessment.assessment_confidence if assessment else None
        sess["schema_version"] = CANDIDATE_SCHEMA_VERSION
        if extra:
            sess.update(extra)


def test_loading_and_failed_states_have_single_h1_and_ai_disclosure(client, monkeypatch, tmp_path):
    monkeypatch.delenv("WATSONX_API_KEY", raising=False)
    monkeypatch.delenv("WATSONX_PROJECT_ID", raising=False)

    # Create a real temporary PDF within retention window so GET /dashboard renders loading view
    import os
    resumes_dir = os.path.join(client.application.config["UPLOAD_FOLDER"], "resumes")
    os.makedirs(resumes_dir, exist_ok=True)
    fn = "resume_5d0000000000000000000000000000aa.pdf"
    with open(os.path.join(resumes_dir, fn), "wb") as fh:
        fh.write(b"%PDF-1.4\n%%EOF\n")

    with client.session_transaction() as sess:
        sess["uploaded_filename"] = fn
        sess["uploaded_role"] = "Backend Developer"
        sess["job_owner_token"] = "owner-5d-loading"

    html_load = client.get("/dashboard").get_data(as_text=True)
    main_load = html_load.split("<main", 1)[1].split("</main>", 1)[0]
    assert len(re.findall(r"<h1\b", main_load)) == 1
    assert 'id="analysis-state-heading"' in main_load
    assert "Analyzing your resume..." in main_load
    assert 'id="dashboard-ai-unconfigured-notice"' in main_load
    assert "ai_not_configured" not in main_load
    assert 'href="/coding"' in main_load
    assert 'href="/roadmap#study-planner"' in main_load
    assert 'href="/report"' in main_load
    assert "aria-disabled=\"true\"" not in main_load

    # Configured env hides unconfigured notice and never leaks credentials/endpoint
    monkeypatch.setenv("WATSONX_API_KEY", "SECRET_KEY_5D_DO_NOT_LEAK")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "SECRET_PROJ_5D_DO_NOT_LEAK")
    monkeypatch.setenv("WATSONX_URL", "https://private-5d.internal.example")
    html_cfg = client.get("/dashboard").get_data(as_text=True)
    assert 'id="dashboard-ai-unconfigured-notice"' not in html_cfg
    assert "SECRET_KEY_5D_DO_NOT_LEAK" not in html_cfg
    assert "SECRET_PROJ_5D_DO_NOT_LEAK" not in html_cfg
    assert "private-5d.internal.example" not in html_cfg

    # Server-rendered failed state with retryable job uses same single <h1>
    from utils.job_manager import JobManager
    with client.application.app_context():
        jid = JobManager.create_job(filename=fn, role="Backend Developer", owner_token="owner-5d-loading")
        JobManager.update_job(jid, "failed", error="Temporary provider error.", retryable=True)
    with client.session_transaction() as sess:
        sess["active_job_id"] = jid
        sess["active_job_role"] = "Backend Developer"
    html_fail = client.get("/dashboard").get_data(as_text=True)
    main_fail = html_fail.split("<main", 1)[1].split("</main>", 1)[0]
    assert len(re.findall(r"<h1\b", main_fail)) == 1
    assert 'id="initial-state-data" value="failed"' in main_fail
    assert 'id="loading-active" class="d-none"' in main_fail
    assert "Resume Analysis Paused" in main_fail
    assert 'id="retry-analysis-btn"' in main_fail


def test_completed_dashboard_evidence_ledger_terminology_and_non_blocking_links(client):
    p = _sample_profile()
    a = score_resume_assessment(p, resolve_role_spec("Backend Developer"))
    _seed_completed(client, profile=p, assessment=a)

    html = client.get("/dashboard").get_data(as_text=True)
    main_html = html.split("<main", 1)[1].split("</main>", 1)[0]

    assert len(re.findall(r"<h1\b", main_html)) == 1
    # D2: accurate wording, no Verified Evidence Ledger badge on resume facts
    assert "Source-Matched Resume Excerpts" in main_html
    assert "Verified Supporting Evidence" not in main_html
    assert "Clean text extraction with source-matched resume references." in main_html
    assert "deduplicated source-matched entries" in main_html
    for misleading in (
        "verified supporting evidence references",
        "deduplicated verified entries",
        "Verified 1 quantified metric",
        "verified resume source excerpts",
        "verified source excerpts",
        "verified excerpt readability",
        "Evidence verification confidence:",
    ):
        assert misleading not in main_html, f"Misleading phrase left on /dashboard: {misleading}"
    assert "Matched to the submitted resume. Claims have not been independently authenticated." in main_html
    assert "Deterministic calculation" in main_html
    assert 'data-evidence-state="verified"' not in main_html
    assert 'data-evidence-state="candidate"' in main_html
    assert 'data-evidence-state="ai"' in main_html
    assert 'data-evidence-state="unassessed"' in main_html

    # D1: no disabled padlock buttons, non-blocking links present
    assert 'aria-disabled="true"' not in main_html
    assert "bi-lock" not in main_html
    assert "Open Preparation Workspace" in main_html
    assert "View Report" in main_html
    assert 'href="/roadmap#study-planner"' in main_html
    assert 'href="/report"' in main_html

    # D5: no removed readiness/baseline metrics reintroduced
    assert "AI-Estimated Readiness" not in main_html
    assert "Resume Baseline" not in main_html
    assert "resume_predicted_interview_score" not in main_html

    # Six rubric categories & bg-score-* contract intact
    for label in (
        "Technical Skill Alignment",
        "Relevant Projects &amp; Experience",
        "Role-Specific Competencies",
        "Demonstrated Impact &amp; Achievements",
        "Resume Structure &amp; Clarity",
        "Machine Readability",
    ):
        assert label in main_html
    assert "bg-score-" in main_html

    # Accurate privacy footnote (24h absolute + 15m periodic eligibility)
    assert "absolute 24-hour lifetime" in main_html
    assert "Activity does not extend this deadline" in main_html or "activity does not extend this deadline" in main_html
    assert "eligible for periodic cleanup after 15 minutes" in main_html


def test_withheld_fallback_legacy_and_normalized_states(client):
    p = _sample_profile()
    # Normalized partial rubric (skill-only custom role JD -> 80 max applicable)
    jd_reqs = extract_deterministic_jd_requirements(
        prepare_jd_lines("Required:\nPython\nFastAPI\nPostgreSQL\n\nPreferred:\nDocker")
    )
    a_norm = score_resume_assessment(p, resolve_role_spec("Custom API Role"), jd_requirements=jd_reqs, jd_provided=True)
    assert a_norm.normalized_from_partial_rubric is True
    _seed_completed(client, profile=p, assessment=a_norm, role="Custom API Role")
    html_norm = client.get("/dashboard").get_data(as_text=True)
    assert "Normalized ATS Match" in html_norm
    assert "/ 80 applicable points" in html_norm
    assert "Not Applicable" in html_norm

    # Withheld custom role without JD -> N/A, never 0%
    a_withheld = score_resume_assessment(p, resolve_role_spec("Custom Unmatched Role"))
    assert a_withheld.overall_score is None
    _seed_completed(client, profile=p, assessment=a_withheld, role="Custom Unmatched Role")
    html_w = client.get("/dashboard").get_data(as_text=True)
    assert "N/A" in html_w
    assert "Score Withheld" in html_w
    assert "No editable extracted facts available" in html_w
    assert "0%" not in html_w.split("Score Withheld")[0].split("dash-ring-pending")[-1]

    # Legacy session (no structured profile) -> shows meaningful empty-facts explanation
    _seed_completed(
        client,
        profile=None,
        assessment=None,
        fn="resume_5d0000000000000000000000000000bb.pdf",
        extra={"scoring_mode": "legacy_transitional"},
    )
    html_leg = client.get("/dashboard").get_data(as_text=True)
    assert "Legacy Assessment" in html_leg
    assert "No extracted facts available yet" in html_leg
    assert 'id="fact-review-empty-notice"' in html_leg
    assert "74%" in html_leg

    # Fallback result
    _seed_completed(
        client,
        profile=None,
        assessment=None,
        fn="resume_5d0000000000000000000000000000cc.pdf",
        extra={"resume_status": "fallback", "resume_is_fallback": True, "resume_score_is_fallback": True, "ats_score": None},
    )
    html_fb = client.get("/dashboard").get_data(as_text=True)
    assert "Fallback Result" in html_fb
    assert "Not Recorded (Fallback)" in html_fb
    assert "No editable extracted facts available" in html_fb


def test_dashboard_zero_legacy_classes_safe_dom_and_local_code_fix():
    tpl = _read("templates/dashboard.html")
    js = _read("static/js/dashboard.js")
    css = _read("static/css/dashboard.css")

    for legacy in (
        "font-poppins",
        "font-inter",
        "bg-dark-slate",
        "text-ibm-blue",
        "btn-ibm-blue",
        "btn-outline-light",
        "shadow-lg",
        "rounded-pill",
        "form-dark",
        "animate-slide-up",
        "|safe",
        "| safe",
    ):
        assert legacy not in tpl, f"Legacy token left in dashboard.html: {legacy}"

    for legacy in (
        "font-poppins",
        "bg-dark-slate",
        "text-ibm-blue",
        "btn-ibm-blue",
        "btn-outline-light",
        "shadow-lg",
        "rounded-pill",
        "form-dark",
        "onclick=",
        ".innerHTML",
        "overall_score",
        "normalized_from_partial_rubric",
    ):
        assert legacy not in js, f"Disallowed token left in dashboard.js: {legacy}"

    # Empty section disclosure, focus restoration, and draft preservation hooks present
    assert "fact-empty-sections-disclosure" in js
    assert "Add entries to other sections" in js
    assert "draftValues" in js
    assert "pendingFocus" in js
    assert "window.syncNavbarWorkflow" in js

    # CSS: no hover lift, reduced motion, local code styling fix, no ui-monospace
    assert "translateY(-3px)" not in css
    assert "prefers-reduced-motion: reduce" in css
    assert ".dash-page code" in css
    assert "ui-monospace" not in css
