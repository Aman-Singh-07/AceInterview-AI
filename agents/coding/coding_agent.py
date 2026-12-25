"""
agents/coding_agent.py

Generates a tailored coding interview problem using IBM Granite and
returns it as a structured dict, guaranteed never to crash the
/api/coding/generate route even if Granite's response is malformed,
truncated, or missing entirely.

THE CRITICAL FIX: this function previously called generate_ai_response()
and then simply ended -- there was no parsing step and no return
statement at all, so it implicitly returned None on every single call.
routes/coding_routes.py then crashed with
`TypeError: 'NoneType' object is not subscriptable` on
`result['status']`. This was NOT a JSON-formatting problem; the
function body was incomplete. It now parses the response through
utils/json_cleaner.py and always returns a well-formed
{"status": ..., "data": ...} dict, matching every other agent in this
codebase (resume_agent, interview_agent, code_review).
"""

import re
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import get_fallback_problem
from schemas.types import CodingProblemResult

# The exact schema requested in prompts/coding_prompt.py's
# CODING_QUESTION_PROMPT. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = [
    "title", "difficulty", "problem", "examples",
    "constraints", "topics", "expected_time", "hints",
]


def _normalize_string_list(val, fallback_list):
    if isinstance(val, list):
        cleaned = [str(item).strip() for item in val if str(item).strip()]
        if cleaned:
            return cleaned, False
    elif isinstance(val, str) and val.strip():
        return [val.strip()], True
    return list(fallback_list), True


def generate_coding_problem(role: str, skills: str, missing_skills: str, difficulty: str) -> CodingProblemResult:
    """
    Generates a tailored coding problem, validates its structure, and parses JSON safely.
    """
    from prompts.coding_prompt import CODING_SYSTEM_PROMPT, CODING_USER_PROMPT

    system_prompt = CODING_SYSTEM_PROMPT.safe_substitute(difficulty=difficulty)
    user_prompt = CODING_USER_PROMPT.safe_substitute(
        role=role,
        skills=skills,
        missing_skills=missing_skills,
        difficulty=difficulty,
    )

    fallback = get_fallback_problem(role, difficulty)
    result = call_granite_with_fallback(system_prompt, user_prompt, fallback, EXPECTED_KEYS)

    if result["status"] == "success":
        merged = dict(result["data"])
        partial = bool(result.get("is_partial", False))

        if not isinstance(merged.get("title"), str) or not merged["title"].strip():
            merged["title"] = fallback["title"]
            partial = True
        if not isinstance(merged.get("problem"), str) or not merged["problem"].strip():
            merged["problem"] = fallback["problem"]
            partial = True

        if merged.get("difficulty") not in {"Easy", "Medium", "Hard"}:
            merged["difficulty"] = difficulty if difficulty in {"Easy", "Medium", "Hard"} else fallback["difficulty"]

        exp_time = str(merged.get("expected_time", "")).strip()
        m_time = re.search(r'\d+', exp_time)
        if not exp_time or not m_time or int(m_time.group(0)) <= 0:
            merged["expected_time"] = fallback["expected_time"]
            partial = True

        for list_key in ("examples", "constraints", "topics", "hints"):
            normalized, used_fb = _normalize_string_list(merged.get(list_key), fallback[list_key])
            merged[list_key] = normalized
            if used_fb and list_key in ("examples", "constraints"):
                partial = True

        if not result.get("is_fallback"):
            result["is_partial"] = partial
            if partial and result.get("quality") == "valid":
                result["quality"] = "partial"

        result["data"] = merged

    return result