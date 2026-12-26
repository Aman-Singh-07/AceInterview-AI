"""
services/interview_scorer.py

Deterministic, Python-owned interview answer rubric definitions and scoring
engine (Phase 4D).

The LLM supplies per-dimension integer ratings (0-4), rationales, optional
verbatim answer excerpts, and applicability flags. Python owns ALL rubric
validation, weight normalization, applicability minimums, excerpt verification,
Decimal arithmetic, rounding, and score bounds.

This module uses its own `INTERVIEW_RUBRIC_VERSION` constant and never modifies
any Phase 3 version constants or scoring formulas.
"""

from decimal import Decimal, ROUND_HALF_UP
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

INTERVIEW_RUBRIC_VERSION = "interview-rubric-v1.0"
MIN_APPLICABLE_WEIGHT = 80
MAX_DIMENSION_RATING = 4

SCORE_ANCHORS: Dict[int, str] = {
    0: "No relevant answer or fundamentally incorrect response",
    1: "Very limited understanding with major errors or gaps",
    2: "Partially correct response with material omissions",
    3: "Mostly correct and relevant response with minor gaps",
    4: "Accurate, sufficiently complete response appropriate to the question and difficulty",
}

TECHNICAL_RUBRIC: Tuple[Dict[str, Any], ...] = (
    {
        "key": "technical_correctness",
        "label": "Technical correctness",
        "weight": 40,
        "description": "Factual, algorithmic, and conceptual accuracy; valid alternatives accepted.",
    },
    {
        "key": "reasoning_problem_solving",
        "label": "Reasoning and problem-solving",
        "weight": 25,
        "description": "Sound logical steps, assumptions, edge-case awareness, and approach justification.",
    },
    {
        "key": "completeness_relevance",
        "label": "Completeness and relevance",
        "weight": 20,
        "description": "Directly answers what the question asked without rewarding irrelevant verbosity.",
    },
    {
        "key": "practical_application",
        "label": "Practical application and trade-offs",
        "weight": 10,
        "description": "Real-world implications, performance, reliability, or trade-offs when relevant.",
    },
    {
        "key": "clarity_precision",
        "label": "Clarity and precision",
        "weight": 5,
        "description": "Clear, unambiguous communication; never substitutes for technical correctness.",
    },
)

HR_RUBRIC: Tuple[Dict[str, Any], ...] = (
    {
        "key": "relevance",
        "label": "Relevance to the question",
        "weight": 25,
        "description": "Directly addresses the prompt (behavioral, situational, or motivational).",
    },
    {
        "key": "specificity_examples",
        "label": "Specificity and supporting examples",
        "weight": 25,
        "description": "Concrete details or grounded reasoning rather than vague generalities.",
    },
    {
        "key": "ownership_actions",
        "label": "Ownership and actions",
        "weight": 20,
        "description": "Clear personal role, decisions, and actions taken by the candidate.",
    },
    {
        "key": "outcome_reflection",
        "label": "Outcome, reflection and learning",
        "weight": 20,
        "description": "Result achieved, lessons learned, or thoughtful reasoning about impact.",
    },
    {
        "key": "communication_clarity",
        "label": "Communication and clarity",
        "weight": 10,
        "description": "Concise, structured, and easy-to-follow expression without requiring corporate phrasing.",
    },
)

RUBRICS: Dict[str, Tuple[Dict[str, Any], ...]] = {
    "Technical": TECHNICAL_RUBRIC,
    "HR": HR_RUBRIC,
}

_RESUME_REF_ONLY_RE = re.compile(r"^(?:JD_)?L[1-9]\d*(?:-L[1-9]\d*)?$", re.IGNORECASE)


def validate_rubric_definitions(rubric_type: str) -> Tuple[Dict[str, Any], ...]:
    """Validates canonical rubric uniqueness, positive weights, and exact sum of 100."""
    if rubric_type not in RUBRICS:
        raise ValueError(f"Unsupported rubric_type: {rubric_type!r}")
    dims = RUBRICS[rubric_type]
    seen = set()
    total = 0
    for dim in dims:
        key = dim["key"]
        weight = dim["weight"]
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError(f"Invalid or duplicate rubric dimension key: {key!r}")
        if isinstance(weight, bool) or not isinstance(weight, int) or weight <= 0:
            raise ValueError(f"Invalid weight for rubric dimension {key!r}: {weight!r}")
        seen.add(key)
        total += weight
    if total != 100:
        raise ValueError(f"Rubric {rubric_type!r} weights must sum to 100, got {total}.")
    return dims


