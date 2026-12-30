
import math
import secrets
from typing import Optional

from agents.clients.granite_client import clear_ai_log_context, set_ai_log_context
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import FALLBACK_ROADMAP
from schemas.types import RoadmapResult
from utils.pii_redactor import escape_xml_data, redact_coach_pii


def _safe_prompt_field(value: Optional[str], fallback: str = "None provided", max_len: int = 2400) -> str:
    """PII-minimizes and XML-escapes untrusted text before inserting into XML prompt delimiters."""
    raw = value if isinstance(value, str) else ""
    raw = raw.strip()
    if not raw:
        return escape_xml_data(fallback)
    redacted, _ = redact_coach_pii(raw)
    redacted = redacted.strip()
    if len(redacted) > max_len:
        redacted = redacted[: max_len - 3].rstrip() + "..."
    return escape_xml_data(redacted or fallback)


def generate_personalized_roadmap(
    role: str,
    ats,
    interview,
    coding,
    missing: str,
    strengths: str,
    *,
    extracted_facts: Optional[str] = None,
    corrected_facts: Optional[str] = None,
    job_description: Optional[str] = None,
) -> RoadmapResult:
    """Generates the 90-day roadmap safely with provenance separation and PII/XML hardening."""

    from prompts.roadmap_prompt import ROADMAP_GENERATION_SYSTEM_PROMPT, ROADMAP_GENERATION_USER_PROMPT

    ats_label = f"{ats}%" if ats is not None else "Not assessed yet"
    interview_label = f"{interview}%" if interview is not None else "Not assessed yet"
    coding_label = f"{coding}%" if coding is not None else "Not assessed yet"

    system_prompt = ROADMAP_GENERATION_SYSTEM_PROMPT.safe_substitute()
    user_prompt = ROADMAP_GENERATION_USER_PROMPT.safe_substitute(
        role=_safe_prompt_field(role, "Software Engineer", max_len=120),
        ats_score=escape_xml_data(ats_label),
        interview_score=escape_xml_data(interview_label),
        coding_score=escape_xml_data(coding_label),
        extracted_facts=_safe_prompt_field(extracted_facts, "None extracted", max_len=2400),
        corrected_facts=_safe_prompt_field(corrected_facts, "None provided", max_len=2400),
        missing_skills=_safe_prompt_field(missing, "Not yet assessed", max_len=1000),
        strengths=_safe_prompt_field(strengths, "Not yet assessed", max_len=1000),
        job_description=_safe_prompt_field(job_description, "None provided", max_len=2000),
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

    set_ai_log_context(operation="roadmap_generate", correlation_id=secrets.token_hex(8))
    try:
        result = call_granite_with_fallback(system_prompt, user_prompt, fallback_data, list(fallback_data.keys()))
    finally:
        clear_ai_log_context()

    if result.get("status") == "success":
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


def chat_with_coach_result(
    role: str,
    readiness,
    user_message: str,
    *,
    extracted_facts: Optional[str] = None,
    corrected_facts: Optional[str] = None,
    ai_assessments: Optional[str] = None,
    job_description: Optional[str] = None,
):
    """
    Handles conversational Q&A with the Career Coach, returning (reply, error).
    Minimizes PII, escapes XML delimiters, sets opaque diagnostic log context,
    and never logs raw conversations, resumes, or personal identifiers.
    """
    from agents.clients.granite_client import generate_ai_response
    from prompts.roadmap_prompt import CAREER_COACH_CHAT_SYSTEM_PROMPT, CAREER_COACH_CHAT_USER_PROMPT

    readiness_label = str(readiness) if readiness is not None else "Not yet assessed"
    system_prompt = CAREER_COACH_CHAT_SYSTEM_PROMPT.safe_substitute()
    user_prompt = CAREER_COACH_CHAT_USER_PROMPT.safe_substitute(
        role=_safe_prompt_field(role, "Software Engineer", max_len=120),
        readiness=escape_xml_data(readiness_label),
        extracted_facts=_safe_prompt_field(extracted_facts, "None extracted", max_len=2000),
        corrected_facts=_safe_prompt_field(corrected_facts, "None provided", max_len=2000),
        ai_assessments=_safe_prompt_field(ai_assessments, "None provided", max_len=1000),
        job_description=_safe_prompt_field(job_description, "None provided", max_len=2000),
        user_message=_safe_prompt_field(user_message, "", max_len=2000),
    )

    set_ai_log_context(operation="career_coach", correlation_id=secrets.token_hex(8))
    try:
        response_text, error = generate_ai_response(system_prompt, user_prompt)
    finally:
        clear_ai_log_context()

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