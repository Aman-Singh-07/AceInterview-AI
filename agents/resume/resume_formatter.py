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

import math
from utils.json_cleaner import clean_and_parse_json, merge_with_fallback_meta

# The exact schema requested in prompts/prompt_templates.py's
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


def parse_granite_json_with_meta(raw_text):
    """
    Cleans and parses Granite's resume-analysis response and returns
    `(data_dict, quality, missing_fields)` where `quality` is `'valid'`,
    `'partial'`, or `'fallback'`. Validates score bounds (0..100).
    """
    import logging

    if not raw_text:
        logging.error("Error: AI returned empty text.")
        return dict(FALLBACK_DATA), "fallback", list(FALLBACK_DATA.keys())

    logging.debug("\n--- RAW AI RESUME ANALYSIS ---")
    logging.debug(raw_text)
    logging.debug("------------------------------\n")

    parsed = clean_and_parse_json(raw_text, expected_keys=EXPECTED_KEYS)

    if parsed is None or not isinstance(parsed, dict):
        logging.error("Error: No recoverable JSON found in resume analysis.")
        return dict(FALLBACK_DATA), "fallback", list(FALLBACK_DATA.keys())

    merged, quality, missing_fields = merge_with_fallback_meta(parsed, FALLBACK_DATA)

    for score_key in ("ats_score", "interview_score"):
        if score_key in missing_fields:
            continue
        raw_val = parsed.get(score_key)
        valid = False
        if not isinstance(raw_val, bool) and raw_val is not None:
            try:
                num = float(raw_val)
                if math.isfinite(num) and 0 <= num <= 100:
                    merged[score_key] = int(num)
                    valid = True
            except (TypeError, ValueError):
                pass
        if not valid:
            merged[score_key] = FALLBACK_DATA[score_key]
            missing_fields.append(score_key)

    if len(missing_fields) == len(FALLBACK_DATA):
        quality = "fallback"
    elif missing_fields:
        quality = "partial"

    return merged, quality, missing_fields


def parse_granite_json(raw_text):
    """
    Cleans and parses Granite's resume-analysis response into a Python
    dictionary. Always returns a fully-populated dict -- any field
    Granite failed to produce (or that failed to parse at all) is
    backfilled from FALLBACK_DATA so the dashboard template never
    KeyErrors on a missing key.
    """
    data, _, _ = parse_granite_json_with_meta(raw_text)
    return data