"""
tests/test_phase3d_dashboard_transparency.py

Focused Phase 3D presentation, evidence-transparency, accessibility,
graceful-degradation, XSS-escaping, and rubric-preservation regression tests.
"""

from pathlib import Path

from schemas.candidate_profile import (
    CANDIDATE_SCHEMA_VERSION,
    EXTRACTION_VERSION,
    RESUME_PROMPT_VERSION,
    ROLE_CATALOG_VERSION,
    RUBRIC_VERSION,
    SCORING_ENGINE_VERSION,
    AchievementEntry,
    CandidateProfile,
    CompetencyClaim,
    EducationEntry,
    EvidenceReference,
    ExperienceEntry,
    ExtractionQuality,
    ProjectEntry,
    SkillClaim,
)
from services.ats_scorer import score_resume_assessment
from services.dashboard_presenter import build_dashboard_evidence_view
from services.role_matcher import (
    extract_deterministic_jd_requirements,
    extract_unsupported_jd_dimensions,
    prepare_jd_lines,
    resolve_role_spec,
)


def _ev(ref: str, section: str, excerpt: str, verification_status: str = "verified") -> EvidenceReference:
    return EvidenceReference(
        source_ref=ref,
        source_section=section,
        excerpt=excerpt,
        verification_status=verification_status,
    )


def _eq(**overrides) -> ExtractionQuality:
    data = dict(
        page_count=1,
        pages_processed=1,
        original_char_count=1200,
        processed_char_count=1200,
        word_count=220,
        section_headers_found=["education", "skills", "projects", "experience", "certifications"],
        extraction_quality="good",
    )
    data.update(overrides)
    return ExtractionQuality(**data)


def _seed_dashboard_session(client, *, profile, assessment, warnings=None, rejected_override=None, filename="resume_00000000000000000000000000000001.pdf"):
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = filename
        sess["analyzed_filename"] = filename
        sess["uploaded_role"] = assessment.target_role
        sess["analyzed_role"] = assessment.target_role
        sess["target_role"] = assessment.target_role
        sess["target_seniority"] = assessment.target_seniority
        sess["jd_provided"] = assessment.jd_provided
        sess["resume_status"] = "completed" if assessment.overall_score is not None else "fallback"
        sess["resume_is_fallback"] = False
        sess["resume_is_partial"] = False
        sess["resume_score_is_fallback"] = assessment.overall_score is None
        sess["ats_score"] = assessment.overall_score
        sess["candidate_summary"] = "Synthetic candidate summary."
        sess["technical_skills"] = profile.all_verified_skill_names() if profile else []
        sess["missing_skills"] = [r.label for r in assessment.unsupported_requirements]
        sess["strengths"] = ["Structured project work"]
        sess["improvements"] = list(assessment.actionable_improvements)
        sess["recommended_topics"] = ["API Design"]
        sess["suggestions"] = ["Add measured outcomes using [X]."]
        sess["candidate_profile"] = profile.model_dump(mode="json") if profile else None
        sess["extraction_quality"] = profile.extraction_quality.model_dump(mode="json") if profile else None
        sess["resume_assessment"] = assessment.model_dump(mode="json")
        sess["assessment_status"] = assessment.assessment_status
        sess["assessment_confidence"] = assessment.assessment_confidence
        sess["scoring_mode"] = assessment.assessment_mode
        sess["withheld_reason"] = assessment.withheld_reason
        sess["rejected_claims_count"] = (
            rejected_override if rejected_override is not None else (profile.rejected_claims_count if profile else 0)
        )
        sess["profile_warnings"] = list(warnings or [])
        sess["rubric_version"] = assessment.rubric_version
        sess["schema_version"] = CANDIDATE_SCHEMA_VERSION
        sess["scoring_engine_version"] = assessment.scoring_engine_version
        sess["role_catalog_version"] = assessment.role_catalog_version


