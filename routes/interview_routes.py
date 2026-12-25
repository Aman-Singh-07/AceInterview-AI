from flask import Blueprint, render_template, request, jsonify, session, redirect, flash
from agents.interview.interview_agent import generate_interview_questions
from agents.interview.interview_evaluator import evaluate_answer
from utils.session_manager import (
    get_skills_summary,
    get_stage_access,
    get_workflow_state,
    get_unscored_interview_indices,
    finalize_interview_score,
    start_interview_session,
    mark_interview_failed,
    try_session_submission_lock,
)

interview_bp = Blueprint('interview', __name__)
from extensions import limiter


def _interview_locked_json(redirect_url, reason):
    return jsonify({
        "status": "error",
        "code": "prerequisite_required",
        "message": reason,
        "redirect": redirect_url,
    }), 403


@interview_bp.route('/interview', methods=['GET'])
def render_interview_page():
    """Renders the interview setup and chat UI once resume analysis is complete."""
    allowed, redirect_url, reason = get_stage_access('interview')
    if not allowed:
        flash(reason, "prereq_interview")
        return redirect(redirect_url)

    target_role = session.get('target_role', 'Software Engineer')
    return render_template('interview.html', target_role=target_role)


@interview_bp.route('/api/interview/start', methods=['POST'])
@limiter.limit("5 per minute")
def start_interview():
    """Initializes the interview session and generates questions."""
    allowed, redirect_url, reason = get_stage_access('interview')
    if not allowed:
        return _interview_locked_json(redirect_url, reason)

    raw_body = request.get_data()
    data = request.get_json(silent=True)
    if (raw_body and data is None) or (data is not None and not isinstance(data, dict)):
        return jsonify({"status": "error", "message": "Invalid JSON object."}), 400
    data = data or {}

    raw_role = data.get('role')
    if raw_role is not None:
        if not isinstance(raw_role, str) or len(raw_role.strip()) > 100:
            return jsonify({"status": "error", "message": "Invalid target role."}), 400
        job_role = raw_role.strip() or session.get('target_role', 'Software Engineer')
    else:
        job_role = str(session.get('target_role', 'Software Engineer'))[:100]

    interview_type = data.get('type', 'Technical')
    if not isinstance(interview_type, str) or interview_type not in {'HR', 'Technical', 'Mixed'}:
        return jsonify({"status": "error", "message": "Invalid interview type. Must be HR, Technical, or Mixed."}), 400

    difficulty = data.get('difficulty', 'Medium')
    if not isinstance(difficulty, str) or difficulty not in {'Easy', 'Medium', 'Hard'}:
        return jsonify({"status": "error", "message": "Invalid difficulty. Must be Easy, Medium, or Hard."}), 400

    raw_count = data.get('num_questions', 5)
    if isinstance(raw_count, bool):
        return jsonify({"status": "error", "message": "Invalid num_questions."}), 400
    try:
        num_questions = int(raw_count)
    except (ValueError, TypeError):
        return jsonify({"status": "error", "message": "num_questions must be an integer."}), 400
    if not (1 <= num_questions <= 20):
        return jsonify({"status": "error", "message": "num_questions must be between 1 and 20."}), 400

    # Pull the candidate's REAL detected/missing skills from the resume analysis.
    skills, missing_skills = get_skills_summary()

    result = generate_interview_questions(
        job_role, interview_type, difficulty, num_questions,
        skills=skills, missing_skills=missing_skills
    )

    if result['status'] == 'error' or not result.get('data') or not isinstance(result['data'], list):
        mark_interview_failed()
        return jsonify({
            "status": "error",
            "message": result.get('message') or "Unable to generate interview questions right now. Please try again."
        }), 503

    # Store questions and progress in Flask Session and reset prior interview score
    start_interview_session(result['data'])

    return jsonify({
        "status": "success",
        "first_question": result['data'][0]['question'],
        "total_questions": len(result['data']),
        "is_fallback": bool(result.get('is_fallback', False)),
        "is_partial": bool(result.get('is_partial', False)),
    })


