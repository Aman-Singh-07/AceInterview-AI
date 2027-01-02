import os
from flask import Blueprint, render_template, request, jsonify, current_app, session
from agents.clients.granite_client import get_ai_provider_status
from utils.file_validator import (
    validate_file,
    generate_secure_filename,
    resolve_safe_resume_path,
    is_resume_within_retention,
    delete_resume_if_inactive,
    cleanup_abandoned_resumes,
    MAX_FILE_SIZE,
    MAX_UPLOAD_PAGES,
)
from schemas.role_catalog import UPLOAD_ROLE_CHOICES
from schemas.resume_review import (
    apply_resume_fact_review_submission,
    build_reviewed_facts_snapshot,
)
from services.dashboard_presenter import build_dashboard_evidence_view
from services.resume_service import run_dashboard_analysis
from services.role_matcher import MAX_JD_CHARS, normalize_job_description
from utils.job_manager import JobCapacityError, JobManager
from utils.session_manager import (
    save_resume_analysis,
    save_resume_fact_corrections,
    get_resume_fact_corrections,
    is_resume_already_analyzed,
    get_full_resume_profile,
    get_workflow_state,
    get_cleared_browser_storage_manifest,
    has_active_opportunity_session,
    delete_current_session_data,
    clear_pipeline_state,
    check_session_expiration,
    register_uploaded_resume,
    owns_resume_file,
    get_or_create_job_owner_token,
    register_active_job,
    owns_job,
    try_session_submission_lock,
    STATUS_FAILED,
)

# Create Blueprint
upload_bp = Blueprint('upload', __name__)
from extensions import limiter


_VALID_SENIORITIES = {'intern', 'entry_level', 'junior', 'mid_level', 'senior', 'unspecified'}


def _normalize_role(raw_role, default='Software Engineer', raw_custom_role=None):
    """Validates and normalizes target role strings (<= 100 chars), supporting 'Other / Custom'."""
    if raw_role is None:
        return default, None
    if not isinstance(raw_role, str):
        return None, "Target role must be a string."
    cleaned = raw_role.strip()
    if not cleaned:
        return default, None
    if cleaned.lower() in ('custom', 'other / custom'):
        if raw_custom_role is None or not isinstance(raw_custom_role, str) or not raw_custom_role.strip():
            return None, "Please enter a custom target role."
        custom_cleaned = raw_custom_role.strip()
        if len(custom_cleaned) > 100:
            return None, "Custom target role must be 100 characters or fewer."
        return custom_cleaned, None
    if len(cleaned) > 100:
        return None, "Target role must be 100 characters or fewer."
    return cleaned, None


def _normalize_seniority(raw_seniority, default='unspecified'):
    """Validates target seniority enum."""
    if raw_seniority is None:
        return default, None
    if not isinstance(raw_seniority, str):
        return None, "Target seniority must be a string."
    cleaned = raw_seniority.strip().lower()
    if not cleaned:
        return default, None
    if cleaned not in _VALID_SENIORITIES:
        return None, "Invalid target seniority."
    return cleaned, None


@upload_bp.route('/upload', methods=['GET'])
def render_upload_page():
    """Renders the frontend upload interface without clearing active session state."""
    ai_status = get_ai_provider_status()
    return render_template(
        'upload.html',
        role_choices=UPLOAD_ROLE_CHOICES,
        max_jd_chars=MAX_JD_CHARS,
        has_active_session=has_active_opportunity_session(),
        ai_configured=ai_status['configured'],
        ai_status=ai_status,
    )


@upload_bp.route('/api/session/clear', methods=['POST'])
@limiter.limit("20 per minute")
def api_clear_session():
    """
    Explicitly deletes the caller's anonymous preparation session and all
    associated server-side opportunity data (jobs, temp PDF, owner cache,
    planner_state, and server-side session file). CSRF-protected and strictly
    owner-derived from the caller's session — never accepts client IDs or paths.
    """
    delete_current_session_data()
    resp = jsonify({
        'status': 'success',
        'message': 'Your preparation session has been cleared.',
        'cleared_browser_storage_keys': get_cleared_browser_storage_manifest(),
        'redirect_url': '/upload',
    })
    resp.headers['Cache-Control'] = 'no-store'
    return resp, 200


