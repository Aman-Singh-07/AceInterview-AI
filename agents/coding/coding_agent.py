"""
agents/coding/coding_agent.py

Generates a tailored, self-contained algorithmic coding problem using the
configured Watsonx model, validates its structure and provenance via
`schemas/coding.py`, secures prompt inputs as JSON-serialized untrusted data,
redacts contact PII on AI-bound copies, and cleans up AI log context cleanly.

Zero code execution, compilation, or test-case generation happens here.
"""

import json
import logging
import re
import secrets
import time
from pydantic import ValidationError

from agents.clients.granite_client import (
    TOTAL_AI_BUDGET_SECONDS,
    clear_ai_log_context,
    set_ai_log_context,
)
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.coding import (
    CODING_SCHEMA_VERSION,
    CodingProblem,
    generate_problem_id,
    validate_no_disallowed_control_chars,
)
from schemas.fallback_defaults import get_fallback_problem
from schemas.types import CodingProblemResult
from utils.pii_redactor import redact_contact_pii

EXPECTED_KEYS = [
    "title", "difficulty", "problem", "examples",
    "constraints", "topics", "expected_time", "hints",
]

_DIFFICULTY_TIME_BOUNDS = {
    "Easy": (15, 30, "20 mins"),
    "Medium": (20, 45, "30 mins"),
    "Hard": (35, 60, "45 mins"),
}

_NON_ALGORITHMIC_PATTERN = re.compile(
    r"\b("
    r"rest(?:ful)?\s+api|http\s+(?:endpoint|server|route)|web\s+(?:app|server|api)|"
    r"crud\s+(?:app|api|service)|flask|django|fastapi|express\.js|spring\s+boot|"
    r"sqlite|postgresql|postgres|mysql|mongodb|dockerfile|kubernetes|k8s|"
    r"terraform|ci/cd\s+pipeline|oauth\s+server|graphql\s+api"
    r")\b|\b(?:GET|POST|PUT|DELETE|PATCH)\s+/[a-zA-Z0-9_\-/]*",
    re.IGNORECASE,
)


def _normalize_string_list(val, fallback_list):
    if isinstance(val, list):
        cleaned = []
        for item in val:
            if not isinstance(item, str):
                continue
            text = item.strip()
            if not text:
                continue
            try:
                validate_no_disallowed_control_chars(text, "list_item")
                cleaned.append(text)
            except ValueError:
                continue
        if cleaned:
            return cleaned, False
    elif isinstance(val, str) and val.strip():
        try:
            text = validate_no_disallowed_control_chars(val.strip(), "list_item")
            return [text], True
        except ValueError:
            pass
    return list(fallback_list), True


def _normalize_expected_time(raw_value, difficulty):
    low, high, default_label = _DIFFICULTY_TIME_BOUNDS.get(difficulty, (20, 45, "30 mins"))
    exp_time = str(raw_value or "").strip()
    m_time = re.search(r"\d+", exp_time)
    if not exp_time or not m_time:
        return default_label, True
    mins = int(m_time.group(0))
    if mins <= 0:
        return default_label, True
    clamped = max(low, min(high, mins))
    return f"{clamped} mins", clamped != mins


def _is_non_algorithmic_problem(problem_dict):
    combined = " ".join([
        str(problem_dict.get("title", "")),
        str(problem_dict.get("problem", "")),
        " ".join(str(x) for x in problem_dict.get("examples", []) if isinstance(problem_dict.get("examples"), list)),
        " ".join(str(x) for x in problem_dict.get("constraints", []) if isinstance(problem_dict.get("constraints"), list)),
    ])
    return bool(_NON_ALGORITHMIC_PATTERN.search(combined))


def _build_validated_fallback(fallback, canonical_diff):
    problem_obj = CodingProblem(
        problem_id=generate_problem_id(),
        schema_version=CODING_SCHEMA_VERSION,
        title=fallback["title"],
        difficulty=canonical_diff,
        problem=fallback["problem"],
        examples=list(fallback["examples"]),
        constraints=list(fallback["constraints"]),
        topics=list(fallback["topics"]),
        expected_time=fallback["expected_time"],
        hints=list(fallback["hints"]),
        is_fallback=True,
        is_partial=False,
        provenance="fallback",
    )
    return problem_obj.model_dump()


