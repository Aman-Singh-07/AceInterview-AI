import json
import re
from agents.granite_client import generate_ai_response
from agents.roadmap_prompt import ROADMAP_GENERATION_PROMPT, CAREER_COACH_CHAT_PROMPT

def generate_personalized_roadmap(role, ats, interview, coding, missing, strengths):
    """Generates the 90-day roadmap and safely parses the JSON."""
    
    prompt = ROADMAP_GENERATION_PROMPT.format(
        role=role, ats_score=ats, interview_score=interview, 
        coding_score=coding, missing_skills=missing, strengths=strengths
    )
    
    response_text, error = generate_ai_response(prompt)
    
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
        
    try:
        clean_text = response_text.replace("```json", "").replace("```", "").strip()
        json_match = re.search(r'\{.*\}', clean_text, re.DOTALL)
        
        if json_match:
            parsed_data = json.loads(json_match.group(0))
            for key in fallback_data.keys():
                if key not in parsed_data:
                    parsed_data[key] = fallback_data[key]
            return parsed_data
        else:
            return fallback_data
    except Exception as e:
        print(f"Roadmap JSON Error: {e}")
        return fallback_data

def chat_with_coach(role, readiness, user_message):
    """Handles conversational Q&A with the Career Coach."""
    prompt = CAREER_COACH_CHAT_PROMPT.format(
        role=role, readiness=readiness, user_message=user_message
    )
    response_text, error = generate_ai_response(prompt)
    
    if error or not response_text:
        return "I'm having trouble connecting right now, but keep focusing on your 30-day plan!"
    return response_text.replace("```", "").strip()