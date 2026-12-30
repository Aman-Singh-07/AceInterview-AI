"""
tests/benchmark_phase4f_interview.py

Deterministic, offline, zero-AI synthetic interview benchmark and rubric
calibration runner for AceInterview AI Phase 4F.

Evaluates `tests/fixtures/phase4f_interview_benchmark.json` directly through
the real Python validation and scoring pipeline (`evaluate_answer()` and
`score_interview_dimensions()`), with deterministic mock provider responses.

Does NOT invoke live IBM watsonx.ai inference, modify production state, or
measure real-world interview prediction accuracy, demographic fairness, or
hiring validity.
"""

import argparse
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agents.interview.interview_evaluator import evaluate_answer  # noqa: E402
from services.interview_scorer import (  # noqa: E402
    INTERVIEW_RUBRIC_VERSION,
    score_interview_dimensions,
)

DEFAULT_FIXTURE = REPO_ROOT / "tests" / "fixtures" / "phase4f_interview_benchmark.json"
DEFAULT_SEEDS = (7, 42, 2026, 54321, 31415926)


def _evaluate_case(case: Dict[str, Any]) -> Dict[str, Any]:
    """Runs one synthetic benchmark case through the real evaluator/scorer."""
    expected = case["expected"]
    rubric_type = case["rubric_type"]

    if case.get("scoring_mode") == "custom_rubric":
        raw_res = score_interview_dimensions(
            expected_rubric_type=rubric_type,
            reported_rubric_type=case["mock_payload"]["rubric_type"],
            raw_dimensions=case["mock_payload"]["dimensions"],
            original_answer=case["answer"],
            custom_rubric=case["custom_rubric"],
        )
        actual_status = raw_res["evaluation_status"]
        actual_score = raw_res["computed_score"]
        actual_weight = raw_res["applicable_weight_total"]
        rejected_excerpts = raw_res["rejected_excerpts_count"]
        model_score_ignored = False
        score_is_fallback = not raw_res["ok"]
    else:
        if "mock_error" in case:
            mock_return = (None, case["mock_error"])
        elif "mock_raw" in case:
            mock_return = (case["mock_raw"], None)
        elif case.get("mock_payload") is None:
            mock_return = (None, "should_not_be_called")
        else:
            mock_return = (json.dumps(case["mock_payload"]), None)

        with patch("agents.clients.granite_helper.generate_ai_response", return_value=mock_return):
            res = evaluate_answer(
                case["question"],
                case["answer"],
                question_category=rubric_type,
                difficulty="Medium",
                interview_type=rubric_type,
            )

        if res.get("status") == "error":
            actual_status = "error"
            actual_score = None
            actual_weight = 0
            rejected_excerpts = 0
            model_score_ignored = False
            score_is_fallback = True
        else:
            data = res["data"]
            actual_status = res.get("evaluation_status", data.get("evaluation_status"))
            score_is_fallback = bool(res.get("score_is_fallback", data.get("score_is_fallback")))
            actual_score = None if score_is_fallback else data.get("score")
            actual_weight = data.get("applicable_weight_total", 0)
            rejected_excerpts = int(data.get("rejected_excerpts_count") or 0)
            model_score_ignored = bool(data.get("model_score_ignored", False))

    status_match = actual_status == expected["status"]
    weight_match = (
        True
        if "applicable_weight" not in expected
        else actual_weight == expected["applicable_weight"]
    )
    fallback_flag_match = (
        True
        if "score_is_fallback" not in expected
        else score_is_fallback == expected["score_is_fallback"]
    )
    model_ignore_match = (
        True
        if "model_score_ignored" not in expected
        else model_score_ignored == expected["model_score_ignored"]
    )
    excerpt_match = (
        True
        if "rejected_excerpts_count" not in expected
        else rejected_excerpts == expected["rejected_excerpts_count"]
    )

    score_error: Optional[float] = None
    score_exact = True
    score_within_tol = True
    exp_score = expected.get("score")
    tol = float(expected.get("tolerance", 0.0))
    if exp_score is not None:
        if actual_score is None:
            score_exact = False
            score_within_tol = False
        else:
            diff = abs(Decimal(str(actual_score)) - Decimal(str(exp_score)))
            score_error = float(diff)
            score_exact = diff == Decimal("0")
            score_within_tol = diff <= Decimal(str(tol))
    elif actual_score is not None:
        score_exact = False
        score_within_tol = False

    passed = all((
        status_match,
        weight_match,
        fallback_flag_match,
        model_ignore_match,
        excerpt_match,
        score_within_tol,
    ))

    return {
        "id": case["id"],
        "group": case["group"],
        "scenario": case["scenario"],
        "rubric_type": rubric_type,
        "expected_status": expected["status"],
        "actual_status": actual_status,
        "expected_score": exp_score,
        "actual_score": actual_score,
        "abs_error": score_error,
        "exact_score_match": score_exact,
        "applicable_weight": actual_weight,
        "rejected_excerpts_count": rejected_excerpts,
        "model_score_ignored": model_score_ignored,
        "passed": passed,
    }


def _group_breakdown(records: Sequence[Dict[str, Any]], key: str) -> Dict[str, Dict[str, Any]]:
    buckets: Dict[str, Dict[str, Any]] = {}
    for rec in records:
        label = rec[key]
        entry = buckets.setdefault(label, {"total": 0, "passed": 0, "failed": 0, "score_errors": []})
        entry["total"] += 1
        if rec["passed"]:
            entry["passed"] += 1
        else:
            entry["failed"] += 1
        if rec["abs_error"] is not None:
            entry["score_errors"].append(rec["abs_error"])

    out: Dict[str, Dict[str, Any]] = {}
    for label, entry in sorted(buckets.items()):
        errs = entry["score_errors"]
        out[label] = {
            "total": entry["total"],
            "passed": entry["passed"],
            "failed": entry["failed"],
            "mae": round(sum(errs) / len(errs), 6) if errs else None,
            "max_abs_error": max(errs) if errs else None,
        }
    return out


