from flask import Blueprint, render_template, request, jsonify, session
from agents.interview_agent import generate_interview_questions
from agents.interview_evaluator import evaluate_answer

interview_bp = Blueprint('interview', __name__)

@interview_bp.route('/interview', methods=['GET'])
def render_interview_page():
    """Renders the interview setup and chat UI."""
    return render_template('interview.html')

@interview_bp.route('/api/interview/start', methods=['POST'])
def start_interview():
    """Initializes the interview session and generates questions."""
    data = request.json
    job_role = data.get('role', 'Software Engineer')
    interview_type = data.get('type', 'Technical')
    difficulty = data.get('difficulty', 'Medium')
    num_questions = int(data.get('num_questions', 5))
    
    # In a full flow, you would pull skills from the DB/Session. Using placeholders for MVP.
    result = generate_interview_questions(job_role, interview_type, difficulty, num_questions)
    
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
    user_answer = request.json.get('answer', '')
    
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
    
    return jsonify({
        "status": "success",
        "feedback": feedback,
        "next_question": next_question,
        "is_complete": is_complete,
        "current_progress": next_index + 1
    })