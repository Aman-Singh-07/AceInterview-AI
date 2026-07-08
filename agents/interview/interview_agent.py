
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import get_fallback_questions
from schemas.types import InterviewQuestionsResult

def generate_interview_questions(job_role: str, interview_type: str, difficulty: str, num_questions: int, skills: str = "None", missing_skills: str = "None") -> InterviewQuestionsResult:
    """Generates a tailored list of interview questions using IBM Granite."""
    from prompts.interview_prompt import QUESTION_GENERATION_SYSTEM_PROMPT, QUESTION_GENERATION_USER_PROMPT
    
    system_prompt = QUESTION_GENERATION_SYSTEM_PROMPT.safe_substitute(
        num_questions=num_questions,
        difficulty=difficulty,
        interview_type=interview_type,
        job_role=job_role
    )
    user_prompt = QUESTION_GENERATION_USER_PROMPT.safe_substitute(
        skills=skills,
        missing_skills=missing_skills
    )
    
    fallback = get_fallback_questions(num_questions, difficulty, interview_type)

    result = call_granite_with_fallback(system_prompt, user_prompt, fallback, ["questions"])

    if result["status"] == "success":
        # The result from the helper returns the entire merged dict {"questions": [...]}, 
        # but the route currently expects `result["data"]` to be the LIST of questions.
        result["data"] = result["data"].get("questions", fallback["questions"])

    return result