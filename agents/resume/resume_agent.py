import os
import hashlib
from cachetools import TTLCache
from utils.pdf_parser import extract_text_from_pdf
from agents.clients.granite_client import generate_ai_response

# Global cache: store up to 100 analysis results for 24 hours
resume_cache = TTLCache(maxsize=100, ttl=86400)

from schemas.types import ResumeAnalysisResult

def analyze_resume(pdf_path: str, job_role: str) -> ResumeAnalysisResult:
    """
    Main orchestration function for Resume Analysis.
    Takes a file path and a target role, returns a structured dictionary.
    """
    # 0. Check Cache (Task 6.6)
    try:
        with open(pdf_path, 'rb') as f:
            file_hash = hashlib.sha256(f.read()).hexdigest()
        cache_key = f"{file_hash}_{job_role}"
        if cache_key in resume_cache:
            return resume_cache[cache_key]
    except Exception:
        cache_key = None

    # 1. Extract Text from PDF
    resume_text, error = extract_text_from_pdf(pdf_path)
    if error:
        return {"status": "error", "message": error}
    
    # 2. Validate extracted text length
    if len(resume_text.strip()) < 50:
        return {"status": "error", "message": "Resume appears empty or unreadable."}
    
    # LITE TIER PROTECTION: Truncate text cleanly without slicing words in half.
    # We find the last space before the 4000 character limit to preserve word boundaries.
    if len(resume_text) > 4000:
        cutoff = resume_text.rfind(" ", 0, 4000)
        if cutoff == -1:
            cutoff = 4000  # Fallback if no spaces exist
        resume_text = resume_text[:cutoff] + "\n...[TRUNCATED FOR LITE TIER LIMITS]"

    # 3. Build the specific Prompt
    from prompts.prompt_templates import RESUME_ANALYSIS_SYSTEM_PROMPT, RESUME_ANALYSIS_USER_PROMPT
    system_prompt = RESUME_ANALYSIS_SYSTEM_PROMPT.safe_substitute()
    user_prompt = RESUME_ANALYSIS_USER_PROMPT.safe_substitute(
        job_role=job_role, 
        resume_text=resume_text
    )

    # 4. Call IBM Granite Client
    ai_response, ai_error = generate_ai_response(system_prompt, user_prompt)
    
    if ai_error:
        return {"status": "error", "message": ai_error}
        
    from utils.json_cleaner import clean_and_parse_json
    parsed = clean_and_parse_json(ai_response)
        
    # 5. Return structured JSON wrapper
    result = {
        "status": "success",
        "data": {
            "target_role": job_role,
            "raw_markdown": ai_response
        },
        "message": "Resume successfully analyzed by IBM Granite."
    }
    
    if cache_key:
        resume_cache[cache_key] = result
        
    return result