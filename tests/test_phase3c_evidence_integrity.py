"""
Phase 3C final evidence-integrity adversarial tests (P0-1, P0-2, P1-3, P1-4, P1-5, P1-6).
"""

import json
import os
import subprocess
import sys
from pathlib import Path

from schemas.candidate_profile import (
    CANDIDATE_SCHEMA_VERSION,
    EXTRACTION_VERSION,
    RESUME_PROMPT_VERSION,
    RUBRIC_VERSION,
    SCORING_ENGINE_VERSION,
    CandidateProfile,
    CompetencyClaim,
    ContradictionEntry,
    EducationEntry,
    EvidenceReference,
    ExperienceEntry,
    ExtractionQuality,
    ProjectEntry,
    SkillClaim,
    verify_and_build_candidate_profile,
)
from services.ats_scorer import score_resume_assessment
from services.role_matcher import (
    extract_deterministic_jd_requirements,
    prepare_jd_lines,
    resolve_role_spec,
)


def _ev(ref: str, section: str, excerpt: str) -> EvidenceReference:
    return EvidenceReference(source_ref=ref, source_section=section, excerpt=excerpt)


def _eq(**overrides) -> ExtractionQuality:
    data = dict(
        page_count=1,
        pages_processed=1,
        original_char_count=1200,
        processed_char_count=1200,
        word_count=200,
        section_headers_found=["education", "skills", "projects", "experience"],
        extraction_quality="good",
    )
    data.update(overrides)
    return ExtractionQuality(**data)


# ---------------------------------------------------------------------------
# P0-1: Exact Single-Line & Same-Section Range Evidence Verification
# ---------------------------------------------------------------------------

def test_p0_1_adjacent_line_substitution_and_cross_section_ref_rejected():
    src = [
        ("L1", "education", "B.Tech Computer Science 2023-2027 CGPA 8.9/10"),
        ("L2", "projects", "Built Python Flask REST API service cutting latency by 30%"),
        ("L3", "projects", "Deployed using Docker and PostgreSQL with automated unit tests"),
        ("L4", "achievements", "Finalist among 90 teams at Regional Hackathon 2025"),
    ]
    profile, rejected, _ = verify_and_build_candidate_profile(
        {
            "projects": [
                # Cites L1 (education) with text from adjacent L2 -> REJECTED!
                {
                    "title": "Python Flask REST API",
                    "technologies": ["Python", "Flask"],
                    "summary": "",
                    "ref": "L1",
                    "q": "Built Python Flask REST API service cutting latency by 30%",
                },
                # Explicit valid SAME-SECTION range L2-L3 -> ACCEPTED!
                {
                    "title": "Python Flask REST API",
                    "technologies": ["Python", "Flask", "Docker", "PostgreSQL"],
                    "summary": "",
                    "ref": "L2-L3",
                    "q": "Built Python Flask REST API service cutting latency by 30% Deployed using Docker and PostgreSQL with automated unit tests",
                },
            ],
            # Cross-section range L3-L4 (projects + achievements) -> REJECTED!
            "achievements": [
                {
                    "description": "Finalist among 90 teams at Regional Hackathon 2025",
                    "ref": "L3-L4",
                    "q": "automated unit tests Finalist among 90 teams at Regional Hackathon 2025",
                },
            ],
            # Cites L2 (projects) for an education degree -> REJECTED (cross-section mismatch)!
            "education": [
                {
                    "degree": "B.Tech",
                    "field": "Computer Science",
                    "graduation_year": 2027,
                    "ref": "L2",
                    "q": "B.Tech Computer Science 2023-2027 CGPA 8.9/10",
                },
            ],
        },
        target_role="Backend Developer",
        source_lines=src,
    )
    assert len(profile.projects) == 1
    assert profile.projects[0].evidence.source_ref == "L2-L3"
    assert profile.achievements == []
    assert profile.education == []
    assert rejected == 3


# ---------------------------------------------------------------------------
# P0-2: Strong Grounding on "Built a Python calculator." Adversarial Cases
# ---------------------------------------------------------------------------

