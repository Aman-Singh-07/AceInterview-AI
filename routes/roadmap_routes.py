from flask import Blueprint, render_template, request, jsonify, session
from agents.roadmap_agent import generate_personalized_roadmap, chat_with_coach

roadmap_bp = Blueprint('roadmap', __name__)

@roadmap_bp.route('/roadmap', methods=['GET'])
def roadmap_page():
    """Renders the main roadmap dashboard."""
    return render_template('roadmap.html')

@roadmap_bp.route('/api/roadmap/generate', methods=['GET'])
def api_generate_roadmap():
    """Pulls session data and triggers the AI roadmap generation."""
    
    # Retrieve data from previous milestones, with safe defaults
    role = session.get('target_role', 'AI Engineer')
    ats = session.get('ats_score', 75)
    interview = session.get('interview_score', 80)
    
    last_review = session.get('last_review', {})
    coding = last_review.get('total_score', 85)
    
    # In a full app, pull missing skills/strengths from the resume analysis session
    missing = "Docker, CI/CD, System Design"
    strengths = "Python, Java, Data Structures"
    
    roadmap_data = generate_personalized_roadmap(role, ats, interview, coding, missing, strengths)
    
    # Save readiness for the chat coach
    session['overall_readiness'] = roadmap_data.get('overall_readiness', 80)
    
    return jsonify({"status": "success", "data": roadmap_data})

@roadmap_bp.route('/api/roadmap/chat', methods=['POST'])
def api_coach_chat():
    """Handles the interactive Q&A feature."""
    data = request.json
    user_message = data.get('message', '')
    
    role = session.get('target_role', 'AI Engineer')
    readiness = session.get('overall_readiness', 80)
    
    reply = chat_with_coach(role, readiness, user_message)
    return jsonify({"status": "success", "reply": reply})
@roadmap_bp.route('/report', methods=['GET'])

def generate_report():
    """Renders a printable report summarizing all candidate scores."""
    report_data = {
        "role": session.get('target_role', 'AI Engineer'),
        "ats_score": session.get('ats_score', 0),
        "interview_score": session.get('interview_score', 0),
        "coding_score": session.get('last_review', {}).get('total_score', 0),
        "readiness": session.get('overall_readiness', 0),
    }
    return render_template('report.html', data=report_data)