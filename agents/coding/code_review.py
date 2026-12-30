r"""
agents/coding/code_review.py

Performs advisory AI-assisted static code review (NO compilation, execution, or
test-case evaluation) with strict Phase 5B runtime contracts:
- Static trusted system prompt; all user/problem/code fields JSON-serialized
  inside the user prompt (`json.dumps()`, no Markdown fences).
- Contact PII redacted solely on the AI-bound copy; original code preserved.
- Structured AI log context (`coding_review`) set and cleared in `finally`.
- Strict integer-only validation across all five axis scores (rejects floats,
  numeric strings, booleans, negatives, missing, and out-of-range values —
  never truncates or clamps invalid model output into a passing score).
- Server-recomputed `total_score` (ignores any model-emitted total score);
  `total_score` is `None` on fallback or `not_evaluable` results so placeholder
  values such as 55 are never persisted or presented as candidate scores.
"""

import json
import secrets
from typing import Any, List, Optional

from agents.clients.granite_client import (
    TOTAL_AI_BUDGET_SECONDS,
    clear_ai_log_context,
    set_ai_log_context,
)
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.coding import (
    AXIS_LIMITS as _SCHEMA_AXIS_LIMITS,
    CODING_SCHEMA_VERSION,
    MAX_CODE_LENGTH,
    MAX_FEEDBACK_STR_LENGTH,
    CodeReviewData,
    validate_strict_axis_int,
)
from schemas.types import CodeReviewResult
from utils.pii_redactor import redact_contact_pii

# Re-export canonical axis limits (keeping existing import path compatible).
AXIS_LIMITS = dict(_SCHEMA_AXIS_LIMITS)

EXPECTED_KEYS = [
    "syntax_score",
    "logic_score",
    "readability_score",
    "complexity_score",
    "edge_cases_score",
    "syntax_feedback",
    "logic_feedback",
    "readability_feedback",
    "time_complexity",
    "space_complexity",
    "bugs",
    "improvements",
    "explanation",
]

_MODEL_FORBIDDEN_SCORE_KEYS = ("total_score", "overall_score", "score")

_NARRATIVE_STR_KEYS = (
    "syntax_feedback",
    "logic_feedback",
    "readability_feedback",
    "time_complexity",
    "space_complexity",
    "explanation",
)

_NEUTRAL_FALLBACK_TEXT = {
    "syntax_feedback": "Syntax feedback was unavailable in this AI response.",
    "logic_feedback": "Logic feedback was unavailable in this AI response.",
    "readability_feedback": "Readability feedback was unavailable in this AI response.",
    "time_complexity": "Unknown",
    "space_complexity": "Unknown",
    "explanation": "Static review summary was unavailable because the AI response was incomplete or could not be parsed.",
}


