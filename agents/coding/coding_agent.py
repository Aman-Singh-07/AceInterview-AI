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

from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import get_fallback_problem
from schemas.types import CodingProblemResult

# The exact schema requested in agents/coding_prompt.py's
# CODING_QUESTION_PROMPT. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = [
    "title", "difficulty", "problem", "examples",
    "constraints", "topics", "expected_time", "hints",
]





def generate_coding_problem(role: str, skills: str, missing_skills: str, difficulty: str) -> CodingProblemResult:
    """
    Generates a tailored coding problem and parses the JSON safely.
    Always returns {"status": "success"|"error", "data": {...}} so
    routes/coding_routes.py can safely read `result['status']`.
    """
    from prompts.coding_prompt import CODING_SYSTEM_PROMPT, CODING_USER_PROMPT

    system_prompt = CODING_SYSTEM_PROMPT.safe_substitute(difficulty=difficulty)
    user_prompt = CODING_USER_PROMPT.safe_substitute(
        role=role,
        skills=skills,
        missing_skills=missing_skills,
        difficulty=difficulty
    )

    fallback = get_fallback_problem(role, difficulty)

    result = call_granite_with_fallback(system_prompt, user_prompt, fallback, EXPECTED_KEYS)

    if result["status"] == "success":
        merged = result["data"]
        # Defensive normalization: coding.js calls .join() / .map() on
        # examples/constraints/topics/hints, so these MUST be lists even if
        # Granite returned a bare string for one of them.
        for list_key in ("examples", "constraints", "topics", "hints"):
            value = merged.get(list_key)
            if not isinstance(value, list):
                merged[list_key] = [str(value)] if value else fallback[list_key]
        result["data"] = merged

    return result