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

import math
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import FALLBACK_REVIEW
from schemas.types import CodeReviewResult

# The exact schema requested in prompts/coding_prompt.py's
# BOB_REVIEW_PROMPT_TEMPLATE. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = [
    "syntax_score", "logic_score", "readability_score",
    "complexity_score", "edge_cases_score",
]

AXIS_LIMITS = {
    "logic_score": 40,
    "syntax_score": 20,
    "readability_score": 15,
    "complexity_score": 15,
    "edge_cases_score": 10,
}


def review_code(
    problem_title: str,
    problem_desc: str,
    code_submission: str,
    language: str = "Python",
) -> CodeReviewResult:
    """Passes code to IBM BOB for advisory static review and enforces axis bounds."""

    from prompts.coding_prompt import BOB_REVIEW_SYSTEM_PROMPT, BOB_REVIEW_USER_PROMPT

    system_prompt = BOB_REVIEW_SYSTEM_PROMPT.safe_substitute()
    user_prompt = BOB_REVIEW_USER_PROMPT.safe_substitute(
        problem_title=problem_title,
        problem_desc=problem_desc,
        language=language,
        code_submission=code_submission,
    )

    # total_score is computed deterministically below rather than requested from the LLM,
    # so exclude it from fallback missing-field detection.
    review_fallback = {k: v for k, v in FALLBACK_REVIEW.items() if k != "total_score"}
    result = call_granite_with_fallback(system_prompt, user_prompt, review_fallback, EXPECTED_KEYS)

    if result["status"] == "success":
        parsed = dict(result["data"])
        missing_fields = set(result.get("missing_fields") or [])
        score_fallback_triggered = bool(result.get("is_fallback", False))

        def _parse_score(key):
            nonlocal score_fallback_triggered
            max_val = AXIS_LIMITS[key]
            raw_val = parsed.get(key)
            if key in missing_fields or raw_val is None or isinstance(raw_val, bool):
                score_fallback_triggered = True
                parsed[key] = FALLBACK_REVIEW[key]
                return FALLBACK_REVIEW[key]
            try:
                num = float(raw_val)
                if not math.isfinite(num) or num < 0:
                    raise ValueError("negative or non-finite score")
                val = min(int(num), max_val)
                parsed[key] = val
                return val
            except (TypeError, ValueError):
                score_fallback_triggered = True
                parsed[key] = FALLBACK_REVIEW[key]
                return FALLBACK_REVIEW[key]

        total_score = sum([
            _parse_score("syntax_score"),
            _parse_score("logic_score"),
            _parse_score("readability_score"),
            _parse_score("complexity_score"),
            _parse_score("edge_cases_score"),
        ])
        parsed["total_score"] = max(0, min(total_score, 100))
        parsed["language"] = language
        parsed["is_fallback"] = bool(result.get("is_fallback", False))
        parsed["is_partial"] = bool(result.get("is_partial", False) or score_fallback_triggered)
        parsed["score_is_fallback"] = score_fallback_triggered
        parsed["missing_fields"] = list(missing_fields)
        parsed["quality"] = result.get("quality", "valid")
        result["score_is_fallback"] = score_fallback_triggered
        result["is_partial"] = parsed["is_partial"]
        result["data"] = parsed

    return result