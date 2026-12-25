import logging
import os
import time
from flask import current_app
from agents.resume.resume_agent import analyze_resume
from agents.resume.resume_formatter import parse_granite_json_with_meta
from utils.file_validator import (
    resolve_safe_resume_path,
    RESUME_RETENTION_SECONDS,
    delete_resume_if_inactive,
)
from utils.job_manager import JobManager


def run_dashboard_analysis(app, filepath, role, job_id, filename, owner_token=None):
    with app.app_context():
        JobManager.update_job(job_id, 'running')
        safe_path = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], filename)
        should_delete_file = False
        try:
            if not safe_path or os.path.realpath(filepath) != safe_path:
                JobManager.update_job(
                    job_id,
                    'failed',
                    error='Invalid or unauthorized resume path.',
                    retryable=False,
                    failure_category='invalid_path',
                    resume_retained=False,
                )
                return

            if owner_token is None:
                job_meta = JobManager.get_job(job_id)
                if isinstance(job_meta, dict):
                    owner_token = job_meta.get('owner_token')

            analysis_result = analyze_resume(
                safe_path,
                role,
                correlation_id=str(job_id)[:8],
                owner_token=owner_token,
            )
            if analysis_result['status'] == 'error':
                is_retryable = bool(analysis_result.get('retryable', False))
                should_delete_file = not is_retryable
                JobManager.update_job(
                    job_id,
                    'failed',
                    error=analysis_result['message'],
                    retryable=is_retryable,
                    failure_category=analysis_result.get('failure_category') or 'provider_error',
                    retry_after=analysis_result.get('retry_after'),
                    resume_retained=is_retryable,
                    retain_until=(time.time() + RESUME_RETENTION_SECONDS) if is_retryable else None,
                    filename=filename,
                    role=role,
                )
            else:
                should_delete_file = True
                raw_ai_text = analysis_result['data']['raw_markdown']
                formatted_data, quality, missing_fields = parse_granite_json_with_meta(raw_ai_text)
                score_is_fallback = (
                    quality == 'fallback'
                    or 'ats_score' in missing_fields
                    or 'interview_score' in missing_fields
                )
                formatted_data['target_role'] = role
                formatted_data['quality'] = quality
                formatted_data['is_fallback'] = (quality == 'fallback')
                formatted_data['is_partial'] = (quality == 'partial')
                formatted_data['score_is_fallback'] = score_is_fallback
                formatted_data['missing_fields'] = missing_fields
                JobManager.update_job(
                    job_id,
                    'completed',
                    data=formatted_data,
                    quality=quality,
                    is_fallback=(quality == 'fallback'),
                    is_partial=(quality == 'partial'),
                    score_is_fallback=score_is_fallback,
                    missing_fields=missing_fields,
                    filename=filename,
                    role=role,
                    resume_retained=False,
                )
        except Exception as exc:
            should_delete_file = True
            logging.error("resume_analysis_unexpected_error corr=%s type=%s", str(job_id)[:8], type(exc).__name__)
            JobManager.update_job(
                job_id,
                'failed',
                error="An unexpected error occurred during analysis.",
                retryable=False,
                failure_category='internal_error',
                resume_retained=False,
            )
        finally:
            # Retain PDF temporarily ONLY on recoverable failures; delete on success/terminal failures.
            if should_delete_file and safe_path:
                try:
                    delete_resume_if_inactive(current_app.config['UPLOAD_FOLDER'], filename)
                except Exception as exc:
                    logging.warning("resume_cleanup_failed corr=%s type=%s", str(job_id)[:8], type(exc).__name__)
