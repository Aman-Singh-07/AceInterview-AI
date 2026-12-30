"""
tests/test_phase3e_v11_remediation.py

Focused regression tests for the Phase 3E v1.1 remediation:
1. React vs React Native (and C vs Objective-C) disambiguation.
2. Canonical skill alias verification (REST API / REST APIs / RESTful API).
3. Demonstrated vs listed skill classification using complete verified source line.
4. Narrow project-title grounding without weakening anti-fabrication checks.
5. Cache-key invalidation for bumped EXTRACTION_VERSION / ROLE_CATALOG_VERSION.
"""

from agents.resume.resume_agent import build_resume_cache_key
from schemas.candidate_profile import (
    EXTRACTION_VERSION,
    ROLE_CATALOG_VERSION,
    verify_and_build_candidate_profile,
)
from schemas.role_catalog import build_skill_match_regex
from services.ats_scorer import score_resume_assessment
from services.role_matcher import (
    extract_deterministic_jd_requirements,
    prepare_jd_lines,
    resolve_role_spec,
)


# ---------------------------------------------------------------------------
# 1. P1 — React vs React Native & C vs Objective-C Disambiguation
# ---------------------------------------------------------------------------

def test_react_native_and_objective_c_prefix_disambiguation():
    # React Native only -> React MUST be rejected; React Native accepted
    src_rn = [("L1", "projects", "Built React Native mobile app for order tracking.")]
    p_rn, rej_rn, _ = verify_and_build_candidate_profile(
        {
            "frameworks": [
                {"name": "React", "usage": "demonstrated", "ref": "L1", "q": src_rn[0][2]},
                {"name": "React Native", "usage": "demonstrated", "ref": "L1", "q": src_rn[0][2]},
            ],
        },
        target_role="Frontend Developer",
        source_lines=src_rn,
    )
    assert p_rn.all_verified_skill_names() == ["React Native"]
    assert rej_rn == 1

    # React only -> React accepted
    src_r = [("L1", "projects", "Built React web interface with TypeScript.")]
    p_r, rej_r, _ = verify_and_build_candidate_profile(
        {"frameworks": [{"name": "React", "usage": "demonstrated", "ref": "L1", "q": src_r[0][2]}]},
        target_role="Frontend Developer",
        source_lines=src_r,
    )
    assert p_r.all_verified_skill_names() == ["React"]
    assert rej_r == 0

    # Both React and React Native used independently -> both accepted
    src_both = [("L1", "projects", "Built React web dashboard and React Native mobile app.")]
    p_both, rej_both, _ = verify_and_build_candidate_profile(
        {
            "frameworks": [
                {"name": "React", "usage": "demonstrated", "ref": "L1", "q": src_both[0][2]},
                {"name": "React Native", "usage": "demonstrated", "ref": "L1", "q": src_both[0][2]},
            ],
        },
        target_role="Full Stack Developer",
        source_lines=src_both,
    )
    assert set(p_both.all_verified_skill_names()) == {"React", "React Native"}
    assert rej_both == 0

    # Objective-C only -> C MUST be rejected; Objective-C accepted
    assert not build_skill_match_regex("C").search("Maintained legacy Objective-C iOS app.")
    assert build_skill_match_regex("C").search("Implemented C firmware driver.")
    assert not build_skill_match_regex("Java").search("Built JavaScript SPA.")


# ---------------------------------------------------------------------------
# 2. P2 — Canonical Skill Alias Verification (REST APIs)
# ---------------------------------------------------------------------------