@upload_bp.route('/api/upload', methods=['POST'])
@limiter.limit("5 per minute")
def handle_upload():
    """Handles the AJAX file upload securely."""
    if 'resume' not in request.files:
        return jsonify({'status': 'error', 'message': 'No file part found.'}), 400

    file = request.files['resume']
    target_role, role_err = _normalize_role(
        request.form.get('role'),
        raw_custom_role=request.form.get('custom_role'),
    )
    if role_err:
        return jsonify({'status': 'error', 'message': role_err}), 400
    target_seniority, sen_err = _normalize_seniority(request.form.get('seniority'))
    if sen_err:
        return jsonify({'status': 'error', 'message': sen_err}), 400
    job_description, jd_err = normalize_job_description(request.form.get('job_description'))
    if jd_err:
        return jsonify({'status': 'error', 'message': jd_err}), 400

    # 1. Validate File (extension, size, PDF header, PDF structure, page cap) BEFORE clearing session state
    max_file_size = int(current_app.config.get('PDF_MAX_FILE_SIZE_BYTES', MAX_FILE_SIZE))
    max_upload_pages = int(current_app.config.get('PDF_MAX_UPLOAD_PAGES', MAX_UPLOAD_PAGES))
    is_valid, error_message = validate_file(file, max_file_size=max_file_size, max_pages=max_upload_pages)
    if not is_valid:
        from utils.file_validator import PDF_VALIDATION_BUSY_MESSAGE
        status_code = 503 if error_message == PDF_VALIDATION_BUSY_MESSAGE else 400
        return jsonify({'status': 'error', 'message': error_message}), status_code

    # 2. Secure and Save within canonical resumes directory BEFORE clearing existing session progress
    safe_filepath = None
    registered = False
    try:
        safe_filename = generate_secure_filename(file.filename)
        resume_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'resumes')
        os.makedirs(resume_dir, exist_ok=True)

        safe_filepath = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], safe_filename)
        if not safe_filepath:
            return jsonify({'status': 'error', 'message': 'Invalid target file path.'}), 400

        file.save(safe_filepath)

        previous_filename = session.get('uploaded_filename')
        previous_owner_token = session.get('job_owner_token')

        # Cancel/revoke prior opportunity background jobs and evict only prior owner's cache
        if previous_owner_token:
            JobManager.cancel_jobs_for_owner(previous_owner_token, upload_folder=current_app.config['UPLOAD_FOLDER'])
            try:
                from agents.resume.resume_agent import evict_resume_cache_for_owner
                evict_resume_cache_for_owner(previous_owner_token)
            except Exception:
                pass

        # Clear prior opportunity state (including planner_state) strictly after new PDF is saved
        clear_pipeline_state(include_planner=True)
        register_uploaded_resume(safe_filename, target_role)
        registered = True
        session['uploaded_seniority'] = target_seniority
        session['jd_provided'] = bool(job_description)
        if job_description:
            session['uploaded_jd'] = job_description
        else:
            session.pop('uploaded_jd', None)
        session.modified = True

        # Clean up previous session PDF (if inactive) and any expired abandoned temp PDFs
        if previous_filename and previous_filename != safe_filename:
            delete_resume_if_inactive(current_app.config['UPLOAD_FOLDER'], previous_filename)
        cleanup_abandoned_resumes(current_app.config['UPLOAD_FOLDER'])

        # 3. Return Success along with authoritative server-side workflow state & browser keys to clear
        return jsonify({
            'status': 'success',
            'filename': safe_filename,
            'role': target_role,
            'seniority': target_seniority,
            'jd_provided': bool(job_description),
            'workflow': get_workflow_state(),
            'cleared_browser_storage_keys': get_cleared_browser_storage_manifest(),
            'message': 'Resume uploaded successfully. Ready for analysis.'
        }), 200

    except Exception:
        if not registered and safe_filepath and os.path.isfile(safe_filepath) and not os.path.islink(safe_filepath):
            try:
                os.remove(safe_filepath)
            except OSError:
                pass
        return jsonify({'status': 'error', 'message': 'Internal server error during upload.'}), 500


