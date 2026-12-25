from flask import Blueprint, render_template, request, jsonify, session, redirect, flash
from agents.coding.coding_agent import generate_coding_problem
from agents.coding.code_review import review_code
from utils.session_manager import (
    get_skills_summary,
    get_stage_access,
    start_coding_session,
    save_coding_result,
    mark_coding_failed,
    try_session_submission_lock,
)
from schemas.fallback_defaults import FALLBACK_REVIEW

coding_bp = Blueprint('coding', __name__)
from extensions import limiter


def _coding_locked_json(redirect_url, reason):
    return jsonify({
        "status": "error",
        "code": "prerequisite_required",
        "message": reason,
        "redirect": redirect_url,
    }), 403


@coding_bp.route('/coding', methods=['GET'])
def coding_setup():
    """Renders the coding challenge setup once resume analysis is complete."""
    allowed, redirect_url, reason = get_stage_access('coding')
    if not allowed:
        flash(reason, "prereq_coding")
        return redirect(redirect_url)

    target_role = session.get('target_role', 'Software Engineer')
    return render_template('coding.html', target_role=target_role)


@coding_bp.route('/api/coding/generate', methods=['POST'])
@limiter.limit("5 per minute")
def api_generate_coding():
    allowed, redirect_url, reason = get_stage_access('coding')
    if not allowed:
        return _coding_locked_json(redirect_url, reason)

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
    return jsonify({
        "status": "error",
        "message": result.get('message') or "Failed to generate coding problem. Please try again."
    }), 503


SUPPORTED_LANGUAGES = {
    'python': 'Python',
    'java': 'Java',
    'cpp': 'C++',
    'javascript': 'JavaScript',
}


@coding_bp.route('/api/coding/submit', methods=['POST'])
@limiter.limit("5 per minute")
def api_submit_code():
    allowed, redirect_url, reason = get_stage_access('coding')
    if not allowed:
        return _coding_locked_json(redirect_url, reason)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object"}), 400

    code = data.get('code')
    if not isinstance(code, str) or not code.strip():
        return jsonify({"status": "error", "message": "Code submission must be a non-empty string."}), 400
    if len(code) > 10000:
        return jsonify({"status": "error", "message": "Code submission exceeds 10000 characters."}), 400

    raw_lang = data.get('language', 'python')
    if not isinstance(raw_lang, str) or raw_lang.strip().lower() not in SUPPORTED_LANGUAGES:
        return jsonify({
            "status": "error",
            "message": "Unsupported programming language. Must be python, java, cpp, or javascript."
        }), 400
    language_label = SUPPORTED_LANGUAGES[raw_lang.strip().lower()]

    with try_session_submission_lock('coding_submit') as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "A code review is already in progress. Please wait."
            }), 409

        # Prevent accidental duplicate submission of an already-scored identical solution
        if (
            session.get('coding_status') == 'completed'
            and not session.get('coding_is_partial')
            and session.get('last_code') == code
            and session.get('last_language', 'Python') == language_label
        ):
            return jsonify({
                "status": "error",
                "message": "This solution was already reviewed. Modify your code or generate a new problem to submit again."
            }), 409

        problem = session.get('active_problem', {})
        title = problem.get('title', 'Unknown Problem')
        desc = problem.get('problem', 'No description available.')
        examples = problem.get('examples') if isinstance(problem.get('examples'), list) else []
        constraints = problem.get('constraints') if isinstance(problem.get('constraints'), list) else []
        desc_parts = [desc]
        if examples:
            desc_parts.append("Examples:\n" + "\n".join(f"- {e}" for e in examples))
        if constraints:
            desc_parts.append("Constraints:\n" + "\n".join(f"- {c}" for c in constraints))
        full_problem_desc = "\n\n".join(desc_parts)

        review_result = review_code(title, full_problem_desc, code, language=language_label)

        if review_result['status'] == 'success':
            is_fallback = bool(review_result.get('is_fallback', False))
            is_partial = bool(review_result.get('is_partial', False))
            score_is_fallback = bool(review_result.get('score_is_fallback', False))
            session['last_language'] = language_label
            save_coding_result(
                review_result['data'],
                code,
                is_fallback=is_fallback,
                is_partial=is_partial,
                score_is_fallback=score_is_fallback,
            )
            return jsonify({"status": "success", "redirect": "/coding/result"})

        mark_coding_failed()
        return jsonify({
            "status": "error",
            "message": review_result.get('message') or "Failed to evaluate code. Please try again."
        }), 503


@coding_bp.route('/coding/result', methods=['GET'])
def coding_result():
    allowed, redirect_url, reason = get_stage_access('coding')
    if not allowed:
        flash(reason, "prereq_coding")
        return redirect(redirect_url)

    if 'last_review' not in session:
        flash("Please complete a coding challenge before viewing results.", "warning")
        return redirect('/coding')

    raw_review = session.get('last_review')

    if not raw_review or not isinstance(raw_review, dict):
        raw_review = {}

    from utils.json_cleaner import merge_with_fallback_meta
    safe_review, _, fallback_missing = merge_with_fallback_meta(raw_review, FALLBACK_REVIEW)
    prior_missing = raw_review.get('missing_fields') if isinstance(raw_review.get('missing_fields'), list) else []
    safe_review['missing_fields'] = list(dict.fromkeys(list(prior_missing) + list(fallback_missing)))

    problem = session.get('active_problem', {})
    return render_template('coding_result.html', review=safe_review, problem=problem)