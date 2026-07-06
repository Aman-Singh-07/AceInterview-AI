import os
from utils.pdf_parser import extract_text_from_pdf
from agents.prompt_templates import RESUME_ANALYSIS_PROMPT
from agents.granite_client import generate_ai_response

def analyze_resume(pdf_path, job_role):
    """
    Main orchestration function for Resume Analysis.
    Takes a file path and a target role, returns a structured dictionary.
    """
    # 1. Extract Text from PDF
    resume_text, error = extract_text_from_pdf(pdf_path)
    if error:
        return {"status": "error", "message": error}
    
    # 2. Validate extracted text length
    if len(resume_text.strip()) < 50:
        return {"status": "error", "message": "Resume appears empty or unreadable."}
    
    # LITE TIER PROTECTION: Truncate text to ~4000 characters (approx 1000 tokens).
    # Ensures we leave enough token space for the AI's generated response.
    if len(resume_text) > 4000:
        resume_text = resume_text[:4000] + "\n...[TRUNCATED FOR LITE TIER LIMITS]"

    # 3. Build the specific Prompt
    prompt = RESUME_ANALYSIS_PROMPT.format(
        job_role=job_role, 
        resume_text=resume_text
    )

    # 4. Call IBM Granite Client
    ai_response, ai_error = generate_ai_response(prompt)
    
    if ai_error:
        return {"status": "error", "message": ai_error}
        
    # 5. Return structured JSON wrapper
    return {
        "status": "success",
        "data": {
            "target_role": job_role,
            "raw_markdown": ai_response
        },
        "message": "Resume successfully analyzed by IBM Granite."
    }