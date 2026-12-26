"""
tests/test_problem_bank_schema.py

Strict Pydantic v2 schema validation tests for `schemas/problem_bank.py`
(Phase 5E). Verifies rejection of duplicate IDs, invalid difficulties,
invalid languages, unknown fields, malformed examples/constraints, oversized
statements/IO, missing or >10 test suites, invalid provenance, invalid Unicode
surrogates, and disallowed control characters.
"""

import copy
import json
import os

import pytest
from pydantic import ValidationError

from schemas.problem_bank import (
    CodingProblemSpec,
    ProblemBankManifest,
    to_public_problem_dict,
    to_session_active_problem,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE_SPEC_PATH = os.path.join(REPO_ROOT, "data", "coding_problems", "p01-running-total.json")


def _load_sample():
    with open(SAMPLE_SPEC_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def test_valid_spec_and_public_serialization():
    raw = _load_sample()
    raw["verification_status"] = "verified"
    spec = CodingProblemSpec(**raw)
    pub = to_public_problem_dict(spec)
    assert pub["provenance"] == "curated_verified"
    assert pub["verification_status"] == "verified"
    assert len(pub["curated_public_tests"]) >= 6
    assert all(tc["provenance"] == "curated_verified" for tc in pub["curated_public_tests"])
    assert "reference_solution" not in pub
    assert "solutions" not in pub

    session_prob = to_session_active_problem(spec)
    assert session_prob["problem_id"] == spec.problem_id
    assert session_prob["provenance"] == "curated_verified"
    assert session_prob["content_origin"] == "aceinterview_original"


def test_unverified_problem_refused_for_public_serialization():
    raw = _load_sample()
    for status in ("draft", "under_review", "rejected"):
        raw["verification_status"] = status
        spec = CodingProblemSpec(**raw)
        with pytest.raises(ValueError, match="Refusing to expose unverified"):
            to_public_problem_dict(spec)
        with pytest.raises(ValueError, match="Cannot activate unverified"):
            to_session_active_problem(spec)


@pytest.mark.parametrize(
    "mutator",
    [
        lambda d: d.update({"difficulty": "Extreme"}),
        lambda d: d.update({"supported_languages": ["rust"]}),
        lambda d: d.update({"supported_languages": ["python", "python"]}),
        lambda d: d.update({"statement": "x" * 4001}),
        lambda d: d.update({"constraints": []}),
        lambda d: d.update({"examples": []}),
        lambda d: d.update({"public_tests": d["public_tests"][:5]}),
        lambda d: d.update({"public_tests": d["public_tests"] + d["public_tests"][:4]}),  # > 10
        lambda d: d.update({"content_origin": "leetcode"}),
        lambda d: d.update({"unknown_critical_field": "nope"}),
        lambda d: d.update({"verification_status": "published"}),
        lambda d: d.update({"statement": "Bad\x00statement text with enough length to pass min_length."}),
        lambda d: d.update({"statement": "Bad surrogate \uD800 text with enough length to pass."}),
        lambda d: d["provenance"].update({"content_origin": "third_party"}),
        lambda d: d["starter_code"].pop("java"),
        lambda d: d["public_tests"][0].update({"provenance": "user_defined"}),
        lambda d: d["public_tests"][0].update({"comparison_mode": "custom_js"}),
        lambda d: d["public_tests"][0].update({"stdin": "a" * 65537}),
        lambda d: d["public_tests"][0].update({"test_case_id": d["public_tests"][1]["test_case_id"]}),
        lambda d: d["public_tests"][0].update({"test_suite_version": "2.0.0"}),
        lambda d: d["examples"][0].update({"explanation": ""}),
    ],
)
def test_schema_rejects_invalid_problem_specs(mutator):
    data = copy.deepcopy(_load_sample())
    mutator(data)
    with pytest.raises(ValidationError):
        CodingProblemSpec(**data)


def test_manifest_rejects_duplicates_and_path_traversal():
    valid_entry = {
        "problem_id": "p01-running-total",
        "problem_version": "1.0.0",
        "filename": "p01-running-total.json",
        "difficulty": "Easy",
        "verification_status": "verified",
    }
    # Duplicate ID
    with pytest.raises(ValidationError):
        ProblemBankManifest(
            catalogue_version="2026.12.1",
            problems=[valid_entry, dict(valid_entry, filename="p02-other-file.json")],
        )
    # Duplicate filename
    with pytest.raises(ValidationError):
        ProblemBankManifest(
            catalogue_version="2026.12.1",
            problems=[valid_entry, dict(valid_entry, problem_id="p02-other-id")],
        )
    # Path traversal filename
    for bad_fn in ("../secret.json", "sub/p01.json", "p01.txt", "a\\b.json"):
        with pytest.raises(ValidationError):
            ProblemBankManifest(
                catalogue_version="2026.12.1",
                problems=[dict(valid_entry, filename=bad_fn)],
            )
