import json
from agents.granite_client import generate_ai_response
from agents.interview_prompt import QUESTION_GENERATION_PROMPT
from utils.json_cleaner import clean_and_parse_json

def generate_interview_questions(job_role, interview_type, difficulty, num_questions, skills="None", missing_skills="None"):
    """Generates a tailored list of interview questions using IBM Granite."""
    from agents.interview_prompt import QUESTION_GENERATION_SYSTEM_PROMPT, QUESTION_GENERATION_USER_PROMPT
    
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
    
    response_text, error = generate_ai_response(system_prompt, user_prompt)
    
    if error:
        return {"status": "error", "message": error}
        
    parsed = clean_and_parse_json(response_text, expected_keys=["questions"])
    if parsed and isinstance(parsed, dict):
        data = parsed.get("questions", [])
        if data:
            return {"status": "success", "data": data}
            
    print("Error parsing questions: clean_and_parse_json failed or returned empty.")
    return {"status": "success", "data": [{"id": 1, "category": interview_type, "difficulty": difficulty, "question": f"Tell me about your experience as a {job_role}."}]}