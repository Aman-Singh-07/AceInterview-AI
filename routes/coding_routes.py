from flask import Blueprint, render_template, request, jsonify, session
from agents.coding.coding_agent import generate_coding_problem
from agents.coding.code_review import review_code
from utils.session_manager import get_skills_summary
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
    data = request.json or {}
    role = str(data.get('role') or session.get('target_role', 'Software Engineer'))[:100]
    difficulty = str(data.get('difficulty', 'Medium'))
    if difficulty not in {'Easy', 'Medium', 'Hard'}:
        difficulty = 'Medium'

    # THE FIX: pull the candidate's REAL detected/missing skills from the
    # resume analysis instead of hardcoded placeholders ("Docker, AWS").
    skills, missing = get_skills_summary()

    result = generate_coding_problem(role, skills, missing, difficulty)

    if result['status'] == 'success':
        session['active_problem'] = result['data']
        return jsonify(result)
    return jsonify({"status": "error", "message": "Failed to generate problem"}), 500


@coding_bp.route('/api/coding/submit', methods=['POST'])
@limiter.limit("5 per minute")
def api_submit_code():
    data = request.json
    if not data:
        return jsonify({"status": "error", "message": "Invalid or missing JSON body"}), 400
    code = str(data.get('code', ''))[:10000]

    problem = session.get('active_problem', {})
    title = problem.get('title', 'Unknown Problem')
    desc = problem.get('problem', 'No description available.')

    review_result = review_code(title, desc, code)

    if review_result['status'] == 'success':
        # Store for the results page
        session['last_review'] = review_result['data']
        session['last_code'] = code
        return jsonify({"status": "success", "redirect": "/coding/result"})

    return jsonify({"status": "error", "message": "Failed to evaluate code"}), 500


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