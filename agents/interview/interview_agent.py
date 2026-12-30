import json
import secrets
from typing import Dict, List, Optional, Set
from pydantic import ValidationError

from agents.clients.granite_client import clear_ai_log_context, set_ai_log_context
from agents.clients.granite_helper import call_granite_with_fallback
from schemas.fallback_defaults import get_fallback_questions
from schemas.interview import (
    CANONICAL_QUESTION_CATEGORIES,
    MAX_QUESTION_LENGTH,
    InterviewConfig,
    InterviewContext,
    allocate_question_categories,
    is_duplicate_or_near_duplicate,
    validate_no_disallowed_control_chars,
)
from schemas.types import InterviewQuestionsResult
from services.interview_context import build_context_snapshot, build_interview_context
from utils.pii_redactor import redact_contact_pii


def _build_fallback_question_items(
    num_questions: int,
    difficulty: str,
    interview_type: str,
    needed_categories: Optional[List[str]] = None,
) -> List[dict]:
    """Builds deterministic fallback questions honoring canonical category allocation."""
    raw_fallback = get_fallback_questions(num_questions, difficulty, interview_type)["questions"]
    cats = needed_categories if needed_categories is not None else allocate_question_categories(interview_type, num_questions)
    items: List[dict] = []
    for idx in range(num_questions):
        src = raw_fallback[idx] if idx < len(raw_fallback) else {
            "question": f"Can you explain a complex problem you solved recently? (Fallback {idx + 1})"
        }
        cat = cats[idx] if idx < len(cats) else ("HR" if interview_type == "HR" else "Technical")
        items.append({
            "id": idx + 1,
            "category": cat,
            "difficulty": difficulty,
            "question": src["question"],
            "is_fallback": True,
            "is_partial": False,
            "evidence_refs": [],
        })
    return items


def _pick_slot_category(
    interview_type: str,
    remaining_quota: Dict[str, int],
) -> Optional[str]:
    if interview_type == "HR":
        return "HR" if remaining_quota["HR"] > 0 else None
    if interview_type == "Technical":
        return "Technical" if remaining_quota["Technical"] > 0 else None
    # Mixed: choose whichever canonical category still has higher remaining quota (Technical tie-break).
    if remaining_quota["Technical"] <= 0 and remaining_quota["HR"] <= 0:
        return None
    if remaining_quota["Technical"] >= remaining_quota["HR"]:
        return "Technical"
    return "HR"


def _remaining_categories(remaining_quota: Dict[str, int], interview_type: str) -> List[str]:
    if interview_type == "HR":
        return ["HR"] * max(0, remaining_quota["HR"])
    if interview_type == "Technical":
        return ["Technical"] * max(0, remaining_quota["Technical"])
    out: List[str] = []
    tech_left = max(0, remaining_quota["Technical"])
    hr_left = max(0, remaining_quota["HR"])
    while tech_left > 0 or hr_left > 0:
        if tech_left >= hr_left and tech_left > 0:
            out.append("Technical")
            tech_left -= 1
        elif hr_left > 0:
            out.append("HR")
            hr_left -= 1
    return out


