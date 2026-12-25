from contextlib import contextmanager
import glob
import json
import os
import re
import tempfile
import threading
import time
import uuid
from flask import current_app

_UUID_V4_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')


class JobManager:
    _locks_guard = threading.Lock()
    _job_locks = {}
    _MAX_LOCK_ENTRIES = 256

    @classmethod
    @contextmanager
    def _job_lock(cls, job_id):
        """
        Acquires a per-job re-entrant lock using reference counting so active
        threads for the same job_id always serialize while idle locks are
        evicted to prevent unbounded memory growth.
        """
        with cls._locks_guard:
            entry = cls._job_locks.get(job_id)
            if entry is None:
                entry = [threading.RLock(), 0]
                cls._job_locks[job_id] = entry
            entry[1] += 1
        try:
            with entry[0]:
                yield
        finally:
            with cls._locks_guard:
                entry[1] -= 1
                if entry[1] <= 0 and (
                    len(cls._job_locks) > cls._MAX_LOCK_ENTRIES
                    or job_id not in cls._job_locks
                ):
                    cls._job_locks.pop(job_id, None)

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

    @staticmethod
    def _atomic_write_json(job_file, data):
        """Writes JSON to a sibling temp file, fsyncs, and atomically replaces job_file."""
        jobs_dir = os.path.dirname(job_file)
        os.makedirs(jobs_dir, exist_ok=True)
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode='w',
                dir=jobs_dir,
                prefix='.job_',
                suffix='.tmp',
                delete=False,
                encoding='utf-8',
            ) as tmp_file:
                tmp_path = tmp_file.name
                json.dump(data, tmp_file)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, job_file)
            tmp_path = None
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    @classmethod
    def create_job(cls, **initial_fields):
        """Creates a new job atomically and returns the job_id."""
        job_id = str(uuid.uuid4())
        job_data = {
            'status': 'queued',
            'created_at': time.time(),
            **initial_fields,
        }
        job_file = cls._get_job_file(job_id)
        with cls._job_lock(job_id):
            cls._atomic_write_json(job_file, job_data)

        # Run cleanup whenever a new job is created (jobs + abandoned temp PDFs)
        cls.cleanup_stale_jobs()
        try:
            from utils.file_validator import cleanup_abandoned_resumes
            cleanup_abandoned_resumes(current_app.config['UPLOAD_FOLDER'])
        except Exception:
            pass
        return job_id

    @classmethod
    def update_job(cls, job_id, status, **kwargs):
        """Atomically updates the status and additional fields of a job."""
        job_file = cls._get_job_file(job_id)
        if not job_file:
            return

        with cls._job_lock(job_id):
            if not os.path.isfile(job_file) or os.path.islink(job_file):
                return

            try:
                with open(job_file, 'r', encoding='utf-8') as f:
                    job_data = json.load(f)
                if not isinstance(job_data, dict):
                    job_data = {}
            except (json.JSONDecodeError, FileNotFoundError, OSError):
                job_data = {}

            job_data['status'] = status
            for k, v in kwargs.items():
                job_data[k] = v

            cls._atomic_write_json(job_file, job_data)

    @classmethod
    def get_job(cls, job_id, timeout_seconds=300):
        """
        Retrieves a job safely. If the job has been queued/running longer than
        timeout_seconds (default 5 mins), it atomically marks it as failed.
        """
        job_file = cls._get_job_file(job_id)
        if not job_file:
            return None

        with cls._job_lock(job_id):
            if not os.path.isfile(job_file) or os.path.islink(job_file):
                return None

            try:
                with open(job_file, 'r', encoding='utf-8') as f:
                    job_data = json.load(f)
            except FileNotFoundError:
                return None
            except (json.JSONDecodeError, OSError):
                return {'status': 'failed', 'error': 'Corrupt job file'}

            if not isinstance(job_data, dict):
                return {'status': 'failed', 'error': 'Invalid job state'}

            # Timeout handling
            if job_data.get('status') in ('queued', 'running'):
                created_at = job_data.get('created_at', 0)
                if not isinstance(created_at, (int, float)):
                    created_at = 0
                if time.time() - created_at > timeout_seconds:
                    job_data['status'] = 'failed'
                    job_data['error'] = 'Job timed out.'
                    cls._atomic_write_json(job_file, job_data)

            return job_data

    @classmethod
    def find_active_job_for_owner_file(cls, owner_token, filename, role, timeout_seconds=300):
        """
        Scans job files on disk for an active (queued/running, non-expired) job
        matching (owner_token, filename, role). Prevents duplicate jobs when two
        tabs submit concurrently with pre-commit session snapshots.
        """
        if not owner_token or not filename:
            return None
        jobs_dir = cls._get_jobs_dir()
        now = time.time()
        for filepath in glob.glob(os.path.join(jobs_dir, "*.json")):
            stem = os.path.splitext(os.path.basename(filepath))[0]
            if not cls.is_valid_job_id(stem):
                continue
            try:
                job_data = cls.get_job(stem, timeout_seconds=timeout_seconds)
                if (
                    isinstance(job_data, dict)
                    and job_data.get('status') in ('queued', 'running')
                    and job_data.get('owner_token') == owner_token
                    and job_data.get('filename') == filename
                    and job_data.get('role') == role
                ):
                    created_at = job_data.get('created_at', 0)
                    if isinstance(created_at, (int, float)) and (now - created_at) <= timeout_seconds:
                        return stem
            except Exception:
                continue
        return None

    @classmethod
    def cleanup_stale_jobs(cls, max_age_seconds=900):
        """Deletes job files and leftover temp files older than max_age_seconds (default 15 min)."""
        jobs_dir = cls._get_jobs_dir()
        now = time.time()

        for pattern in ("*.json", "*.tmp"):
            for filepath in glob.glob(os.path.join(jobs_dir, pattern)):
                try:
                    if os.path.isfile(filepath) and not os.path.islink(filepath):
                        file_mtime = os.path.getmtime(filepath)
                        if now - file_mtime > max_age_seconds:
                            stem = os.path.splitext(os.path.basename(filepath))[0]
                            if cls.is_valid_job_id(stem):
                                with cls._job_lock(stem):
                                    if os.path.isfile(filepath) and not os.path.islink(filepath):
                                        os.remove(filepath)
                                with cls._locks_guard:
                                    entry = cls._job_locks.get(stem)
                                    if entry and entry[1] <= 0:
                                        cls._job_locks.pop(stem, None)
                            else:
                                os.remove(filepath)
                except Exception:
                    pass  # Ignore permission errors or concurrent deletions