def _dedupe_preserve_order(items: List[str]) -> List[str]:
    seen = set()
    out: List[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _clean_string_list(value: Any) -> Optional[List[str]]:
    if not isinstance(value, list):
        return None
    cleaned: List[str] = []
    for item in value:
        if isinstance(item, str) and item.strip():
            cleaned.append(item.strip()[:400])
        elif item is not None:
            return None
    return cleaned[:30]


def review_code(
    problem_title: str,
    problem_desc: str,
    code_submission: str,
    language: str = "Python",
    *,
    problem_id: Optional[str] = None,
) -> CodeReviewResult:
    """
    Sends code to the configured AI model for advisory static review and
    enforces strict Phase 5B integer axis contracts and server-side totaling.
    """
    from prompts.coding_prompt import BOB_REVIEW_SYSTEM_PROMPT, BOB_REVIEW_USER_PROMPT

    safe_code = code_submission if isinstance(code_submission, str) else ""
    if not safe_code.strip() or len(safe_code) > MAX_CODE_LENGTH:
        invalid_data = CodeReviewData(
            syntax_score=None,
            logic_score=None,
            readability_score=None,
            complexity_score=None,
            edge_cases_score=None,
            total_score=None,
            syntax_feedback=_NEUTRAL_FALLBACK_TEXT["syntax_feedback"],
            logic_feedback=_NEUTRAL_FALLBACK_TEXT["logic_feedback"],
            readability_feedback=_NEUTRAL_FALLBACK_TEXT["readability_feedback"],
            time_complexity="Unknown",
            space_complexity="Unknown",
            bugs=[],
            improvements=[],
            explanation="Code submission could not be evaluated because it was empty or exceeded the length limit.",
            language=language,
            problem_id=problem_id,
            is_fallback=False,
            is_partial=False,
            score_is_fallback=True,
            evaluation_status="not_evaluable",
            not_evaluable_reason="invalid_code_submission",
            quality="failed",
            missing_fields=["code"],
            schema_version=CODING_SCHEMA_VERSION,
        ).model_dump()
        return {
            "status": "error",
            "data": invalid_data,
            "message": "Invalid code submission.",
            "is_fallback": True,
            "is_partial": False,
            "score_is_fallback": True,
            "evaluation_status": "not_evaluable",
            "not_evaluable_reason": "invalid_code_submission",
            "quality": "failed",
            "missing_fields": ["code"],
        }

    # Redact contact PII strictly on the copy transmitted to the AI provider;
    # callers retain the original unredacted source code in session storage.
    redacted_code, _ = redact_contact_pii(safe_code)
    redacted_title, _ = redact_contact_pii(str(problem_title or ""))
    redacted_desc, _ = redact_contact_pii(str(problem_desc or ""))

    system_prompt = BOB_REVIEW_SYSTEM_PROMPT.safe_substitute()
    payload = {
        "problem_title": redacted_title[:200],
        "problem_desc": redacted_desc[:8000],
        "language": str(language or "Python")[:30],
        "code_submission": redacted_code,
    }
    user_prompt = BOB_REVIEW_USER_PROMPT.safe_substitute(
        payload_json=json.dumps(payload, ensure_ascii=False),
    )

    # IMPORTANT: axis defaults MUST be None so json_cleaner.merge_with_fallback_meta()
    # never coerces numeric strings ("19") or floats (19.9) via int(float(val))
    # before strict validation runs below.
    review_fallback = {
        "syntax_score": None,
        "logic_score": None,
        "readability_score": None,
        "complexity_score": None,
        "edge_cases_score": None,
        "syntax_feedback": _NEUTRAL_FALLBACK_TEXT["syntax_feedback"],
        "logic_feedback": _NEUTRAL_FALLBACK_TEXT["logic_feedback"],
        "readability_feedback": _NEUTRAL_FALLBACK_TEXT["readability_feedback"],
        "time_complexity": _NEUTRAL_FALLBACK_TEXT["time_complexity"],
        "space_complexity": _NEUTRAL_FALLBACK_TEXT["space_complexity"],
        "bugs": [],
        "improvements": [],
        "explanation": _NEUTRAL_FALLBACK_TEXT["explanation"],
    }

    set_ai_log_context(operation="coding_review", correlation_id=secrets.token_hex(8))
    try:
        result = call_granite_with_fallback(
            system_prompt,
            user_prompt,
            review_fallback,
            EXPECTED_KEYS,
            total_budget_seconds=TOTAL_AI_BUDGET_SECONDS,
        )
    finally:
        clear_ai_log_context()

    if result["status"] != "success":
        return result

    raw_data = dict(result["data"])
    missing_fields = list(result.get("missing_fields") or [])
    prior_fallback = bool(result.get("is_fallback", False))

    # Explicitly ignore any model-emitted overall/total score field; server computes total.
    model_score_ignored = any(
        k in raw_data and raw_data[k] is not None for k in _MODEL_FORBIDDEN_SCORE_KEYS
    )
    for forbidden in _MODEL_FORBIDDEN_SCORE_KEYS:
        raw_data.pop(forbidden, None)

    validated_axes = {}
    axis_invalid = prior_fallback
    invalid_axis_reasons: List[str] = []

    for axis_key, max_val in AXIS_LIMITS.items():
        if prior_fallback or axis_key in missing_fields:
            validated_axes[axis_key] = None
            axis_invalid = True
            invalid_axis_reasons.append(f"missing:{axis_key}")
            continue
        raw_val = raw_data.get(axis_key)
        try:
            validated_axes[axis_key] = validate_strict_axis_int(raw_val, axis_key, max_val)
        except ValueError:
            validated_axes[axis_key] = None
            axis_invalid = True
            missing_fields.append(axis_key)
            invalid_axis_reasons.append(f"invalid:{axis_key}")

    cleaned_strs = {}
    for str_key in _NARRATIVE_STR_KEYS:
        max_len = 120 if str_key in ("time_complexity", "space_complexity") else MAX_FEEDBACK_STR_LENGTH
        if prior_fallback or str_key in missing_fields:
            cleaned_strs[str_key] = _NEUTRAL_FALLBACK_TEXT[str_key]
            missing_fields.append(str_key)
            continue
        val = raw_data.get(str_key)
        if not isinstance(val, str) or not val.strip():
            cleaned_strs[str_key] = _NEUTRAL_FALLBACK_TEXT[str_key]
            missing_fields.append(str_key)
        else:
            cleaned_strs[str_key] = val.strip()[:max_len]

    cleaned_lists = {}
    for list_key in ("bugs", "improvements"):
        if prior_fallback or list_key in missing_fields:
            cleaned_lists[list_key] = []
            missing_fields.append(list_key)
            continue
        parsed_list = _clean_string_list(raw_data.get(list_key))
        if parsed_list is None:
            cleaned_lists[list_key] = []
            missing_fields.append(list_key)
        else:
            cleaned_lists[list_key] = parsed_list

    missing_fields = _dedupe_preserve_order(missing_fields)
    narrative_missing = any(
        k in missing_fields for k in (*_NARRATIVE_STR_KEYS, "bugs", "improvements")
    )

    if prior_fallback:
        is_fallback = True
        is_partial = False
        score_is_fallback = True
        quality = "fallback"
        evaluation_status = "fallback"
        not_evaluable_reason = "unparseable_ai_output"
        computed_total = None
    elif axis_invalid:
        is_fallback = False
        is_partial = True
        score_is_fallback = True
        quality = "partial"
        evaluation_status = "not_evaluable"
        not_evaluable_reason = "invalid_or_missing_axis_scores"
        computed_total = None
    else:
        is_fallback = False
        is_partial = bool(narrative_missing or result.get("is_partial", False))
        score_is_fallback = False
        quality = "partial" if is_partial else "valid"
        evaluation_status = "partial" if is_partial else "valid"
        not_evaluable_reason = None
        computed_total = sum(validated_axes.values())

    review_obj = CodeReviewData(
        syntax_score=validated_axes["syntax_score"],
        logic_score=validated_axes["logic_score"],
        readability_score=validated_axes["readability_score"],
        complexity_score=validated_axes["complexity_score"],
        edge_cases_score=validated_axes["edge_cases_score"],
        total_score=computed_total,
        syntax_feedback=cleaned_strs["syntax_feedback"],
        logic_feedback=cleaned_strs["logic_feedback"],
        readability_feedback=cleaned_strs["readability_feedback"],
        time_complexity=cleaned_strs["time_complexity"],
        space_complexity=cleaned_strs["space_complexity"],
        bugs=cleaned_lists["bugs"],
        improvements=cleaned_lists["improvements"],
        explanation=cleaned_strs["explanation"],
        language=str(language or "Python"),
        problem_id=problem_id,
        is_fallback=is_fallback,
        is_partial=is_partial,
        score_is_fallback=score_is_fallback,
        evaluation_status=evaluation_status,
        not_evaluable_reason=not_evaluable_reason,
        quality=quality,
        missing_fields=missing_fields,
        model_score_ignored=model_score_ignored,
        schema_version=CODING_SCHEMA_VERSION,
    ).model_dump()

    result["data"] = review_obj
    result["is_fallback"] = is_fallback
    result["is_partial"] = is_partial
    result["score_is_fallback"] = score_is_fallback
    result["evaluation_status"] = evaluation_status
    result["not_evaluable_reason"] = not_evaluable_reason
    result["quality"] = quality
    result["missing_fields"] = missing_fields
    return result