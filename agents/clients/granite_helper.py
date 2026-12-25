import logging
from agents.clients.granite_client import generate_ai_response
from utils.json_cleaner import clean_and_parse_json, merge_with_fallback_meta


def call_granite_with_fallback(system_prompt, user_prompt, fallback, expected_keys=None):
    """
    Centralized helper that collapses the repeated pattern of:
    1. Call Granite
    2. Check API error
    3. Parse JSON
    4. Retry on invalid JSON
    5. Merge with fallback while recording explicit quality metadata
       ('valid', 'partial', 'fallback', or 'failed').
    """
    response_text, error = generate_ai_response(system_prompt, user_prompt)

    if error:
        return {
            "status": "error",
            "data": dict(fallback),
            "message": error,
            "is_fallback": True,
            "is_partial": False,
            "quality": "failed",
            "missing_fields": list(fallback.keys()),
        }

    parsed = clean_and_parse_json(response_text, expected_keys=expected_keys)

    # RELIABILITY RETRY
    if parsed is None or not isinstance(parsed, dict):
        logging.warning("Invalid JSON received. Retrying once...")
        response_text, error = generate_ai_response(system_prompt, user_prompt)
        if error:
            return {
                "status": "error",
                "data": dict(fallback),
                "message": error,
                "is_fallback": True,
                "is_partial": False,
                "quality": "failed",
                "missing_fields": list(fallback.keys()),
            }
        parsed = clean_and_parse_json(response_text, expected_keys=expected_keys)

    if parsed is None or not isinstance(parsed, dict):
        logging.warning("Error: No recoverable JSON found in AI generation.")
        return {
            "status": "success",
            "data": dict(fallback),
            "message": "AI returned unparseable output; fallback defaults applied.",
            "is_fallback": True,
            "is_partial": False,
            "quality": "fallback",
            "missing_fields": list(fallback.keys()),
        }

    merged, quality, missing_fields = merge_with_fallback_meta(parsed, fallback)
    return {
        "status": "success",
        "data": merged,
        "is_fallback": (quality == "fallback"),
        "is_partial": (quality == "partial"),
        "quality": quality,
        "missing_fields": missing_fields,
    }