def generate_interview_questions(
    job_role: str,
    interview_type: str,
    difficulty: str,
    num_questions: int,
    skills: str = "None",
    missing_skills: str = "None",
    *,
    interview_context: Optional[InterviewContext] = None,
) -> InterviewQuestionsResult:
    """
    Generates, validates, deduplicates, and tags a tailored list of interview questions.

    Phase 4C:
    - Consumes structured `InterviewContext` when supplied (never invents experience).
    - Enforces canonical categories (`HR`, `Technical`), deterministic `Mixed` balance,
      exact requested difficulty (no silent rewrite of invalid values), unique IDs,
      and deterministic exact/near-duplicate filtering.
    - Marks padded or fallback questions honestly (`is_fallback=True`,
      `questions_is_partial`/`questions_is_fallback`) so downstream scoring and
      Roadmap gating keep provisional practice sessions distinct from official assessments.
    """
    from prompts.interview_prompt import (
        QUESTION_GENERATION_SYSTEM_PROMPT,
        QUESTION_GENERATION_USER_PROMPT,
    )

    try:
        config = InterviewConfig(
            interview_type=interview_type,
            difficulty=difficulty,
            num_questions=num_questions,
            interview_role=job_role,
            skills_summary=skills if isinstance(skills, str) else str(skills),
            missing_skills_summary=missing_skills if isinstance(missing_skills, str) else str(missing_skills),
        )
    except ValidationError:
        return {
            "status": "error",
            "data": [],
            "message": "Invalid interview generation configuration.",
            "is_fallback": True,
            "is_partial": False,
            "quality": "failed",
            "missing_fields": ["config"],
            "requested_count": 0,
            "valid_ai_count": 0,
            "fallback_count": 0,
            "rejected_count": 0,
            "validation_issues": ["invalid_config"],
        }

    ctx = interview_context
    if ctx is None:
        ctx = build_interview_context(
            target_role=config.interview_role,
            interview_role=config.interview_role,
            interview_type=config.interview_type,
            difficulty=config.difficulty,
        )
    allowed_refs: Set[str] = {r.upper() for r in (ctx.allowed_evidence_refs or [])}

    allocation = allocate_question_categories(config.interview_type, config.num_questions)
    category_counts = {
        "Technical": allocation.count("Technical"),
        "HR": allocation.count("HR"),
    }
    remaining_quota = dict(category_counts)

    redacted_skills, _ = redact_contact_pii(config.skills_summary)
    redacted_missing, _ = redact_contact_pii(config.missing_skills_summary)

    # Phase 4B/4C: keep system prompt strictly static; serialize all context as JSON data.
    system_prompt = QUESTION_GENERATION_SYSTEM_PROMPT.safe_substitute()
    payload = {
        "target_role": config.interview_role,
        "interview_type": config.interview_type,
        "difficulty": config.difficulty,
        "num_questions": config.num_questions,
        "category_allocation": allocation,
        "category_counts": category_counts,
        "personalization_available": ctx.personalization_available,
        "interview_context": ctx.model_dump(),
        "detected_skills": redacted_skills,
        "missing_skills": redacted_missing,
    }
    user_prompt = QUESTION_GENERATION_USER_PROMPT.safe_substitute(
        payload_json=json.dumps(payload, ensure_ascii=False),
    )

    fallback_template = {"questions": _build_fallback_question_items(
        config.num_questions, config.difficulty, config.interview_type, allocation,
    )}
    set_ai_log_context(operation="interview_generate", correlation_id=secrets.token_hex(8))
    try:
        result = call_granite_with_fallback(system_prompt, user_prompt, fallback_template, ["questions"])
    finally:
        clear_ai_log_context()

    if result["status"] != "success":
        result["requested_count"] = config.num_questions
        result["valid_ai_count"] = 0
        result["fallback_count"] = 0
        result["rejected_count"] = 0
        result["validation_issues"] = ["provider_error"]
        result["context_snapshot"] = build_context_snapshot(ctx)
        return result

    prior_fallback = bool(result.get("is_fallback", False))
    context_snapshot = build_context_snapshot(ctx)

    # Full unparseable JSON fallback from call_granite_with_fallback
    if prior_fallback:
        fallback_items = _build_fallback_question_items(
            config.num_questions, config.difficulty, config.interview_type, allocation,
        )
        result["data"] = fallback_items
        result["is_fallback"] = True
        result["is_partial"] = False
        result["quality"] = "fallback"
        result["requested_count"] = config.num_questions
        result["valid_ai_count"] = 0
        result["fallback_count"] = len(fallback_items)
        result["rejected_count"] = 0
        result["validation_issues"] = ["unparseable_output"]
        result["context_snapshot"] = context_snapshot
        return result

    raw_questions = result["data"].get("questions") if isinstance(result["data"], dict) else None
    validated: List[dict] = []
    accepted_texts: List[str] = []
    seen_ids: Set[int] = set()
    validation_issues: List[str] = []
    rejected_count = 0
    had_missing_metadata = False

    if isinstance(raw_questions, list):
        for item in raw_questions:
            if len(validated) >= config.num_questions:
                break
            if not isinstance(item, dict):
                rejected_count += 1
                validation_issues.append("non_dict_item")
                continue

            raw_id = item.get("id")
            if raw_id is not None:
                if isinstance(raw_id, bool) or not isinstance(raw_id, int) or raw_id < 1:
                    rejected_count += 1
                    validation_issues.append("invalid_id")
                    continue
                if raw_id in seen_ids:
                    rejected_count += 1
                    validation_issues.append("duplicate_id")
                    continue

            raw_q = item.get("question")
            if not isinstance(raw_q, str) or not raw_q.strip():
                rejected_count += 1
                validation_issues.append("empty_question")
                continue
            q_text = raw_q.strip()
            if len(q_text) > MAX_QUESTION_LENGTH:
                rejected_count += 1
                validation_issues.append("question_too_long")
                continue
            try:
                validate_no_disallowed_control_chars(q_text, "question")
            except ValueError:
                rejected_count += 1
                validation_issues.append("invalid_control_chars")
                continue

            # Sanitize any stray contact PII echoed in generated question text.
            q_text, _ = redact_contact_pii(q_text)

            # Validate category strictly when provided; never accept arbitrary values.
            item_partial = False
            raw_cat = item.get("category")
            if raw_cat is None:
                chosen_cat = _pick_slot_category(config.interview_type, remaining_quota)
                if chosen_cat is None:
                    rejected_count += 1
                    validation_issues.append("category_quota_exceeded")
                    continue
                item_partial = True
                had_missing_metadata = True
                validation_issues.append("missing_category")
            else:
                if not isinstance(raw_cat, str) or raw_cat.strip() not in CANONICAL_QUESTION_CATEGORIES:
                    rejected_count += 1
                    validation_issues.append("invalid_category")
                    continue
                chosen_cat = raw_cat.strip()
                if remaining_quota.get(chosen_cat, 0) <= 0:
                    rejected_count += 1
                    validation_issues.append("category_type_mismatch")
                    continue

            # Validate difficulty strictly when provided; never silently overwrite invalid/mismatched values.
            raw_diff = item.get("difficulty")
            if raw_diff is None:
                chosen_diff = config.difficulty
                item_partial = True
                had_missing_metadata = True
                validation_issues.append("missing_difficulty")
            else:
                if not isinstance(raw_diff, str) or raw_diff.strip() != config.difficulty:
                    rejected_count += 1
                    validation_issues.append("invalid_or_mismatched_difficulty")
                    continue
                chosen_diff = raw_diff.strip()

            # Deterministic exact & near-duplicate rejection.
            if is_duplicate_or_near_duplicate(q_text, accepted_texts):
                rejected_count += 1
                validation_issues.append("duplicate_question")
                continue

            # Filter optional evidence_refs strictly against verified Phase 3 refs.
            verified_refs: List[str] = []
            raw_refs = item.get("evidence_refs")
            if isinstance(raw_refs, list):
                for ref in raw_refs:
                    if not isinstance(ref, str):
                        continue
                    norm_ref = ref.strip().upper()
                    if norm_ref in allowed_refs and norm_ref not in verified_refs:
                        verified_refs.append(norm_ref)
                    elif norm_ref:
                        validation_issues.append("unverified_evidence_ref_dropped")
                    if len(verified_refs) >= 6:
                        break

            if raw_id is not None:
                seen_ids.add(raw_id)
            remaining_quota[chosen_cat] -= 1
            accepted_texts.append(q_text)
            validated.append({
                "id": len(validated) + 1,
                "category": chosen_cat,
                "difficulty": chosen_diff,
                "question": q_text,
                "is_fallback": False,
                "is_partial": item_partial,
                "evidence_refs": verified_refs,
            })

    valid_ai_count = len(validated)
    deduped_issues = list(dict.fromkeys(validation_issues))

    if valid_ai_count == 0:
        fallback_items = _build_fallback_question_items(
            config.num_questions, config.difficulty, config.interview_type, allocation,
        )
        result["data"] = fallback_items
        result["is_fallback"] = True
        result["is_partial"] = False
        result["quality"] = "fallback"
        result["requested_count"] = config.num_questions
        result["valid_ai_count"] = 0
        result["fallback_count"] = len(fallback_items)
        result["rejected_count"] = rejected_count
        result["validation_issues"] = deduped_issues or ["no_valid_questions"]
        result["context_snapshot"] = context_snapshot
        return result

    fallback_count = 0
    if valid_ai_count < config.num_questions:
        needed_cats = _remaining_categories(remaining_quota, config.interview_type)
        pad_items = _build_fallback_question_items(
            config.num_questions - valid_ai_count,
            config.difficulty,
            config.interview_type,
            needed_cats,
        )
        for pad_idx, pad_item in enumerate(pad_items):
            pad_item["id"] = len(validated) + 1
            # Ensure padded fallback text never collides with earlier fallback labels
            if pad_item["question"] in accepted_texts:
                pad_item["question"] = f"Can you explain a complex problem you solved recently? (Fallback {len(validated) + 1})"
            accepted_texts.append(pad_item["question"])
            validated.append(pad_item)
        fallback_count = len(pad_items)
        result["is_fallback"] = False
        result["is_partial"] = True
        result["quality"] = "partial"
    elif had_missing_metadata:
        result["is_fallback"] = False
        result["is_partial"] = True
        result["quality"] = "partial"
    else:
        result["is_fallback"] = False
        result["is_partial"] = False
        result["quality"] = "valid"

    result["data"] = validated
    result["requested_count"] = config.num_questions
    result["valid_ai_count"] = valid_ai_count
    result["fallback_count"] = fallback_count
    result["rejected_count"] = rejected_count
    result["validation_issues"] = deduped_issues
    result["context_snapshot"] = context_snapshot
    return result