def _validate_and_normalize_problem(result, fallback, difficulty):
    canonical_diff = difficulty if difficulty in _DIFFICULTY_TIME_BOUNDS else fallback["difficulty"]
    if result.get("is_fallback"):
        fb_data = _build_validated_fallback(fallback, canonical_diff)
        result["data"] = fb_data
        result["is_fallback"] = True
        result["is_partial"] = False
        result["quality"] = "fallback"
        result["provenance"] = "fallback"
        result["eligible_for_official_score"] = False
        return result

    merged = dict(result["data"])
    partial = bool(result.get("is_partial", False))
    core_missing = False

    raw_title = merged.get("title")
    try:
        if not isinstance(raw_title, str) or not raw_title.strip():
            raise ValueError("empty title")
        merged["title"] = validate_no_disallowed_control_chars(raw_title.strip(), "title")
    except ValueError:
        merged["title"] = fallback["title"]
        partial = True
        core_missing = True

    raw_problem = merged.get("problem")
    try:
        if not isinstance(raw_problem, str) or not raw_problem.strip():
            raise ValueError("empty problem")
        merged["problem"] = validate_no_disallowed_control_chars(raw_problem.strip(), "problem")
    except ValueError:
        merged["problem"] = fallback["problem"]
        partial = True
        core_missing = True

    if merged.get("difficulty") not in _DIFFICULTY_TIME_BOUNDS:
        merged["difficulty"] = canonical_diff
        partial = True

    merged["expected_time"], time_adjusted = _normalize_expected_time(merged.get("expected_time"), canonical_diff)
    if time_adjusted:
        partial = True

    for list_key in ("examples", "constraints", "topics", "hints"):
        normalized, used_fb = _normalize_string_list(merged.get(list_key), fallback[list_key])
        merged[list_key] = normalized
        if used_fb and list_key in ("examples", "constraints"):
            partial = True

    provenance = "fallback" if core_missing else ("ai_partial" if partial else "ai_generated")
    is_fb = bool(core_missing)
    eligible = not core_missing

    try:
        problem_obj = CodingProblem(
            problem_id=generate_problem_id(),
            schema_version=CODING_SCHEMA_VERSION,
            title=merged["title"],
            difficulty=merged["difficulty"],
            problem=merged["problem"],
            examples=merged["examples"],
            constraints=merged["constraints"],
            topics=merged["topics"],
            expected_time=merged["expected_time"],
            hints=merged["hints"],
            is_fallback=is_fb,
            is_partial=partial and not is_fb,
            provenance=provenance,
        )
        result["data"] = problem_obj.model_dump()
    except ValidationError:
        fb_data = _build_validated_fallback(fallback, canonical_diff)
        result["data"] = fb_data
        result["is_fallback"] = True
        result["is_partial"] = False
        result["quality"] = "fallback"
        result["provenance"] = "fallback"
        result["eligible_for_official_score"] = False
        return result

    result["is_fallback"] = is_fb
    result["is_partial"] = partial and not is_fb
    if is_fb:
        result["quality"] = "fallback"
    elif partial and result.get("quality") == "valid":
        result["quality"] = "partial"
    result["provenance"] = provenance
    result["eligible_for_official_score"] = eligible
    return result


def generate_coding_problem(role: str, skills: str, missing_skills: str, difficulty: str) -> CodingProblemResult:
    """
    Generates a tailored, self-contained algorithmic coding problem, validates its
    scope/structure/difficulty/time limit/provenance, and stays inside a shared AI
    time budget with redacted inputs and guaranteed log-context cleanup.
    """
    from prompts.coding_prompt import CODING_SYSTEM_PROMPT, CODING_USER_PROMPT

    canonical_diff = difficulty if difficulty in _DIFFICULTY_TIME_BOUNDS else "Medium"
    redacted_role, _ = redact_contact_pii(str(role or "Software Engineer")[:100])
    redacted_skills, _ = redact_contact_pii(str(skills or "")[:4000])
    redacted_missing, _ = redact_contact_pii(str(missing_skills or "")[:4000])

    system_prompt = CODING_SYSTEM_PROMPT.safe_substitute()
    payload = {
        "target_role": redacted_role,
        "skills": redacted_skills,
        "missing_skills": redacted_missing,
        "difficulty": canonical_diff,
    }
    user_prompt = CODING_USER_PROMPT.safe_substitute(
        payload_json=json.dumps(payload, ensure_ascii=False),
    )

    fallback = get_fallback_problem(redacted_role, canonical_diff)
    deadline = time.monotonic() + TOTAL_AI_BUDGET_SECONDS

    set_ai_log_context(operation="coding_generate", correlation_id=secrets.token_hex(8))
    try:
        result = call_granite_with_fallback(
            system_prompt,
            user_prompt,
            fallback,
            EXPECTED_KEYS,
            deadline=deadline,
        )

        if result["status"] != "success":
            result["provenance"] = "fallback"
            result["eligible_for_official_score"] = False
            return result

        # Reject web-app/infra/DB prompts and retry once with explicit algorithmic constraint if budget remains
        if not result.get("is_fallback") and _is_non_algorithmic_problem(result["data"]):
            logging.warning("Generated non-algorithmic coding prompt; retrying once within budget.")
            if deadline - time.monotonic() >= 8.0:
                retry_payload = dict(payload)
                retry_payload["retry_note"] = (
                    "Previous draft required a web framework, database, HTTP route, or infrastructure. "
                    "Generate a PURE in-memory algorithmic or data-structure function/class using standard library types only."
                )
                strict_user = CODING_USER_PROMPT.safe_substitute(
                    payload_json=json.dumps(retry_payload, ensure_ascii=False),
                )
                retry_res = call_granite_with_fallback(
                    system_prompt,
                    strict_user,
                    fallback,
                    EXPECTED_KEYS,
                    deadline=deadline,
                )
                if retry_res["status"] == "success":
                    result = retry_res

            if result["status"] == "success" and _is_non_algorithmic_problem(result["data"]):
                logging.warning("Retry still produced non-algorithmic coding prompt; using algorithmic fallback.")
                return {
                    "status": "success",
                    "data": _build_validated_fallback(fallback, canonical_diff),
                    "message": "AI returned a non-algorithmic prompt; fallback algorithmic challenge applied.",
                    "is_fallback": True,
                    "is_partial": False,
                    "quality": "fallback",
                    "missing_fields": list(fallback.keys()),
                    "provenance": "fallback",
                    "eligible_for_official_score": False,
                }

        return _validate_and_normalize_problem(result, fallback, canonical_diff)
    finally:
        clear_ai_log_context()