@upload_bp.route('/dashboard', methods=['GET'])
def render_dashboard():
    from flask import flash, redirect
    query_filename = request.args.get('filename')
    query_role = request.args.get('role')
    force_refresh = request.args.get('refresh') == '1'

    check_session_expiration()
    ai_status = get_ai_provider_status()
    ai_ctx = {
        'ai_configured': ai_status['configured'],
        'ai_status': ai_status,
    }

    # Validate legacy query parameters defensively, never trusting them to select
    # another session's resume or override the server-side target role.
    if query_filename is not None:
        legacy_path = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], query_filename)
        if not legacy_path:
            return render_template('errors/message.html', code=400, title="Invalid Resume Link", message="The resume identifier is invalid. Please upload your PDF again."), 400
        session_role = session.get('analyzed_role') or session.get('uploaded_role') or 'Software Engineer'
        if not owns_resume_file(query_filename) and not is_resume_already_analyzed(query_filename, session_role):
            return render_template('errors/message.html', code=403, title="Access Denied", message="This resume does not belong to your current session. Please upload your own PDF."), 403
        return redirect('/dashboard')

    if query_role is not None:
        return redirect('/dashboard')

    filename = session.get('analyzed_filename') or session.get('uploaded_filename')
    if not filename:
        flash("Please upload and analyze your resume first.", "prereq_dashboard")
        return redirect('/upload')

    role = session.get('uploaded_role') or session.get('target_role') or 'Software Engineer'

    safe_filepath = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], filename)
    if not safe_filepath:
        return render_template('errors/message.html', code=400, title="Invalid Resume Link", message="The resume identifier is invalid. Please upload your PDF again."), 400

    if not owns_resume_file(filename) and not is_resume_already_analyzed(filename, role):
        return render_template('errors/message.html', code=403, title="Access Denied", message="This resume does not belong to your current session. Please upload your own PDF."), 403

    # Preserve authoritative server-side role bound to the owned uploaded resume
    if owns_resume_file(filename) and session.get('uploaded_role'):
        role = session.get('uploaded_role')

    if not force_refresh and is_resume_already_analyzed(filename, role):
        cached_data = get_full_resume_profile()
        evidence_view = build_dashboard_evidence_view(cached_data)
        fact_review = build_reviewed_facts_snapshot(
            cached_data.get('candidate_profile'),
            get_resume_fact_corrections(),
            ai_inferred={
                'missing_skills': cached_data.get('missing_skills') or [],
                'strengths': cached_data.get('strengths') or [],
                'recommended_topics': cached_data.get('recommended_topics') or [],
            },
            reviewed_at=session.get('resume_facts_reviewed_at'),
            confirmed=bool(session.get('resume_facts_confirmed', False)),
        )
        return render_template(
            'dashboard.html',
            data=cached_data,
            evidence_view=evidence_view,
            fact_review=fact_review,
            **ai_ctx,
        )

    # Check existing job state so refresh/back never silently restarts a failed job
    existing_job_id = session.get('active_job_id')
    if existing_job_id and owns_resume_file(filename):
        existing_job = JobManager.get_job(existing_job_id)
        if existing_job and existing_job.get('filename') == filename and existing_job.get('owner_token') == session.get('job_owner_token'):
            if existing_job.get('status') in ('queued', 'running'):
                return render_template(
                    'dashboard.html',
                    data=None,
                    role=role,
                    initial_state='loading',
                    existing_job_id=existing_job_id,
                    can_retry=False,
                    error_message='',
                    resume_expired=False,
                    **ai_ctx,
                )
            if existing_job.get('status') == 'failed':
                session['resume_status'] = STATUS_FAILED
                session.modified = True
                file_available = is_resume_within_retention(safe_filepath)
                can_retry = bool(existing_job.get('retryable', False)) and file_available
                return render_template(
                    'dashboard.html',
                    data=None,
                    role=role,
                    initial_state='failed',
                    existing_job_id=existing_job_id,
                    can_retry=can_retry,
                    error_message=existing_job.get('error') or 'We could not analyze your resume. Please try again.',
                    resume_expired=(not file_available),
                    **ai_ctx,
                )

    if not os.path.isfile(safe_filepath):
        session.pop('uploaded_jd', None)
        session.modified = True
        return render_template('errors/message.html', code=404, title="Resume Expired or Missing", message="Your temporary resume has expired or been removed after analysis. Please upload your PDF again to run a fresh analysis."), 404

    if not is_resume_within_retention(safe_filepath):
        session.pop('uploaded_jd', None)
        session.modified = True
        delete_resume_if_inactive(current_app.config['UPLOAD_FOLDER'], filename)
        return render_template('errors/message.html', code=404, title="Resume Expired or Missing", message="Your temporary resume exceeded the retention window for privacy. Please upload your PDF again."), 404

    # Render loading state. The JS will call /api/dashboard/start once.
    return render_template(
        'dashboard.html',
        data=None,
        role=role,
        initial_state='loading',
        existing_job_id='',
        can_retry=False,
        error_message='',
        resume_expired=False,
        **ai_ctx,
    )


