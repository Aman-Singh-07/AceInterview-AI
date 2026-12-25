
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import FALLBACK_ROADMAP
from schemas.types import RoadmapResult

def generate_personalized_roadmap(role: str, ats, interview, coding, missing: str, strengths: str) -> RoadmapResult:
    """Generates the 90-day roadmap and safely parses the JSON."""

    from prompts.roadmap_prompt import ROADMAP_GENERATION_SYSTEM_PROMPT, ROADMAP_GENERATION_USER_PROMPT

    ats_label = f"{ats}%" if ats is not None else "Not assessed yet"
    interview_label = f"{interview}%" if interview is not None else "Not assessed yet"
    coding_label = f"{coding}%" if coding is not None else "Not assessed yet"

    system_prompt = ROADMAP_GENERATION_SYSTEM_PROMPT.safe_substitute()
    user_prompt = ROADMAP_GENERATION_USER_PROMPT.safe_substitute(
        role=role,
        ats_score=ats_label,
        interview_score=interview_label,
        coding_score=coding_label,
        missing_skills=missing,
        strengths=strengths,
    )

    # Adjust fallback overall_readiness dynamically over assessed numeric scores only
    numeric_scores = [
        s for s in (ats, interview, coding)
        if isinstance(s, (int, float)) and not isinstance(s, bool)
    ]
    fallback_data = dict(FALLBACK_ROADMAP)
    if numeric_scores:
        fallback_data["overall_readiness"] = int(sum(numeric_scores) / len(numeric_scores))
    else:
        fallback_data["overall_readiness"] = 0

    result = call_granite_with_fallback(system_prompt, user_prompt, fallback_data, list(fallback_data.keys()))
    if result.get("status") == "success":
        import math
        data = dict(result["data"])
        missing_fields = set(result.get("missing_fields") or [])
        raw_r = data.get("overall_readiness")
        readiness_invalid = "overall_readiness" in missing_fields or isinstance(raw_r, bool) or raw_r is None
        if not readiness_invalid:
            try:
                num_r = float(raw_r)
                if not math.isfinite(num_r) or num_r < 0 or num_r > 100:
                    readiness_invalid = True
                else:
                    data["overall_readiness"] = int(num_r)
            except (TypeError, ValueError):
                readiness_invalid = True

        score_is_fallback = bool(result.get("is_fallback") or readiness_invalid)
        if readiness_invalid:
            data["overall_readiness"] = fallback_data["overall_readiness"]
            if not result.get("is_fallback"):
                result["is_partial"] = True
                result["quality"] = "partial"
        result["score_is_fallback"] = score_is_fallback
        result["data"] = data
    return result

def chat_with_coach_result(role: str, readiness, user_message: str):
    """Handles conversational Q&A with the Career Coach, returning (reply, error)."""
    from agents.clients.granite_client import generate_ai_response
    from prompts.roadmap_prompt import CAREER_COACH_CHAT_SYSTEM_PROMPT, CAREER_COACH_CHAT_USER_PROMPT

    readiness_label = readiness if readiness is not None else "Not yet assessed"
    system_prompt = CAREER_COACH_CHAT_SYSTEM_PROMPT.safe_substitute()
    user_prompt = CAREER_COACH_CHAT_USER_PROMPT.safe_substitute(
        role=role, readiness=readiness_label, user_message=user_message
    )
    response_text, error = generate_ai_response(system_prompt, user_prompt)

    if error:
        return None, error
    if not response_text:
        return None, "The AI service returned an empty response. Please try again."
    return response_text.replace("```", "").strip(), None


def chat_with_coach(role: str, readiness, user_message: str) -> str:
    """Backward-compatible helper returning a string reply."""
    reply, error = chat_with_coach_result(role, readiness, user_message)
    if error or not reply:
        return "I'm having trouble connecting right now, but keep focusing on your 30-day plan!"
    return reply