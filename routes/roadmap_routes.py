from flask import Blueprint, render_template, request, jsonify, session
import re
from agents.clients.granite_client import (
    classify_availability_state,
    get_ai_provider_status,
    get_last_ai_error_meta,
)
from agents.roadmap.roadmap_agent import generate_personalized_roadmap, chat_with_coach_result
from schemas.planner import PLANNER_SESSION_KEY
from schemas.resume_review import (
    compute_corrections_digest,
    format_reviewed_facts_for_prompt,
)
from services.roadmap_planner import build_planner_state, normalize_stored_state
from utils.session_manager import (
    get_assessment_summary,
    get_overall_readiness,
    get_resume_fact_corrections,
    get_stage_access,
    get_workflow_state,
    save_roadmap_result,
    mark_roadmap_failed,
    try_session_submission_lock,
    STATUS_COMPLETED,
)

roadmap_bp = Blueprint('roadmap', __name__)
from extensions import limiter

_DISALLOWED_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _roadmap_locked_json(redirect_url, reason):
    return jsonify({
        "status": "error",
        "code": "prerequisite_required",
        "message": reason,
        "redirect": redirect_url,
    }), 403


def _build_cache_key(summary):
    edits_digest = compute_corrections_digest(summary.get('resume_fact_corrections'))
    return (
        f"{summary['target_role']}|{summary['ats_score']}|"
        f"{summary['interview_score']}|{summary['coding_score']}|{edits_digest}"
    )


def _clean_candidate_items(items):
    cleaned = []
    for item in (items or []):
        text = str(item).strip()
        if text and text.lower() != "not found":
            cleaned.append(text)
    return cleaned


def _ai_error_response(message, result=None):
    cat = (result or {}).get("error_category") or (result or {}).get("failure_category")
    if not cat:
        cat = get_last_ai_error_meta().get("category")
    payload = {"status": "error", "message": message}
    if cat:
        payload["error_category"] = cat
        payload["availability_state"] = classify_availability_state(cat)
    return jsonify(payload), 503


@roadmap_bp.route('/roadmap', methods=['GET'])
def roadmap_page():
    """
    Renders the roadmap page without locking on upstream interview/coding
    completion. Missing upstream evidence is surfaced explicitly as unassessed
    (never fabricated as confirmed gaps or scores), and the zero-cost Study
    Schedule and Preparation Tasks remain embedded alongside optional AI generation.
    """
    summary = get_assessment_summary()
    missing_stages = []
    if summary['ats_score'] is None:
        missing_stages.append('Resume Analysis')
    if summary['interview_score'] is None:
        missing_stages.append('Mock Interview')
    if summary['coding_score'] is None:
        missing_stages.append('Coding Assessment')
    has_any_evidence = len(missing_stages) < 3

    cache_key = _build_cache_key(summary)
    cached_data = session.get('roadmap_data')
    has_current_roadmap = (
        not summary['roadmap_stale']
        and summary['roadmap_status'] == STATUS_COMPLETED
        and not summary['roadmap_is_fallback']
        and session.get('roadmap_cache_key') == cache_key
        and isinstance(cached_data, dict)
    )
    cached_payload = None
    if has_current_roadmap:
        wf = get_workflow_state()
        cached_payload = {
            "status": "success",
            "data": cached_data,
            "deterministic_aggregate_score": summary['deterministic_aggregate_score'],
            "completed_stage_count": 3 - len(missing_stages),
            "is_fallback": False,
            "is_partial": summary['roadmap_is_partial'],
            "score_is_fallback": False,
            "quality": "partial" if summary['roadmap_is_partial'] else "valid",
            "cached": True,
            "report_unlocked": wf['report_unlocked'],
            "coach_unlocked": wf['coach_unlocked'],
        }

    ai_status = get_ai_provider_status()
    stored_planner = normalize_stored_state(session.get(PLANNER_SESSION_KEY))
    initial_planner_state = build_planner_state(stored_planner, summary)
    return render_template(
        'roadmap.html',
        has_current_roadmap=has_current_roadmap,
        cached_roadmap_payload=cached_payload,
        roadmap_summary=summary,
        missing_stages=missing_stages,
        has_any_evidence=has_any_evidence,
        ai_configured=ai_status['configured'],
        ai_status=ai_status,
        initial_planner_state=initial_planner_state,
    )