def test_p0_2_generic_python_word_cannot_validate_fabricated_claims():
    src = [
        ("L1", "projects", "Built a Python calculator."),
        ("L2", "certifications", "Python Certified Beginner (2025)"),
    ]
    profile, rejected, warnings = verify_and_build_candidate_profile(
        {
            "projects": [
                # MUST REJECT fabricated project title sharing "Python"
                {"title": "Python Kubernetes Platform", "technologies": ["Python", "Kubernetes"], "ref": "L1", "q": "Built a Python calculator."},
                # Legitimate short project title -> MUST ACCEPT, but fabricated summary MUST be dropped!
                {"title": "Python Calculator", "technologies": ["Python"], "summary": "Python banking infrastructure", "ref": "L1", "q": "Built a Python calculator."},
            ],
            "achievements": [
                # MUST REJECT fabricated achievement sharing "Python"
                {"description": "Python Competition Winner", "ref": "L1", "q": "Built a Python calculator."},
            ],
            "certifications": [
                # MUST REJECT fabricated certification on project line
                {"description": "Python Certified Professional", "ref": "L1", "q": "Built a Python calculator."},
                # MUST REJECT upgraded level ("Professional" vs "Beginner" on L2!)
                {"description": "Python Certified Professional", "ref": "L2", "q": "Python Certified Beginner (2025)"},
                # Legitimate exact credential -> ACCEPTED (still self-reported, 0.5 pt max each)
                {"description": "Python Certified Beginner", "ref": "L2", "q": "Python Certified Beginner (2025)"},
            ],
        },
        target_role="Backend Developer",
        source_lines=src,
        extraction_metadata={"word_count": 100, "extraction_quality": "good", "section_headers_found": ["projects", "certifications"]},
    )
    assert len(profile.projects) == 1
    assert profile.projects[0].title == "Python Calculator"
    assert profile.projects[0].summary == ""
    assert profile.projects[0].summary_verified is False
    assert "unverified_summary_excluded" in warnings
    assert profile.achievements == []
    assert [c.description for c in profile.certifications] == ["Python Certified Beginner"]
    assert rejected == 4


# ---------------------------------------------------------------------------
# P1-3: Negation & Aspirational-Context Protection Across All 4 Stages
# ---------------------------------------------------------------------------

