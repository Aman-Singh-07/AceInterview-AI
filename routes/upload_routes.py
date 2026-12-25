import os
import threading
from flask import Blueprint, render_template, request, jsonify, current_app, session
from utils.file_validator import (
    validate_file,
    generate_secure_filename,
    resolve_safe_resume_path,
)
from services.resume_service import run_dashboard_analysis
from utils.job_manager import JobManager
from utils.session_manager import (
    save_resume_analysis,
    is_resume_already_analyzed,
    get_full_resume_profile,
    clear_pipeline_state,
    check_session_expiration,
    register_uploaded_resume,
    owns_resume_file,
    get_or_create_job_owner_token,
    register_active_job,
    owns_job,
)

# Create Blueprint
upload_bp = Blueprint('upload', __name__)
from extensions import limiter


def _normalize_role(raw_role, default='Software Engineer'):
    """Validates and normalizes target role strings (<= 100 chars)."""
    if raw_role is None:
        return default, None
    if not isinstance(raw_role, str):
        return None, "Target role must be a string."
    cleaned = raw_role.strip()
    if not cleaned:
        return default, None
    if len(cleaned) > 100:
        return None, "Target role must be 100 characters or fewer."
    return cleaned, None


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
    target_role, role_err = _normalize_role(request.form.get('role'))
    if role_err:
        return jsonify({'status': 'error', 'message': role_err}), 400

    # 1. Validate File (extension, size, PDF header, PDF structure) BEFORE clearing session state
    is_valid, error_message = validate_file(file)
    if not is_valid:
        return jsonify({'status': 'error', 'message': error_message}), 400

    # Clear stale data from previous pipeline runs only after confirming valid PDF
    clear_pipeline_state()

    # 2. Secure and Save within canonical resumes directory
    try:
        safe_filename = generate_secure_filename(file.filename)
        resume_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'resumes')
        os.makedirs(resume_dir, exist_ok=True)

        safe_filepath = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], safe_filename)
        if not safe_filepath:
            return jsonify({'status': 'error', 'message': 'Invalid target file path.'}), 400

        file.save(safe_filepath)
        register_uploaded_resume(safe_filename, target_role)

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
    from flask import flash, redirect
    filename = request.args.get('filename')
    raw_role = request.args.get('role')
    force_refresh = request.args.get('refresh') == '1'

    check_session_expiration()

    if not filename:
        session_filename = session.get('analyzed_filename') or session.get('uploaded_filename')
        if session_filename:
            filename = session_filename
            if not raw_role:
                raw_role = session.get('target_role')
        else:
            flash("Please upload and analyze your resume first.", "warning")
            return redirect('/upload')

    role, role_err = _normalize_role(raw_role)

    if role_err:
        return render_template('errors/message.html', code=400, title="Invalid Role", message=role_err), 400

    safe_filepath = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], filename)
    if not safe_filepath:
        return render_template('errors/message.html', code=400, title="Invalid Resume Link", message="The resume identifier is invalid. Please upload your PDF again."), 400

    if not owns_resume_file(filename) and not is_resume_already_analyzed(filename, role):
        return render_template('errors/message.html', code=403, title="Access Denied", message="This resume does not belong to your current session. Please upload your own PDF."), 403

    if not force_refresh and is_resume_already_analyzed(filename, role):
        cached_data = get_full_resume_profile()
        return render_template('dashboard.html', data=cached_data)

    if not os.path.isfile(safe_filepath):
        return render_template('errors/message.html', code=404, title="Resume Expired or Missing", message="For privacy, temporary PDF files are removed after analysis. Please upload your PDF again to run a fresh analysis."), 404

    # Render loading state. The JS will call /api/dashboard/start
    return render_template('dashboard.html', data=None, filename=filename, role=role)


@upload_bp.route('/api/dashboard/start', methods=['POST'])
@limiter.limit("5 per minute")
def api_dashboard_start():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'status': 'error', 'message': 'Invalid or missing JSON object.'}), 400

    filename = data.get('filename')
    if not isinstance(filename, str) or not filename.strip():
        return jsonify({'status': 'error', 'message': 'Invalid or missing filename.'}), 400

    role, role_err = _normalize_role(data.get('role'))
    if role_err:
        return jsonify({'status': 'error', 'message': role_err}), 400

    safe_filepath = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], filename)
    if not safe_filepath:
        return jsonify({'status': 'error', 'message': 'Invalid filename.'}), 400

    if not owns_resume_file(filename):
        return jsonify({'status': 'error', 'message': 'Unauthorized access to resume.'}), 403

    # Prevent duplicate background jobs if one is already running for this file & role
    existing_job_id = session.get('active_job_id')
    if existing_job_id:
        existing_job = JobManager.get_job(existing_job_id)
        if (
            existing_job
            and existing_job.get('status') in ('queued', 'running')
            and existing_job.get('filename') == filename
            and existing_job.get('role') == role
        ):
            return jsonify({"status": "success", "job_id": existing_job_id})

    if not os.path.isfile(safe_filepath):
        return jsonify({'status': 'error', 'message': 'File not found'}), 404

    owner_token = get_or_create_job_owner_token()
    job_id = JobManager.create_job(filename=filename, role=role, owner_token=owner_token)
    register_active_job(job_id)

    thread = threading.Thread(
        target=run_dashboard_analysis,
        args=(current_app._get_current_object(), safe_filepath, role, job_id, filename)
    )
    thread.start()

    return jsonify({"status": "success", "job_id": job_id})


@upload_bp.route('/api/dashboard/status/<job_id>', methods=['GET'])
@limiter.limit("60 per minute; 600 per hour", override_defaults=True)
def api_dashboard_status(job_id):
    if not JobManager.is_valid_job_id(job_id):
        return jsonify({"status": "error", "message": "Invalid job ID."}), 400

    if not owns_job(job_id):
        return jsonify({"status": "error", "message": "Unauthorized access to job."}), 403

    job_data = JobManager.get_job(job_id)
    if not job_data:
        return jsonify({"status": "error", "message": "Job not found"}), 404

    if (
        job_data.get('owner_token') != session.get('job_owner_token')
        or job_data.get('filename') != session.get('uploaded_filename')
    ):
        return jsonify({"status": "error", "message": "Unauthorized access to job."}), 403

    if job_data.get('status') == 'failed':
        session['resume_status'] = 'failed'
        session.modified = True

    if job_data.get('status') == 'completed' and not is_resume_already_analyzed(
        job_data.get('filename'), job_data.get('role')
    ):
        save_resume_analysis(job_data['data'], job_data['role'], filename=job_data['filename'])

    public_job = {k: v for k, v in job_data.items() if k != 'owner_token'}
    return jsonify(public_job)