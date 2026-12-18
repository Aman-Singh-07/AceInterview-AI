import logging
import os
from flask import current_app
from agents.resume.resume_agent import analyze_resume
from agents.resume.resume_formatter import parse_granite_json_with_meta
from utils.file_validator import resolve_safe_resume_path
from utils.job_manager import JobManager


def run_dashboard_analysis(app, filepath, role, job_id, filename):
    with app.app_context():
        JobManager.update_job(job_id, 'running')
        safe_path = resolve_safe_resume_path(current_app.config['UPLOAD_FOLDER'], filename)
        try:
            if not safe_path or os.path.realpath(filepath) != safe_path:
                JobManager.update_job(job_id, 'failed', error='Invalid or unauthorized resume path.')
                return

            analysis_result = analyze_resume(safe_path, role)
            if analysis_result['status'] == 'error':
                JobManager.update_job(job_id, 'failed', error=analysis_result['message'])
            else:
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
                )
        except Exception as e:
            logging.error(f"Resume analysis failed: {str(e)}")
            JobManager.update_job(job_id, 'failed', error="An unexpected error occurred during analysis.")
        finally:
            # Only delete a verified, non-symlink file inside the authorized resumes directory
            if safe_path and os.path.isfile(safe_path) and not os.path.islink(safe_path):
                try:
                    os.remove(safe_path)
                except Exception as e:
                    logging.warning(f"Failed to delete {safe_path}: {str(e)}")