def _build_rich_profile(rejected_claims_count: int = 0, eq_overrides=None, long_excerpt: str = None) -> CandidateProfile:
    proj_ex = long_excerpt or (
        "Architected Python FastAPI and PostgreSQL REST API cutting p95 latency by 42% for 50k users with Redis caching and Docker."
    )
    return CandidateProfile(
        target_role="Backend Developer",
        target_seniority="entry_level",
        education=[
            EducationEntry(degree="B.Tech", field="Computer Science", graduation_year=2027, evidence=_ev("L1", "education", "B.Tech Computer Science, Expected 2027")),
        ],
        programming_languages=[
            SkillClaim(name="Python", usage="demonstrated", evidence=_ev("L2", "projects", proj_ex)),
        ],
        frameworks=[
            SkillClaim(name="FastAPI", usage="demonstrated", evidence=_ev("L2", "projects", proj_ex)),
        ],
        databases=[
            SkillClaim(name="PostgreSQL", usage="demonstrated", evidence=_ev("L2", "projects", proj_ex)),
            SkillClaim(name="Redis", usage="listed", evidence=_ev("L3", "skills", "Skills: Redis, Git")),
        ],
        projects=[
            ProjectEntry(
                title="FastAPI Service",
                technologies=["Python", "FastAPI", "PostgreSQL"],
                has_quantified_impact=True,
                verified_metric="42%",
                evidence=_ev("L2", "projects", proj_ex),
            ),
        ],
        certifications=[
            AchievementEntry(description="AWS Certified Cloud Practitioner", category="certification", evidence=_ev("L4", "certifications", "AWS Certified Cloud Practitioner (2026)")),
        ],
        achievements=[
            AchievementEntry(description="Regional Hackathon Finalist", category="achievement", evidence=_ev("L5", "achievements", "Finalist at Regional Hackathon 2025")),
        ],
        demonstrated_competencies=[
            CompetencyClaim(competency="api_design", evidence=_ev("L2", "projects", proj_ex)),
        ],
        extraction_quality=_eq(**(eq_overrides or {})),
        extraction_confidence=("low" if (eq_overrides or {}).get("extraction_quality") == "low" else ("medium" if (eq_overrides or {}).get("extraction_quality") == "partial" else "high")),
        rejected_claims_count=rejected_claims_count,
    )


# ---------------------------------------------------------------------------
# A. Confidence States & Older Sessions
# ---------------------------------------------------------------------------

def test_confidence_states_high_medium_low_and_insufficient(client):
    be = resolve_role_spec("Backend Developer")

    # High
    p_high = _build_rich_profile()
    a_high = score_resume_assessment(p_high, be)
    _seed_dashboard_session(client, profile=p_high, assessment=a_high)
    html_high = client.get("/dashboard").get_data(as_text=True)
    assert "Evidence Confidence: High" in html_high
    assert "PDF Extraction Quality" in html_high
    assert "Independent Authenticity" in html_high
    assert "Not Authenticated" in html_high
    assert "Clean text extraction with source-matched resume references." in html_high

    # Medium
    p_med = _build_rich_profile(rejected_claims_count=1, eq_overrides={"extraction_quality": "partial"})
    a_med = score_resume_assessment(p_med, be)
    _seed_dashboard_session(client, profile=p_med, assessment=a_med)
    html_med = client.get("/dashboard").get_data(as_text=True)
    assert "Evidence Confidence: Medium" in html_med
    assert "1 unsupported or unverified claim(s) excluded from scoring." in html_med

    # Low
    p_low = _build_rich_profile(rejected_claims_count=5, eq_overrides={"extraction_quality": "low"})
    a_low = score_resume_assessment(p_low, be)
    _seed_dashboard_session(client, profile=p_low, assessment=a_low)
    html_low = client.get("/dashboard").get_data(as_text=True)
    assert "Evidence Confidence: Low" in html_low
    assert "5 unsupported or unverified claim(s) excluded from scoring." in html_low

    # Insufficient Evidence (0 verified claims, readable PDF)
    p_none = CandidateProfile(target_role="Backend Developer", extraction_quality=_eq(), extraction_confidence="high")
    a_none = score_resume_assessment(p_none, be)
    assert a_none.assessment_confidence == "insufficient_evidence"
    _seed_dashboard_session(client, profile=p_none, assessment=a_none)
    html_ins = client.get("/dashboard").get_data(as_text=True)
    assert "Evidence Confidence: Insufficient Evidence" in html_ins
    assert "insufficient_evidence" not in html_ins
    assert "Adequate source-matched resume evidence could not be established" in html_ins
    assert "Evidence Confidence: High" not in html_ins
    assert "Evidence Confidence: Medium" not in html_ins
    assert "Evidence Confidence: Low" not in html_ins


