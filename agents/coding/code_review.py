r"""
agents/code_review.py

Passes a candidate's code submission to IBM BOB for review and returns
structured feedback, guaranteed never to crash the
/api/coding/submit route even if BOB's response is malformed,
truncated, wrapped in an extra key, or contains illegal trailing commas.

KEPT FROM THE PREVIOUS FIX: BOB_REVIEW_PROMPT_TEMPLATE uses
string.Template.safe_substitute(), NOT str.format(), so literal "{" and
"}" characters in the user's submitted Java/C++/JavaScript code are
never mangled before BOB ever sees them.

THE NEW FIX: the JSON-parsing side previously used a bare
`re.search(r'\{.*\}', ...)` with no trailing-comma handling, no
truncation repair, and no wrapper-unwrapping. This now routes through
utils/json_cleaner.py.
"""

from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import FALLBACK_REVIEW
from schemas.types import CodeReviewResult

# The exact schema requested in agents/coding_prompt.py's
# BOB_REVIEW_PROMPT_TEMPLATE. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = [
    "syntax_score", "logic_score", "readability_score",
    "complexity_score", "edge_cases_score",
]


def review_code(problem_title: str, problem_desc: str, code_submission: str) -> CodeReviewResult:
    """Passes code to IBM BOB for review and returns structured feedback safely."""

    from prompts.coding_prompt import BOB_REVIEW_SYSTEM_PROMPT, BOB_REVIEW_USER_PROMPT

    system_prompt = BOB_REVIEW_SYSTEM_PROMPT.safe_substitute()
    user_prompt = BOB_REVIEW_USER_PROMPT.safe_substitute(
        problem_title=problem_title,
        problem_desc=problem_desc,
        code_submission=code_submission
    )

    result = call_granite_with_fallback(system_prompt, user_prompt, dict(FALLBACK_REVIEW), EXPECTED_KEYS)

    if result["status"] == "success":
        parsed = result["data"]

        def _parse_score(key):
            raw_val = parsed.get(key)
            if raw_val is None or isinstance(raw_val, bool):
                fallback_val = FALLBACK_REVIEW[key]
                parsed[key] = fallback_val
                return fallback_val
            try:
                val = int(float(raw_val))
                val = max(0, val)
                parsed[key] = val
                return val
            except (TypeError, ValueError):
                fallback_val = FALLBACK_REVIEW[key]
                parsed[key] = fallback_val
                return fallback_val

        total_score = sum([
            _parse_score("syntax_score"),
            _parse_score("logic_score"),
            _parse_score("readability_score"),
            _parse_score("complexity_score"),
            _parse_score("edge_cases_score"),
        ])
        parsed["total_score"] = max(0, min(total_score, 100))
        parsed["is_fallback"] = bool(result.get("is_fallback", False))
        parsed["is_partial"] = bool(result.get("is_partial", False))
        parsed["quality"] = result.get("quality", "valid")
        result["data"] = parsed

    return result