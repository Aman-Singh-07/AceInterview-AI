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

from agents.granite_client import generate_ai_response
from agents.coding_prompt import CODING_QUESTION_PROMPT
from utils.json_cleaner import clean_and_parse_json, merge_with_fallback

# The exact schema requested in agents/coding_prompt.py's
# CODING_QUESTION_PROMPT. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = [
    "title", "difficulty", "problem", "examples",
    "constraints", "topics", "expected_time", "hints",
]


def _fallback_problem(role, difficulty):
    """
    Bulletproof fallback so the coding workspace UI
    (static/js/coding.js -> populateWorkspace()) never breaks, even if
    Granite is completely unreachable or its response can't be
    salvaged. Every key here matches what populateWorkspace() reads.
    """
    return {
        "title": "Two Sum",
        "difficulty": difficulty or "Medium",
        "problem": (
            f"Given an array of integers, return indices of the two "
            f"numbers such that they add up to a specific target. "
            f"(Fallback problem shown because IBM Granite's response "
            f"couldn't be parsed for this {role} challenge -- try "
            f"generating again.)"
        ),
        "examples": [
            "Input: nums = [2,7,11,15], target = 9, Output: [0,1] - "
            "nums[0] + nums[1] == 9"
        ],
        "constraints": [
            "2 <= nums.length <= 10^4",
            "Only one valid answer exists.",
        ],
        "topics": ["Array", "Hash Table"],
        "expected_time": "20 mins",
        "hints": [
            "Try a brute-force O(n^2) approach first.",
            "Can you use a hash map to do it in one pass?",
        ],
    }


def generate_coding_problem(role, skills, missing_skills, difficulty):
    """
    Generates a tailored coding problem and parses the JSON safely.
    Always returns {"status": "success"|"error", "data": {...}} so
    routes/coding_routes.py can safely read `result['status']`.
    """
    from agents.coding_prompt import CODING_SYSTEM_PROMPT, CODING_USER_PROMPT

    system_prompt = CODING_SYSTEM_PROMPT.safe_substitute(difficulty=difficulty)
    user_prompt = CODING_USER_PROMPT.safe_substitute(
        role=role,
        skills=skills,
        missing_skills=missing_skills,
        difficulty=difficulty
    )

    response_text, error = generate_ai_response(system_prompt, user_prompt)

    fallback = _fallback_problem(role, difficulty)

    # True API-level failure (auth, rate limit, network) -- mirrors the
    # "error" status convention used by resume_agent.py and
    # interview_agent.py for the same class of failure.
    if error:
        print(f"Coding Problem Generation Error: {error}")
        return {"status": "error", "data": fallback, "message": error}

    parsed = clean_and_parse_json(response_text, expected_keys=EXPECTED_KEYS)

    if parsed is None or not isinstance(parsed, dict):
        print("Error: No recoverable JSON found in coding problem generation.")
        return {"status": "success", "data": fallback}

    merged = merge_with_fallback(parsed, fallback)

    # Defensive normalization: coding.js calls .join() / .map() on
    # examples/constraints/topics/hints, so these MUST be lists even if
    # Granite returned a bare string for one of them.
    for list_key in ("examples", "constraints", "topics", "hints"):
        value = merged.get(list_key)
        if not isinstance(value, list):
            merged[list_key] = [str(value)] if value else fallback[list_key]

    return {"status": "success", "data": merged}