def test_missing_diagnostics_and_legacy_session_degrade_gracefully(client):
    # Older session lacking Phase 3B/3C/3D optional diagnostic keys
    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "resume_00000000000000000000000000000002.pdf"
        sess["analyzed_filename"] = "resume_00000000000000000000000000000002.pdf"
        sess["uploaded_role"] = "Backend Developer"
        sess["analyzed_role"] = "Backend Developer"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = 74
        sess["candidate_summary"] = "Legacy summary."
        sess["technical_skills"] = ["Python"]
        sess["missing_skills"] = []
        sess["strengths"] = []
        sess["improvements"] = []
        sess["recommended_topics"] = []
        sess["suggestions"] = []

    html = client.get("/dashboard").get_data(as_text=True)
    assert "Legacy Assessment" in html
    assert "74%" in html
    import re
    visible_html = re.sub(
        r'<script[^>]+id="resume-fact-review-data"[^>]*>.*?</script>',
        "",
        html,
        flags=re.S,
    )
    assert "None" not in visible_html.replace("None Detected", "")
    assert "[]" not in visible_html

    # Deterministic assessment with empty confidence_reasons
    p = _build_rich_profile()
    a = score_resume_assessment(p, resolve_role_spec("Backend Developer")).model_copy(
        update={"confidence_reasons": [], "confidence_summary": ""}
    )
    _seed_dashboard_session(client, profile=p, assessment=a)
    html_empty = client.get("/dashboard").get_data(as_text=True)
    assert "Detailed confidence diagnostics are unavailable for this session." in html_empty


# ---------------------------------------------------------------------------
# B. Evidence Display, Filtering, Truncation & Privacy
# ---------------------------------------------------------------------------