@roadmap_bp.route('/api/roadmap/generate', methods=['POST'])
@limiter.limit("5 per minute")
def api_generate_roadmap():
    """
    Generates/caches an AI 90-day roadmap using available real assessment state.
    Allows partial-context generation once at least one official stage exists;
    refuses generation when all three stages are unassessed (never fabricates
    candidate evidence).
    """
    summary = get_assessment_summary()
    if (
        summary['ats_score'] is None
        and summary['interview_score'] is None
        and summary['coding_score'] is None
    ):
        return jsonify({
            "status": "error",
            "code": "insufficient_context",
            "message": "Complete at least one assessment (resume analysis, mock interview, or coding challenge) before generating an AI roadmap, or use the zero-cost Study Schedule and Tasks below.",
            "redirect": "/roadmap#study-planner",
        }), 400

    raw_body = request.get_data()
    if raw_body:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"status": "error", "message": "Invalid JSON object."}), 400

    with try_session_submission_lock('roadmap_generate') as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "Roadmap generation is already in progress. Please wait."
            }), 409

        summary = get_assessment_summary()
        cache_key = _build_cache_key(summary)

        if (
            not summary['roadmap_stale']
            and summary['roadmap_status'] == STATUS_COMPLETED
            and not summary['roadmap_is_fallback']
            and session.get('roadmap_cache_key') == cache_key
            and isinstance(session.get('roadmap_data'), dict)
        ):
            wf = get_workflow_state()
            return jsonify({
                "status": "success",
                "data": session['roadmap_data'],
                "deterministic_aggregate_score": summary['deterministic_aggregate_score'],
                "completed_stage_count": sum(1 for s in (summary['ats_score'], summary['interview_score'], summary['coding_score']) if s is not None),
                "is_fallback": False,
                "is_partial": summary['roadmap_is_partial'],
                "score_is_fallback": False,
                "quality": "partial" if summary['roadmap_is_partial'] else "valid",
                "cached": True,
                "report_unlocked": wf['report_unlocked'],
                "coach_unlocked": wf['coach_unlocked'],
            })

        missing_items = _clean_candidate_items(summary['missing_skills'])
        strength_items = _clean_candidate_items(summary['strengths'])
        empty_label = (
            "Not identified from resume analysis"
            if summary['ats_score'] is not None
            else "Not yet assessed"
        )
        missing = ", ".join(missing_items) if missing_items else empty_label
        strengths = ", ".join(strength_items) if strength_items else empty_label

        extracted_facts, corrected_facts = format_reviewed_facts_for_prompt(
            summary.get('candidate_profile'),
            get_resume_fact_corrections(),
        )
        result = generate_personalized_roadmap(
            summary['target_role'],
            summary['ats_score'],
            summary['interview_score'],
            summary['coding_score'],
            missing,
            strengths,
            extracted_facts=extracted_facts,
            corrected_facts=corrected_facts,
        )

        if result.get('status') == 'error':
            mark_roadmap_failed()
            return _ai_error_response(
                result.get('message') or "Unable to generate personalized roadmap right now. Please try again.",
                result=result,
            )

        is_fallback = bool(result.get('is_fallback', False))
        is_partial = bool(result.get('is_partial', False))
        score_is_fallback = bool(result.get('score_is_fallback', False))
        save_roadmap_result(
            result['data'],
            cache_key=cache_key,
            is_fallback=is_fallback,
            is_partial=is_partial,
            score_is_fallback=score_is_fallback,
        )
        wf = get_workflow_state()
        result['deterministic_aggregate_score'] = summary['deterministic_aggregate_score']
        result['completed_stage_count'] = sum(1 for s in (summary['ats_score'], summary['interview_score'], summary['coding_score']) if s is not None)
        result['report_unlocked'] = wf['report_unlocked']
        result['coach_unlocked'] = wf['coach_unlocked']
        return jsonify(result)


@roadmap_bp.route('/api/roadmap/chat', methods=['POST'])
@limiter.limit("5 per minute")
def api_coach_chat():
    """Handles interactive Career Coach Q&A once a current, valid roadmap exists (State 6)."""
    allowed, redirect_url, reason = get_stage_access('coach')
    if not allowed:
        return _roadmap_locked_json(redirect_url, reason)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object"}), 400

    user_message = data.get('message')
    if not isinstance(user_message, str) or not user_message.strip():
        return jsonify({"status": "error", "message": "Message must be a non-empty string."}), 400
    if _DISALLOWED_CONTROL_CHAR_RE.search(user_message):
        return jsonify({"status": "error", "message": "Message contains unsupported control characters."}), 400
    if len(user_message) > 2000:
        return jsonify({"status": "error", "message": "Message exceeds 2000 characters."}), 400

    summary = get_assessment_summary()
    readiness = get_overall_readiness()
    extracted_facts, corrected_facts = format_reviewed_facts_for_prompt(
        summary.get('candidate_profile'),
        get_resume_fact_corrections(),
    )
    missing_items = _clean_candidate_items(summary['missing_skills'])
    strength_items = _clean_candidate_items(summary['strengths'])
    ai_assessments_parts = []
    if missing_items:
        ai_assessments_parts.append("Missing/unverified skills (assessment): " + ", ".join(missing_items[:12]))
    if strength_items:
        ai_assessments_parts.append("Strengths (assessment): " + ", ".join(strength_items[:12]))
    ai_assessments = "\n".join(ai_assessments_parts) if ai_assessments_parts else None

    reply, error = chat_with_coach_result(
        summary['target_role'],
        readiness,
        user_message.strip(),
        extracted_facts=extracted_facts,
        corrected_facts=corrected_facts,
        ai_assessments=ai_assessments,
    )
    if error:
        return _ai_error_response(error)
    return jsonify({"status": "success", "reply": reply})


