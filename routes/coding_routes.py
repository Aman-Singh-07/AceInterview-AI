from flask import Blueprint, render_template, request, jsonify, session
from agents.coding_agent import generate_coding_problem
from agents.code_review import review_code
from utils.session_manager import get_skills_summary

coding_bp = Blueprint('coding', __name__)


@coding_bp.route('/coding', methods=['GET'])
def coding_setup():
    """Renders the coding challenge setup, pre-filling the target role
    from the candidate's resume analysis instead of a hardcoded default."""
    target_role = session.get('target_role', 'Software Engineer')
    return render_template('coding.html', target_role=target_role)


@coding_bp.route('/api/coding/generate', methods=['POST'])
def api_generate_coding():
    data = request.json or {}
    role = data.get('role') or session.get('target_role', 'Software Engineer')
    difficulty = data.get('difficulty', 'Medium')

    # THE FIX: pull the candidate's REAL detected/missing skills from the
    # resume analysis instead of hardcoded placeholders ("Docker, AWS").
    skills, missing = get_skills_summary()

    result = generate_coding_problem(role, skills, missing, difficulty)

    if result['status'] == 'success':
        session['active_problem'] = result['data']
        return jsonify(result)
    return jsonify({"status": "error", "message": "Failed to generate problem"}), 500


@coding_bp.route('/api/coding/submit', methods=['POST'])
def api_submit_code():
    data = request.json
    if not data:
        return jsonify({"status": "error", "message": "Invalid or missing JSON body"}), 400
    code = data.get('code', '')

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

    # Guarantee every key exists for the HTML template
    safe_review = {
        "syntax_score": raw_review.get("syntax_score", 0),
        "logic_score": raw_review.get("logic_score", 0),
        "readability_score": raw_review.get("readability_score", 0),
        "complexity_score": raw_review.get("complexity_score", 0),
        "edge_cases_score": raw_review.get("edge_cases_score", 0),
        "total_score": raw_review.get("total_score", 0),
        "syntax_feedback": raw_review.get("syntax_feedback", "No data available."),
        "logic_feedback": raw_review.get("logic_feedback", "No data available."),
        "readability_feedback": raw_review.get("readability_feedback", "No data available."),
        "time_complexity": raw_review.get("time_complexity", "N/A"),
        "space_complexity": raw_review.get("space_complexity", "N/A"),
        "bugs": raw_review.get("bugs", ["None detected."]),
        "improvements": raw_review.get("improvements", ["None suggested."]),
        "explanation": raw_review.get("explanation", "IBM BOB encountered an error parsing the data.")
    }

    problem = session.get('active_problem', {})
    return render_template('coding_result.html', review=safe_review, problem=problem)