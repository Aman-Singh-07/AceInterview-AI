import json
from agents.granite_client import generate_ai_response
from agents.roadmap_prompt import ROADMAP_GENERATION_PROMPT, CAREER_COACH_CHAT_PROMPT
from utils.json_cleaner import clean_and_parse_json, merge_with_fallback

def generate_personalized_roadmap(role, ats, interview, coding, missing, strengths):
    """Generates the 90-day roadmap and safely parses the JSON."""
    
    from agents.roadmap_prompt import ROADMAP_GENERATION_SYSTEM_PROMPT, ROADMAP_GENERATION_USER_PROMPT
    
    system_prompt = ROADMAP_GENERATION_SYSTEM_PROMPT.safe_substitute()
    user_prompt = ROADMAP_GENERATION_USER_PROMPT.safe_substitute(
        role=role, ats_score=ats, interview_score=interview, 
        coding_score=coding, missing_skills=missing, strengths=strengths
    )
    
    response_text, error = generate_ai_response(system_prompt, user_prompt)
    
    # Bulletproof fallback tailored to an AI/ML context
    fallback_data = {
        "overall_readiness": int((ats + interview + coding) / 3),
        "summary": "You have a solid foundation in core programming, but need to bridge the gap in specialized frameworks to become interview-ready.",
        "priority_skills": ["Docker", "AWS/Cloud", "System Design"],
        "day_30_plan": ["Master core Data Structures & Algorithms.", "Build a basic API using Flask or FastAPI.", "Optimize your resume for ATS tracking."],
        "day_60_plan": ["Containerize your applications using Docker.", "Learn basics of Cloud Deployment (AWS/IBM Cloud).", "Start participating in weekly coding contests."],
        "day_90_plan": ["Build a full-stack RAG or ML project.", "Conduct weekly mock interviews.", "Start applying for internships/roles."],
        "projects": ["AI Resume Screener", "Multi-Agent Research Assistant"],
        "certifications": ["IBM SkillsBuild AI", "AWS Cloud Practitioner"],
        "resources": ["Official Documentation", "LeetCode / Codeforces", "System Design Primer (GitHub)"],
        "motivation": "Consistency is your superpower. Stick to the plan and you will reach your goal!"
    }

    if error:
        print(f"Roadmap API Error: {error}")
        return fallback_data
        
    parsed = clean_and_parse_json(response_text, expected_keys=list(fallback_data.keys()))
    
    if parsed is None:
        print("Roadmap JSON Error: clean_and_parse_json returned None")
        return fallback_data
        
    return merge_with_fallback(parsed, fallback_data)

def chat_with_coach(role, readiness, user_message):
    """Handles conversational Q&A with the Career Coach."""
    from agents.roadmap_prompt import CAREER_COACH_CHAT_SYSTEM_PROMPT, CAREER_COACH_CHAT_USER_PROMPT
    
    system_prompt = CAREER_COACH_CHAT_SYSTEM_PROMPT.safe_substitute()
    user_prompt = CAREER_COACH_CHAT_USER_PROMPT.safe_substitute(
        role=role, readiness=readiness, user_message=user_message
    )
    response_text, error = generate_ai_response(system_prompt, user_prompt)
    
    if error or not response_text:
        return "I'm having trouble connecting right now, but keep focusing on your 30-day plan!"
    return response_text.replace("```", "").strip()