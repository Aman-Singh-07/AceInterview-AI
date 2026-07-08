from agents.resume.resume_agent import analyze_resume
from agents.resume.resume_formatter import parse_granite_json
from utils.job_manager import JobManager

def run_dashboard_analysis(app, filepath, role, job_id, filename):
    with app.app_context():
        JobManager.update_job(job_id, 'running')
        try:
            analysis_result = analyze_resume(filepath, role)
            if analysis_result['status'] == 'error':
                JobManager.update_job(job_id, 'failed', error=analysis_result['message'])
            else:
                raw_ai_text = analysis_result['data']['raw_markdown']
                formatted_data = parse_granite_json(raw_ai_text)
                formatted_data['target_role'] = role
                JobManager.update_job(job_id, 'completed', data=formatted_data, filename=filename, role=role)
        except Exception as e:
            import logging
            logging.error(f"Resume analysis failed: {str(e)}")
            JobManager.update_job(job_id, 'failed', error="An unexpected error occurred during analysis.")
        finally:
            import os
            if os.path.exists(filepath):
                try:
                    os.remove(filepath)
                except Exception as e:
                    import logging
                    logging.warning(f"Failed to delete {filepath}: {str(e)}")
