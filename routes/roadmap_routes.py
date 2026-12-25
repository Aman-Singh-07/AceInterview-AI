from flask import Blueprint, render_template, request, jsonify, session
from agents.roadmap.roadmap_agent import generate_personalized_roadmap, chat_with_coach_result
from utils.session_manager import (
    get_assessment_summary,
    get_overall_readiness,
    save_roadmap_result,
    mark_roadmap_failed,
    STATUS_COMPLETED,
)

roadmap_bp = Blueprint('roadmap', __name__)
from extensions import limiter


@roadmap_bp.route('/roadmap', methods=['GET'])
def roadmap_page():
    """Renders the main roadmap dashboard."""
    return render_template('roadmap.html')


@roadmap_bp.route('/api/roadmap/generate', methods=['POST'])
@limiter.limit("5 per minute")
def api_generate_roadmap():
    """Pulls centralized session assessment summary and generates/caches the 90-day roadmap."""
    raw_body = request.get_data()
    if raw_body:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"status": "error", "message": "Invalid JSON object."}), 400

    summary = get_assessment_summary()

    cache_key = (
        f"{summary['target_role']}|{summary['ats_score']}|"
        f"{summary['interview_score']}|{summary['coding_score']}"
    )

    if (
        not summary['roadmap_stale']
        and summary['roadmap_status'] == STATUS_COMPLETED
        and session.get('roadmap_cache_key') == cache_key
        and isinstance(session.get('roadmap_data'), dict)
    ):
        return jsonify({
            "status": "success",
            "data": session['roadmap_data'],
            "deterministic_aggregate_score": summary['deterministic_aggregate_score'],
            "is_fallback": False,
            "is_partial": summary['roadmap_is_partial'],
            "score_is_fallback": False,
            "quality": "partial" if summary['roadmap_is_partial'] else "valid",
            "cached": True,
        })

    missing = ", ".join(summary['missing_skills']) if summary['missing_skills'] else "Docker, CI/CD, System Design"
    strengths = ", ".join(summary['strengths']) if summary['strengths'] else "Python, Java, Data Structures"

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
    result['deterministic_aggregate_score'] = summary['deterministic_aggregate_score']
    return jsonify(result)


@roadmap_bp.route('/api/roadmap/chat', methods=['POST'])
@limiter.limit("5 per minute")
def api_coach_chat():
    """Handles the interactive Q&A feature."""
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


