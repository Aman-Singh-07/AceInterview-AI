r"""
agents/interview/interview_evaluator.py

Evaluates a single interview answer using versioned Technical or HR rubrics
(Phase 4D). The LLM supplies per-dimension ratings (0-4), rationales, optional
verbatim answer excerpts, and feedback; Python owns ALL validation, excerpt
verification, applicability minimums, and weighted Decimal score calculation
via services/interview_scorer.py.

Preserves all Phase 4B/4C guarantees:
- Static trusted system prompt; all user/context fields JSON-serialized inside
  the user prompt (INT-02).
- Contact PII redaction applied solely to the AI-bound copy (INT-13).
- Structured AI log context (`interview_evaluate` / `interview_retry`) set and
  cleared reliably in `finally` (INT-13).
- Blank/empty required feedback fields recorded in `missing_fields` and flagged
  `is_partial=True` / `quality='partial'` (INT-07).
- Blanket `< 5`-char hard-zero shortcut removed (INT-06): concise valid
  technical answers (e.g. "O(1)", "LIFO", "ACID", "404", "GET") are evaluated
  against the actual question.
"""

import json
import secrets
from typing import Optional

from agents.clients.granite_client import clear_ai_log_context, set_ai_log_context
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import FALLBACK_EVALUATION
from schemas.interview import InterviewEvaluationData, InterviewStudyTopic, WEAK_DIMENSION_RATING_THRESHOLD
from schemas.types import InterviewEvaluationResult
from services.interview_scorer import (
    INTERVIEW_RUBRIC_VERSION,
    get_rubric_for_category,
    score_interview_dimensions,
    serialize_rubric_for_prompt,
)
from utils.pii_redactor import redact_contact_pii

_VALID_STUDY_KINDS = frozenset({"demonstrated_gap", "not_demonstrated", "additional_practice"})
_CONTROL_CHAR_RE = __import__("re").compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Conservative local fallback mapping keyed strictly by canonical rubric dimension.
# Used ONLY when a weak applicable dimension (rating <= 2) exists and AI study_next
# guidance is absent or invalid — always labeled source="deterministic_fallback".
_DETERMINISTIC_STUDY_MAP = {
    "technical_correctness": (
        "Core technical fundamentals for this question",
        "Technical correctness was rated low in the rubric breakdown.",
        "demonstrated_gap",
    ),
    "reasoning_problem_solving": (
        "Structured problem-solving and edge-case reasoning",
        "The answer showed limited step-by-step reasoning or edge-case analysis.",
        "not_demonstrated",
    ),
    "completeness_relevance": (
        "Answering all parts of the prompt directly",
        "Parts of the question were not fully addressed in this answer.",
        "not_demonstrated",
    ),
    "practical_application": (
        "Real-world trade-offs and applied examples",
        "Practical application or trade-offs were not demonstrated in this answer.",
        "additional_practice",
    ),
    "clarity_precision": (
        "Concise, precise technical terminology",
        "Explanation clarity could be tightened around key definitions.",
        "additional_practice",
    ),
    "relevance": (
        "Tailoring behavioral examples to the prompt",
        "The response did not stay fully focused on what the question asked.",
        "not_demonstrated",
    ),
    "specificity_examples": (
        "Concrete supporting details and examples",
        "The answer lacked specific supporting examples.",
        "not_demonstrated",
    ),
    "ownership_actions": (
        "Articulating your personal role and decisions",
        "Individual ownership and concrete actions were not clearly stated.",
        "not_demonstrated",
    ),
    "outcome_reflection": (
        "Summarizing outcomes and lessons learned",
        "Results or reflection were limited in this answer.",
        "additional_practice",
    ),
    "communication_clarity": (
        "Structuring concise, easy-to-follow answers",
        "Answer structure could be clearer and more concise.",
        "additional_practice",
    ),
}


