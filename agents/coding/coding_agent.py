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

import logging
import re
import time
from agents.clients.granite_client import TOTAL_AI_BUDGET_SECONDS
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import get_fallback_problem
from schemas.types import CodingProblemResult

# The exact schema requested in prompts/coding_prompt.py's
# CODING_SYSTEM_PROMPT. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = [
    "title", "difficulty", "problem", "examples",
    "constraints", "topics", "expected_time", "hints",
]

_DIFFICULTY_TIME_BOUNDS = {
    "Easy": (15, 30, "20 mins"),
    "Medium": (20, 45, "30 mins"),
    "Hard": (35, 60, "45 mins"),
}

_NON_ALGORITHMIC_PATTERN = re.compile(
    r"\b("
    r"rest(?:ful)?\s+api|http\s+(?:endpoint|server|route)|web\s+(?:app|server|api)|"
    r"crud\s+(?:app|api|service)|flask|django|fastapi|express\.js|spring\s+boot|"
    r"sqlite|postgresql|postgres|mysql|mongodb|dockerfile|kubernetes|k8s|"
    r"terraform|ci/cd\s+pipeline|oauth\s+server|graphql\s+api"
    r")\b|\b(?:GET|POST|PUT|DELETE|PATCH)\s+/[a-zA-Z0-9_\-/]*",
    re.IGNORECASE,
)


def _normalize_string_list(val, fallback_list):
    if isinstance(val, list):
        cleaned = [str(item).strip() for item in val if str(item).strip()]
        if cleaned:
            return cleaned, False
    elif isinstance(val, str) and val.strip():
        return [val.strip()], True
    return list(fallback_list), True


def _normalize_expected_time(raw_value, difficulty):
    low, high, default_label = _DIFFICULTY_TIME_BOUNDS.get(difficulty, (20, 45, "30 mins"))
    exp_time = str(raw_value or "").strip()
    m_time = re.search(r"\d+", exp_time)
    if not exp_time or not m_time:
        return default_label, True
    mins = int(m_time.group(0))
    if mins <= 0:
        return default_label, True
    clamped = max(low, min(high, mins))
    return f"{clamped} mins", clamped != mins


def _is_non_algorithmic_problem(problem_dict):
    combined = " ".join([
        str(problem_dict.get("title", "")),
        str(problem_dict.get("problem", "")),
        " ".join(str(x) for x in problem_dict.get("examples", []) if isinstance(problem_dict.get("examples"), list)),
        " ".join(str(x) for x in problem_dict.get("constraints", []) if isinstance(problem_dict.get("constraints"), list)),
    ])
    return bool(_NON_ALGORITHMIC_PATTERN.search(combined))


def _validate_and_normalize_problem(result, fallback, difficulty):
    merged = dict(result["data"])
    partial = bool(result.get("is_partial", False))

    if not isinstance(merged.get("title"), str) or not merged["title"].strip():
        merged["title"] = fallback["title"]
        partial = True
    if not isinstance(merged.get("problem"), str) or not merged["problem"].strip():
        merged["problem"] = fallback["problem"]
        partial = True

    canonical_diff = difficulty if difficulty in _DIFFICULTY_TIME_BOUNDS else fallback["difficulty"]
    if merged.get("difficulty") not in _DIFFICULTY_TIME_BOUNDS:
        merged["difficulty"] = canonical_diff

    merged["expected_time"], time_adjusted = _normalize_expected_time(merged.get("expected_time"), canonical_diff)
    if time_adjusted:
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


def generate_coding_problem(role: str, skills: str, missing_skills: str, difficulty: str) -> CodingProblemResult:
    """
    Generates a tailored, self-contained algorithmic coding problem, validates its
    scope/structure/difficulty/time limit, and stays inside a shared AI time budget.
    """
    from prompts.coding_prompt import CODING_SYSTEM_PROMPT, CODING_USER_PROMPT

    canonical_diff = difficulty if difficulty in _DIFFICULTY_TIME_BOUNDS else "Medium"
    system_prompt = CODING_SYSTEM_PROMPT.safe_substitute(difficulty=canonical_diff)
    user_prompt = CODING_USER_PROMPT.safe_substitute(
        role=role,
        skills=skills,
        missing_skills=missing_skills,
        difficulty=canonical_diff,
    )

    fallback = get_fallback_problem(role, canonical_diff)
    deadline = time.monotonic() + TOTAL_AI_BUDGET_SECONDS
    result = call_granite_with_fallback(
        system_prompt,
        user_prompt,
        fallback,
        EXPECTED_KEYS,
        deadline=deadline,
    )

    if result["status"] != "success":
        return result

    # Reject web-app/infra/DB prompts and retry once with explicit algorithmic constraint if budget remains
    if not result.get("is_fallback") and _is_non_algorithmic_problem(result["data"]):
        logging.warning("Generated non-algorithmic coding prompt (%r); retrying once within budget.", result["data"].get("title"))
        if deadline - time.monotonic() >= 8.0:
            strict_user = (
                user_prompt
                + "\nIMPORTANT: Your previous draft required a web framework, database, HTTP route, or infrastructure. "
                + "Generate a PURE in-memory algorithmic or data-structure function/class using standard library types only."
            )
            retry_res = call_granite_with_fallback(
                system_prompt,
                strict_user,
                fallback,
                EXPECTED_KEYS,
                deadline=deadline,
            )
            if retry_res["status"] == "success":
                result = retry_res

        if result["status"] == "success" and _is_non_algorithmic_problem(result["data"]):
            logging.warning("Retry still produced non-algorithmic coding prompt; using algorithmic fallback.")
            return {
                "status": "success",
                "data": dict(fallback),
                "message": "AI returned a non-algorithmic prompt; fallback algorithmic challenge applied.",
                "is_fallback": True,
                "is_partial": False,
                "quality": "fallback",
                "missing_fields": list(fallback.keys()),
            }

    return _validate_and_normalize_problem(result, fallback, canonical_diff)