@interview_bp.route('/api/interview/answer', methods=['POST'])
@limiter.limit("30 per minute; 180 per hour", override_defaults=True)
def submit_answer():
    """Evaluates the user's answer and returns the next question."""
    allowed, redirect_url, reason = get_stage_access('interview')
    if not allowed:
        return _interview_locked_json(redirect_url, reason)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object"}), 400

    user_answer = data.get('answer')
    if not isinstance(user_answer, str):
        return jsonify({"status": "error", "message": "Answer must be a string."}), 400
    if len(user_answer) > 10000:
        return jsonify({"status": "error", "message": "Answer exceeds maximum length of 10000 characters."}), 400

    with try_session_submission_lock('interview_answer') as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "An answer evaluation is already in progress. Please wait."
            }), 409

        questions = session.get('interview_questions', [])
        current_index = session.get('current_q_index', 0)

        if not questions or current_index >= len(questions):
            return jsonify({"status": "error", "message": "Interview already completed."}), 400

        # Prevent accidental duplicate submissions when question_index is supplied by UI
        if 'question_index' in data and data.get('question_index') is not None:
            raw_q_idx = data.get('question_index')
            if isinstance(raw_q_idx, bool):
                return jsonify({"status": "error", "message": "Invalid question_index."}), 400
            try:
                q_idx = int(raw_q_idx)
            except (TypeError, ValueError):
                return jsonify({"status": "error", "message": "Invalid question_index."}), 400
            if q_idx != current_index:
                return jsonify({
                    "status": "error",
                    "message": "Duplicate or out-of-order submission for this question."
                }), 409

        current_question = questions[current_index]['question']

        # Evaluate Answer — preserve in_progress session state if evaluation fails transiently
        eval_result = evaluate_answer(current_question, user_answer)

        if eval_result['status'] == 'error':
            return jsonify({
                "status": "error",
                "message": eval_result.get('message') or "AI evaluation service is temporarily unavailable. Please retry submitting your answer."
            }), 503

        feedback = dict(eval_result['data'])
        is_fallback = bool(eval_result.get('is_fallback', False))
        is_partial = bool(eval_result.get('is_partial', False))
        score_is_fallback = bool(eval_result.get('score_is_fallback', False))
        feedback['is_fallback'] = is_fallback
        feedback['is_partial'] = is_partial
        feedback['score_is_fallback'] = score_is_fallback
        feedback['quality'] = eval_result.get('quality', 'valid')

        # Save results to session
        results = session.get('interview_results', [])
        results.append({
            "question": current_question,
            "answer": user_answer,
            "feedback": feedback,
            "is_fallback": is_fallback,
            "is_partial": is_partial,
            "score_is_fallback": score_is_fallback,
        })
        session['interview_results'] = results

        # Advance to next question
        session['current_q_index'] += 1
        next_index = session['current_q_index']

        is_complete = next_index >= len(questions)
        next_question = questions[next_index]['question'] if not is_complete else None

        if is_complete:
            finalize_interview_score(results)
            wf = get_workflow_state()
            unscored_indices = get_unscored_interview_indices()
            workflow_payload = {
                "coding_completed": wf["coding_completed"],
                "roadmap_unlocked": wf["roadmap_unlocked"],
                "report_unlocked": wf["report_unlocked"],
                "coach_unlocked": wf["coach_unlocked"],
                "next_action": wf["next_action"],
                "lock_reasons": wf["lock_reasons"],
            }
        else:
            workflow_payload = None
            unscored_indices = []

        return jsonify({
            "status": "success",
            "feedback": feedback,
            "next_question": next_question,
            "is_complete": is_complete,
            "current_progress": next_index + 1,
            "question_index": next_index,
            "is_fallback": is_fallback,
            "is_partial": is_partial,
            "overall_interview_score": session.get('interview_score') if is_complete else None,
            "interview_status": session.get('interview_status') if is_complete else 'in_progress',
            "interview_scored_count": session.get('interview_scored_count') if is_complete else None,
            "interview_unscored_count": session.get('interview_unscored_count', 0) if is_complete else 0,
            "interview_partial_average": session.get('interview_partial_average') if is_complete else None,
            "unscored_indices": unscored_indices,
            "workflow": workflow_payload,
        })


