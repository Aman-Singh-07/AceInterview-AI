import os
import json
import uuid
import time
import glob
from flask import current_app

class JobManager:
    @staticmethod
    def _get_jobs_dir():
        jobs_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'jobs')
        os.makedirs(jobs_dir, exist_ok=True)
        return jobs_dir

    @staticmethod
    def _get_job_file(job_id):
        return os.path.join(JobManager._get_jobs_dir(), f"{job_id}.json")

    @classmethod
    def create_job(cls):
        """Creates a new job and returns the job_id."""
        job_id = str(uuid.uuid4())
        job_data = {
            'status': 'queued',
            'created_at': time.time()
        }
        with open(cls._get_job_file(job_id), 'w') as f:
            json.dump(job_data, f)
            
        # Run cleanup whenever a new job is created
        cls.cleanup_stale_jobs()
        return job_id

    @classmethod
    def update_job(cls, job_id, status, **kwargs):
        """Updates the status and any additional fields of a job."""
        job_file = cls._get_job_file(job_id)
        if not os.path.exists(job_file):
            return
            
        with open(job_file, 'r') as f:
            try:
                job_data = json.load(f)
            except json.JSONDecodeError:
                job_data = {}
                
        job_data['status'] = status
        for k, v in kwargs.items():
            job_data[k] = v
            
        with open(job_file, 'w') as f:
            json.dump(job_data, f)

    @classmethod
    def get_job(cls, job_id, timeout_seconds=300):
        """
        Retrieves a job. If the job has been queued/running longer than 
        timeout_seconds (default 5 mins), it marks it as failed.
        """
        job_file = cls._get_job_file(job_id)
        if not os.path.exists(job_file):
            return None
            
        with open(job_file, 'r') as f:
            try:
                job_data = json.load(f)
            except json.JSONDecodeError:
                return {'status': 'failed', 'error': 'Corrupt job file'}
                
        # Timeout handling
        if job_data.get('status') in ['queued', 'running']:
            created_at = job_data.get('created_at', 0)
            if time.time() - created_at > timeout_seconds:
                job_data['status'] = 'failed'
                job_data['error'] = 'Job timed out.'
                cls.update_job(job_id, 'failed', error='Job timed out.')
                
        return job_data

    @classmethod
    def cleanup_stale_jobs(cls, max_age_seconds=3600):
        """Deletes job files older than max_age_seconds (default 1 hour)."""
        jobs_dir = cls._get_jobs_dir()
        now = time.time()
        
        for filepath in glob.glob(os.path.join(jobs_dir, "*.json")):
            try:
                if os.path.isfile(filepath):
                    file_mtime = os.path.getmtime(filepath)
                    if now - file_mtime > max_age_seconds:
                        os.remove(filepath)
            except Exception:
                pass # Ignore permission errors or concurrent deletions