def test_evidence_display_verified_only_truncation_and_category_isolation():
    long_ex = (
        "Architected Python FastAPI and PostgreSQL REST API cutting p95 latency by 42% for 50k users "
        "with Redis caching, background queues, observability metrics, structured logging, automated integration testing, and Docker deployment."
    )
    p = _build_rich_profile(long_excerpt=long_ex)
    a = score_resume_assessment(p, resolve_role_spec("Backend Developer"))

    # Inject an unverified evidence item into serialized profile dict; presenter MUST ignore it.
    profile_dict = p.model_dump(mode="json")
    profile_dict["projects"].append({
        "title": "Unverified Project",
        "technologies": ["Kubernetes"],
        "evidence": {
            "source_ref": "L99",
            "source_section": "projects",
            "excerpt": "UNVERIFIED_SECRET_SHOULD_NOT_SHOW",
            "verification_status": "rejected_bad_ref",
        },
    })
    assessment_dict = a.model_dump(mode="json")
    for cat in assessment_dict["categories"]:
        if cat["key"] == "projects_experience":
            cat["evidence_refs"] = list(cat["evidence_refs"]) + ["L99"]

    view = build_dashboard_evidence_view({
        "candidate_profile": profile_dict,
        "resume_assessment": assessment_dict,
        "extraction_quality": profile_dict["extraction_quality"],
    })
    proj_cat = next(c for c in view["categories"] if c["key"] == "projects_experience")
    assert any(item["source_ref"] == "L2" for item in proj_cat["evidence_items"])
    assert all("UNVERIFIED_SECRET_SHOULD_NOT_SHOW" not in item["excerpt"] for item in proj_cat["evidence_items"])
    assert "L99" in proj_cat["refs_without_excerpt"]

    # Long excerpt is truncated cleanly while preserving full text for expandable disclosure.
    ev_l2 = next(item for item in proj_cat["evidence_items"] if item["source_ref"] == "L2")
    assert ev_l2["truncated"] is True
    assert ev_l2["preview"].endswith("...")
    assert len(ev_l2["preview"]) < len(ev_l2["excerpt"])

    # Cross-category isolation: education ref L1 must NOT bleed into projects_experience
    assert all(item["source_ref"] != "L1" for item in proj_cat["evidence_items"])

    # Empty evidence handled cleanly
    empty_p = CandidateProfile(target_role="Backend Developer", extraction_quality=_eq(), extraction_confidence="high")
    empty_a = score_resume_assessment(empty_p, resolve_role_spec("Backend Developer"))
    empty_view = build_dashboard_evidence_view({
        "candidate_profile": empty_p.model_dump(mode="json"),
        "resume_assessment": empty_a.model_dump(mode="json"),
        "extraction_quality": empty_p.extraction_quality.model_dump(mode="json"),
    })
    for c in empty_view["categories"]:
        if c["applicable"]:
            assert c["evidence_items"] == []


# ---------------------------------------------------------------------------
# C. Scoring Categories, Zero vs N/A, Partial Rubric & No Client Recalculation
# ---------------------------------------------------------------------------

def test_six_categories_zero_vs_na_and_partial_rubric_rendering(client):
    p = _build_rich_profile()
    jd_skill_only = extract_deterministic_jd_requirements(
        prepare_jd_lines("Required:\nPython\nFastAPI\nPostgreSQL\n\nPreferred:\nDocker")
    )
    custom_spec = resolve_role_spec("Custom API Specialist")
    a_skill_only = score_resume_assessment(p, custom_spec, jd_requirements=jd_skill_only, jd_provided=True)
    assert a_skill_only.applicable_max_points == 80
    assert a_skill_only.normalized_from_partial_rubric is True

    _seed_dashboard_session(client, profile=p, assessment=a_skill_only)
    html = client.get("/dashboard").get_data(as_text=True)

    # All 6 approved category labels appear
    for label in (
        "Technical Skill Alignment",
        "Relevant Projects &amp; Experience",
        "Role-Specific Competencies",
        "Demonstrated Impact &amp; Achievements",
        "Resume Structure &amp; Clarity",
        "Machine Readability",
    ):
        assert label in html

    # Partial rubric normalization clearly distinguished from raw / 100
    assert "Normalized ATS Match" in html
    assert "Normalized from" in html
    assert "/ 80 applicable points" in html
    assert "not a raw score out of 100" in html
    assert "Not Applicable" in html
    assert "Normalized Estimate" in html
    assert "View Evidence &amp; Subcriteria" in html
    assert "Subcriteria" in html
    assert "Role Relevance" in html

    # Genuine zero-point category stays distinct from Not Applicable
    p_zero = CandidateProfile(target_role="Backend Developer", extraction_quality=_eq(), extraction_confidence="high")
    a_zero = score_resume_assessment(p_zero, resolve_role_spec("Backend Developer"))
    _seed_dashboard_session(client, profile=p_zero, assessment=a_zero)
    html_zero = client.get("/dashboard").get_data(as_text=True)
    assert "0 / 25" in html_zero
    assert "0 pts" in html_zero
    assert "Not Applicable" not in html_zero
    assert "No source-matched resume excerpt is available." in html_zero

    # Client-side JS does not recompute deterministic rubric scores
    dash_js = (Path(__file__).resolve().parent.parent / "static" / "js" / "dashboard.js").read_text(encoding="utf-8")
    assert "overall_score" not in dash_js
    assert "normalized_from_partial_rubric" not in dash_js


