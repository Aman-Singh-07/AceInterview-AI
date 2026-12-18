import os
import re
import json
import uuid
import time
import glob
from flask import current_app

_UUID_V4_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')


class JobManager:
    @staticmethod
    def is_valid_job_id(job_id):
        """Validates that job_id is a strict canonical lowercase UUIDv4 string."""
        if not isinstance(job_id, str):
            return False
        if not _UUID_V4_RE.match(job_id):
            return False
        try:
            parsed = uuid.UUID(job_id, version=4)
            return str(parsed) == job_id
        except ValueError:
            return False

    @staticmethod
    def _get_jobs_dir():
        jobs_dir = os.path.join(current_app.config['UPLOAD_FOLDER'], 'jobs')
        os.makedirs(jobs_dir, exist_ok=True)
        return jobs_dir

    @staticmethod
    def _get_job_file(job_id):
        if not JobManager.is_valid_job_id(job_id):
            return None
        jobs_dir = JobManager._get_jobs_dir()
        jobs_real = os.path.realpath(jobs_dir)
        candidate = os.path.join(jobs_dir, f"{job_id}.json")
        if os.path.islink(candidate):
            return None
        candidate_real = os.path.realpath(candidate)
        try:
            if os.path.commonpath([jobs_real, candidate_real]) != jobs_real:
                return None
        except ValueError:
            return None
        if os.path.dirname(candidate_real) != jobs_real:
            return None
        return candidate_real

    @classmethod
    def create_job(cls, **initial_fields):
        """Creates a new job and returns the job_id."""
        job_id = str(uuid.uuid4())
        job_data = {
            'status': 'queued',
            'created_at': time.time(),
            **initial_fields,
        }
        job_file = cls._get_job_file(job_id)
        with open(job_file, 'w') as f:
            json.dump(job_data, f)
            
        # Run cleanup whenever a new job is created
        cls.cleanup_stale_jobs()
        return job_id

    @classmethod
    def update_job(cls, job_id, status, **kwargs):
        """Updates the status and any additional fields of a job."""
        job_file = cls._get_job_file(job_id)
        if not job_file or not os.path.exists(job_file):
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
        if not job_file or not os.path.exists(job_file):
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
                if os.path.isfile(filepath) and not os.path.islink(filepath):
                    file_mtime = os.path.getmtime(filepath)
                    if now - file_mtime > max_age_seconds:
                        os.remove(filepath)
            except Exception:
                pass # Ignore permission errors or concurrent deletions
