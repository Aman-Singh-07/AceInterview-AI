import os
from flask import Blueprint, render_template, request, jsonify, current_app
from utils.file_validator import validate_file, generate_secure_filename
from services.resume_service import run_dashboard_analysis
from utils.session_manager import (
    save_resume_analysis,
    is_resume_already_analyzed,
    get_full_resume_profile,
)

# Create Blueprint
upload_bp = Blueprint('upload', __name__)
from extensions import limiter


@upload_bp.route('/upload', methods=['GET'])
def render_upload_page():
    """Renders the frontend upload interface."""
    return render_template('upload.html')


@upload_bp.route('/api/upload', methods=['POST'])
@limiter.limit("5 per minute")
def handle_upload():
    """Handles the AJAX file upload securely."""
    if 'resume' not in request.files:
        return jsonify({'status': 'error', 'message': 'No file part found.'}), 400

    file = request.files['resume']
    target_role = request.form.get('role', 'Software Engineer')

    # THE FIX: Clear any stale data from previous pipeline runs
    from utils.session_manager import clear_pipeline_state
    clear_pipeline_state()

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


import threading
from utils.job_manager import JobManager

@upload_bp.route('/dashboard', methods=['GET'])
def render_dashboard():
    filename = request.args.get('filename')
    role = request.args.get('role', 'Software Engineer')
    force_refresh = request.args.get('refresh') == '1'

    from utils.session_manager import check_session_expiration
    check_session_expiration()

    if not filename:
        return "Error: No filename provided.", 400

    if not force_refresh and is_resume_already_analyzed(filename, role):
        cached_data = get_full_resume_profile()
        return render_template('dashboard.html', data=cached_data)

    filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], 'resumes', filename)
    if not os.path.exists(filepath):
        return "Error: Resume file not found on the server.", 404

    # Render loading state. The JS will call /api/dashboard/start
    return render_template('dashboard.html', data=None, filename=filename, role=role)

@upload_bp.route('/api/dashboard/start', methods=['POST'])
@limiter.limit("5 per minute")
def api_dashboard_start():
    data = request.json
    filename = data.get('filename')
    role = data.get('role', 'Software Engineer')
    
    filepath = os.path.join(current_app.config['UPLOAD_FOLDER'], 'resumes', filename)
    if not os.path.exists(filepath):
        return jsonify({'status': 'error', 'message': 'File not found'}), 404
        
    job_id = JobManager.create_job()
        
    thread = threading.Thread(
        target=run_dashboard_analysis, 
        args=(current_app._get_current_object(), filepath, role, job_id, filename)
    )
    thread.start()
    
    return jsonify({"status": "success", "job_id": job_id})

@upload_bp.route('/api/dashboard/status/<job_id>', methods=['GET'])
def api_dashboard_status(job_id):
    job_data = JobManager.get_job(job_id)
    if not job_data:
        return jsonify({"status": "error", "message": "Job not found"}), 404
        
    if job_data.get('status') == 'completed':
        save_resume_analysis(job_data['data'], job_data['role'], filename=job_data['filename'])
        
    return jsonify(job_data)