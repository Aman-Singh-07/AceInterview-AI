import os
import hashlib
from cachetools import TTLCache
from utils.pdf_parser import extract_text_from_pdf
from agents.clients.granite_client import (
    generate_ai_response,
    get_last_ai_error_meta,
    set_ai_log_context,
    clear_ai_log_context,
)

# Bounded in-memory cache aligned with the 15-minute resume retention window
# to limit cross-session analysis retention in RAM.
resume_cache = TTLCache(maxsize=32, ttl=900)

from schemas.types import ResumeAnalysisResult


def analyze_resume(
    pdf_path: str,
    job_role: str,
    correlation_id: str = None,
    owner_token: str = None,
) -> ResumeAnalysisResult:
    """
    Main orchestration function for Resume Analysis.
    Takes a file path and a target role, returns a structured dictionary including
    sanitized retry metadata for recoverable failures.
    """
    # 0. Check session-scoped cache (never shares results across sessions)
    cache_key = None
    if owner_token and isinstance(owner_token, str):
        try:
            with open(pdf_path, 'rb') as f:
                file_hash = hashlib.sha256(f.read()).hexdigest()
            owner_hash = hashlib.sha256(owner_token.encode('utf-8')).hexdigest()[:16]
            cache_key = f"{owner_hash}:{file_hash}:{job_role}"
            if cache_key in resume_cache:
                return resume_cache[cache_key]
        except Exception:
            cache_key = None

    # 1. Extract Text from PDF
    resume_text, error = extract_text_from_pdf(pdf_path)
    if error:
        return {"status": "error", "message": error, "retryable": False, "failure_category": "pdf_parse_error"}

    # 2. Validate extracted text length
    if len(resume_text.strip()) < 50:
        return {
            "status": "error",
            "message": "Resume appears empty or unreadable.",
            "retryable": False,
            "failure_category": "pdf_unreadable",
        }

    # LITE TIER PROTECTION: Truncate text cleanly without slicing words in half.
    if len(resume_text) > 4000:
        cutoff = resume_text.rfind(" ", 0, 4000)
        if cutoff == -1:
            cutoff = 4000
        resume_text = resume_text[:cutoff] + "\n...[TRUNCATED FOR LITE TIER LIMITS]"

    # 3. Build the specific Prompt
    from prompts.prompt_templates import RESUME_ANALYSIS_SYSTEM_PROMPT, RESUME_ANALYSIS_USER_PROMPT
    system_prompt = RESUME_ANALYSIS_SYSTEM_PROMPT.safe_substitute()
    user_prompt = RESUME_ANALYSIS_USER_PROMPT.safe_substitute(
        job_role=job_role,
        resume_text=resume_text,
    )

    # 4. Call IBM Watsonx.ai Client with privacy-safe log context
    set_ai_log_context(operation="resume_analysis", correlation_id=correlation_id)
    try:
        ai_response, ai_error = generate_ai_response(system_prompt, user_prompt)
        meta = get_last_ai_error_meta()
    finally:
        clear_ai_log_context()

    if ai_error:
        return {
            "status": "error",
            "message": ai_error,
            "retryable": bool(meta.get("retryable", False)),
            "failure_category": meta.get("category") or "unknown_error",
            "http_status": meta.get("http_status"),
            "retry_after": meta.get("retry_after"),
        }

    # 5. Return structured JSON wrapper
    result = {
        "status": "success",
        "data": {
            "target_role": job_role,
            "raw_markdown": ai_response
        },
        "message": "Resume analyzed successfully."
    }
    
    if cache_key:
        resume_cache[cache_key] = result
        
    return result