@upload_bp.route('/api/dashboard/start', methods=['POST'])
@limiter.limit("5 per minute")
def api_dashboard_start():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'status': 'error', 'message': 'Invalid or missing JSON object.'}), 400

    filename = data.get('filename')
    if filename is None:
        filename = session.get('uploaded_filename')
    if not isinstance(filename, str) or not filename.strip():
        return jsonify({'status': 'error', 'message': 'Invalid or missing resume reference.'}), 400

    _, role_err = _normalize_role(data.get('role'))
    if role_err:
        return jsonify({'status': 'error', 'message': role_err}), 400

    is_retry = bool(data.get('retry') is True)

    safe_filepath = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], filename)
    if not safe_filepath:
        return jsonify({'status': 'error', 'message': 'Invalid filename.'}), 400

    if not owns_resume_file(filename):
        return jsonify({'status': 'error', 'message': 'Unauthorized access to resume.'}), 403

    # Authoritative role from session upload — never trust client role override
    role = session.get('uploaded_role') or _normalize_role(data.get('role'))[0]

    with try_session_submission_lock('dashboard_start') as acquired:
        if not acquired:
            return jsonify({
                'status': 'error',
                'message': 'Resume analysis is already being started. Please wait.'
            }), 409

        # Also check on-disk active jobs so two tabs submitting Retry concurrently
        # with pre-commit session snapshots always share ONE single job_id.
        owner_token = get_or_create_job_owner_token()
        disk_active_job = JobManager.find_active_job_for_owner_file(owner_token, filename, role)
        if disk_active_job:
            register_active_job(disk_active_job, role=role)
            return jsonify({"status": "success", "job_id": disk_active_job})

        # Reuse active job if one is already running for this file & role (prevents duplicates across tabs)
        existing_job_id = session.get('active_job_id')
        if existing_job_id:
            existing_job = JobManager.get_job(existing_job_id)
            if (
                existing_job
                and existing_job.get('owner_token') == session.get('job_owner_token')
                and existing_job.get('filename') == filename
                and existing_job.get('role') == role
            ):
                if existing_job.get('status') in ('queued', 'running'):
                    return jsonify({"status": "success", "job_id": existing_job_id})
                if existing_job.get('status') == 'completed' and is_resume_already_analyzed(filename, role):
                    return jsonify({"status": "success", "job_id": existing_job_id, "already_completed": True})
                if existing_job.get('status') == 'failed' and not is_retry:
                    file_ok = is_resume_within_retention(safe_filepath)
                    return jsonify({
                        "status": "failed",
                        "job_id": existing_job_id,
                        "error": existing_job.get('error') or 'Analysis failed.',
                        "retryable": bool(existing_job.get('retryable', False)),
                        "resume_available": file_ok,
                    })
                if existing_job.get('status') == 'failed' and is_retry and not existing_job.get('retryable', False):
                    return jsonify({
                        "status": "error",
                        "message": "This failure cannot be retried automatically. Please upload a different resume.",
                        "retryable": False,
                        "resume_available": False,
                    }), 409

        if not os.path.isfile(safe_filepath):
            return jsonify({
                'status': 'error',
                'message': 'Your temporary resume is no longer available. Please upload it again.',
                'resume_available': False,
                'retryable': False,
            }), 404

        if not is_resume_within_retention(safe_filepath):
            delete_resume_if_inactive(current_app.config['UPLOAD_FOLDER'], filename)
            return jsonify({
                'status': 'error',
                'message': 'Your temporary resume has expired. Please upload it again.',
                'resume_available': False,
                'retryable': False,
            }), 410

        owner_token = get_or_create_job_owner_token()
        target_seniority = session.get('uploaded_seniority') or 'unspecified'
        job_description = session.get('uploaded_jd') or ''
        app_obj = current_app._get_current_object()
        max_concurrent = int(current_app.config.get('MAX_CONCURRENT_ANALYSIS_JOBS', 2))
        max_queued = int(current_app.config.get('MAX_QUEUED_ANALYSIS_JOBS', 4))

        def _create_registered_job():
            new_job_id = JobManager.create_job(filename=filename, role=role, owner_token=owner_token)
            register_active_job(new_job_id, role=role)
            return new_job_id

        try:
            job_id = JobManager.submit_with_admission(
                _create_registered_job,
                run_dashboard_analysis,
                lambda jid: (
                    app_obj,
                    safe_filepath,
                    role,
                    jid,
                    filename,
                    owner_token,
                    target_seniority,
                    job_description,
                ),
                max_concurrent=max_concurrent,
                max_queued=max_queued,
            )
        except JobCapacityError as exc:
            resp = jsonify({
                'status': 'error',
                'message': str(exc),
                'retryable': True,
            })
            resp.status_code = 503
            resp.headers['Retry-After'] = '5'
            return resp
        except Exception:
            return jsonify({
                'status': 'error',
                'message': 'Unable to start resume analysis right now. Please try again shortly.',
                'retryable': True,
            }), 503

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

    expected_role = session.get('active_job_role') or session.get('uploaded_role')
    if (
        job_data.get('owner_token') != session.get('job_owner_token')
        or job_data.get('filename') != session.get('uploaded_filename')
        or (expected_role is not None and job_data.get('role') != expected_role)
    ):
        return jsonify({"status": "error", "message": "Unauthorized access to job."}), 403

    if job_data.get('status') == 'failed' and not is_resume_already_analyzed(
        job_data.get('filename'), job_data.get('role')
    ):
        session['resume_status'] = STATUS_FAILED
        if not job_data.get('retryable', False):
            session.pop('uploaded_jd', None)
        session.modified = True

    if job_data.get('status') == 'completed' and not is_resume_already_analyzed(
        job_data.get('filename'), job_data.get('role')
    ):
        save_resume_analysis(job_data['data'], job_data['role'], filename=job_data['filename'])
    elif job_data.get('status') == 'completed':
        session.pop('uploaded_jd', None)
        session.modified = True

    public_job = {k: v for k, v in job_data.items() if k not in ('owner_token', 'filename')}
    if job_data.get('status') == 'failed':
        safe_path = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], job_data.get('filename'))
        file_ok = is_resume_within_retention(safe_path)
        if not file_ok and safe_path:
            session.pop('uploaded_jd', None)
            session.modified = True
            delete_resume_if_inactive(current_app.config['UPLOAD_FOLDER'], job_data.get('filename'))
        public_job['resume_available'] = file_ok
        public_job['retryable'] = bool(job_data.get('retryable', False)) and file_ok
    return jsonify(public_job)


