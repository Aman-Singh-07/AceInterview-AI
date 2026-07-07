import json
import re
from agents.granite_client import generate_ai_response
from agents.interview_prompt import QUESTION_GENERATION_PROMPT

def generate_interview_questions(job_role, interview_type, difficulty, num_questions, skills="None", missing_skills="None"):
    """Generates a tailored list of interview questions using IBM Granite."""
    
    prompt = QUESTION_GENERATION_PROMPT.format(
        num_questions=num_questions,
        difficulty=difficulty,
        interview_type=interview_type,
        job_role=job_role,
        skills=skills,
        missing_skills=missing_skills
    )
    
    response_text, error = generate_ai_response(prompt)
    
    if error:
        return {"status": "error", "message": error}
        
    try:
        # Extract JSON block to prevent parsing errors
        json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
        if json_match:
            questions_data = json.loads(json_match.group(0))
            return {"status": "success", "data": questions_data.get("questions", [])}
        else:
            raise ValueError("No JSON found in AI response.")
    except Exception as e:
        print(f"Error parsing questions: {e}")
        # Fallback question if AI fails
        return {"status": "success", "data": [{"id": 1, "category": interview_type, "difficulty": difficulty, "question": f"Tell me about your experience as a {job_role}."}]}