def get_rubric_for_category(category: Optional[str], interview_type: Optional[str] = None) -> Tuple[str, Tuple[Dict[str, Any], ...]]:
    """Selects canonical rubric (`Technical` or `HR`) from question category first."""
    if isinstance(category, str) and category.strip() in RUBRICS:
        rtype = category.strip()
        return rtype, validate_rubric_definitions(rtype)
    if isinstance(interview_type, str) and interview_type.strip() in RUBRICS:
        rtype = interview_type.strip()
        return rtype, validate_rubric_definitions(rtype)
    return "Technical", validate_rubric_definitions("Technical")


def serialize_rubric_for_prompt(rubric_type: str) -> List[Dict[str, Any]]:
    """Returns clean JSON-serializable rubric definitions for the user prompt."""
    dims = validate_rubric_definitions(rubric_type)
    return [
        {
            "key": d["key"],
            "label": d["label"],
            "weight": d["weight"],
            "description": d["description"],
        }
        for d in dims
    ]


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _verify_supporting_excerpt(
    excerpt: Any,
    original_answer: str,
    redacted_answer: Optional[str] = None,
) -> Tuple[Optional[str], bool]:
    """
    Validates that a supporting answer excerpt occurs verbatim inside the
    candidate's answer (or redacted AI-bound copy). Rejects fabricated text
    and standalone Phase 3 resume-line references like 'L1' or 'L2-L3'.
    Returns `(verified_excerpt_or_none, was_rejected)`.
    """
    if excerpt is None:
        return None, False
    if not isinstance(excerpt, str):
        return None, True
    cleaned = excerpt.strip()
    if not cleaned:
        return None, False
    if _RESUME_REF_ONLY_RE.match(cleaned):
        return None, True

    sources = [s for s in (original_answer, redacted_answer) if isinstance(s, str) and s]
    norm_cleaned = _normalize_whitespace(cleaned)
    for src in sources:
        if cleaned in src or (norm_cleaned and norm_cleaned in _normalize_whitespace(src)):
            return cleaned[:300], False
    return None, True


def compute_weighted_rubric_score(dimensions: Sequence[Dict[str, Any]]) -> Tuple[Optional[Decimal], int, int]:
    """
    Deterministically computes:
        S_10 = (sum(r_i * w_i) / (4 * sum(w_i))) * 10
    over applicable dimensions only using Python Decimal + ROUND_HALF_UP.

    Returns `(rounded_score_decimal_or_none, applicable_weight_total, total_weight)`.
    Requires at least `MIN_APPLICABLE_WEIGHT` (80) weight points applicable.
    """
    total_weight = 0
    applicable_weight = 0
    weighted_sum = Decimal(0)

    for dim in dimensions:
        weight = dim.get("weight")
        if isinstance(weight, bool) or not isinstance(weight, int) or weight <= 0:
            raise ValueError("Invalid dimension weight in aggregation.")
        total_weight += weight
        if not dim.get("applicable", False):
            continue
        rating = dim.get("rating")
        if isinstance(rating, bool) or not isinstance(rating, int) or not (0 <= rating <= MAX_DIMENSION_RATING):
            raise ValueError("Applicable dimension requires an integer rating in [0, 4].")
        applicable_weight += weight
        weighted_sum += Decimal(rating) * Decimal(weight)

    if total_weight != 100:
        raise ValueError(f"Expected total rubric weight 100, got {total_weight}.")
    if applicable_weight < MIN_APPLICABLE_WEIGHT:
        return None, applicable_weight, total_weight

    denominator = Decimal(MAX_DIMENSION_RATING) * Decimal(applicable_weight)
    raw = (weighted_sum / denominator) * Decimal(10)
    rounded = raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded < Decimal("0.00"):
        rounded = Decimal("0.00")
    elif rounded > Decimal("10.00"):
        rounded = Decimal("10.00")
    return rounded, applicable_weight, total_weight


