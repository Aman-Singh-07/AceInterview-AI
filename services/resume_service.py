import logging
import os
from flask import current_app
from agents.resume.resume_agent import analyze_resume
from agents.resume.resume_formatter import parse_granite_json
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
                formatted_data = parse_granite_json(raw_ai_text)
                formatted_data['target_role'] = role
                JobManager.update_job(job_id, 'completed', data=formatted_data, filename=filename, role=role)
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