def run_benchmark(
    fixture_path: Path = DEFAULT_FIXTURE,
    *,
    seed: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Runs the full synthetic interview benchmark deterministically.

    Note on `seed`: The underlying Phase 4 validation and scoring functions are
    100% deterministic and do not consume randomness. `seed` is recorded only
    for repeatability tracking across runs without introducing artificial RNG.
    """
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    cases = fixture["cases"]
    records: List[Dict[str, Any]] = [_evaluate_case(case) for case in cases]

    total = len(records)
    passed = sum(1 for r in records if r["passed"])
    failed_cases = [r for r in records if not r["passed"]]

    valid_eval_cases = [r for r in records if r["expected_status"] in ("valid", "partial")]
    not_eval_cases = [r for r in records if r["expected_status"] == "not_evaluable"]
    invalid_cases = [r for r in records if r["expected_status"] in ("not_evaluable", "fallback", "error")]
    correctly_rejected = sum(1 for r in invalid_cases if r["passed"])

    excerpt_cases = [
        (c, r) for c, r in zip(cases, records)
        if "rejected_excerpts_count" in c["expected"]
    ]
    exp_rejected_total = sum(c["expected"]["rejected_excerpts_count"] for c, _ in excerpt_cases)
    act_rejected_total = sum(r["rejected_excerpts_count"] for _, r in excerpt_cases)
    fabricated_excerpt_rejection_rate = (
        round(min(act_rejected_total, exp_rejected_total) / exp_rejected_total, 4)
        if exp_rejected_total > 0
        else None
    )

    scored_errors = [r["abs_error"] for r in valid_eval_cases if r["abs_error"] is not None]
    exact_score_agreements = sum(1 for r in valid_eval_cases if r["exact_score_match"])
    mae = round(sum(scored_errors) / len(scored_errors), 6) if scored_errors else None
    max_err = max(scored_errors) if scored_errors else None

    core_result = {
        "benchmark_version": fixture["benchmark_version"],
        "rubric_version": fixture["rubric_version"],
        "runtime_rubric_version": INTERVIEW_RUBRIC_VERSION,
        "disclaimer": fixture["disclaimer"],
        "seed_note": "Underlying Phase 4 scoring/validation uses zero randomness; seed is tracked for hash-identical repeatability checks only.",
        "summary": {
            "total_cases": total,
            "passed_cases": passed,
            "failed_cases": len(failed_cases),
            "valid_evaluation_cases": len(valid_eval_cases),
            "not_evaluable_cases": len(not_eval_cases),
            "correctly_rejected_cases": correctly_rejected,
            "technical_rubric_cases": sum(1 for r in records if r["rubric_type"] == "Technical"),
            "hr_rubric_cases": sum(1 for r in records if r["rubric_type"] == "HR"),
            "exact_score_agreement_count": exact_score_agreements,
            "exact_score_agreement_rate": round(exact_score_agreements / len(valid_eval_cases), 4) if valid_eval_cases else None,
            "mean_absolute_score_error": mae,
            "max_absolute_score_error": max_err,
            "invalid_output_rejection_rate": round(correctly_rejected / len(invalid_cases), 4) if invalid_cases else None,
            "fabricated_excerpt_rejection_rate": fabricated_excerpt_rejection_rate,
        },
        "by_group": _group_breakdown(records, "group"),
        "by_rubric": _group_breakdown(records, "rubric_type"),
        "failures": failed_cases,
        "cases": records,
    }
    digest = hashlib.sha256(
        json.dumps(core_result, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    core_result["output_sha256"] = digest
    core_result["seed"] = seed
    return core_result


def check_seed_determinism(
    fixture_path: Path = DEFAULT_FIXTURE,
    seeds: Sequence[int] = DEFAULT_SEEDS,
) -> Dict[str, Any]:
    """Runs the benchmark across all requested seeds and verifies identical hashes."""
    runs = {}
    for seed in seeds:
        res = run_benchmark(fixture_path=fixture_path, seed=seed)
        runs[str(seed)] = res["output_sha256"]
    unique_hashes = sorted(set(runs.values()))
    return {
        "seeds": list(seeds),
        "hashes_by_seed": runs,
        "unique_hash_count": len(unique_hashes),
        "deterministic": len(unique_hashes) == 1,
        "canonical_sha256": unique_hashes[0] if unique_hashes else None,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run AceInterview AI Phase 4F synthetic interview benchmark.")
    parser.add_argument("--fixture", type=Path, default=DEFAULT_FIXTURE)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--check-seeds", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)

    result = run_benchmark(fixture_path=args.fixture, seed=args.seed)
    if args.check_seeds:
        result["determinism"] = check_seed_determinism(fixture_path=args.fixture, seeds=DEFAULT_SEEDS)

    rendered = json.dumps(result, indent=2, ensure_ascii=False)
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")

    print(json.dumps({
        "benchmark_version": result["benchmark_version"],
        "rubric_version": result["rubric_version"],
        "summary": result["summary"],
        "by_group": result["by_group"],
        "by_rubric": result["by_rubric"],
        "output_sha256": result["output_sha256"],
        "determinism": result.get("determinism"),
        "failures": result["failures"],
    }, indent=2, ensure_ascii=False))
    if result["summary"]["failed_cases"] > 0:
        return 1
    if args.check_seeds and not result["determinism"]["deterministic"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
