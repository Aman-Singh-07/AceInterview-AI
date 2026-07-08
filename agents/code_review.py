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

from agents.bob_client import call_ibm_bob
from agents.coding_prompt import BOB_REVIEW_PROMPT_TEMPLATE
from utils.json_cleaner import clean_and_parse_json, merge_with_fallback

# The exact schema requested in agents/coding_prompt.py's
# BOB_REVIEW_PROMPT_TEMPLATE. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = [
    "syntax_score", "logic_score", "readability_score",
    "complexity_score", "edge_cases_score",
]

FALLBACK_REVIEW = {
    "syntax_score": 10, "logic_score": 20, "readability_score": 10,
    "complexity_score": 10, "edge_cases_score": 5,
    "total_score": 55,
    "syntax_feedback": "Code was submitted successfully.",
    "logic_feedback": "IBM BOB encountered an error parsing the logic.",
    "readability_feedback": "Always use clear variable names.",
    "time_complexity": "Unknown", "space_complexity": "Unknown",
    "bugs": ["Unable to run deep scan."],
    "improvements": ["Try submitting the code again."],
    "explanation": "IBM BOB fallback triggered due to JSON parsing error."
}


def review_code(problem_title, problem_desc, code_submission):
    """Passes code to IBM BOB for review and returns structured feedback safely."""

    from agents.coding_prompt import BOB_REVIEW_SYSTEM_PROMPT, BOB_REVIEW_USER_PROMPT

    system_prompt = BOB_REVIEW_SYSTEM_PROMPT.safe_substitute()
    user_prompt = BOB_REVIEW_USER_PROMPT.safe_substitute(
        problem_title=problem_title,
        problem_desc=problem_desc,
        code_submission=code_submission
    )

    response_text, error = call_ibm_bob(system_prompt, user_prompt)

    if error:
        return {"status": "error", "data": dict(FALLBACK_REVIEW)}

    parsed = clean_and_parse_json(response_text, expected_keys=EXPECTED_KEYS)

    if parsed is None or not isinstance(parsed, dict):
        print("IBM BOB Parsing Error: no recoverable JSON in response.")
        return {"status": "success", "data": dict(FALLBACK_REVIEW)}

    def _parse_score(key):
        try:
            val = int(float(parsed.get(key, 0) or 0))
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
    parsed["total_score"] = min(total_score, 100)

    review_data = merge_with_fallback(parsed, FALLBACK_REVIEW)
    return {"status": "success", "data": review_data}