def _build_study_next(raw_study_next, rubric_result, evaluation_status):
    """
    Validates AI-supplied `study_next` recommendations or falls back strictly
    to canonical weak-dimension mapping when reliable ratings exist.
    Never fabricates study gaps for strong answers or non-evaluable responses.
    """
    if isinstance(raw_study_next, list) and evaluation_status in ("valid", "partial"):
        validated_topics = []
        seen_topics = set()
        for item in raw_study_next[:3]:
            if not isinstance(item, dict):
                continue
            raw_topic = item.get("topic")
            raw_reason = item.get("reason")
            raw_kind = item.get("kind")
            if not isinstance(raw_topic, str) or not isinstance(raw_reason, str):
                continue
            if _CONTROL_CHAR_RE.search(raw_topic) or _CONTROL_CHAR_RE.search(raw_reason):
                continue
            topic_clean, _ = redact_contact_pii(raw_topic.strip())
            reason_clean, _ = redact_contact_pii(raw_reason.strip())
            if not topic_clean or not reason_clean:
                continue
            kind = raw_kind.strip() if isinstance(raw_kind, str) and raw_kind.strip() in _VALID_STUDY_KINDS else "additional_practice"
            key = topic_clean.lower()
            if key in seen_topics:
                continue
            seen_topics.add(key)
            validated_topics.append(InterviewStudyTopic(
                topic=topic_clean[:120],
                reason=reason_clean[:240],
                kind=kind,
                # Always assign provenance server-side; never trust model-emitted source.
                source="ai_evaluation",
            ))
        if validated_topics:
            return validated_topics, "available"
        # Explicit empty list on a valid strong answer with no weak dimensions -> not_needed.
        dims = rubric_result.get("dimensions") or []
        has_weak = any(
            d.get("applicable") is True
            and isinstance(d.get("rating"), int)
            and not isinstance(d.get("rating"), bool)
            and d["rating"] <= WEAK_DIMENSION_RATING_THRESHOLD
            for d in dims
        )
        if not raw_study_next and not has_weak:
            return [], "not_needed"

    if not rubric_result.get("ok") or evaluation_status not in ("valid", "partial"):
        return [], "unavailable"

    weak_dims = [
        d for d in (rubric_result.get("dimensions") or [])
        if isinstance(d, dict)
        and d.get("applicable") is True
        and isinstance(d.get("rating"), int)
        and not isinstance(d.get("rating"), bool)
        and d["rating"] <= WEAK_DIMENSION_RATING_THRESHOLD
    ]
    weak_dims.sort(key=lambda d: (d["rating"], -int(d.get("weight") or 0)))
    if not weak_dims:
        return [], "not_needed"

    mapped = []
    for d in weak_dims[:3]:
        spec = _DETERMINISTIC_STUDY_MAP.get(d.get("key"))
        if not spec:
            continue
        topic, reason, default_kind = spec
        mapped.append(InterviewStudyTopic(
            topic=topic,
            reason=reason,
            kind=default_kind,
            source="deterministic_fallback",
        ))
    if mapped:
        return mapped, "deterministic_fallback"
    return [], "unavailable"

# Exact schema keys expected from the LLM (notice: NO overall `score` key).
EXPECTED_KEYS = [
    "rubric_type",
    "dimensions",
    "strengths",
    "weaknesses",
    "improved_answer",
    "interview_tip",
]

_FEEDBACK_LIST_KEYS = ("strengths", "weaknesses")
_FEEDBACK_STR_KEYS = ("improved_answer", "interview_tip")
_MODEL_FORBIDDEN_SCORE_KEYS = ("score", "total_score", "overall_score")

_NEUTRAL_FALLBACK_FIELDS = {
    "strengths": ["Strength feedback was unavailable in this AI response."],
    "weaknesses": ["Improvement feedback was unavailable in this AI response."],
    "improved_answer": "An improved answer suggestion was unavailable in this AI response.",
    "interview_tip": "An interview tip was unavailable in this AI response.",
}