@interview_bp.route('/api/interview/retry-question', methods=['POST'])
@limiter.limit("10 per minute")
def retry_unscored_question():
    """Re-evaluates a single failed/fallback interview entry while preserving valid scores."""
    allowed, redirect_url, reason = get_stage_access('interview')
    if not allowed:
        return _interview_locked_json(redirect_url, reason)

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid or missing JSON object."}), 400

    raw_idx = data.get('question_index')
    if isinstance(raw_idx, bool) or raw_idx is None:
        return jsonify({"status": "error", "message": "Missing or invalid question_index."}), 400
    try:
        q_idx = int(raw_idx)
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "Invalid question_index."}), 400

    with try_session_submission_lock('interview_answer') as acquired:
        if not acquired:
            return jsonify({
                "status": "error",
                "message": "An answer evaluation is already in progress. Please wait."
            }), 409

        results = session.get('interview_results') or []
        if not (0 <= q_idx < len(results)):
            return jsonify({"status": "error", "message": "Question index out of range."}), 400

        unscored_indices = get_unscored_interview_indices()
        if q_idx not in unscored_indices:
            return jsonify({
                "status": "error",
                "message": "This question already has a valid official evaluation and cannot be overwritten."
            }), 409

        entry = dict(results[q_idx])
        question_text = entry.get('question', '')
        raw_answer = data.get('answer')
        if raw_answer is not None:
            if not isinstance(raw_answer, str) or len(raw_answer) > 10000:
                return jsonify({"status": "error", "message": "Invalid answer payload."}), 400
            answer_text = raw_answer
        else:
            answer_text = str(entry.get('answer', ''))

        eval_result = evaluate_answer(question_text, answer_text)
        if eval_result['status'] == 'error':
            return jsonify({
                "status": "error",
                "message": eval_result.get('message') or "AI evaluation service is temporarily unavailable. Please try again."
            }), 503

        feedback = dict(eval_result['data'])
        is_fallback = bool(eval_result.get('is_fallback', False))
        is_partial = bool(eval_result.get('is_partial', False))
        score_is_fallback = bool(eval_result.get('score_is_fallback', False))
        feedback['is_fallback'] = is_fallback
        feedback['is_partial'] = is_partial
        feedback['score_is_fallback'] = score_is_fallback
        feedback['quality'] = eval_result.get('quality', 'valid')

        results[q_idx] = {
            "question": question_text,
            "answer": answer_text,
            "feedback": feedback,
            "is_fallback": is_fallback,
            "is_partial": is_partial,
            "score_is_fallback": score_is_fallback,
        }
        session['interview_results'] = results
        finalize_interview_score(results)
        wf = get_workflow_state()

        return jsonify({
            "status": "success",
            "question_index": q_idx,
            "feedback": feedback,
            "is_fallback": is_fallback,
            "is_partial": is_partial,
            "overall_interview_score": session.get('interview_score'),
            "interview_status": session.get('interview_status'),
            "interview_scored_count": session.get('interview_scored_count'),
            "interview_unscored_count": session.get('interview_unscored_count', 0),
            "interview_partial_average": session.get('interview_partial_average'),
            "unscored_indices": get_unscored_interview_indices(),
            "workflow": {
                "coding_completed": wf["coding_completed"],
                "roadmap_unlocked": wf["roadmap_unlocked"],
                "report_unlocked": wf["report_unlocked"],
                "coach_unlocked": wf["coach_unlocked"],
                "next_action": wf["next_action"],
                "lock_reasons": wf["lock_reasons"],
            },
        })