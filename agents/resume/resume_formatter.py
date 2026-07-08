r"""
agents/resume_formatter.py

Parses and normalizes IBM Granite's resume-analysis response into the
flat schema the dashboard template (templates/dashboard.html) and
utils/session_manager.save_resume_analysis() expect.

THE FIX: previously this used a hand-rolled
`raw_text.replace("```json", ...).replace("```", ...)` + a bare
`re.search(r'\{.*\}', ...)` scan, with no trailing-comma handling, no
truncation repair, and no wrapper-unwrapping. Your own terminal logs
showed Granite sometimes emitting zero JSON at all (pure prose plus a
stray "### Instruction:" continuation) -- that case still correctly
falls back today, but any *partial* JSON (trailing commas, a truncated
object cut off by MAX_NEW_TOKENS, or a spurious wrapper key) used to
throw the whole analysis away and fall back to "Not found" for every
field. This now routes through utils/json_cleaner.py, which recovers
all of those partial-failure cases before ever calling json.loads().
"""

from utils.json_cleaner import clean_and_parse_json, merge_with_fallback

# The exact schema requested in agents/prompt_templates.py's
# RESUME_ANALYSIS_PROMPT. Kept in sync with that prompt intentionally.
EXPECTED_KEYS = [
    "candidate_summary", "ats_score", "interview_score",
    "technical_skills", "missing_skills", "strengths",
    "improvements", "recommended_topics", "suggestions",
]

FALLBACK_DATA = {
    "candidate_summary": "Analysis currently unavailable.",
    "ats_score": 0,
    "interview_score": 0,
    "technical_skills": ["Not found"],
    "missing_skills": ["Not found"],
    "strengths": ["Not found"],
    "improvements": ["Not found"],
    "recommended_topics": ["Not found"],
    "suggestions": ["Please try analyzing the resume again."],
}


def parse_granite_json(raw_text):
    """
    Cleans and parses Granite's resume-analysis response into a Python
    dictionary. Always returns a fully-populated dict -- any field
    Granite failed to produce (or that failed to parse at all) is
    backfilled from FALLBACK_DATA so the dashboard template never
    KeyErrors on a missing key.
    """
    if not raw_text:
        import logging
        logging.error("Error: AI returned empty text.")
        return dict(FALLBACK_DATA)

    import logging
    logging.debug("\n--- RAW AI RESUME ANALYSIS ---")
    logging.debug(raw_text)
    logging.debug("------------------------------\n")

    parsed = clean_and_parse_json(raw_text, expected_keys=EXPECTED_KEYS)

    if parsed is None:
        import logging
        logging.error("Error: No recoverable JSON found in resume analysis.")
        return dict(FALLBACK_DATA)

    if not isinstance(parsed, dict):
        import logging
        logging.error(f"Error: Parsed resume analysis was a {type(parsed).__name__}, not a dict.")
        return dict(FALLBACK_DATA)

    return merge_with_fallback(parsed, FALLBACK_DATA)