def generate_followup_question(
    *,
    original_question: str,
    candidate_answer: str,
    weak_dimensions: List[dict],
    category: str,
    difficulty: str,
    interview_role: str = "Software Engineer",
    experience_level: str = "unknown",
) -> dict:
    """
    Generates ONE bounded adaptive follow-up question targeting the weakest
    applicable rubric dimension(s) from a validated parent evaluation (Phase 4E).

    Follows all Phase 4B/4C security rules: static system prompt, JSON user
    payload, PII-redacted answer copy, AI log context cleanup, and strict
    non-duplicate/bounds validation.
    """
    from prompts.interview_prompt import (
        FOLLOWUP_GENERATION_SYSTEM_PROMPT,
        FOLLOWUP_GENERATION_USER_PROMPT,
    )

    valid_weak_keys = {
        str(d.get("key")).strip()
        for d in (weak_dimensions or [])
        if isinstance(d, dict) and isinstance(d.get("key"), str) and d.get("key").strip()
    }
    if not valid_weak_keys:
        return {"status": "error", "message": "No weak rubric dimensions available for a follow-up."}

    redacted_answer, _ = redact_contact_pii(candidate_answer or "")
    redacted_role, _ = redact_contact_pii(interview_role or "Software Engineer")
    compact_weak = [
        {
            "key": str(d["key"]).strip(),
            "rating": d.get("rating"),
            "rationale": str(d.get("rationale") or "")[:240],
        }
        for d in (weak_dimensions or [])
        if isinstance(d, dict) and str(d.get("key") or "").strip() in valid_weak_keys
    ][:3]

    system_prompt = FOLLOWUP_GENERATION_SYSTEM_PROMPT.safe_substitute()
    payload = {
        "original_question": str(original_question or "")[:MAX_QUESTION_LENGTH],
        "candidate_answer": redacted_answer[:4000],
        "category": category if category in CANONICAL_QUESTION_CATEGORIES else "Technical",
        "difficulty": difficulty if difficulty in {"Easy", "Medium", "Hard"} else "Medium",
        "interview_role": redacted_role[:100],
        "experience_level": str(experience_level or "unknown")[:40],
        "weak_dimensions": compact_weak,
    }
    user_prompt = FOLLOWUP_GENERATION_USER_PROMPT.safe_substitute(
        payload_json=json.dumps(payload, ensure_ascii=False),
    )

    fallback_template = {"target_dimension": "", "question": ""}
    set_ai_log_context(operation="interview_followup_generate", correlation_id=secrets.token_hex(8))
    try:
        result = call_granite_with_fallback(
            system_prompt, user_prompt, fallback_template, ["target_dimension", "question"],
        )
    finally:
        clear_ai_log_context()

    if result.get("status") != "success":
        return {"status": "error", "message": result.get("message") or "Unable to generate follow-up right now."}

    raw = result.get("data") if isinstance(result.get("data"), dict) else {}
    raw_q = raw.get("question")
    raw_dim = raw.get("target_dimension")
    if result.get("is_fallback") or not isinstance(raw_q, str) or not raw_q.strip():
        return {"status": "error", "message": "AI returned an unusable follow-up question. Please try again."}

    q_text = raw_q.strip()
    if len(q_text) > MAX_QUESTION_LENGTH:
        return {"status": "error", "message": "Generated follow-up exceeded maximum length."}
    try:
        validate_no_disallowed_control_chars(q_text, "question")
    except ValueError:
        return {"status": "error", "message": "Generated follow-up contained unsupported characters."}

    q_text, _ = redact_contact_pii(q_text)
    if is_duplicate_or_near_duplicate(q_text, [original_question or ""]):
        return {"status": "error", "message": "Generated follow-up was too similar to the original question."}

    chosen_dim = raw_dim.strip() if isinstance(raw_dim, str) and raw_dim.strip() in valid_weak_keys else compact_weak[0]["key"]
    return {
        "status": "success",
        "data": {
            "question": q_text,
            "target_dimension": chosen_dim,
        },
    }
