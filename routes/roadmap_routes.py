from flask import Blueprint, render_template, request, jsonify, session, redirect, flash
from agents.roadmap.roadmap_agent import generate_personalized_roadmap, chat_with_coach_result
from utils.session_manager import (
    get_assessment_summary,
    get_overall_readiness,
    get_stage_access,
    get_workflow_state,
    save_roadmap_result,
    mark_roadmap_failed,
    try_session_submission_lock,
    STATUS_COMPLETED,
)

roadmap_bp = Blueprint('roadmap', __name__)
from extensions import limiter


def _roadmap_locked_json(redirect_url, reason):
    return jsonify({
        "status": "error",
        "code": "prerequisite_required",
        "message": reason,
        "redirect": redirect_url,
    }), 403


def _build_cache_key(summary):
    return (
        f"{summary['target_role']}|{summary['ats_score']}|"
        f"{summary['interview_score']}|{summary['coding_score']}"
    )


def _clean_candidate_items(items):
    cleaned = []
    for item in (items or []):
        text = str(item).strip()
        if text and text.lower() != "not found":
            cleaned.append(text)
    return cleaned


@roadmap_bp.route('/roadmap', methods=['GET'])
def roadmap_page():
    """Renders the roadmap page without triggering automatic AI generation."""
    allowed, redirect_url, reason = get_stage_access('roadmap')
    if not allowed:
        flash(reason, "prereq_roadmap")
        return redirect(redirect_url)

    summary = get_assessment_summary()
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
            "is_fallback": False,
            "is_partial": summary['roadmap_is_partial'],
            "score_is_fallback": False,
            "quality": "partial" if summary['roadmap_is_partial'] else "valid",
            "cached": True,
            "report_unlocked": wf['report_unlocked'],
            "coach_unlocked": wf['coach_unlocked'],
        }

    return render_template(
        'roadmap.html',
        has_current_roadmap=has_current_roadmap,
        cached_roadmap_payload=cached_payload,
        roadmap_summary=summary,
    )


@roadmap_bp.route('/api/roadmap/generate', methods=['POST'])
@limiter.limit("5 per minute")
def api_generate_roadmap():
    """Pulls centralized session assessment summary and generates/caches the 90-day roadmap."""
    allowed, redirect_url, reason = get_stage_access('roadmap')
    if not allowed:
        return _roadmap_locked_json(redirect_url, reason)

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
        missing = ", ".join(missing_items) if missing_items else "Not identified from resume analysis"
        strengths = ", ".join(strength_items) if strength_items else "Not identified from resume analysis"

        result = generate_personalized_roadmap(
            summary['target_role'],
            summary['ats_score'],
            summary['interview_score'],
            summary['coding_score'],
            missing,
            strengths,
        )

        if result.get('status') == 'error':
            mark_roadmap_failed()
            return jsonify({
                "status": "error",
                "message": result.get('message') or "Unable to generate personalized roadmap right now. Please try again.",
            }), 503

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
    if len(user_message) > 2000:
        return jsonify({"status": "error", "message": "Message exceeds 2000 characters."}), 400

    summary = get_assessment_summary()
    readiness = get_overall_readiness()

    reply, error = chat_with_coach_result(summary['target_role'], readiness, user_message.strip())
    if error:
        return jsonify({"status": "error", "message": error}), 503
    return jsonify({"status": "success", "reply": reply})


