
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import get_fallback_questions
from schemas.types import InterviewQuestionsResult


def generate_interview_questions(
    job_role: str,
    interview_type: str,
    difficulty: str,
    num_questions: int,
    skills: str = "None",
    missing_skills: str = "None",
) -> InterviewQuestionsResult:
    """Generates and validates a tailored list of interview questions."""
    from prompts.interview_prompt import (
        QUESTION_GENERATION_SYSTEM_PROMPT,
        QUESTION_GENERATION_USER_PROMPT,
    )

    system_prompt = QUESTION_GENERATION_SYSTEM_PROMPT.safe_substitute(
        num_questions=num_questions,
        difficulty=difficulty,
        interview_type=interview_type,
        job_role=job_role,
    )
    user_prompt = QUESTION_GENERATION_USER_PROMPT.safe_substitute(
        skills=skills,
        missing_skills=missing_skills,
    )

    fallback = get_fallback_questions(num_questions, difficulty, interview_type)
    result = call_granite_with_fallback(system_prompt, user_prompt, fallback, ["questions"])

    if result["status"] != "success":
        return result

    raw_questions = result["data"].get("questions") if isinstance(result["data"], dict) else None
    validated = []
    if isinstance(raw_questions, list):
        for idx, item in enumerate(raw_questions):
            if not isinstance(item, dict):
                continue
            q_text = item.get("question")
            if not isinstance(q_text, str) or not q_text.strip():
                continue
            cat = item.get("category")
            if not isinstance(cat, str) or not cat.strip():
                cat = interview_type
            diff = item.get("difficulty")
            if not isinstance(diff, str) or diff not in {"Easy", "Medium", "Hard"}:
                diff = difficulty
            validated.append({
                "id": len(validated) + 1,
                "category": cat.strip(),
                "difficulty": diff,
                "question": q_text.strip(),
            })
            if len(validated) >= num_questions:
                break

    if not validated:
        result["data"] = fallback["questions"]
        result["is_fallback"] = True
        result["is_partial"] = False
        result["quality"] = "fallback"
        return result

    if len(validated) < num_questions:
        for pad_item in fallback["questions"][len(validated):num_questions]:
            validated.append({
                "id": len(validated) + 1,
                "category": pad_item["category"],
                "difficulty": pad_item["difficulty"],
                "question": pad_item["question"],
            })
        result["is_partial"] = True
        if result.get("quality") == "valid":
            result["quality"] = "partial"

    result["data"] = validated
    return result