_VALID_EXPERIENCE_LEVELS = frozenset({
    "entry_level", "student", "fresher", "junior", "mid", "mid_level",
    "senior", "lead", "principal", "staff", "unknown",
})
_VALID_SENIORITIES = frozenset({
    "intern", "entry_level", "junior", "mid", "mid_level", "senior", "lead", "unspecified",
})
_VALID_DIFFICULTIES = frozenset({"Easy", "Medium", "Hard"})


def _dedupe_preserve_order(items):
    seen = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def evaluate_answer(
    question: str,
    answer: str,
    *,
    operation: str = "interview_evaluate",
    question_category: Optional[str] = None,
    difficulty: Optional[str] = None,
    interview_type: Optional[str] = None,
    interview_role: Optional[str] = None,
    experience_level: Optional[str] = None,
    target_seniority: Optional[str] = None,
) -> InterviewEvaluationResult:
    """
    Evaluates a single candidate answer using the question's canonical rubric
    (`Technical` or `HR`) and returns validated feedback + Python-computed score.
    """
    rubric_type, _ = get_rubric_for_category(question_category, interview_type)
    safe_difficulty = difficulty.strip() if isinstance(difficulty, str) and difficulty.strip() in _VALID_DIFFICULTIES else "Medium"
    safe_interview_type = interview_type.strip() if isinstance(interview_type, str) and interview_type.strip() in {"HR", "Technical", "Mixed"} else rubric_type
    safe_role = interview_role.strip()[:100] if isinstance(interview_role, str) and interview_role.strip() else "Software Engineer"
    raw_exp = str(experience_level or "unknown").strip().lower()
    safe_exp_level = raw_exp if raw_exp in _VALID_EXPERIENCE_LEVELS else "unknown"
    raw_sen = str(target_seniority or "unspecified").strip().lower()
    safe_seniority = raw_sen if raw_sen in _VALID_SENIORITIES else "unspecified"

    if not isinstance(answer, str) or not answer.strip():
        empty_data = InterviewEvaluationData(
            score=FALLBACK_EVALUATION["score"],
            strengths=list(_NEUTRAL_FALLBACK_FIELDS["strengths"]),
            weaknesses=["Answer was empty or whitespace only."],
            improved_answer=_NEUTRAL_FALLBACK_FIELDS["improved_answer"],
            interview_tip=_NEUTRAL_FALLBACK_FIELDS["interview_tip"],
            is_fallback=False,
            is_partial=False,
            score_is_fallback=True,
            quality="fallback",
            missing_fields=["answer"],
            rubric_type=rubric_type,
            rubric_version=INTERVIEW_RUBRIC_VERSION,
            dimensions=[],
            total_weight=100,
            applicable_weight_total=0,
            evaluation_status="not_evaluable",
            not_evaluable_reason="empty_answer",
        )
        return {
            "status": "success",
            "data": empty_data.model_dump(),
            "is_fallback": False,
            "is_partial": False,
            "score_is_fallback": True,
            "quality": "fallback",
            "missing_fields": ["answer"],
            "evaluation_status": "not_evaluable",
            "not_evaluable_reason": "empty_answer",
        }

    # Redact contact PII strictly on the copy transmitted to the AI provider;
    # callers keep the original unredacted answer in the session transcript.
    redacted_answer, _ = redact_contact_pii(answer)
    redacted_role, _ = redact_contact_pii(safe_role)

    from prompts.interview_prompt import (
        ANSWER_EVALUATION_SYSTEM_PROMPT,
        ANSWER_EVALUATION_USER_PROMPT,
    )

    system_prompt = ANSWER_EVALUATION_SYSTEM_PROMPT.safe_substitute()
    payload = {
        "question": question if isinstance(question, str) else str(question or ""),
        "candidate_answer": redacted_answer,
        "question_category": rubric_type,
        "rubric_type": rubric_type,
        "rubric_version": INTERVIEW_RUBRIC_VERSION,
        "rubric_dimensions": serialize_rubric_for_prompt(rubric_type),
        "difficulty": safe_difficulty,
        "interview_type": safe_interview_type,
        "interview_role": redacted_role,
        "experience_level": safe_exp_level,
        "target_seniority": safe_seniority,
    }
    user_prompt = ANSWER_EVALUATION_USER_PROMPT.safe_substitute(
        payload_json=json.dumps(payload, ensure_ascii=False),
    )

    fallback_template = {
        "rubric_type": rubric_type,
        "dimensions": [],
        "strengths": list(_NEUTRAL_FALLBACK_FIELDS["strengths"]),
        "weaknesses": list(_NEUTRAL_FALLBACK_FIELDS["weaknesses"]),
        "improved_answer": _NEUTRAL_FALLBACK_FIELDS["improved_answer"],
        "interview_tip": _NEUTRAL_FALLBACK_FIELDS["interview_tip"],
    }

    op_label = operation if operation in ("interview_evaluate", "interview_retry", "interview_followup_evaluate") else "interview_evaluate"
    set_ai_log_context(operation=op_label, correlation_id=secrets.token_hex(8))
    try:
        result = call_granite_with_fallback(system_prompt, user_prompt, fallback_template, EXPECTED_KEYS)
    finally:
        clear_ai_log_context()

    if result.get("status") != "success":
        return result

    raw_data = dict(result["data"])
    missing_fields = list(result.get("missing_fields") or [])
    prior_fallback = bool(result.get("is_fallback"))

    # Explicitly ignore any model-emitted overall score field; Python owns scoring.
    model_score_ignored = any(k in raw_data and raw_data[k] is not None for k in _MODEL_FORBIDDEN_SCORE_KEYS)
    for forbidden in _MODEL_FORBIDDEN_SCORE_KEYS:
        raw_data.pop(forbidden, None)

    raw_uncertainty = raw_data.get("uncertainty_note")
    uncertainty_note = raw_uncertainty.strip()[:300] if isinstance(raw_uncertainty, str) and raw_uncertainty.strip() else None
    explicit_not_evaluable = raw_data.get("not_evaluable") is True

    # Validate rubric dimensions and compute score deterministically in Python.
    reported_rubric_type = None if "rubric_type" in missing_fields else raw_data.get("rubric_type")
    raw_dimensions = None if "dimensions" in missing_fields else raw_data.get("dimensions")
    if prior_fallback:
        rubric_result = {
            "ok": False,
            "evaluation_status": "fallback",
            "not_evaluable_reason": "unparseable_ai_output",
            "rubric_type": rubric_type,
            "rubric_version": INTERVIEW_RUBRIC_VERSION,
            "dimensions": [],
            "total_weight": 100,
            "applicable_weight_total": 0,
            "applicable_coverage_pct": 0,
            "computed_score": None,
            "exact_score_decimal": None,
            "issues": ["unparseable_output"],
            "rejected_excerpts_count": 0,
        }
    elif explicit_not_evaluable:
        rubric_result = {
            "ok": False,
            "evaluation_status": "not_evaluable",
            "not_evaluable_reason": uncertainty_note or "model_reported_not_evaluable",
            "rubric_type": rubric_type,
            "rubric_version": INTERVIEW_RUBRIC_VERSION,
            "dimensions": [],
            "total_weight": 100,
            "applicable_weight_total": 0,
            "applicable_coverage_pct": 0,
            "computed_score": None,
            "exact_score_decimal": None,
            "issues": ["model_reported_not_evaluable"],
            "rejected_excerpts_count": 0,
        }
    else:
        rubric_result = score_interview_dimensions(
            expected_rubric_type=rubric_type,
            reported_rubric_type=reported_rubric_type,
            raw_dimensions=raw_dimensions,
            original_answer=answer,
            redacted_answer=redacted_answer,
        )

    if not rubric_result["ok"]:
        missing_fields.append("dimensions")
        missing_fields.extend(rubric_result["issues"])

    if rubric_result["rejected_excerpts_count"] > 0:
        missing_fields.append("supporting_excerpt")

    # Validate feedback lists & strings strictly (INT-07).
    cleaned_lists = {}
    for list_key in _FEEDBACK_LIST_KEYS:
        if list_key in missing_fields and prior_fallback:
            cleaned_lists[list_key] = list(_NEUTRAL_FALLBACK_FIELDS[list_key])
            continue
        val = raw_data.get(list_key)
        if not isinstance(val, list):
            cleaned_lists[list_key] = list(_NEUTRAL_FALLBACK_FIELDS[list_key])
            missing_fields.append(list_key)
        else:
            cleaned = [str(item).strip() for item in val if isinstance(item, str) and item.strip()]
            if not cleaned or list_key in missing_fields:
                cleaned_lists[list_key] = list(_NEUTRAL_FALLBACK_FIELDS[list_key])
                missing_fields.append(list_key)
            else:
                cleaned_lists[list_key] = cleaned

    cleaned_strs = {}
    for str_key in _FEEDBACK_STR_KEYS:
        if str_key in missing_fields:
            cleaned_strs[str_key] = _NEUTRAL_FALLBACK_FIELDS[str_key]
            continue
        val = raw_data.get(str_key)
        if not isinstance(val, str) or not val.strip():
            cleaned_strs[str_key] = _NEUTRAL_FALLBACK_FIELDS[str_key]
            missing_fields.append(str_key)
        else:
            cleaned_strs[str_key] = val.strip()

    missing_fields = _dedupe_preserve_order(missing_fields)
    feedback_missing = any(k in missing_fields for k in (*_FEEDBACK_LIST_KEYS, *_FEEDBACK_STR_KEYS))

    if rubric_result["ok"] and rubric_result["computed_score"] is not None:
        final_score = rubric_result["computed_score"]
        score_is_fallback = False
        is_fallback = False
        if feedback_missing or rubric_result["rejected_excerpts_count"] > 0:
            is_partial = True
            quality = "partial"
            evaluation_status = "partial"
        else:
            is_partial = False
            quality = "valid"
            evaluation_status = "valid"
    else:
        final_score = FALLBACK_EVALUATION["score"]
        score_is_fallback = True
        if prior_fallback or rubric_result["evaluation_status"] == "fallback":
            is_fallback = True
            is_partial = False
            quality = "fallback"
            evaluation_status = "fallback"
        else:
            is_fallback = False
            is_partial = True
            quality = "partial"
            evaluation_status = "not_evaluable"

    study_next_items, study_next_status = _build_study_next(
        raw_data.get("study_next"),
        rubric_result,
        evaluation_status,
    )

    validated = InterviewEvaluationData(
        score=final_score,
        strengths=cleaned_lists["strengths"],
        weaknesses=cleaned_lists["weaknesses"],
        improved_answer=cleaned_strs["improved_answer"],
        interview_tip=cleaned_strs["interview_tip"],
        is_fallback=is_fallback,
        is_partial=is_partial,
        score_is_fallback=score_is_fallback,
        quality=quality,
        missing_fields=missing_fields,
        rubric_type=rubric_result["rubric_type"],
        rubric_version=rubric_result["rubric_version"],
        dimensions=rubric_result["dimensions"],
        total_weight=rubric_result["total_weight"],
        applicable_weight_total=rubric_result["applicable_weight_total"],
        exact_score_decimal=rubric_result["exact_score_decimal"],
        evaluation_status=evaluation_status,
        not_evaluable_reason=rubric_result["not_evaluable_reason"],
        model_score_ignored=model_score_ignored,
        rejected_excerpts_count=rubric_result["rejected_excerpts_count"],
        uncertainty_note=uncertainty_note,
        study_next=study_next_items,
        study_next_status=study_next_status,
    )

    result["data"] = validated.model_dump()
    result["is_fallback"] = is_fallback
    result["is_partial"] = is_partial
    result["score_is_fallback"] = score_is_fallback
    result["quality"] = quality
    result["missing_fields"] = missing_fields
    result["evaluation_status"] = evaluation_status
    result["not_evaluable_reason"] = rubric_result["not_evaluable_reason"]
    return result
