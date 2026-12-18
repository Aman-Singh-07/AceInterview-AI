from flask import Blueprint, render_template, request, jsonify
from agents.roadmap.roadmap_agent import generate_personalized_roadmap, chat_with_coach
from utils.session_manager import (
    get_candidate_profile,
    get_coding_score,
    save_coding_score,
    get_overall_readiness,
    save_overall_readiness,
)

roadmap_bp = Blueprint('roadmap', __name__)
from extensions import limiter


@roadmap_bp.route('/roadmap', methods=['GET'])
def roadmap_page():
    """Renders the main roadmap dashboard."""
    return render_template('roadmap.html')


@roadmap_bp.route('/api/roadmap/generate', methods=['GET'])
@limiter.limit("5 per minute")
def api_generate_roadmap():
    """Pulls REAL session data and triggers the AI roadmap generation."""

    # Pulls the candidate's actual resume/interview data instead of
    # hardcoded defaults for role, ATS score, and interview score.
    profile = get_candidate_profile()

    # THE FIX: get_coding_score() is now the single source of truth for
    # this value. It used to be computed inline here as
    # `last_review.get('total_score', 85)` -- a DIFFERENT fallback (0)
    # was independently duplicated in the /report route below, so a
    # candidate who skipped the coding module could see two different
    # coding scores depending on which page they viewed first.
    coding = get_coding_score()
    save_coding_score(coding)

    # Use the real missing skills / strengths from the resume analysis,
    # falling back to sensible generic text only if the candidate
    # somehow skipped the resume upload stage.
    missing = ", ".join(profile['missing_skills']) if profile['missing_skills'] else "Docker, CI/CD, System Design"
    strengths = ", ".join(profile['strengths']) if profile['strengths'] else "Python, Java, Data Structures"

    result = generate_personalized_roadmap(
        profile['target_role'],
        profile['ats_score'],
        profile['interview_score'],
        coding,
        missing,
        strengths
    )

    roadmap_data = result["data"]

    # THE FIX: same centralization for readiness -- previously
    # `session['overall_readiness'] = roadmap_data.get('overall_readiness', 80)`
    # duplicated its default inline, separately from api_coach_chat()'s
    # own inline default below.
    save_overall_readiness(roadmap_data.get('overall_readiness', get_overall_readiness()))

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

    profile = get_candidate_profile()
    readiness = get_overall_readiness()

    reply = chat_with_coach(profile['target_role'], readiness, user_message.strip())
    return jsonify({"status": "success", "reply": reply})