# ---------------------------------------------------------------------------
# D. JD Alignment & Unsupported JD Dimensions
# ---------------------------------------------------------------------------

def test_jd_alignment_states_unsupported_dimensions_and_role_only_mode(client):
    p = _build_rich_profile()
    jd_text = (
        "Required:\n"
        "Python\n"
        "FastAPI\n"
        "Kubernetes\n"
        "Bachelor's degree in Computer Science\n"
        "Minimum 3 years of experience\n"
        "Preferred:\n"
        "Redis\n"
        "Go\n"
    )
    jd_lines = prepare_jd_lines(jd_text)
    jd_reqs = extract_deterministic_jd_requirements(jd_lines)
    unsup_dims = extract_unsupported_jd_dimensions(jd_lines)
    a_jd = score_resume_assessment(
        p,
        resolve_role_spec("Backend Developer"),
        jd_requirements=jd_reqs,
        jd_provided=True,
        unsupported_jd_dimensions=unsup_dims,
    )
    _seed_dashboard_session(client, profile=p, assessment=a_jd)
    html_jd = client.get("/dashboard").get_data(as_text=True)

    assert "Job Description Alignment" in html_jd
    assert "Demonstrated (" in html_jd
    assert "Listed, Not Demonstrated" in html_jd
    assert "Partially Demonstrated" in html_jd or "Credit: 0.75×" in html_jd or "Credit: 0.50×" in html_jd
    assert "Not Demonstrated in Submitted Evidence" in html_jd
    assert "Not demonstrated in the submitted resume evidence." in html_jd
    assert "You do not know this skill" not in html_jd
    assert "Tier: Required" in html_jd
    assert "Tier: Preferred" in html_jd
    assert "Job Description Dimensions Not Evaluated" in html_jd
    assert "not included in or passed by the deterministic technical match score" in html_jd
    assert "Degree/academic qualification requirements mentioned in the JD are not automatically scored." in html_jd

    # Role-only assessment must NOT show misleading JD-specific sections
    a_role = score_resume_assessment(p, resolve_role_spec("Backend Developer"))
    _seed_dashboard_session(client, profile=p, assessment=a_role)
    html_role = client.get("/dashboard").get_data(as_text=True)
    assert "Target Role Alignment" in html_role
    assert "Job Description Alignment" not in html_role
    assert "Job Description Dimensions Not Evaluated" not in html_role


# ---------------------------------------------------------------------------
# E. Verification Feedback, Neutral Wording & Credential Disclaimer
# ---------------------------------------------------------------------------

def test_verification_feedback_neutral_language_and_credential_disclaimer(client):
    p = _build_rich_profile(rejected_claims_count=2, eq_overrides={"suspected_multicolumn": True, "suspected_reading_order_issues": True})
    a = score_resume_assessment(p, resolve_role_spec("Backend Developer"))
    _seed_dashboard_session(
        client,
        profile=p,
        assessment=a,
        warnings=["unverified_graduation_year_rejected", "unverified_summary_excluded"],
    )
    html = client.get("/dashboard").get_data(as_text=True)
    assert "Resume Verification Feedback" in html
    assert "2 Excluded" in html
    assert "2 resume claims could not be matched to the extracted source text and were excluded from scoring." in html
    assert "The graduation year could not be confirmed from the education evidence and was excluded." in html
    assert "Some PDF content may not have been extracted in its original reading order." in html
    # Neutral tone: never accuses candidate of fraud/fabrication
    low = html.lower()
    assert "fraudulent" not in low
    assert "fraud" not in low
    assert "fabricated" not in low
    # Credential disclaimer visible with resume-reported certifications
    assert "Certifications &amp; Achievements (Resume-Reported)" in html
    assert "AWS Certified Cloud Practitioner" in html
    assert "Self-reported — not independently authenticated." in html
    assert "Certifications and achievements are resume-reported and not independently authenticated." in html


