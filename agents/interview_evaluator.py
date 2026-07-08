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

from agents.granite_client import generate_ai_response
from agents.interview_prompt import ANSWER_EVALUATION_PROMPT
from utils.json_cleaner import clean_and_parse_json, merge_with_fallback

# The exact schema requested in agents/interview_prompt.py's
# ANSWER_EVALUATION_PROMPT. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = ["score", "strengths", "weaknesses", "improved_answer", "interview_tip"]


def evaluate_answer(question, answer):
    """Evaluates a single answer and returns structured feedback safely."""

    # 1. The Safety Net: If the AI completely fails, show this instead of crashing (500 error)
    fallback_data = {
        "score": 5,
        "strengths": ["You provided an answer to the question."],
        "weaknesses": ["The AI had trouble formatting this specific evaluation."],
        "improved_answer": "Try formatting your answer more clearly using the STAR method.",
        "interview_tip": "Don't worry, even AI interviewers get confused sometimes!"
    }

    if not answer or len(answer.strip()) < 5:
        fallback_data["weaknesses"] = ["Answer was too short or empty."]
        fallback_data["score"] = 0
        return {"status": "success", "data": fallback_data}

    # 2. Safely construct prompt using string.Template
    from agents.interview_prompt import ANSWER_EVALUATION_SYSTEM_PROMPT, ANSWER_EVALUATION_USER_PROMPT
    system_prompt = ANSWER_EVALUATION_SYSTEM_PROMPT.safe_substitute()
    user_prompt = ANSWER_EVALUATION_USER_PROMPT.safe_substitute(question=question, answer=answer)

    response_text, error = generate_ai_response(system_prompt, user_prompt)

    if error:
        print(f"Granite API Error: {error}")
        return {"status": "success", "data": fallback_data}

    # 3. Print the raw output to your terminal so we can see what Granite is actually doing!
    print("\n--- RAW AI RESPONSE ---")
    print(response_text)
    print("-----------------------\n")

    # 4. Clean and parse -- handles markdown fences, trailing commas,
    # truncated objects, and wrapper keys like {"response": {...}} in
    # one pass.
    parsed = clean_and_parse_json(response_text, expected_keys=EXPECTED_KEYS)

    if parsed is None or not isinstance(parsed, dict):
        print("Error: No recoverable JSON found in answer evaluation.")
        return {"status": "success", "data": fallback_data}

    # 5. Ensure no missing keys break the frontend UI.
    merged = merge_with_fallback(parsed, fallback_data)
    return {"status": "success", "data": merged}