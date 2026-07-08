
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import FALLBACK_ROADMAP
from schemas.types import RoadmapResult

def generate_personalized_roadmap(role: str, ats: int, interview: int, coding: int, missing: str, strengths: str) -> RoadmapResult:
    """Generates the 90-day roadmap and safely parses the JSON."""
    
    from prompts.roadmap_prompt import ROADMAP_GENERATION_SYSTEM_PROMPT, ROADMAP_GENERATION_USER_PROMPT
    
    system_prompt = ROADMAP_GENERATION_SYSTEM_PROMPT.safe_substitute()
    user_prompt = ROADMAP_GENERATION_USER_PROMPT.safe_substitute(
        role=role, ats_score=ats, interview_score=interview, 
        coding_score=coding, missing_skills=missing, strengths=strengths
    )
    
    # Adjust fallback overall_readiness dynamically
    fallback_data = dict(FALLBACK_ROADMAP)
    fallback_data["overall_readiness"] = int((ats + interview + coding) / 3)

    result = call_granite_with_fallback(system_prompt, user_prompt, fallback_data, list(fallback_data.keys()))
    
    # If the helper returns error (API error), original agent returned bare fallback dict.
    # To conform to standard, we now return {"status": "success"|"error", "data": ...}
    return result

def chat_with_coach(role: str, readiness: int, user_message: str) -> str:
    """Handles conversational Q&A with the Career Coach."""
    from agents.clients.granite_client import generate_ai_response
    from prompts.roadmap_prompt import CAREER_COACH_CHAT_SYSTEM_PROMPT, CAREER_COACH_CHAT_USER_PROMPT
    
    system_prompt = CAREER_COACH_CHAT_SYSTEM_PROMPT.safe_substitute()
    user_prompt = CAREER_COACH_CHAT_USER_PROMPT.safe_substitute(
        role=role, readiness=readiness, user_message=user_message
    )
    response_text, error = generate_ai_response(system_prompt, user_prompt)
    
    if error or not response_text:
        return "I'm having trouble connecting right now, but keep focusing on your 30-day plan!"
    return response_text.replace("```", "").strip()