def test_canonical_rest_api_alias_verification_and_guards():
    src = [
        ("L1", "projects", "Built Python FastAPI and PostgreSQL REST API service."),
        ("L2", "projects", "Implemented RESTful API endpoints for billing."),
        ("L3", "projects", "Took a short rest after coding sprint."),
        ("L4", "projects", "No experience with REST API design."),
    ]
    p, rej, _ = verify_and_build_candidate_profile(
        {
            "other_tools": [
                {"name": "REST APIs", "usage": "demonstrated", "ref": "L1", "q": src[0][2]},
                {"name": "REST APIs", "usage": "demonstrated", "ref": "L2", "q": src[1][2]},
                # Unrelated prose word "rest" MUST be rejected
                {"name": "REST APIs", "usage": "demonstrated", "ref": "L3", "q": src[2][2]},
                # Negated "REST API" MUST be rejected
                {"name": "REST APIs", "usage": "demonstrated", "ref": "L4", "q": src[3][2]},
                # JD-only mention MUST be rejected
                {"name": "REST APIs", "usage": "demonstrated", "ref": "JD_L1", "q": "REST API"},
            ],
        },
        target_role="Backend Developer",
        source_lines=src,
    )
    assert p.all_verified_skill_names() == ["REST APIs"]
    assert p.other_tools[0].usage == "demonstrated"
    assert rej == 3

    # Non-canonical specific alias "python3" MUST NOT match generic "Python"
    p_py3, rej_py3, _ = verify_and_build_candidate_profile(
        {"programming_languages": [{"name": "python3", "usage": "demonstrated", "ref": "L1", "q": "Built Python script."}]},
        target_role="Backend Developer",
        source_lines=[("L1", "projects", "Built Python script.")],
    )
    assert p_py3.all_verified_skill_names() == []
    assert rej_py3 == 1


# ---------------------------------------------------------------------------
# 3. P2 — Demonstrated vs Listed Using Complete Cited Source Line Only
# ---------------------------------------------------------------------------

def test_demonstrated_vs_listed_uses_complete_verified_line():
    src = [
        ("L1", "projects", "Implemented a FastAPI backend with Redis caching, JWT authentication, Docker, CI/CD, and Git branching."),
        ("L2", "skills", "Python, Redis, Docker, Git"),
        ("L3", "projects", "Familiar with Python but no hands-on project experience."),
        ("L4", "projects", "No Kubernetes experience."),
    ]
    p, rej, _ = verify_and_build_candidate_profile(
        {
            "frameworks": [{"name": "FastAPI", "usage": "demonstrated", "ref": "L1", "q": "FastAPI backend with Redis caching"}],
            "databases": [{"name": "Redis", "usage": "demonstrated", "ref": "L1", "q": "with Redis caching, JWT authentication"}],
            "cloud_devops_tools": [
                {"name": "Docker", "usage": "demonstrated", "ref": "L1", "q": "JWT authentication, Docker, CI/CD"},
                {"name": "CI/CD", "usage": "demonstrated", "ref": "L1", "q": "Docker, CI/CD, and Git branching."},
                {"name": "Kubernetes", "usage": "demonstrated", "ref": "L4", "q": src[3][2]},
            ],
            "other_tools": [{"name": "Git", "usage": "demonstrated", "ref": "L1", "q": "CI/CD, and Git branching."}],
            "programming_languages": [{"name": "Python", "usage": "demonstrated", "ref": "L3", "q": src[2][2]}],
        },
        target_role="Backend Developer",
        source_lines=src,
    )
    usage = {s.name: s.usage for s in p.all_verified_skills()}
    # Shortened quotes from L1 remain demonstrated because L1 itself opens with "Implemented"
    assert usage["FastAPI"] == "demonstrated"
    assert usage["Redis"] == "demonstrated"
    assert usage["Docker"] == "demonstrated"
    assert usage["CI/CD"] == "demonstrated"
    assert usage["Git"] == "demonstrated"
    # Unscoped no-hands-on on L3 stays listed; negated Kubernetes on L4 rejected
    assert usage["Python"] == "listed"
    assert "Kubernetes" not in usage
    assert rej == 1

    # Bare inventory on L2 stays listed even when claiming demonstrated
    p_inv, _, _ = verify_and_build_candidate_profile(
        {
            "programming_languages": [{"name": "Python", "usage": "demonstrated", "ref": "L2", "q": src[1][2]}],
            "databases": [{"name": "Redis", "usage": "demonstrated", "ref": "L2", "q": src[1][2]}],
            "cloud_devops_tools": [{"name": "Docker", "usage": "demonstrated", "ref": "L2", "q": src[1][2]}],
            "other_tools": [{"name": "Git", "usage": "demonstrated", "ref": "L2", "q": src[1][2]}],
        },
        target_role="Backend Developer",
        source_lines=src,
    )
    assert all(s.usage == "listed" for s in p_inv.all_verified_skills())

    # Unscoped no-hands-on on L3 still scores 0.00 in projects/experience
    jd = extract_deterministic_jd_requirements(prepare_jd_lines("Required:\nPython"))
    p_nho, _, _ = verify_and_build_candidate_profile(
        {"projects": [{"title": "Python", "technologies": ["Python"], "ref": "L3", "q": src[2][2]}]},
        target_role="Custom Python Role",
        source_lines=src,
        extraction_metadata={"word_count": 100, "extraction_quality": "good", "section_headers_found": ["projects"]},
    )
    res_nho = score_resume_assessment(p_nho, resolve_role_spec("Custom Python Role"), jd_requirements=jd, jd_provided=True)
    assert res_nho.categories[1].exact_decimal == "0.00"


