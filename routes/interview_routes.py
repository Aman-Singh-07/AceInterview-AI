from flask import Blueprint, render_template, request, jsonify, session
from agents.interview_agent import generate_interview_questions
from agents.interview_evaluator import evaluate_answer
from utils.session_manager import get_skills_summary, save_interview_score

interview_bp = Blueprint('interview', __name__)


@interview_bp.route('/interview', methods=['GET'])
def render_interview_page():
    """Renders the interview setup and chat UI, displaying the
    candidate's real target role from their resume analysis for
    pipeline continuity."""
    target_role = session.get('target_role', 'Software Engineer')
    return render_template('interview.html', target_role=target_role)


@interview_bp.route('/api/interview/start', methods=['POST'])
def start_interview():
    """Initializes the interview session and generates questions."""
    data = request.json or {}
    # THE FIX: fall back to the candidate's real target_role from the
    # resume analysis (session) instead of always defaulting blindly.
    job_role = data.get('role') or session.get('target_role', 'Software Engineer')
    interview_type = data.get('type', 'Technical')
    difficulty = data.get('difficulty', 'Medium')
    num_questions = int(data.get('num_questions', 5))

    # THE FIX: pull the candidate's REAL detected/missing skills from the
    # resume analysis instead of hardcoded placeholders ("Python, Java, SQL").
    skills, missing_skills = get_skills_summary()

    result = generate_interview_questions(
        job_role, interview_type, difficulty, num_questions,
        skills=skills, missing_skills=missing_skills
    )

    if result['status'] == 'error':
        return jsonify(result), 500

    # Store questions and progress in Flask Session
    session['interview_questions'] = result['data']
    session['current_q_index'] = 0
    session['interview_results'] = []

    return jsonify({
        "status": "success",
        "first_question": result['data'][0]['question'],
        "total_questions": len(result['data'])
    })


@interview_bp.route('/api/interview/answer', methods=['POST'])
def submit_answer():
    """Evaluates the user's answer and returns the next question."""
    data = request.json
    if not data:
        return jsonify({"status": "error", "message": "Invalid or missing JSON body"}), 400
    user_answer = data.get('answer', '')

    questions = session.get('interview_questions', [])
    current_index = session.get('current_q_index', 0)

    if current_index >= len(questions):
        return jsonify({"status": "error", "message": "Interview already completed."}), 400

    current_question = questions[current_index]['question']

    # Evaluate Answer
    eval_result = evaluate_answer(current_question, user_answer)

    if eval_result['status'] == 'error':
        return jsonify(eval_result), 500

    feedback = eval_result['data']

    # Save results to session
    results = session.get('interview_results', [])
    results.append({"question": current_question, "answer": user_answer, "feedback": feedback})
    session['interview_results'] = results

    # Advance to next question
    session['current_q_index'] += 1
    next_index = session['current_q_index']

    is_complete = next_index >= len(questions)
    next_question = questions[next_index]['question'] if not is_complete else None

    # THE FIX: when the interview finishes, aggregate the per-answer
    # scores into a single overall interview_score and persist it, so the
    # Roadmap and Report stages reflect this candidate's REAL performance
    # instead of the resume-predicted baseline.
    if is_complete:
        _finalize_interview_score(results)

    return jsonify({
        "status": "success",
        "feedback": feedback,
        "next_question": next_question,
        "is_complete": is_complete,
        "current_progress": next_index + 1
    })


def _finalize_interview_score(results):
    """
    Averages the per-answer scores (each on a 0-10 scale from Granite's
    evaluation) into a single 0-100 interview_score and saves it via the
    session_manager, so it overwrites the resume-predicted baseline.
    """
    scores = []
    for entry in results:
        raw_score = entry.get('feedback', {}).get('score', 0)
        try:
            scores.append(float(raw_score))
        except (TypeError, ValueError):
            continue

    if scores:
        average_out_of_10 = sum(scores) / len(scores)
        interview_score_percent = round(average_out_of_10 * 10)
    else:
        interview_score_percent = 0

    save_interview_score(interview_score_percent)