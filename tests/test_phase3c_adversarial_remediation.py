"""
Mandatory Phase 3C independent-review remediation adversarial tests.

Covers all 12 required adversarial scenarios plus:
- 5-seed PYTHONHASHSEED subprocess full-assessment determinism check
- 15-role catalog integrity audit (zero duplicates, zero core/preferred overlap,
  disjoint competency patterns, safe R/C/Go boundaries, empty custom role)
- Cross-category deduplication (work vs internship vs project, renamed title/summary)
- Confidence matrix (low extraction quality NEVER produces High confidence)
- Version-constant cache invalidation against v3.1 / v1.0 keys
- Unselected-project ownership isolation & preferred-only Mode B cap
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from agents.resume.resume_agent import build_resume_cache_key
from schemas.candidate_profile import (
    CANDIDATE_SCHEMA_VERSION,
    EXTRACTION_VERSION,
    RESUME_PROMPT_VERSION,
    ROLE_CATALOG_VERSION,
    RUBRIC_VERSION,
    SCORING_ENGINE_VERSION,
    CandidateProfile,
    CompetencyClaim,
    EducationEntry,
    EvidenceReference,
    ExperienceEntry,
    ExtractionQuality,
    ProjectEntry,
    SkillClaim,
    verify_and_build_candidate_profile,
)
from schemas.role_catalog import (
    COMPETENCY_PATTERNS,
    ROLE_CATALOG,
    build_skill_match_regex,
    canonicalize_skill,
    pattern_matches_text,
)
from services.ats_scorer import score_resume_assessment
from services.role_matcher import (
    extract_deterministic_jd_requirements,
    extract_unsupported_jd_dimensions,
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
# 1-5: P0 Evidence Verification & Anti-Fabrication
# ---------------------------------------------------------------------------

def test_01_fabricated_demonstrated_competencies_without_source_evidence_rejected():
    src = [("L1", "projects", "Built a simple Python calculator script.")]
    profile, rejected, _ = verify_and_build_candidate_profile(
        {
            "demonstrated_competencies": [
                "api_design",
                "auth_security",
                "query_optimization",
                {"competency": "auth_security", "ref": "L1", "q": "Built a simple Python calculator script."},
                {"competency": "nonexistent_comp", "ref": "L1", "q": "Built a simple Python calculator script."},
            ],
        },
        target_role="Backend Developer",
        source_lines=src,
        extraction_metadata={"word_count": 120, "extraction_quality": "good", "section_headers_found": ["projects"]},
    )
    assert profile.demonstrated_competencies == []
    assert rejected == 5

    res = score_resume_assessment(profile, resolve_role_spec("Backend Developer"))
    assert res.categories[2].awarded_points == 0
    assert res.categories[2].evidence_refs == []
    for cat in res.categories:
        assert "profile" not in cat.evidence_refs


def test_02_fabricated_project_title_or_summary_attached_to_unrelated_quote_rejected():
    src = [("L1", "projects", "Built a static HTML portfolio page for personal blog.")]
    profile, rejected, warnings = verify_and_build_candidate_profile(
        {
            "projects": [
                # Completely unrelated title attached to real quote -> REJECTED
                {
                    "title": "Distributed Kubernetes Payment Engine",
                    "technologies": ["Kubernetes", "Go"],
                    "summary": "Scaled checkout traffic to 50k rps",
                    "has_quantified_impact": True,
                    "ref": "L1",
                    "q": "Built a static HTML portfolio page for personal blog.",
                },
                # Valid title, fabricated summary + fake metric -> summary cleared, metric rejected
                {
                    "title": "HTML Portfolio",
                    "technologies": ["HTML"],
                    "summary": "Reduced backend API latency by 90% serving 100k users on AWS",
                    "has_quantified_impact": True,
                    "ref": "L1",
                    "q": "Built a static HTML portfolio page for personal blog.",
                },
            ],
        },
        target_role="Backend Developer",
        source_lines=src,
    )
    assert rejected == 1
    assert len(profile.projects) == 1
    kept = profile.projects[0]
    assert kept.summary == ""
    assert kept.summary_verified is False
    assert kept.has_quantified_impact is False
    assert kept.verified_metric is None
    assert "unverified_summary_excluded" in warnings
    # Score must NOT credit AWS, API latency, Kubernetes, or Go
    res = score_resume_assessment(profile, resolve_role_spec("Backend Developer"))
    assert res.categories[0].awarded_points == 0
    assert res.categories[1].awarded_points == 0
    assert res.categories[3].awarded_points == 0


def test_03_fabricated_certification_and_degree_on_unrelated_line_rejected():
    src = [
        ("L1", "skills", "Python, SQL, Flask, Git"),
        ("L2", "projects", "Built Flask web application deployed on AWS"),
        ("L3", "certifications", "AWS Certified Solutions Architect - Associate (2025)"),
    ]
    profile, rejected, _ = verify_and_build_candidate_profile(
        {
            "education": [
                # Fabricated PhD attached to skills line -> REJECTED
                {"degree": "PhD", "field": "Computer Science", "ref": "L1", "q": "Python, SQL, Flask, Git"},
            ],
            "certifications": [
                # Fabricated cert attached to unrelated deployment quote -> REJECTED (no credential indicator)
                {"description": "AWS Certified Solutions Architect", "ref": "L2", "q": "Built Flask web application deployed on AWS"},
                # Legitimate self-reported cert on L3 -> ACCEPTED with bounded 0.5 pt credit only
                {"description": "AWS Certified Solutions Architect - Associate", "ref": "L3", "q": "AWS Certified Solutions Architect - Associate (2025)"},
            ],
        },
        target_role="Backend Developer",
        source_lines=src,
        extraction_metadata={"word_count": 140, "extraction_quality": "good", "section_headers_found": ["skills", "projects", "certifications"]},
    )
    assert profile.education == []
    assert len(profile.certifications) == 1
    assert rejected == 2

    res = score_resume_assessment(profile, resolve_role_spec("Backend Developer"))
    impact = res.categories[3]
    # Single self-reported certification earns 0.5 pt (NOT 2.5 pts!), clearly disclaimed
    assert impact.exact_decimal == "0.50"
    assert impact.subcriteria["certifications_self_reported"] == "1"
    assert "not independently authenticated" in res.credential_disclaimer.lower()


def test_04_05_fabricated_achievements_and_academic_marks_rejected():
    src = [
        ("L1", "education", "B.Tech CSE 2024-2028, CGPA 9.5/10, 95% academic score, Class 12th 92% marks"),
        ("L2", "projects", "Built CRUD app in Python"),
    ]
    profile, rejected, _ = verify_and_build_candidate_profile(
        {
            "achievements": [
                # Fabricated award attached to education line -> REJECTED
                {"description": "Winner of National AI Hackathon", "ref": "L1", "q": src[0][2]},
                # Academic 95% claimed as 95% latency/performance improvement -> REJECTED
                {"description": "Improved system speed by 95%", "ref": "L1", "q": src[0][2]},
            ],
            "projects": [
                {
                    "title": "CRUD App",
                    "technologies": ["Python"],
                    "summary": "Reduced latency by 95%",
                    "has_quantified_impact": True,
                    "ref": "L1",
                    "q": src[0][2],
                },
                {
                    "title": "Python CRUD",
                    "technologies": ["Python"],
                    "summary": "Built CRUD app in Python",
                    "has_quantified_impact": True,
                    "ref": "L2",
                    "q": "Built CRUD app in Python",
                },
            ],
        },
        target_role="Backend Developer",
        source_lines=src,
    )
    assert profile.achievements == []
    assert rejected >= 3
    for p in profile.projects:
        assert p.has_quantified_impact is False
        assert p.verified_metric is None


# ---------------------------------------------------------------------------
# 6: Duplicate Evidence Protection (Cross-Category + Renamed)
# ---------------------------------------------------------------------------

def test_06_duplicate_projects_and_cross_category_entries_do_not_inflate_score():
    ex = "Built FastAPI and PostgreSQL REST API service cutting p95 latency by 40% for 5k users"
    base = CandidateProfile(
        target_role="Backend Developer",
        projects=[
            ProjectEntry(title="Order API", technologies=["FastAPI", "PostgreSQL"], summary="REST API", has_quantified_impact=True, verified_metric="40%", evidence=_ev("L2", "projects", ex)),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    dup_renamed_title = CandidateProfile(
        target_role="Backend Developer",
        projects=[
            ProjectEntry(title="Order API", technologies=["FastAPI", "PostgreSQL"], summary="REST API", has_quantified_impact=True, verified_metric="40%", evidence=_ev("L2", "projects", ex)),
            ProjectEntry(title="Completely Different Title", technologies=["FastAPI", "PostgreSQL"], summary="Different summary words", has_quantified_impact=True, verified_metric="40%", evidence=_ev("L2", "projects", ex)),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    dup_cross_category = CandidateProfile(
        target_role="Backend Developer",
        internships=[
            ExperienceEntry(title="Backend Intern Project", technologies=["FastAPI", "PostgreSQL"], summary="API intern", has_quantified_impact=True, verified_metric="40%", evidence=_ev("L2", "internships", ex)),
        ],
        professional_experience=[
            ExperienceEntry(title="Full Time Order Service", technologies=["FastAPI", "PostgreSQL"], summary="Prod API", has_quantified_impact=True, verified_metric="40%", evidence=_ev("L2", "experience", ex)),
        ],
        projects=[
            ProjectEntry(title="Order API", technologies=["FastAPI", "PostgreSQL"], summary="Same excerpt", has_quantified_impact=True, verified_metric="40%", evidence=_ev("L2", "projects", ex)),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )

    spec = resolve_role_spec("Backend Developer")
    r_base = score_resume_assessment(base, spec)
    r_dup_title = score_resume_assessment(dup_renamed_title, spec)
    r_dup_cross = score_resume_assessment(dup_cross_category, spec)

    assert r_dup_title.duplicate_entries_removed == 1
    assert r_dup_cross.duplicate_entries_removed == 2
    assert r_dup_title.categories[1].exact_decimal == r_base.categories[1].exact_decimal
    assert r_dup_title.categories[3].exact_decimal == r_base.categories[3].exact_decimal
    assert r_dup_cross.categories[1].exact_decimal == r_base.categories[1].exact_decimal
    assert r_dup_cross.categories[3].exact_decimal == r_base.categories[3].exact_decimal
    assert r_dup_title.overall_score == r_base.overall_score
    assert r_dup_cross.overall_score == r_base.overall_score


# ---------------------------------------------------------------------------
# 7: Determinism Across 5 PYTHONHASHSEED Values (Full Assessment Equality)
# ---------------------------------------------------------------------------

def test_07_identical_full_assessment_across_five_pythonhashseeds():
    repo_root = str(Path(__file__).resolve().parent.parent)
    code = r"""