def score_interview_dimensions(
    *,
    expected_rubric_type: str,
    reported_rubric_type: Any,
    raw_dimensions: Any,
    original_answer: str,
    redacted_answer: Optional[str] = None,
    custom_rubric: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Validates LLM-returned per-dimension evaluations and computes the official
    per-answer 0-10 score deterministically in Python.

    Never accepts or uses a model-provided overall score.
    """
    rubric_defs = (
        tuple(custom_rubric)
        if custom_rubric is not None
        else validate_rubric_definitions(expected_rubric_type)
    )
    # Validate rubric definitions even if custom_rubric is passed (tests).
    if custom_rubric is not None:
        seen_def = set()
        total_def = 0
        for d in rubric_defs:
            k = d.get("key")
            w = d.get("weight")
            if not isinstance(k, str) or not k or k in seen_def:
                raise ValueError(f"Invalid or duplicate rubric dimension key: {k!r}")
            if isinstance(w, bool) or not isinstance(w, int) or w <= 0:
                raise ValueError(f"Invalid weight for rubric dimension {k!r}: {w!r}")
            seen_def.add(k)
            total_def += w
        if total_def != 100:
            raise ValueError(f"Rubric weights must sum to 100, got {total_def}.")

    def_map = {d["key"]: d for d in rubric_defs}
    issues: List[str] = []
    rejected_excerpts = 0

    if not isinstance(reported_rubric_type, str) or reported_rubric_type.strip() != expected_rubric_type:
        return {
            "ok": False,
            "evaluation_status": "not_evaluable" if reported_rubric_type is not None else "fallback",
            "not_evaluable_reason": "rubric_type_mismatch_or_missing",
            "rubric_type": expected_rubric_type,
            "rubric_version": INTERVIEW_RUBRIC_VERSION,
            "dimensions": [],
            "total_weight": 100,
            "applicable_weight_total": 0,
            "applicable_coverage_pct": 0,
            "computed_score": None,
            "exact_score_decimal": None,
            "issues": ["invalid_or_mismatched_rubric_type"],
            "rejected_excerpts_count": 0,
        }

    if not isinstance(raw_dimensions, list) or not raw_dimensions:
        return {
            "ok": False,
            "evaluation_status": "fallback",
            "not_evaluable_reason": "missing_rubric_dimensions",
            "rubric_type": expected_rubric_type,
            "rubric_version": INTERVIEW_RUBRIC_VERSION,
            "dimensions": [],
            "total_weight": 100,
            "applicable_weight_total": 0,
            "applicable_coverage_pct": 0,
            "computed_score": None,
            "exact_score_decimal": None,
            "issues": ["missing_dimensions"],
            "rejected_excerpts_count": 0,
        }

    parsed_by_key: Dict[str, Dict[str, Any]] = {}
    duplicate_keys: List[str] = []
    unknown_keys: List[str] = []

    for item in raw_dimensions:
        if not isinstance(item, dict):
            issues.append("non_dict_dimension")
            continue
        raw_key = item.get("key")
        if not isinstance(raw_key, str) or not raw_key.strip():
            issues.append("missing_dimension_key")
            continue
        key = raw_key.strip()
        if key not in def_map:
            unknown_keys.append(key)
            issues.append(f"unknown_dimension:{key}")
            continue
        if key in parsed_by_key:
            duplicate_keys.append(key)
            issues.append(f"duplicate_dimension:{key}")
            continue

        applicable = item.get("applicable")
        if not isinstance(applicable, bool):
            issues.append(f"invalid_applicable_flag:{key}")
            continue

        raw_rating = item.get("rating")
        raw_rationale = item.get("rationale")
        raw_na_reason = item.get("non_applicable_reason")
        verified_excerpt, excerpt_rejected = _verify_supporting_excerpt(
            item.get("supporting_excerpt"),
            original_answer,
            redacted_answer,
        )
        if excerpt_rejected:
            rejected_excerpts += 1
            issues.append(f"fabricated_supporting_excerpt:{key}")

        if applicable:
            if isinstance(raw_rating, bool) or not isinstance(raw_rating, int) or not (0 <= raw_rating <= MAX_DIMENSION_RATING):
                issues.append(f"invalid_rating:{key}")
                continue
            rationale = raw_rationale.strip() if isinstance(raw_rationale, str) else ""
            if not rationale:
                issues.append(f"missing_rationale:{key}")
                continue
            parsed_by_key[key] = {
                "key": key,
                "label": def_map[key]["label"],
                "weight": def_map[key]["weight"],
                "applicable": True,
                "rating": raw_rating,
                "rationale": rationale[:400],
                "non_applicable_reason": None,
                "supporting_excerpt": verified_excerpt,
            }
        else:
            if raw_rating is not None:
                issues.append(f"rating_provided_for_non_applicable:{key}")
                continue
            na_reason = raw_na_reason.strip() if isinstance(raw_na_reason, str) else ""
            if not na_reason:
                na_reason = raw_rationale.strip() if isinstance(raw_rationale, str) else ""
            if not na_reason:
                issues.append(f"missing_non_applicable_reason:{key}")
                continue
            parsed_by_key[key] = {
                "key": key,
                "label": def_map[key]["label"],
                "weight": def_map[key]["weight"],
                "applicable": False,
                "rating": None,
                "rationale": na_reason[:400],
                "non_applicable_reason": na_reason[:300],
                "supporting_excerpt": None,
            }

    missing_keys = [d["key"] for d in rubric_defs if d["key"] not in parsed_by_key]
    for mk in missing_keys:
        if not any(iss.endswith(f":{mk}") for iss in issues):
            issues.append(f"missing_dimension:{mk}")

    ordered_dims = [parsed_by_key[d["key"]] for d in rubric_defs if d["key"] in parsed_by_key]

    # Do not treat missing, duplicate, unknown, or invalid dimensions as N/A.
    structural_invalid = bool(missing_keys or duplicate_keys or unknown_keys or any(
        not iss.startswith("fabricated_supporting_excerpt:") for iss in issues
    ))
    if structural_invalid:
        app_weight = sum(d["weight"] for d in ordered_dims if d["applicable"])
        return {
            "ok": False,
            "evaluation_status": "not_evaluable",
            "not_evaluable_reason": "incomplete_or_invalid_rubric_dimensions",
            "rubric_type": expected_rubric_type,
            "rubric_version": INTERVIEW_RUBRIC_VERSION,
            "dimensions": ordered_dims,
            "total_weight": 100,
            "applicable_weight_total": app_weight,
            "applicable_coverage_pct": app_weight,
            "computed_score": None,
            "exact_score_decimal": None,
            "issues": list(dict.fromkeys(issues)),
            "rejected_excerpts_count": rejected_excerpts,
        }

    score_dec, app_weight, total_weight = compute_weighted_rubric_score(ordered_dims)
    if score_dec is None:
        return {
            "ok": False,
            "evaluation_status": "not_evaluable",
            "not_evaluable_reason": "insufficient_applicable_rubric_weight",
            "rubric_type": expected_rubric_type,
            "rubric_version": INTERVIEW_RUBRIC_VERSION,
            "dimensions": ordered_dims,
            "total_weight": total_weight,
            "applicable_weight_total": app_weight,
            "applicable_coverage_pct": app_weight,
            "computed_score": None,
            "exact_score_decimal": None,
            "issues": list(dict.fromkeys(issues + ["insufficient_applicable_weight"])),
            "rejected_excerpts_count": rejected_excerpts,
        }

    return {
        "ok": True,
        "evaluation_status": "partial" if rejected_excerpts > 0 else "valid",
        "not_evaluable_reason": None,
        "rubric_type": expected_rubric_type,
        "rubric_version": INTERVIEW_RUBRIC_VERSION,
        "dimensions": ordered_dims,
        "total_weight": total_weight,
        "applicable_weight_total": app_weight,
        "applicable_coverage_pct": app_weight,
        "computed_score": float(score_dec),
        "exact_score_decimal": f"{score_dec:.2f}",
        "issues": list(dict.fromkeys(issues)),
        "rejected_excerpts_count": rejected_excerpts,
    }