# ---------------------------------------------------------------------------
# 4. P2 — Narrow Project-Title Grounding (Generic Nouns Only)
# ---------------------------------------------------------------------------

def test_narrow_project_title_grounding_preserves_anti_fabrication():
    src = [
        ("L1", "projects", "Built responsive React TypeScript HTML CSS frontend integrated with Python FastAPI PostgreSQL REST API cutting load time by 35%."),
        ("L2", "projects", "Added JWT auth, schema design, automated unit tests, Docker CI/CD, and Git."),
        ("L3", "projects", "Built a Python calculator."),
    ]
    p, rej, _ = verify_and_build_candidate_profile(
        {
            "projects": [
                # Legitimate titles with generic structural nouns -> ACCEPTED
                {"title": "React FastAPI Platform", "technologies": ["React", "FastAPI"], "ref": "L1", "q": src[0][2]},
                {"title": "Docker CI/CD Setup", "technologies": ["Docker", "CI/CD"], "ref": "L2", "q": src[1][2]},
                {"title": "Python Calculator", "technologies": ["Python"], "ref": "L3", "q": src[2][2]},
                # Fabricated / domain-changing titles -> REJECTED!
                {"title": "Python Kubernetes Platform", "technologies": ["Python", "Kubernetes"], "ref": "L3", "q": src[2][2]},
                {"title": "Python Banking Infrastructure", "technologies": ["Python"], "ref": "L3", "q": src[2][2]},
                {"title": "Python Enterprise Platform", "technologies": ["Python"], "ref": "L3", "q": src[2][2]},
                {"title": "Platform", "technologies": [], "ref": "L3", "q": src[2][2]},
            ],
            # Achievements and certifications stay STRICT (generic nouns NOT relaxed!)
            "achievements": [{"description": "Python Competition Winner", "ref": "L3", "q": src[2][2]}],
            "certifications": [{"description": "Python Service Certified", "ref": "L3", "q": src[2][2]}],
        },
        target_role="Full Stack Developer",
        source_lines=src,
    )
    assert [x.title for x in p.projects] == ["React FastAPI Platform", "Docker CI/CD Setup", "Python Calculator"]
    assert p.achievements == []
    assert p.certifications == []
    assert rej == 6


def test_cache_key_reflects_bumped_versions():
    assert EXTRACTION_VERSION == "3.4"
    assert ROLE_CATALOG_VERSION == "roles-v1.2"
    old_k = build_resume_cache_key("tok", "hash", "Backend Developer", extraction_version="3.3", role_catalog_version="roles-v1.1")
    new_k = build_resume_cache_key("tok", "hash", "Backend Developer")
    assert old_k != new_k
