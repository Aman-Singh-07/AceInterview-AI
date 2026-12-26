"""
tests/test_problem_bank_service.py

Tests for `services/problem_bank.py` (Phase 5E): verified-only filtering,
difficulty/topic/role/query filtering, deterministic non-fabricated role
recommendations, path-traversal protection, and internal reference-solution
loading.
"""

import json
import os

import pytest

from services.problem_bank import (
    clear_catalogue_cache,
    get_verified_problem_public,
    infer_canonical_role_tag,
    list_verified_problems,
    load_reference_solution,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REAL_PROB_DIR = os.path.join(REPO_ROOT, "data", "coding_problems")


def _write_temp_catalogue(tmp_path, statuses):
    prob_dir = tmp_path / "problems"
    prob_dir.mkdir()
    entries = []
    for idx, status in enumerate(statuses, start=1):
        pid = f"p0{idx}-running-total" if idx == 1 else f"p0{idx}-second-distinct-max"
        src = "p01-running-total.json" if idx == 1 else "p02-second-distinct-max.json"
        spec = json.load(open(os.path.join(REAL_PROB_DIR, src), encoding="utf-8"))
        spec["problem_id"] = pid
        spec["verification_status"] = status
        fn = f"{pid}.json"
        (prob_dir / fn).write_text(json.dumps(spec), encoding="utf-8")
        entries.append({
            "problem_id": pid,
            "problem_version": spec["problem_version"],
            "filename": fn,
            "difficulty": spec["difficulty"],
            "verification_status": status,
        })
    (prob_dir / "manifest.json").write_text(
        json.dumps({
            "schema_version": "1.0",
            "catalogue_version": "test.1",
            "content_origin": "aceinterview_original",
            "problems": entries,
        }),
        encoding="utf-8",
    )
    return str(prob_dir)


def test_unverified_problems_excluded_from_public_service(tmp_path):
    clear_catalogue_cache()
    pdir = _write_temp_catalogue(tmp_path, ["verified", "under_review"])
    listing = list_verified_problems(problems_dir=pdir)
    assert listing["total_verified"] == 1
    assert [p["problem_id"] for p in listing["problems"]] == ["p01-running-total"]
    assert get_verified_problem_public("p01-running-total", problems_dir=pdir) is not None
    assert get_verified_problem_public("p02-second-distinct-max", problems_dir=pdir) is None


def test_filters_and_invalid_filter_rejection():
    easy = list_verified_problems(difficulty="Easy")
    assert all(p["difficulty"] == "Easy" for p in easy["problems"])
    hard = list_verified_problems(difficulty="Hard")
    assert all(p["difficulty"] == "Hard" for p in hard["problems"])

    bfs = list_verified_problems(topic="BFS")
    assert any(p["problem_id"] == "p11-shortest-binary-grid" for p in bfs["problems"])

    ml = list_verified_problems(role="AI/ML Engineering")
    assert all("AI/ML Engineering" in p["role_tags"] for p in ml["problems"])

    search = list_verified_problems(query="palindrome")
    assert [p["problem_id"] for p in search["problems"]] == ["p04-normalized-palindrome"]

    with pytest.raises(ValueError, match="Invalid difficulty"):
        list_verified_problems(difficulty="Impossible")
    with pytest.raises(ValueError, match="Invalid role"):
        list_verified_problems(role="Pirate Captain")


def test_recommendations_are_honest_and_grounded():
    assert infer_canonical_role_tag("Backend Developer") == "Backend Engineering"
    assert infer_canonical_role_tag("Frontend Engineer") == "Frontend Engineering"
    assert infer_canonical_role_tag("ML Engineer") == "AI/ML Engineering"
    assert infer_canonical_role_tag("") is None
    assert infer_canonical_role_tag("Chief Happiness Officer") is None

    # No profile evidence -> MUST NOT claim personalized recommendation
    none_res = list_verified_problems(target_role="", technical_skills=[], missing_skills=[])
    assert all(p["recommended"] is False for p in none_res["problems"])
    assert all(p["recommendation_reason"] is None for p in none_res["problems"])

    # Real missing skill match -> honest explanation referencing actual skill gap
    gap_res = list_verified_problems(
        target_role="Backend Developer",
        technical_skills=["Python"],
        missing_skills=["Dynamic Programming"],
    )
    lis = next(p for p in gap_res["problems"] if p["problem_id"] == "p12-longest-increasing-subseq")
    assert lis["recommended"] is True
    assert "Dynamic Programming" in lis["recommendation_reason"]


def test_path_traversal_and_invalid_ids_blocked():
    assert get_verified_problem_public("../manifest") is None
    assert get_verified_problem_public("p01-running-total/../../config.py") is None
    assert get_verified_problem_public("nonexistent-problem") is None
    with pytest.raises(ValueError):
        load_reference_solution("../p01-running-total", "python")
    with pytest.raises(ValueError):
        load_reference_solution("p01-running-total", "bash")