import json, sys
sys.path.insert(0, %r)
from schemas.candidate_profile import CandidateProfile, EducationEntry, EvidenceReference, ExtractionQuality, ProjectEntry, SkillClaim, CompetencyClaim
from services.ats_scorer import score_resume_assessment
from services.role_matcher import resolve_role_spec, prepare_jd_lines, extract_deterministic_jd_requirements

def ev(ref, sec, q): return EvidenceReference(source_ref=ref, source_section=sec, excerpt=q)
p = CandidateProfile(
    target_role='Data Analyst',
    target_seniority='entry_level',
    education=[EducationEntry(degree='B.Sc', field='Statistics', evidence=ev('L1', 'education', 'B.Sc Statistics 2025'))],
    programming_languages=[SkillClaim(name='SQL', usage='demonstrated', evidence=ev('L2', 'projects', 'Wrote SQL analytics queries and annual report for stakeholders'))],
    other_tools=[SkillClaim(name='Tableau', usage='demonstrated', evidence=ev('L3', 'projects', 'Built Tableau dashboard'))],
    projects=[ProjectEntry(title='Sales Report', technologies=['SQL'], summary='', evidence=ev('L2', 'projects', 'Wrote SQL analytics queries and annual report for stakeholders'))],
    demonstrated_competencies=[CompetencyClaim(competency='data_cleaning_eda', evidence=ev('L4', 'projects', 'Performed data cleaning and EDA on sales CSVs'))],
    extraction_quality=ExtractionQuality(page_count=1, pages_processed=1, word_count=180, section_headers_found=['education', 'skills', 'projects'], extraction_quality='good'),
    extraction_confidence='high',
)
jd = 'Required:\nPython, SQL, R, Go, C++, Tableau, Power BI, Airflow, Apache Spark, NumPy, Pandas, Excel, Git, PostgreSQL, MySQL'
reqs = extract_deterministic_jd_requirements(prepare_jd_lines(jd))
res = score_resume_assessment(p, resolve_role_spec('Data Analyst'), target_seniority='entry_level', jd_requirements=reqs, jd_provided=True)
print(json.dumps(res.model_dump(mode='json'), sort_keys=True))
""" % repo_root

    outputs = []
    for seed in ("1", "42", "1337", "99999", "271828182"):
        env = dict(os.environ)
        env["PYTHONHASHSEED"] = seed
        proc = subprocess.run(
            [sys.executable, "-c", code],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        outputs.append(proc.stdout.strip())

    assert all(out == outputs[0] for out in outputs), "Assessment differed across PYTHONHASHSEED values!"
    parsed = json.loads(outputs[0])
    # Also confirm "report" in project excerpt did NOT match R programming language!
    matched_labels = {m["label"] for m in parsed["matched_requirements"]}
    assert "R" not in matched_labels
    assert "Go" not in matched_labels


# ---------------------------------------------------------------------------
# 8: Extraction Confidence Matrix (Low NEVER Returns High)
# ---------------------------------------------------------------------------

def test_08_confidence_matrix_low_never_high_and_disclaims_truthfulness():
    spec = resolve_role_spec("Backend Developer")
    base_ev = {
        "education": [EducationEntry(degree="B.Tech", field="CS", evidence=_ev("L1", "education", "B.Tech CS 2025"))],
        "programming_languages": [SkillClaim(name="Python", usage="demonstrated", evidence=_ev("L2", "projects", "Built Python FastAPI service"))],
        "projects": [ProjectEntry(title="FastAPI Service", technologies=["Python"], summary="", evidence=_ev("L2", "projects", "Built Python FastAPI service"))],
    }

    # Low extraction_quality (without encoding flag, so score still computed) -> NEVER high!
    p_low = CandidateProfile(
        target_role="Backend Developer",
        **base_ev,
        extraction_quality=_eq(extraction_quality="low", suspected_encoding_issues=False),
        extraction_confidence="low",
    )
    r_low = score_resume_assessment(p_low, spec)
    assert r_low.assessment_confidence == "low"

    # Good extraction_quality but extractor set extraction_confidence="low" -> NEVER high!
    p_low_flag = CandidateProfile(
        target_role="Backend Developer",
        **base_ev,
        extraction_quality=_eq(extraction_quality="good"),
        extraction_confidence="low",
    )
    assert score_resume_assessment(p_low_flag, spec).assessment_confidence == "low"

    # Partial extraction / reading-order issue -> at most medium
    p_partial = CandidateProfile(
        target_role="Backend Developer",
        **base_ev,
        extraction_quality=_eq(extraction_quality="partial", suspected_reading_order_issues=True),
        extraction_confidence="medium",
    )
    assert score_resume_assessment(p_partial, spec).assessment_confidence == "medium"

    # Clean high-confidence run requires MULTIPLE consistent verified claims + >=1 entry (NOT empty profile!)
    p_empty = CandidateProfile(
        target_role="Backend Developer",
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    assert score_resume_assessment(p_empty, spec).assessment_confidence == "insufficient_evidence"

    p_one = CandidateProfile(
        target_role="Backend Developer",
        programming_languages=[SkillClaim(name="Python", usage="listed", evidence=_ev("L1", "skills", "Python"))],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    assert score_resume_assessment(p_one, spec).assessment_confidence == "medium"

    p_high = CandidateProfile(
        target_role="Backend Developer",
        education=[EducationEntry(degree="B.Tech", field="CS", evidence=_ev("L1", "education", "B.Tech CS 2025"))],
        programming_languages=[SkillClaim(name="Python", usage="demonstrated", evidence=_ev("L2", "projects", "Built Python FastAPI service"))],
        projects=[ProjectEntry(title="FastAPI Service", technologies=["Python"], summary="", evidence=_ev("L2", "projects", "Built Python FastAPI service"))],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_high = score_resume_assessment(p_high, spec)
    assert r_high.assessment_confidence == "high"
    assert any("not independent authentication" in reason.lower() for reason in r_high.confidence_reasons)

    # Rejected claims >= 1 downgrade confidence from high
    p_rej1 = p_high.model_copy(update={"rejected_claims_count": 1})
    assert score_resume_assessment(p_rej1, spec).assessment_confidence == "medium"

    # Rejected claims >= 4 downgrade to low
    p_rej4 = p_high.model_copy(update={"rejected_claims_count": 4})
    assert score_resume_assessment(p_rej4, spec).assessment_confidence == "low"


# ---------------------------------------------------------------------------
# 9-10: Role Catalog Integrity (SWE DSA, Frontend Overlap, R/Go/C Safety)
# ---------------------------------------------------------------------------

def test_09_10_role_catalog_integrity_and_java_only_no_dsa_credit():
    # Every role: zero duplicate core skills, zero core/preferred overlap
    for role_id, spec in ROLE_CATALOG.items():
        core_all = []
        for grp in spec.get("core_skill_groups", []):
            skills_canon = [canonicalize_skill(s) for s in grp["skills"]]
            assert len(skills_canon) == len(set(skills_canon)), f"Duplicate in {role_id}: {grp['label']}"
            core_all.extend(skills_canon)
        pref_canon = [canonicalize_skill(s) for s in spec.get("preferred_skills", [])]
        assert len(pref_canon) == len(set(pref_canon)), f"Duplicate preferred in {role_id}"
        overlap = set(core_all) & set(pref_canon)
        assert not overlap, f"Core/preferred overlap in {role_id}: {overlap}"

    # SWE DSA group must NOT contain plain programming languages
    swe_dsa_group = next(g for g in ROLE_CATALOG["software_engineer"]["core_skill_groups"] if "Algorithms" in g["label"])
    assert swe_dsa_group["skills"] == ["Data Structures & Algorithms"]

    # Custom role must NOT inject generic Software Engineer competencies
    assert ROLE_CATALOG["custom"]["core_skill_groups"] == []
    assert ROLE_CATALOG["custom"]["preferred_skills"] == []
    assert ROLE_CATALOG["custom"]["core_competencies"] == []

    # Disjoint competency patterns (no exact pattern duplicated across two keys)
    seen_patterns = {}
    for ck, pats in COMPETENCY_PATTERNS.items():
        for p in pats:
            assert p not in seen_patterns, f"Pattern {p!r} duplicated in {seen_patterns[p]} and {ck}"
            seen_patterns[p] = ck

    # Short/ambiguous token guards
    assert not build_skill_match_regex("R").search("Wrote a quarterly report for R&D team (r)")
    assert build_skill_match_regex("R").search("Built forecasting scripts in R and SQL")
    assert not build_skill_match_regex("Go").search("Ready to go to production")
    assert build_skill_match_regex("Go").search("Built microservice in Go and Docker")
    assert not pattern_matches_text("eda", "Updated metadata and redacted feedback")
    assert pattern_matches_text("eda", "Performed EDA on customer churn dataset")

    # Java-only resume must NOT satisfy Software Engineer DSA core group
    p_java = CandidateProfile(
        target_role="Software Engineer",
        programming_languages=[SkillClaim(name="Java", usage="demonstrated", evidence=_ev("L1", "projects", "Built Java desktop app"))],
        projects=[ProjectEntry(title="Java App", technologies=["Java"], summary="", evidence=_ev("L1", "projects", "Built Java desktop app"))],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    res_swe = score_resume_assessment(p_java, resolve_role_spec("Software Engineer"))
    dsa_unsupported = [m.label for m in res_swe.unsupported_requirements]
    assert "Algorithms & Data Structures" in dsa_unsupported


# ---------------------------------------------------------------------------
# 11-12: JD Conjunction/OR Parsing & Mode B Non-Leakage + Ownership + Versions
# ---------------------------------------------------------------------------

def test_11_jd_conjunction_and_alternative_parsing():
    # 'Python or Java' -> ONE alternative group
    r1 = extract_deterministic_jd_requirements(prepare_jd_lines("Required: Python or Java"))
    assert len(r1) == 1 and sorted(r1[0].alternatives) == ["Java", "Python"]

    # 'PostgreSQL, MySQL or equivalent' -> ONE database alternative group
    r2 = extract_deterministic_jd_requirements(prepare_jd_lines("Required: PostgreSQL, MySQL or equivalent"))
    assert len(r2) == 1 and sorted(r2[0].alternatives) == ["MySQL", "PostgreSQL"]

    # 'Python, Flask or Django' -> Python AND (Flask OR Django)!
    r3 = extract_deterministic_jd_requirements(prepare_jd_lines("Required: Python, Flask or Django"))
    alt_sets = [sorted(r.alternatives) for r in r3 if r.kind == "skill_group"]
    assert ["Python"] in alt_sets
    assert ["Django", "Flask"] in alt_sets
    assert len(alt_sets) == 2

    # 'Java, Python, or Go' -> ONE language alternative group (same class)
    r4 = extract_deterministic_jd_requirements(prepare_jd_lines("Required: Java, Python, or Go"))
    assert len(r4) == 1 and sorted(r4[0].alternatives) == ["Go", "Java", "Python"]

    # Unsupported JD qualification/experience dimensions are transparently disclosed
    dims = extract_unsupported_jd_dimensions(prepare_jd_lines("B.S. in Computer Science with 3+ years of experience required."))
    assert len(dims) == 2


def test_12_mode_b_strict_jd_relevance_preferred_only_cap_and_selected_ownership():
    # Mode B: Candidate only has Flask (in Backend catalog, NOT in supplied JD!).
    # Project MUST earn 0 relevance — NOT catalog leakage!
    p_flask_only = CandidateProfile(
        target_role="Backend Developer",
        frameworks=[SkillClaim(name="Flask", usage="demonstrated", evidence=_ev("L2", "projects", "Built Flask web portal"))],
        projects=[ProjectEntry(title="Flask Portal", technologies=["Flask"], summary="", evidence=_ev("L2", "projects", "Built Flask web portal"))],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    jd_rust_pg = extract_deterministic_jd_requirements(prepare_jd_lines("Required:\nRust\nPostgreSQL"))
    res_b = score_resume_assessment(
        p_flask_only,
        resolve_role_spec("Backend Developer"),
        jd_requirements=jd_rust_pg,
        jd_provided=True,
    )
    assert res_b.categories[0].exact_decimal == "0.00"
    assert res_b.categories[1].exact_decimal == "0.00"

    # Custom role with PREFERRED-ONLY JD must NOT inflate 1 preferred skill to 25 pts!
    p_docker = CandidateProfile(
        target_role="Custom Specialist",
        cloud_devops_tools=[SkillClaim(name="Docker", usage="demonstrated", evidence=_ev("L2", "projects", "Deployed Docker container"))],
        projects=[ProjectEntry(title="Docker Setup", technologies=["Docker"], summary="", evidence=_ev("L2", "projects", "Deployed Docker container"))],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    jd_pref_only = extract_deterministic_jd_requirements(prepare_jd_lines("Preferred:\nDocker"))
    res_pref = score_resume_assessment(
        p_docker,
        resolve_role_spec("Custom Specialist"),
        jd_requirements=jd_pref_only,
        jd_provided=True,
    )
    assert res_pref.categories[0].exact_decimal == "7.50"
    assert res_pref.assessment_confidence in ("medium", "low")

    # Ownership hits on an UNSELECTED unrelated project must NOT boost mid/senior ownership!
    p_own = CandidateProfile(
        target_role="Backend Developer",
        target_seniority="senior",
        professional_experience=[
            ExperienceEntry(title="Backend Engineer", technologies=["Python", "PostgreSQL"], summary="", evidence=_ev("L1", "experience", "Built Python PostgreSQL API")),
            ExperienceEntry(title="API Engineer", technologies=["Python", "Redis"], summary="", evidence=_ev("L2", "experience", "Built Python Redis API")),
            ExperienceEntry(title="Data Engineer", technologies=["Python", "SQL"], summary="", evidence=_ev("L3", "experience", "Built Python SQL ETL")),
        ],
        projects=[
            # 4th unselected unrelated project containing ownership buzzwords
            ProjectEntry(title="Campus Club", technologies=[], summary="", evidence=_ev("L4", "projects", "Led architected mentored owned Campus Club event")),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    res_own = score_resume_assessment(p_own, resolve_role_spec("Backend Developer"), target_seniority="senior")
    # 3 selected work roles have zero ownership verbs -> breadth_or_ownership = (0 + 1.0)/2 * 5 = 2.50 (NOT 5.00!)
    assert res_own.categories[1].subcriteria["breadth_or_ownership"] == "2.50"


def test_version_constants_bumped_and_invalidate_old_cache_keys():
    assert EXTRACTION_VERSION == "3.4"
    assert RESUME_PROMPT_VERSION == "resume-extract-v3.3"
    assert CANDIDATE_SCHEMA_VERSION == "3.3"
    assert RUBRIC_VERSION == "role-v1.3"
    assert SCORING_ENGINE_VERSION == "deterministic-v1.3"
    assert ROLE_CATALOG_VERSION == "roles-v1.2"

    new_key = build_resume_cache_key("tok", "h1", "Backend Developer", "intern", "Python")
    old_key_v10 = build_resume_cache_key(
        "tok", "h1", "Backend Developer", "intern", "Python",
        extraction_version="3.1",
        prompt_version="resume-extract-v3.1",
        schema_version="3.1",
        rubric_version="role-v1.0",
        scoring_engine_version="deterministic-v1.0",
        role_catalog_version="roles-v1.0",
    )
    old_key_v11 = build_resume_cache_key(
        "tok", "h1", "Backend Developer", "intern", "Python",
        rubric_version="role-v1.1",
        scoring_engine_version="deterministic-v1.1",
    )
    old_key_v12 = build_resume_cache_key(
        "tok", "h1", "Backend Developer", "intern", "Python",
        extraction_version="3.2",
        prompt_version="resume-extract-v3.2",
        schema_version="3.2",
        rubric_version="role-v1.2",
        scoring_engine_version="deterministic-v1.2",
    )
    assert new_key != old_key_v10
    assert new_key != old_key_v11
    assert new_key != old_key_v12


# ---------------------------------------------------------------------------
# Phase 3C Final Calibration Tests (Skill-only/Comp-only/Mixed, FE, Confidence)
# ---------------------------------------------------------------------------

def test_calibration_custom_skill_only_competency_only_and_mixed_jds():
    from decimal import Decimal, ROUND_HALF_UP

    ev_api = _ev("L2", "projects", "Architected Python FastAPI and PostgreSQL REST API cutting p95 latency by 40% with Redis caching, Docker, and automated unit tests.")
    ev_db = _ev("L3", "experience", "Designed normalized database schema with PostgreSQL and Python reducing query time by 50%.")
    p = CandidateProfile(
        target_role="Platform Data Integrator",
        programming_languages=[SkillClaim(name="Python", usage="demonstrated", evidence=ev_api)],
        databases=[
            SkillClaim(name="PostgreSQL", usage="demonstrated", evidence=ev_api),
            SkillClaim(name="Redis", usage="demonstrated", evidence=ev_api),
        ],
        cloud_devops_tools=[SkillClaim(name="Docker", usage="demonstrated", evidence=ev_api)],
        projects=[ProjectEntry(title="FastAPI Platform", technologies=["Python", "PostgreSQL", "Redis", "Docker"], summary="", has_quantified_impact=True, verified_metric="40%", evidence=ev_api)],
        professional_experience=[ExperienceEntry(title="Backend Engineer", technologies=["Python", "PostgreSQL"], summary="", has_quantified_impact=True, verified_metric="50%", evidence=ev_db)],
        demonstrated_competencies=[
            CompetencyClaim(competency="api_design", evidence=ev_api),
            CompetencyClaim(competency="testing_quality", evidence=ev_api),
            CompetencyClaim(competency="data_modeling", evidence=ev_db),
        ],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    custom_spec = resolve_role_spec("Platform Data Integrator")

    # 1. Skill-only custom JD: Role-Specific Competencies is Not Applicable (normalized / 80)
    jd_skill_only = extract_deterministic_jd_requirements(prepare_jd_lines("Required:\nPython\nPostgreSQL\nDocker\nPreferred:\nRedis"))
    res_skill = score_resume_assessment(p, custom_spec, jd_requirements=jd_skill_only, jd_provided=True)
    comp_cat = next(c for c in res_skill.categories if c.key == "role_competencies")
    assert comp_cat.applicable is False
    assert comp_cat.awarded_points is None
    assert comp_cat.unawarded_points is None
    assert comp_cat.exact_decimal == "N/A"
    assert res_skill.applicable_max_points == 80
    assert res_skill.normalized_from_partial_rubric is True
    expected_norm = int((Decimal(res_skill.raw_applicable_score_decimal) / Decimal("80") * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    assert res_skill.overall_score == expected_norm

    # 2. Competency-only custom JD: Technical Skill Alignment is Not Applicable (normalized / 75)
    jd_comp_only = extract_deterministic_jd_requirements(prepare_jd_lines("Required:\nStrong API design and database schema normalization with unit test coverage."))
    res_comp = score_resume_assessment(p, custom_spec, jd_requirements=jd_comp_only, jd_provided=True)
    tech_cat = next(c for c in res_comp.categories if c.key == "technical_skills")
    assert tech_cat.applicable is False
    assert tech_cat.awarded_points is None
    assert tech_cat.exact_decimal == "N/A"
    assert res_comp.applicable_max_points == 75
    assert res_comp.normalized_from_partial_rubric is True
    proj_cat = next(c for c in res_comp.categories if c.key == "projects_experience")
    assert float(proj_cat.exact_decimal) > 15.0  # Matched via JD competencies!
    expected_norm_c = int((Decimal(res_comp.raw_applicable_score_decimal) / Decimal("75") * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    assert res_comp.overall_score == expected_norm_c

    # 3. Mixed custom JD: ALL 6 categories applicable, denominator == 100, zero normalization
    jd_mixed = extract_deterministic_jd_requirements(prepare_jd_lines("Required:\nPython\nPostgreSQL\nAPI design and unit tests\nPreferred:\nDocker"))
    res_mixed = score_resume_assessment(p, custom_spec, jd_requirements=jd_mixed, jd_provided=True)
    assert all(c.applicable for c in res_mixed.categories)
    assert res_mixed.applicable_max_points == 100
    assert res_mixed.normalized_from_partial_rubric is False
    assert sum(c.awarded_points for c in res_mixed.categories) == res_mixed.overall_score

    # 4. Empty custom JD (no recognized skills or competencies): still withheld as insufficient_context
    res_empty = score_resume_assessment(p, custom_spec, jd_requirements=[], jd_provided=True)
    assert res_empty.assessment_status == "insufficient_context"
    assert res_empty.overall_score is None


def test_calibration_frontend_project_relevance_and_git_neutrality():
    from tests.test_phase3c_scoring_and_jd import _archetype_strong_backend

    strong_be = _archetype_strong_backend()
    r_be = score_resume_assessment(strong_be, resolve_role_spec("Backend Developer"))
    r_ml = score_resume_assessment(strong_be, resolve_role_spec("Machine Learning Engineer"))
    r_fe = score_resume_assessment(strong_be, resolve_role_spec("Frontend Developer"))

    # Strong backend project with zero HTML/CSS/JS/TS/React must NOT score near-full Frontend project credit!
    assert r_fe.categories[1].awarded_points <= 12
    assert r_be.overall_score > r_ml.overall_score > r_fe.overall_score

    # Git alone must NOT confer domain project relevance on Frontend role
    p_git_only = CandidateProfile(
        target_role="Frontend Developer",
        other_tools=[SkillClaim(name="Git", usage="demonstrated", evidence=_ev("L2", "projects", "Managed SQL batch script versions in Git"))],
        projects=[ProjectEntry(title="SQL Batch Script", technologies=["Git"], summary="", evidence=_ev("L2", "projects", "Managed SQL batch script versions in Git"))],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    r_git = score_resume_assessment(p_git_only, resolve_role_spec("Frontend Developer"))
    assert r_git.categories[1].exact_decimal == "0.00"


def test_calibration_confidence_presentation_and_dashboard_rendering(client):
    p = CandidateProfile(
        target_role="Custom Skill Role",
        programming_languages=[SkillClaim(name="Python", usage="demonstrated", evidence=_ev("L2", "projects", "Built Python API service"))],
        projects=[ProjectEntry(title="Python API", technologies=["Python"], summary="", evidence=_ev("L2", "projects", "Built Python API service"))],
        extraction_quality=_eq(),
        extraction_confidence="high",
    )
    jd = extract_deterministic_jd_requirements(prepare_jd_lines("Required:\nPython"))
    res = score_resume_assessment(p, resolve_role_spec("Custom Skill Role"), jd_requirements=jd, jd_provided=True)
    assert res.authenticity_status == "resume_reported_unauthenticated"
    assert "Extraction quality: Good" in res.confidence_summary
    assert "Evidence verification confidence:" in res.confidence_summary
    assert "not independently authenticated" in res.confidence_summary.lower()

    with client.session_transaction() as sess:
        sess["analyzed_filename"] = "resume_" + "a" * 32 + ".pdf"
        sess["uploaded_filename"] = sess["analyzed_filename"]
        sess["target_role"] = "Custom Skill Role"
        sess["analyzed_role"] = "Custom Skill Role"
        sess["uploaded_role"] = "Custom Skill Role"
        sess["resume_status"] = "completed"
        sess["assessment_status"] = "completed"
        sess["resume_is_fallback"] = False
        sess["resume_score_is_fallback"] = False
        sess["ats_score"] = res.overall_score
        sess["resume_assessment"] = res.model_dump(mode="json")
        sess["extraction_quality"] = p.extraction_quality.model_dump(mode="json")
        sess["assessment_confidence"] = res.assessment_confidence
        sess["jd_provided"] = True

    html = client.get("/dashboard").get_data(as_text=True)
    assert "PDF Extraction Quality" in html
    assert re.search(
        r'PDF Extraction Quality</p>\s*<p class="dash-pillar-value">\s*<i[^>]*></i>Good\s*</p>',
        html,
    ) is not None
    assert "Evidence Confidence:" in html
    assert "Not Applicable" in html
    assert "Normalized from" in html
    assert "not independently authenticated" in html.lower()
