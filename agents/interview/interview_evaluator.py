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

from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import FALLBACK_EVALUATION
from schemas.types import InterviewEvaluationResult

# The exact schema requested in agents/interview_prompt.py's
# ANSWER_EVALUATION_PROMPT. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = ["score", "strengths", "weaknesses", "improved_answer", "interview_tip"]


def evaluate_answer(question: str, answer: str) -> InterviewEvaluationResult:
    """Evaluates a single answer and returns structured feedback safely."""

    fallback_data = dict(FALLBACK_EVALUATION)

    if not answer or len(answer.strip()) < 5:
        fallback_data["weaknesses"] = ["Answer was too short or empty."]
        fallback_data["score"] = 0
        return {"status": "success", "data": fallback_data}

    # 2. Safely construct prompt using string.Template
    from prompts.interview_prompt import ANSWER_EVALUATION_SYSTEM_PROMPT, ANSWER_EVALUATION_USER_PROMPT
    system_prompt = ANSWER_EVALUATION_SYSTEM_PROMPT.safe_substitute()
    user_prompt = ANSWER_EVALUATION_USER_PROMPT.safe_substitute(question=question, answer=answer)

    result = call_granite_with_fallback(system_prompt, user_prompt, fallback_data, EXPECTED_KEYS)
    
    # If there was a true error (like API failure), it would return status="error", 
    # but the previous behavior for this agent was to catch errors and return success+fallback.
    # We will enforce the original behavior here so we don't break the frontend.
    if result["status"] == "error":
        return {"status": "success", "data": fallback_data}

    return result