from flask import Blueprint, render_template, request, jsonify, session
from agents.coding.coding_agent import generate_coding_problem
from agents.coding.code_review import review_code
from utils.session_manager import (
    get_skills_summary,
    start_coding_session,
    save_coding_result,
    mark_coding_failed,
)
from schemas.fallback_defaults import FALLBACK_REVIEW

coding_bp = Blueprint('coding', __name__)
from extensions import limiter


@coding_bp.route('/coding', methods=['GET'])
def coding_setup():
    """Renders the coding challenge setup, pre-filling the target role
    from the candidate's resume analysis instead of a hardcoded default."""
    target_role = session.get('target_role', 'Software Engineer')
    return render_template('coding.html', target_role=target_role)


@coding_bp.route('/api/coding/generate', methods=['POST'])
@limiter.limit("5 per minute")
def api_generate_coding():
    raw_body = request.get_data()
    data = request.get_json(silent=True)
    if (raw_body and data is None) or (data is not None and not isinstance(data, dict)):
        return jsonify({"status": "error", "message": "Invalid JSON object."}), 400
    data = data or {}

    raw_role = data.get('role')
    if raw_role is not None:
        if not isinstance(raw_role, str) or len(raw_role.strip()) > 100:
            return jsonify({"status": "error", "message": "Invalid target role."}), 400
        role = raw_role.strip() or session.get('target_role', 'Software Engineer')
    else:
        role = str(session.get('target_role', 'Software Engineer'))[:100]

    difficulty = data.get('difficulty', 'Medium')
    if not isinstance(difficulty, str) or difficulty not in {'Easy', 'Medium', 'Hard'}:
        return jsonify({"status": "error", "message": "Invalid difficulty. Must be Easy, Medium, or Hard."}), 400

    # Pull the candidate's REAL detected/missing skills from the resume analysis.
    skills, missing = get_skills_summary()

    result = generate_coding_problem(role, skills, missing, difficulty)

    if result['status'] == 'success':
        start_coding_session(result['data'])
        return jsonify(result)
    mark_coding_failed()
    return jsonify({"status": "error", "message": "Failed to generate coding problem. Please try again."}), 503


@coding_bp.route('/api/coding/submit', methods=['POST'])
@limiter.limit("5 per minute")
def api_submit_code():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object"}), 400

    code = data.get('code')
    if not isinstance(code, str) or not code.strip():
        return jsonify({"status": "error", "message": "Code submission must be a non-empty string."}), 400
    if len(code) > 10000:
        return jsonify({"status": "error", "message": "Code submission exceeds 10000 characters."}), 400

    problem = session.get('active_problem', {})
    title = problem.get('title', 'Unknown Problem')
    desc = problem.get('problem', 'No description available.')

    review_result = review_code(title, desc, code)

    if review_result['status'] == 'success':
        is_fallback = bool(review_result.get('is_fallback', False))
        is_partial = bool(review_result.get('is_partial', False))
        save_coding_result(
            review_result['data'],
            code,
            is_fallback=is_fallback,
            is_partial=is_partial,
        )
        return jsonify({"status": "success", "redirect": "/coding/result"})

    mark_coding_failed()
    return jsonify({"status": "error", "message": "Failed to evaluate code. Please try again."}), 503


@coding_bp.route('/coding/result', methods=['GET'])
def coding_result():
    from flask import redirect, flash
    
    if 'last_review' not in session:
        flash("Please complete a coding challenge before viewing results.", "warning")
        return redirect('/coding')

    raw_review = session.get('last_review')

    if not raw_review or not isinstance(raw_review, dict):
        raw_review = {}

    from utils.json_cleaner import merge_with_fallback
    safe_review = merge_with_fallback(raw_review, FALLBACK_REVIEW)

    problem = session.get('active_problem', {})
    return render_template('coding_result.html', review=safe_review, problem=problem)