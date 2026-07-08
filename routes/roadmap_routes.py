from flask import Blueprint, render_template, request, jsonify
from agents.roadmap_agent import generate_personalized_roadmap, chat_with_coach
from utils.session_manager import (
    get_candidate_profile,
    get_coding_score,
    save_coding_score,
    get_overall_readiness,
    save_overall_readiness,
)

roadmap_bp = Blueprint('roadmap', __name__)


@roadmap_bp.route('/roadmap', methods=['GET'])
def roadmap_page():
    """Renders the main roadmap dashboard."""
    return render_template('roadmap.html')


@roadmap_bp.route('/api/roadmap/generate', methods=['GET'])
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

    roadmap_data = generate_personalized_roadmap(
        profile['target_role'],
        profile['ats_score'],
        profile['interview_score'],
        coding,
        missing,
        strengths
    )

    # THE FIX: same centralization for readiness -- previously
    # `session['overall_readiness'] = roadmap_data.get('overall_readiness', 80)`
    # duplicated its default inline, separately from api_coach_chat()'s
    # own inline default below.
    save_overall_readiness(roadmap_data.get('overall_readiness', get_overall_readiness()))

    return jsonify({"status": "success", "data": roadmap_data})


@roadmap_bp.route('/api/roadmap/chat', methods=['POST'])
def api_coach_chat():
    """Handles the interactive Q&A feature."""
    data = request.json
    if not data:
        return jsonify({"status": "error", "message": "Invalid or missing JSON body"}), 400
    user_message = data.get('message', '')

    profile = get_candidate_profile()
    readiness = get_overall_readiness()

    reply = chat_with_coach(profile['target_role'], readiness, user_message)
    return jsonify({"status": "success", "reply": reply})


@roadmap_bp.route('/report', methods=['GET'])
def generate_report():
    """Renders a printable report summarizing all REAL candidate scores."""
    profile = get_candidate_profile()

    report_data = {
        "role": profile['target_role'],
        "ats_score": profile['ats_score'],
        "interview_score": profile['interview_score'],
        # THE FIX: was `session.get('coding_score', session.get('last_review', {}).get('total_score', 0))`
        # -- a fallback of 0, independently duplicated from and
        # inconsistent with the 85 used in api_generate_roadmap() above.
        # Both routes now agree because both read through the same
        # get_coding_score() accessor.
        "coding_score": get_coding_score(),
        "readiness": get_overall_readiness(),
    }
    return render_template('report.html', data=report_data)