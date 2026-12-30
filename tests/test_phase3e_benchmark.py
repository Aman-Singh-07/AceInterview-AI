"""
tests/test_phase3e_benchmark.py

Pytest wrapper executing the reproducible Phase 3E synthetic benchmark dataset
against the unmodified Phase 3B/3C/3D pipeline.
"""

from schemas.candidate_profile import (
    CANDIDATE_SCHEMA_VERSION,
    EXTRACTION_VERSION,
    RESUME_PROMPT_VERSION,
    ROLE_CATALOG_VERSION,
    RUBRIC_VERSION,
    SCORING_ENGINE_VERSION,
)
from tools.phase3e_benchmark import (
    APPROVED_WEIGHTS,
    DEFAULT_SEEDS,
    check_multi_seed_determinism,
    run_benchmark,
)


def test_phase3e_benchmark_all_groups_and_invariants():
    report = run_benchmark()
    assert report["benchmark_version"] == "phase3e-v1.1"
    assert report["total_cases"] == 48
    assert report["failed_cases"] == [], f"Failed cases: {report['failed_cases']}"
    assert report["failed_relative_invariants"] == [], f"Failed invariants: {report['failed_relative_invariants']}"
    assert report["cross_role_dominance_failures"] == [], f"Cross-role dominance issues: {report['cross_role_dominance_failures']}"


def test_phase3e_rubric_weights_and_versions_preserved():
    assert APPROVED_WEIGHTS == [
        ("technical_skills", 25),
        ("projects_experience", 25),
        ("role_competencies", 20),
        ("impact_achievements", 15),
        ("structure_clarity", 10),
        ("machine_readability", 5),
    ]
    assert EXTRACTION_VERSION == "3.4"
    assert RESUME_PROMPT_VERSION == "resume-extract-v3.3"
    assert CANDIDATE_SCHEMA_VERSION == "3.3"
    assert RUBRIC_VERSION == "role-v1.3"
    assert SCORING_ENGINE_VERSION == "deterministic-v1.3"
    assert ROLE_CATALOG_VERSION == "roles-v1.2"


def test_phase3e_five_seed_determinism():
    det = check_multi_seed_determinism(seeds=DEFAULT_SEEDS)
    assert det["deterministic"] is True, f"Nondeterminism detected: {det['diffs']}"
