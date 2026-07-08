from agents.clients.granite_client import generate_ai_response
from utils.json_cleaner import clean_and_parse_json, merge_with_fallback

def call_granite_with_fallback(system_prompt, user_prompt, fallback, expected_keys=None):
    """
    Centralized helper that collapses the repeated pattern of:
    1. Call Granite
    2. Check API error
    3. Parse JSON
    4. Retry on invalid JSON
    5. Merge with fallback
    """
    response_text, error = generate_ai_response(system_prompt, user_prompt)
    
    if error:
        return {"status": "error", "data": fallback, "message": error}

    parsed = clean_and_parse_json(response_text, expected_keys=expected_keys)
    
    # RELIABILITY RETRY
    if parsed is None or not isinstance(parsed, dict):
        import logging
        logging.warning("Invalid JSON received. Retrying once...")
        response_text, error = generate_ai_response(system_prompt, user_prompt)
        if not error:
            parsed = clean_and_parse_json(response_text, expected_keys=expected_keys)

    if parsed is None or not isinstance(parsed, dict):
        import logging
        logging.warning("Error: No recoverable JSON found in AI generation.")
        return {"status": "success", "data": fallback}

    merged = merge_with_fallback(parsed, fallback)
    return {"status": "success", "data": merged}