def test_p1_3_negation_and_aspirational_clauses_block_skill_project_and_competency_credit():
    src = [
        ("L1", "projects", "No experience with API design. Planning to learn Kubernetes. Interested in learning database optimization."),
        ("L2", "projects", "Familiar with Python but no hands-on project experience."),
        ("L3", "projects", "Built Flask web service with PostgreSQL."),
    ]
    profile, rejected, _ = verify_and_build_candidate_profile(
        {
            "programming_languages": [
                {"name": "Python", "usage": "demonstrated", "ref": "L2", "q": src[1][2]},
            ],
            "frameworks": [
                {"name": "Flask", "usage": "demonstrated", "ref": "L3", "q": src[2][2]},
            ],
            "cloud_devops_tools": [
                {"name": "Kubernetes", "usage": "demonstrated", "ref": "L1", "q": src[0][2]},
            ],
            "demonstrated_competencies": [
                {"competency": "api_design", "ref": "L1", "q": src[0][2]},
                {"competency": "query_optimization", "ref": "L1", "q": src[0][2]},
            ],
            "projects": [
                {"title": "Flask Web Service", "technologies": ["Flask", "PostgreSQL"], "ref": "L3", "q": src[2][2]},
            ],
        },
        target_role="Backend Developer",
        source_lines=src,
        extraction_metadata={"word_count": 120, "extraction_quality": "good", "section_headers_found": ["projects"]},
    )
    # Kubernetes negated & both competencies negated -> rejected
    assert profile.cloud_devops_tools == []
    assert profile.demonstrated_competencies == []
    assert rejected == 3
    # Python without hands-on project experience MUST be downgraded to listed (NOT demonstrated)!
    py = next(s for s in profile.programming_languages if s.name == "Python")
    assert py.usage == "listed"
    # Unrelated valid Flask skill MUST remain demonstrated!
    fl = next(s for s in profile.frameworks if s.name == "Flask")
    assert fl.usage == "demonstrated"

    # Scorer-level defense-in-depth even if a caller constructs negated entries directly
    neg_entry = ProjectEntry(
        title="Learning Notes",
        technologies=["Kubernetes"],
        summary="",
        evidence=_ev("L1", "projects", "No experience with API design. Planning to learn Kubernetes. Interested in learning database optimization. Familiar with Python but no hands-on project experience."),
    )
    p_direct = CandidateProfile(
        target_role="Custom Cloud Ops",
        projects=[neg_entry],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    jd = extract_deterministic_jd_requirements(prepare_jd_lines("Required:\nKubernetes\nPython\nAPI design\nQuery optimization"))
    res = score_resume_assessment(p_direct, resolve_role_spec("Custom Cloud Ops"), jd_requirements=jd, jd_provided=True)
    assert res.categories[0].exact_decimal == "0.00"
    assert res.categories[1].exact_decimal == "0.00"
    assert res.categories[2].exact_decimal == "0.00"


# ---------------------------------------------------------------------------
# P1-4: Relevant Full-Time Experience Required to Lift Mid/Senior 12/25 Cap
# ---------------------------------------------------------------------------

def test_p1_4_mid_senior_cap_requires_domain_relevant_fulltime_work():
    be = resolve_role_spec("Backend Developer")

    # 1. Purely academic / internship history -> capped at 12/25 for senior
    p_academic = CandidateProfile(
        target_role="Backend Developer",
        target_seniority="senior",
        internships=[
            ExperienceEntry(title="Backend Intern", technologies=["Python", "FastAPI", "PostgreSQL"], has_quantified_impact=True, verified_metric="40%", evidence=_ev("L1", "internships", "Architected FastAPI PostgreSQL REST API cutting latency 40%")),
        ],
        projects=[
            ProjectEntry(title="Rate Limiter", technologies=["Python", "Redis", "Docker"], has_quantified_impact=True, verified_metric="10k req/s", evidence=_ev("L2", "projects", "Owned and scaled Python Redis Docker rate limiter handling 10k req/s")),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_acad = score_resume_assessment(p_academic, be, target_seniority="senior")
    assert r_acad.categories[1].awarded_points <= 12
    assert r_acad.categories[1].subcriteria["relevant_fulltime_roles"] == "0"

    # 2. Unrelated full-time job (marketing manager) + strong academic project -> STILL capped at 12/25!
    p_unrelated_work = p_academic.model_copy(update={
        "professional_experience": [
            ExperienceEntry(title="Marketing Manager", technologies=[], evidence=_ev("L3", "experience", "Led brand marketing campaigns across print and social media")),
        ],
    })
    r_unrel = score_resume_assessment(p_unrelated_work, be, target_seniority="senior")
    assert r_unrel.categories[1].awarded_points <= 12
    assert r_unrel.categories[1].subcriteria["relevant_fulltime_roles"] == "0"

    # 3. Missing employment -> 0/25
    p_missing = CandidateProfile(target_role="Backend Developer", target_seniority="senior", extraction_quality=_eq(), extraction_confidence="high")
    assert score_resume_assessment(p_missing, be, target_seniority="senior").categories[1].awarded_points == 0

    # 4. Domain-relevant full-time work -> lifts the 12/25 cap cleanly!
    p_relevant = CandidateProfile(
        target_role="Backend Developer",
        target_seniority="senior",
        professional_experience=[
            ExperienceEntry(title="Senior Backend Engineer", technologies=["Python", "FastAPI", "PostgreSQL"], has_quantified_impact=True, verified_metric="42%", evidence=_ev("L1", "experience", "Architected FastAPI PostgreSQL REST API cutting p95 latency 42%")),
            ExperienceEntry(title="Backend Engineer", technologies=["Python", "Flask", "Redis"], has_quantified_impact=True, verified_metric="55%", evidence=_ev("L2", "experience", "Owned Flask Redis API cutting query time 55%")),
            ExperienceEntry(title="Software Engineer", technologies=["Python", "Docker", "PostgreSQL"], has_quantified_impact=True, verified_metric="30%", evidence=_ev("L3", "experience", "Scaled Docker PostgreSQL worker pipeline cutting cost 30%")),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_rel = score_resume_assessment(p_relevant, be, target_seniority="senior")
    assert r_rel.categories[1].awarded_points > 20
    assert r_rel.categories[1].subcriteria["relevant_fulltime_roles"] == "3"

    # 5. Same academic profile under INTERN seniority keeps full fair credit (> 20/25)
    r_intern = score_resume_assessment(p_academic, be, target_seniority="intern")
    assert r_intern.categories[1].awarded_points >= 20


# ---------------------------------------------------------------------------
# P1-5: Evidence Confidence Requires Actual Evidence
# ---------------------------------------------------------------------------

def test_p1_5_evidence_confidence_matrix():
    be = resolve_role_spec("Backend Developer")

    # No verified evidence + good extraction -> MUST NOT be High!
    p_none = CandidateProfile(target_role="Backend Developer", extraction_quality=_eq(extraction_quality="good"), extraction_confidence="high")
    assert score_resume_assessment(p_none, be).assessment_confidence == "insufficient_evidence"

    # One verified claim -> medium (never high)
    p_one = CandidateProfile(
        target_role="Backend Developer",
        programming_languages=[SkillClaim(name="Python", usage="listed", evidence=_ev("L1", "skills", "Python"))],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    assert score_resume_assessment(p_one, be).assessment_confidence == "medium"

    # Multiple consistent verified claims incl. project -> high
    p_multi = CandidateProfile(
        target_role="Backend Developer",
        education=[EducationEntry(degree="B.Tech", field="CS", evidence=_ev("L1", "education", "B.Tech CS 2026"))],
        programming_languages=[SkillClaim(name="Python", usage="demonstrated", evidence=_ev("L2", "projects", "Built Python FastAPI service"))],
        projects=[ProjectEntry(title="FastAPI Service", technologies=["Python"], evidence=_ev("L2", "projects", "Built Python FastAPI service"))],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_multi = score_resume_assessment(p_multi, be)
    assert r_multi.assessment_confidence == "high"
    assert r_multi.authenticity_status == "resume_reported_unauthenticated"

    # Numerous rejected claims -> low
    assert score_resume_assessment(p_multi.model_copy(update={"rejected_claims_count": 5}), be).assessment_confidence == "low"

    # Contradictory claims -> capped at medium
    p_contra = p_multi.model_copy(update={"contradictions": [ContradictionEntry(topic="Dates", detail="Conflicting graduation year", source_refs=["L1"])]})
    assert score_resume_assessment(p_contra, be).assessment_confidence == "medium"

    # Low and partial extraction quality
    assert score_resume_assessment(p_multi.model_copy(update={"extraction_quality": _eq(extraction_quality="low"), "extraction_confidence": "low"}), be).assessment_confidence == "low"
    assert score_resume_assessment(p_multi.model_copy(update={"extraction_quality": _eq(extraction_quality="partial"), "extraction_confidence": "medium"}), be).assessment_confidence == "medium"


# ---------------------------------------------------------------------------
# P1-6: Top-Level graduation_year Must Be Source-Verified
# ---------------------------------------------------------------------------

def test_p1_6_fabricated_graduation_year_rejected():
    src = [
        ("L1", "education", "B.Tech Computer Science, Ongoing"),
        ("L2", "experience", "Interned at Demo Corp in 2024"),
    ]
    # Fabricated 2028 not in education -> MUST be None & rejected
    p_fab, rej_fab, warn_fab = verify_and_build_candidate_profile(
        {
            "graduation_year": 2028,
            "education": [{"degree": "B.Tech", "field": "Computer Science", "ref": "L1", "q": src[0][2]}],
        },
        target_role="Backend Developer",
        source_lines=src,
    )
    assert p_fab.graduation_year is None
    assert "unverified_graduation_year_rejected" in warn_fab
    assert rej_fab == 1

    # Random work-history year (2024) on L2 MUST NOT validate graduation_year!
    p_work_yr, rej_work_yr, _ = verify_and_build_candidate_profile(
        {"graduation_year": 2024},
        target_role="Backend Developer",
        source_lines=src,
    )
    assert p_work_yr.graduation_year is None
    assert rej_work_yr == 1

    # Genuine education year (2027) on verified education entry -> ACCEPTED!
    p_ok, rej_ok, _ = verify_and_build_candidate_profile(
        {
            "graduation_year": 2027,
            "education": [{"degree": "B.Tech", "field": "Computer Science", "graduation_year": 2027, "ref": "L1", "q": "B.Tech Computer Science, Expected 2027"}],
        },
        target_role="Backend Developer",
        source_lines=[("L1", "education", "B.Tech Computer Science, Expected 2027")],
    )
    assert p_ok.graduation_year == 2027
    assert p_ok.education[0].graduation_year == 2027
    assert rej_ok == 0


def test_p1_education_graduation_year_integrity_cases():
    # 1 & 2 & 6: Ongoing with nested + top-level fabricated 2028 -> neither survives, degree retained,
    # single warning & single rejection count (no duplicate warning/count).
    src_ongoing = [
        ("L1", "education", "B.Tech Computer Science, Ongoing"),
        ("L2", "experience", "Interned at Demo Corp in 2024"),
        ("L3", "summary", "Software developer active since 2021"),
        ("L4", "general", "Portfolio updated 2022"),
    ]
    p_both, rej_both, warn_both = verify_and_build_candidate_profile(
        {
            "graduation_year": 2028,
            "education": [{"degree": "B.Tech", "field": "Computer Science", "graduation_year": 2028, "ref": "L1", "q": "B.Tech Computer Science, Ongoing"}],
        },
        target_role="Backend Developer",
        source_lines=src_ongoing,
    )
    assert len(p_both.education) == 1
    assert p_both.education[0].degree == "B.Tech"
    assert p_both.education[0].graduation_year is None
    assert p_both.graduation_year is None
    assert rej_both == 1
    assert warn_both.count("unverified_graduation_year_rejected") == 1

    # 1b: Nested-only fabricated year on Ongoing education line -> rejected, degree retained.
    p_nested, rej_nested, warn_nested = verify_and_build_candidate_profile(
        {
            "education": [{"degree": "B.Tech", "field": "Computer Science", "graduation_year": 2028, "ref": "L1", "q": "B.Tech Computer Science, Ongoing"}],
        },
        target_role="Backend Developer",
        source_lines=src_ongoing,
    )
    assert len(p_nested.education) == 1
    assert p_nested.education[0].graduation_year is None
    assert p_nested.graduation_year is None
    assert rej_nested == 1
    assert "unverified_graduation_year_rejected" in warn_nested

    # 3: Legitimate formats + shortened LLM quote validated against full source line/range.
    for edu_line in (
        "B.Tech Computer Science, Expected 2027",
        "B.Tech Computer Science, Graduation: 2027",
        "B.Tech Computer Science, Class of 2027",
        "B.Tech Computer Science, 2023\u20132027",
    ):
        p_legit, rej_legit, warn_legit = verify_and_build_candidate_profile(
            {
                "graduation_year": 2027,
                "education": [{"degree": "B.Tech", "field": "Computer Science", "graduation_year": 2027, "ref": "L1", "q": "B.Tech Computer Science"}],
            },
            target_role="Backend Developer",
            source_lines=[("L1", "education", edu_line)],
        )
        assert p_legit.education[0].graduation_year == 2027, edu_line
        assert p_legit.graduation_year == 2027, edu_line
        assert rej_legit == 0, edu_line
        assert warn_legit == [], edu_line

    # 3b: Consecutive same-section education range L1-L2 supports graduation year on L2.
    p_rng, rej_rng, _ = verify_and_build_candidate_profile(
        {
            "graduation_year": 2027,
            "education": [{"degree": "B.Tech", "field": "Computer Science", "graduation_year": 2027, "ref": "L1-L2", "q": "B.Tech Computer Science Expected May 2027"}],
        },
        target_role="Backend Developer",
        source_lines=[
            ("L1", "education", "B.Tech Computer Science"),
            ("L2", "education", "Expected May 2027"),
        ],
    )
    assert p_rng.education[0].graduation_year == 2027
    assert p_rng.graduation_year == 2027
    assert rej_rng == 0

    # 4b: Range start year (2023) and Ongoing/Present date ranges must NOT validate graduation_year.
    for bad_line, bad_yr in (
        ("B.Tech Computer Science, 2023\u20132027", 2023),
        ("B.Tech Computer Science, 2023 - Present", 2023),
        ("B.Tech Computer Science, Started 2023, Ongoing", 2023),
        ("B.Tech Computer Science, Ongoing (University founded 1998)", 1998),
    ):
        p_bad, rej_bad, warn_bad = verify_and_build_candidate_profile(
            {
                "graduation_year": bad_yr,
                "education": [{"degree": "B.Tech", "field": "Computer Science", "graduation_year": bad_yr, "ref": "L1", "q": bad_line}],
            },
            target_role="Backend Developer",
            source_lines=[("L1", "education", bad_line)],
        )
        assert p_bad.education[0].graduation_year is None, (bad_line, bad_yr)
        assert p_bad.graduation_year is None, (bad_line, bad_yr)
        assert rej_bad == 1, (bad_line, bad_yr)
        assert "unverified_graduation_year_rejected" in warn_bad

    # 5: Work-history (2024), summary (2021), or general (2022) year must NEVER validate graduation_year.
    for stray_yr in (2024, 2021, 2022):
        p_stray, rej_stray, warn_stray = verify_and_build_candidate_profile(
            {
                "graduation_year": stray_yr,
                "education": [{"degree": "B.Tech", "field": "Computer Science", "graduation_year": stray_yr, "ref": "L1", "q": "B.Tech Computer Science, Ongoing"}],
            },
            target_role="Backend Developer",
            source_lines=src_ongoing,
        )
        assert p_stray.education[0].graduation_year is None, stray_yr
        assert p_stray.graduation_year is None, stray_yr
        assert rej_stray == 1, stray_yr
        assert warn_stray.count("unverified_graduation_year_rejected") == 1


def test_p2_negation_tightening_and_positive_without_phrasing():
    src = [
        ("L1", "projects", "Built API without downtime using Redis and PostgreSQL."),
        ("L2", "projects", "Built a Redis-backed service without downtime."),
        ("L3", "projects", "No Kubernetes. No Docker experience. Currently learning Kubernetes. Exploring Redis."),
        ("L4", "projects", "Built Flask API with PostgreSQL. Exploring Redis."),
        ("L5", "projects", "No Kubernetes experience, but built Flask API."),
        ("L6", "projects", "Built Flask API with PostgreSQL, but no hands-on Kubernetes experience."),
        ("L7", "projects", "Built machine learning pipeline in Python."),
    ]
    prof, rej, _ = verify_and_build_candidate_profile(
        {
            "databases": [
                {"name": "Redis", "usage": "demonstrated", "ref": "L1", "q": src[0][2]},
                {"name": "PostgreSQL", "usage": "demonstrated", "ref": "L1", "q": src[0][2]},
            ],
            "cloud_devops_tools": [
                {"name": "Kubernetes", "usage": "demonstrated", "ref": "L3", "q": src[2][2]},
                {"name": "Docker", "usage": "demonstrated", "ref": "L3", "q": src[2][2]},
                {"name": "Kubernetes", "usage": "demonstrated", "ref": "L5", "q": src[4][2]},
                {"name": "Kubernetes", "usage": "demonstrated", "ref": "L6", "q": src[5][2]},
            ],
            "other_tools": [
                {"name": "Redis", "usage": "demonstrated", "ref": "L4", "q": src[3][2]},
            ],
            "frameworks": [
                {"name": "Flask", "usage": "demonstrated", "ref": "L4", "q": src[3][2]},
                {"name": "Flask", "usage": "demonstrated", "ref": "L5", "q": src[4][2]},
                {"name": "Flask", "usage": "demonstrated", "ref": "L6", "q": src[5][2]},
            ],
            "programming_languages": [
                {"name": "Python", "usage": "demonstrated", "ref": "L7", "q": src[6][2]},
            ],
            "projects": [
                {"title": "API Without Downtime", "technologies": ["Redis", "PostgreSQL"], "ref": "L1", "q": src[0][2]},
                {"title": "Redis Service", "technologies": ["Redis"], "ref": "L2", "q": src[1][2]},
                {"title": "Machine Learning Pipeline", "technologies": ["Python"], "ref": "L7", "q": src[6][2]},
            ],
        },
        target_role="Backend Developer",
        source_lines=src,
        extraction_metadata={"word_count": 150, "extraction_quality": "good", "section_headers_found": ["projects"]},
    )
    # Positive skills in "without downtime" survive as demonstrated!
    db_map = {s.name: s.usage for s in prof.databases}
    assert db_map["Redis"] == "demonstrated"
    assert db_map["PostgreSQL"] == "demonstrated"
    assert prof.other_tools == []  # Redis in L4 ("Exploring Redis.") rejected!
    assert prof.cloud_devops_tools == []  # All negated/learning Kubernetes & Docker rejected!
    assert rej == 5
    # Unrelated positive clauses in L4/L5/L6 and "machine learning" in L7 stay intact!
    assert any(s.name == "Flask" and s.usage == "demonstrated" for s in prof.frameworks)
    assert any(s.name == "Python" and s.usage == "demonstrated" for s in prof.programming_languages)
    assert any("Redis" in p.technologies and "PostgreSQL" in p.technologies for p in prof.projects)

    # Confirm unrelated Flask skill on a scoped no-hands-on line stays demonstrated independently.
    p_l6, rej_l6, _ = verify_and_build_candidate_profile(
        {
            "frameworks": [{"name": "Flask", "usage": "demonstrated", "ref": "L6", "q": src[5][2]}],
            "cloud_devops_tools": [{"name": "Kubernetes", "usage": "demonstrated", "ref": "L6", "q": src[5][2]}],
        },
        target_role="Backend Developer",
        source_lines=src,
    )
    assert [s.usage for s in p_l6.frameworks] == ["demonstrated"]
    assert p_l6.cloud_devops_tools == []
    assert rej_l6 == 1

    # Confirm positive "without downtime" keeps legitimate deterministic score (not zeroed!)
    be = resolve_role_spec("Backend Developer")
    p_pos = CandidateProfile(
        target_role="Backend Developer",
        databases=[
            SkillClaim(name="Redis", usage="demonstrated", evidence=_ev("L1", "projects", src[0][2])),
            SkillClaim(name="PostgreSQL", usage="demonstrated", evidence=_ev("L1", "projects", src[0][2])),
        ],
        projects=[
            ProjectEntry(title="API Service", technologies=["Redis", "PostgreSQL"], evidence=_ev("L1", "projects", src[0][2])),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_pos = score_resume_assessment(p_pos, be)
    assert r_pos.categories[0].awarded_points > 0
    assert r_pos.categories[1].awarded_points > 0

    # Confirm explicit negative/aspirational statements yield 0.00 in scorer even via direct construction
    jd = extract_deterministic_jd_requirements(prepare_jd_lines("Required:\nKubernetes\nDocker\nRedis"))
    p_neg = CandidateProfile(
        target_role="Custom Infra Role",
        projects=[
            ProjectEntry(title="Notes", technologies=["Kubernetes", "Docker", "Redis"], evidence=_ev("L3", "projects", src[2][2])),
            ProjectEntry(title="Explicit Skip", technologies=["Redis"], evidence=_ev("L8", "projects", "Built API without using Redis.")),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_neg = score_resume_assessment(p_neg, resolve_role_spec("Custom Infra Role"), jd_requirements=jd, jd_provided=True)
    assert r_neg.categories[0].exact_decimal == "0.00"
    assert r_neg.categories[1].exact_decimal == "0.00"


def test_p2_qualitative_impact_ignores_negated_and_aspirational_clauses():
    be = resolve_role_spec("Backend Developer")

    p_neg = CandidateProfile(
        target_role="Backend Developer",
        projects=[
            ProjectEntry(
                title="Testing Note",
                technologies=[],
                evidence=_ev("L1", "projects", "No experience with automated testing."),
            ),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_neg = score_resume_assessment(p_neg, be)
    c4_neg = next(c for c in r_neg.categories if c.key == "impact_achievements")
    assert c4_neg.subcriteria["qualitative_items"] == "0"
    assert c4_neg.exact_decimal == "0.00"

    p_pos = CandidateProfile(
        target_role="Backend Developer",
        projects=[
            ProjectEntry(
                title="Testing Upgrade",
                technologies=[],
                evidence=_ev("L1", "projects", "Improved automated testing coverage."),
            ),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_pos = score_resume_assessment(p_pos, be)
    c4_pos = next(c for c in r_pos.categories if c.key == "impact_achievements")
    assert c4_pos.subcriteria["qualitative_items"] == "1"
    assert c4_pos.exact_decimal == "2.00"

    # Mixed excerpt: negated clause must NOT award qualitative impact, positive skill remains intact.
    p_mix = CandidateProfile(
        target_role="Backend Developer",
        projects=[
            ProjectEntry(
                title="Flask API",
                technologies=["Flask"],
                evidence=_ev("L1", "projects", "No experience with automated testing. Built Flask API with PostgreSQL."),
            ),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_mix = score_resume_assessment(p_mix, be)
    c4_mix = next(c for c in r_mix.categories if c.key == "impact_achievements")
    assert c4_mix.subcriteria["qualitative_items"] == "0"
    assert c4_mix.exact_decimal == "0.00"
    assert r_mix.categories[0].awarded_points > 0


def test_version_constants_updated_for_evidence_integrity():
    assert EXTRACTION_VERSION == "3.4"
    assert RESUME_PROMPT_VERSION == "resume-extract-v3.3"
    assert CANDIDATE_SCHEMA_VERSION == "3.3"
    assert RUBRIC_VERSION == "role-v1.3"
    assert SCORING_ENGINE_VERSION == "deterministic-v1.3"


def test_five_seed_determinism_on_evidence_integrity_profile():
    repo_root = str(Path(__file__).resolve().parent.parent)
    code = r"""
import json, sys
sys.path.insert(0, %r)
from schemas.candidate_profile import verify_and_build_candidate_profile
from services.ats_scorer import score_resume_assessment
from services.role_matcher import resolve_role_spec
src = [
    ('L1', 'education', 'B.Tech Computer Science 2023-2027'),
    ('L2', 'projects', 'Built Python Flask REST API service cutting latency by 35%% with PostgreSQL'),
    ('L3', 'projects', 'No experience with API design. Planning to learn Kubernetes.'),
]
prof, rej, warns = verify_and_build_candidate_profile({
    'graduation_year': 2027,
    'education': [{'degree': 'B.Tech', 'field': 'Computer Science', 'graduation_year': 2027, 'ref': 'L1', 'q': src[0][2]}],
    'programming_languages': [{'name': 'Python', 'usage': 'demonstrated', 'ref': 'L2', 'q': src[1][2]}],
    'frameworks': [{'name': 'Flask', 'usage': 'demonstrated', 'ref': 'L2', 'q': src[1][2]}],
    'projects': [{'title': 'Python Flask REST API', 'technologies': ['Python', 'Flask', 'PostgreSQL'], 'ref': 'L2', 'q': src[1][2]}],
    'demonstrated_competencies': [{'competency': 'api_design', 'ref': 'L2', 'q': src[1][2]}],
}, target_role='Backend Developer', source_lines=src, extraction_metadata={'word_count': 150, 'extraction_quality': 'good', 'section_headers_found': ['education', 'projects']})
res = score_resume_assessment(prof, resolve_role_spec('Backend Developer'))
print(json.dumps({'rejected': rej, 'warnings': warns, 'result': res.model_dump(mode='json')}, sort_keys=True))
""" % repo_root
    outs = []
    for seed in ("7", "42", "2026", "54321", "31415926"):
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = seed
        proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
        outs.append(proc.stdout.strip())
    assert all(o == outs[0] for o in outs)
