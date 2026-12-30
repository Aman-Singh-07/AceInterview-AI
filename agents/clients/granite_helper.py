import logging
import time
from agents.clients.granite_client import (
    generate_ai_response,
    get_last_ai_error_meta,
    TOTAL_AI_BUDGET_SECONDS,
    MIN_RETRY_REMAINING_SECONDS,
)
from utils.json_cleaner import clean_and_parse_json, merge_with_fallback_meta


def _call_with_optional_deadline(system_prompt, user_prompt, deadline):
    try:
        return generate_ai_response(system_prompt, user_prompt, deadline=deadline)
    except TypeError:
        # Compatibility for unit-test mocks with (system_prompt, user_prompt) signature
        return generate_ai_response(system_prompt, user_prompt)


def call_granite_with_fallback(
    system_prompt,
    user_prompt,
    fallback,
    expected_keys=None,
    total_budget_seconds=TOTAL_AI_BUDGET_SECONDS,
    deadline=None,
):
    """
    Centralized helper that enforces one shared deadline across:
    1. Initial Watsonx inference call
    2. JSON cleaning & parsing
    3. Single invalid-JSON retry (only if sufficient budget remains)
    4. Merge with fallback while recording explicit quality metadata
       ('valid', 'partial', 'fallback', or 'failed').
    """
    effective_deadline = deadline if deadline is not None else (time.monotonic() + float(total_budget_seconds))
    response_text, error = _call_with_optional_deadline(system_prompt, user_prompt, effective_deadline)

    if error:
        meta = get_last_ai_error_meta()
        cat = meta.get("category") or "provider_error"
        return {
            "status": "error",
            "data": dict(fallback),
            "message": error,
            "error_category": cat,
            "failure_category": cat,
            "is_fallback": True,
            "is_partial": False,
            "quality": "failed",
            "missing_fields": list(fallback.keys()),
        }

    parsed = clean_and_parse_json(response_text, expected_keys=expected_keys)

    # RELIABILITY RETRY (strictly within the shared time budget)
    if parsed is None or not isinstance(parsed, dict):
        if effective_deadline - time.monotonic() >= MIN_RETRY_REMAINING_SECONDS:
            logging.warning("Invalid JSON received. Retrying once within deadline budget...")
            response_text, error = _call_with_optional_deadline(system_prompt, user_prompt, effective_deadline)
            if error:
                meta = get_last_ai_error_meta()
                cat = meta.get("category") or "provider_error"
                return {
                    "status": "error",
                    "data": dict(fallback),
                    "message": error,
                    "error_category": cat,
                    "failure_category": cat,
                    "is_fallback": True,
                    "is_partial": False,
                    "quality": "failed",
                    "missing_fields": list(fallback.keys()),
                }
            parsed = clean_and_parse_json(response_text, expected_keys=expected_keys)
        else:
            logging.warning("Invalid JSON received, but insufficient time budget remains for retry.")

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