# ---------------------------------------------------------------------------
# F. XSS Escaping & Version / Rubric Preservation
# ---------------------------------------------------------------------------

def test_xss_payloads_escaped_in_excerpts_requirements_and_warnings(client):
    xss_ex = '<script>alert("ex")</script> Built Python FastAPI service'
    xss_req = '<img src=x onerror="alert(1)">'
    xss_warn = '<svg onload=alert("warn")>'
    p = _build_rich_profile(rejected_claims_count=1)
    a = score_resume_assessment(p, resolve_role_spec("Backend Developer"))

    p_dict = p.model_dump(mode="json")
    p_dict["projects"][0]["evidence"]["excerpt"] = xss_ex
    p_dict["certifications"][0]["description"] = '<script>alert("cert")</script>'
    a_dict = a.model_dump(mode="json")
    a_dict["unsupported_requirements"].append({
        "label": xss_req,
        "tier": "required",
        "status": "not_demonstrated",
        "credit_ratio": "0.00",
        "note": '<script>alert("note")</script>',
        "evidence_refs": [],
    })
    a_dict["unsupported_jd_dimensions"].append('<script>alert("dim")</script>')

    with client.session_transaction() as sess:
        sess["uploaded_filename"] = "resume_00000000000000000000000000000003.pdf"
        sess["analyzed_filename"] = "resume_00000000000000000000000000000003.pdf"
        sess["uploaded_role"] = "Backend Developer"
        sess["analyzed_role"] = "Backend Developer"
        sess["target_role"] = "Backend Developer"
        sess["resume_status"] = "completed"
        sess["ats_score"] = a_dict["overall_score"]
        sess["candidate_profile"] = p_dict
        sess["extraction_quality"] = p_dict["extraction_quality"]
        sess["resume_assessment"] = a_dict
        sess["assessment_status"] = "completed"
        sess["assessment_confidence"] = a_dict["assessment_confidence"]
        sess["rejected_claims_count"] = 1
        sess["profile_warnings"] = [xss_warn]
        sess["jd_provided"] = True

    html = client.get("/dashboard").get_data(as_text=True)
    for raw_tag in (
        '<script>alert("ex")</script>',
        '<img src=x onerror="alert(1)">',
        '<svg onload=alert("warn")>',
        '<script>alert("cert")</script>',
        '<script>alert("note")</script>',
        '<script>alert("dim")</script>',
    ):
        assert raw_tag not in html
    assert "&lt;script&gt;alert" in html
    assert "&lt;img src=x onerror=" in html
    assert "&lt;svg onload=" in html

    # Confirm zero |safe usage inside dashboard.html
    dash_tpl = (Path(__file__).resolve().parent.parent / "templates" / "dashboard.html").read_text(encoding="utf-8")
    assert "|safe" not in dash_tpl
    assert "| safe" not in dash_tpl


def test_phase3d_preserves_versions_and_rubric_weights():
    assert EXTRACTION_VERSION == "3.4"
    assert RESUME_PROMPT_VERSION == "resume-extract-v3.3"
    assert CANDIDATE_SCHEMA_VERSION == "3.3"
    assert RUBRIC_VERSION == "role-v1.3"
    assert SCORING_ENGINE_VERSION == "deterministic-v1.3"
    assert ROLE_CATALOG_VERSION == "roles-v1.2"

    p = _build_rich_profile()
    a = score_resume_assessment(p, resolve_role_spec("Backend Developer"))
    weights = [(c.key, c.max_points) for c in a.categories]
    assert weights == [
        ("technical_skills", 25),
        ("projects_experience", 25),
        ("role_competencies", 20),
        ("impact_achievements", 15),
        ("structure_clarity", 10),
        ("machine_readability", 5),
    ]
