import os
from flask import Blueprint, render_template, request, jsonify, current_app
from utils.file_validator import validate_file, generate_secure_filename
from agents.resume_agent import analyze_resume
from agents.resume_formatter import parse_granite_json
from utils.session_manager import (
    save_resume_analysis,
    is_resume_already_analyzed,
    get_full_resume_profile,
)

# Create Blueprint
upload_bp = Blueprint('upload', __name__)


@upload_bp.route('/upload', methods=['GET'])
def render_upload_page():
    """Renders the frontend upload interface."""
    return render_template('upload.html')


@upload_bp.route('/api/upload', methods=['POST'])
def handle_upload():
    """Handles the AJAX file upload securely."""
    if 'resume' not in request.files:
        return jsonify({'status': 'error', 'message': 'No file part found.'}), 400

    file = request.files['resume']
    target_role = request.form.get('role', 'Software Engineer')

    # 1. Validate File
    is_valid, error_message = validate_file(file)
    if not is_valid:
        return jsonify({'status': 'error', 'message': error_message}), 400

    # 2. Secure and Save
    try:
        safe_filename = generate_secure_filename(file.filename)
        resume_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'resumes')
        os.makedirs(resume_dir, exist_ok=True)

        filepath = os.path.join(resume_dir, safe_filename)
        file.save(filepath)

        # 3. Return Success
        return jsonify({
            'status': 'success',
            'filename': safe_filename,
            'role': target_role,
            'message': 'Resume uploaded successfully. Ready for AI Analysis.'
        }), 200

    except Exception:
        return jsonify({'status': 'error', 'message': 'Internal server error during upload.'}), 500


@upload_bp.route('/dashboard', methods=['GET'])
def render_dashboard():
    """
    Handles IBM Granite AI processing and renders the dashboard.

    THE FIX: previously this called Granite's resume analysis on EVERY
    single request to this route, including a plain page refresh or the
    browser back button -- with no caching at all. The terminal logs
    showed exactly the cost of that: the SAME uploaded resume got
    analyzed twice within five minutes, producing two different (and
    both broken) results, because Granite's output isn't deterministic.
    Now, if this exact (filename, role) pair was already analyzed this
    session, the cached profile is served directly and Granite is never
    called again -- unless the candidate explicitly asks for a fresh
    analysis via ?refresh=1.
    """
    filename = request.args.get('filename')
    role = request.args.get('role', 'Software Engineer')
    force_refresh = request.args.get('refresh') == '1'

    if not filename:
        return "Error: No filename provided.", 400

    if not force_refresh and is_resume_already_analyzed(filename, role):
        cached_data = get_full_resume_profile()
        return render_template('dashboard.html', data=cached_data)

    filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], 'resumes', filename)

    if not os.path.exists(filepath):
        return "Error: Resume file not found on the server.", 404

    # 1. Pass the file to IBM Granite
    analysis_result = analyze_resume(filepath, role)

    if analysis_result['status'] == 'error':
        return f"AI Analysis Failed: {analysis_result['message']}", 500

    # 2. Extract and format the JSON response
    raw_ai_text = analysis_result['data']['raw_markdown']
    formatted_data = parse_granite_json(raw_ai_text)

    # Add the role to the dictionary so the HTML template can display it
    formatted_data['target_role'] = role

    # 3. Persist the real analysis to the session (tagged with this
    #    filename+role) so the Interview, Coding, and Roadmap stages
    #    downstream use THIS candidate's actual data instead of
    #    hardcoded placeholders, AND so a repeat visit to this exact
    #    URL can be served from cache instead of re-calling Granite.
    save_resume_analysis(formatted_data, role, filename=filename)

    # 4. Render the final dashboard with the structured data
    return render_template('dashboard.html', data=formatted_data)