@upload_bp.route('/api/dashboard/facts/review', methods=['POST'])
@limiter.limit("20 per minute")
def api_review_resume_facts():
    """
    Saves, confirms, or resets user corrections to extracted resume facts inside
    the caller's temporary anonymous session only (Phase 9C-C Workstream A).

    Security & integrity invariants:
    - CSRF-protected and rate-limited.
    - Strictly scoped to the caller's session; ignores no-owner requests (403).
    - Server assigns `provenance="user_corrected"` and never marks edits
      independently verified or mutates `ats_score`/`candidate_profile`.
    - Invalidates downstream cached roadmap whenever corrections change.
    """
    check_session_expiration()
    wf = get_workflow_state()
    if not wf.get('resume_completed'):
        return jsonify({
            'status': 'error',
            'code': 'resume_required',
            'message': 'Complete resume analysis before reviewing extracted facts.',
        }), 400

    filename = session.get('analyzed_filename') or session.get('uploaded_filename')
    if not filename or (not owns_resume_file(filename) and session.get('analyzed_filename') != filename):
        return jsonify({'status': 'error', 'message': 'Unauthorized access to session facts.'}), 403

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'status': 'error', 'message': 'Invalid or missing JSON object.'}), 400

    with try_session_submission_lock('resume_fact_review') as acquired:
        if not acquired:
            return jsonify({
                'status': 'error',
                'message': 'A fact review update is already in progress. Please wait.',
            }), 409

        profile = session.get('candidate_profile')
        existing = get_resume_fact_corrections()
        updated, confirmed, err = apply_resume_fact_review_submission(profile, existing, payload)
        if err:
            return jsonify({'status': 'error', 'message': err}), 400

        save_resume_fact_corrections(updated, confirmed=confirmed)
        cached_data = get_full_resume_profile()
        snapshot = build_reviewed_facts_snapshot(
            cached_data.get('candidate_profile'),
            updated,
            ai_inferred={
                'missing_skills': cached_data.get('missing_skills') or [],
                'strengths': cached_data.get('strengths') or [],
                'recommended_topics': cached_data.get('recommended_topics') or [],
            },
            reviewed_at=session.get('resume_facts_reviewed_at'),
            confirmed=confirmed,
        )
        return jsonify({
            'status': 'success',
            'fact_review': snapshot,
            'score_recalculated': False,
            'message': (
                'Reviewed facts confirmed for downstream interview and roadmap context.'
                if confirmed
                else 'Corrections saved for this session. ATS score was not recalculated.'
            ),
            'workflow': get_workflow_state(),
        }), 200