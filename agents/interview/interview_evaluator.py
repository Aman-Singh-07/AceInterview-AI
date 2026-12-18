r"""
agents/interview_evaluator.py

Evaluates a single interview answer using IBM Granite and returns
structured feedback, guaranteed never to crash the
/api/interview/answer route even if Granite's response is malformed,
truncated, wrapped in an extra key, or missing entirely.

THE FIX: previously this used a bare `re.search(r'\{.*\}', ...)` scan
with no trailing-comma handling and no wrapper-unwrapping. Your own
terminal logs showed Granite wrapping the whole schema in an extra
{"response": {...}} layer -- the old regex grabbed *a* dict, but every
field then silently fell back to the fallback defaults afterward,
because "score", "strengths", etc. weren't sitting at the top level of
that dict. This now routes through utils/json_cleaner.py, which detects
and unwraps that kind of single-key wrapper automatically, and also
repairs trailing commas / truncated objects before parsing.
"""

import math
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import FALLBACK_EVALUATION
from schemas.types import InterviewEvaluationResult

# The exact schema requested in prompts/interview_prompt.py's
# ANSWER_EVALUATION_PROMPT. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = ["score", "strengths", "weaknesses", "improved_answer", "interview_tip"]


def evaluate_answer(question: str, answer: str) -> InterviewEvaluationResult:
    """Evaluates a single answer and returns validated structured feedback + quality metadata."""

    fallback_data = dict(FALLBACK_EVALUATION)

    if not answer or len(answer.strip()) < 5:
        fallback_data["weaknesses"] = ["Answer was too short or empty."]
        fallback_data["score"] = 0
        return {
            "status": "success",
            "data": fallback_data,
            "is_fallback": False,
            "is_partial": False,
            "quality": "valid",
        }

    # Safely construct prompt using string.Template
    from prompts.interview_prompt import ANSWER_EVALUATION_SYSTEM_PROMPT, ANSWER_EVALUATION_USER_PROMPT
    system_prompt = ANSWER_EVALUATION_SYSTEM_PROMPT.safe_substitute()
    user_prompt = ANSWER_EVALUATION_USER_PROMPT.safe_substitute(question=question, answer=answer)

    result = call_granite_with_fallback(system_prompt, user_prompt, fallback_data, EXPECTED_KEYS)
    if result.get("status") != "success":
        return result

    data = dict(result["data"])
    missing_fields = set(result.get("missing_fields") or [])
    raw_score = data.get("score")
    score_invalid = "score" in missing_fields
    if not score_invalid:
        if isinstance(raw_score, bool) or raw_score is None:
            score_invalid = True
        else:
            try:
                num_score = float(raw_score)
                if not math.isfinite(num_score) or num_score < 0.0 or num_score > 10.0:
                    score_invalid = True
                else:
                    data["score"] = round(num_score, 1)
            except (TypeError, ValueError):
                score_invalid = True

    score_is_fallback = bool(result.get("is_fallback") or score_invalid)
    if score_invalid:
        data["score"] = FALLBACK_EVALUATION["score"]
        if not result.get("is_fallback"):
            result["is_partial"] = True
            result["quality"] = "partial"
            missing = list(result.get("missing_fields") or [])
            if "score" not in missing:
                missing.append("score")
            result["missing_fields"] = missing
    result["score_is_fallback"] = score_is_fallback

    for list_key in ("strengths", "weaknesses"):
        val = data.get(list_key)
        if not isinstance(val, list) or not val:
            data[list_key] = list(FALLBACK_EVALUATION[list_key])
        else:
            data[list_key] = [str(item) for item in val if str(item).strip()] or list(FALLBACK_EVALUATION[list_key])

    for str_key in ("improved_answer", "interview_tip"):
        val = data.get(str_key)
        if not isinstance(val, str) or not val.strip():
            data[str_key] = FALLBACK_EVALUATION[str_key]

    result["data"] = data
    return result