from collections import deque
from contextlib import contextmanager
import glob
import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import time
import uuid
from flask import current_app, has_app_context

_UUID_V4_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')


class JobCapacityError(RuntimeError):
    """Raised when bounded in-process background-job capacity is exhausted."""


class JobManager:
    """
    File-backed job state store with bounded in-process background execution.

    Scope limitation: `_admission_lock`, `_pending_queue`, and `_job_locks` are
    process-local and designed strictly for the supported single-worker Gunicorn
    deployment (`--workers 1 --worker-class gthread --threads 8`). They do NOT
    enforce global caps across multiple OS worker processes or replicas.
    """
    _locks_guard = threading.Lock()
    _job_locks = {}
    _MAX_LOCK_ENTRIES = 256
    _MAX_SCAN_ENTRIES = 1000

    _admission_lock = threading.Lock()
    _pending_queue = deque()
    _active_jobs = 0
    _queued_jobs = 0

    _revoked_owners_lock = threading.Lock()
    _revoked_owners = {}
    _MAX_REVOKED_OWNERS = 1024
    _REVOKED_OWNER_TTL_SECONDS = 3600

    @staticmethod
    def _hash_owner_token(owner_token):
        if not owner_token or not isinstance(owner_token, str):
            return None
        return hashlib.sha256(owner_token.encode("utf-8")).hexdigest()[:32]

    @classmethod
    def revoke_owner(cls, owner_token, ttl_seconds=None):
        """Records a bounded, TTL-expiring hashed tombstone for a cleared/replaced session owner."""
        owner_hash = cls._hash_owner_token(owner_token)
        if not owner_hash:
            return False
        ttl = cls._REVOKED_OWNER_TTL_SECONDS if ttl_seconds is None else max(60, int(ttl_seconds))
        now = time.time()
        with cls._revoked_owners_lock:
            expired = [k for k, exp in cls._revoked_owners.items() if exp <= now]
            for k in expired:
                cls._revoked_owners.pop(k, None)
            cls._revoked_owners[owner_hash] = now + ttl
            if len(cls._revoked_owners) > cls._MAX_REVOKED_OWNERS:
                oldest = sorted(cls._revoked_owners.items(), key=lambda kv: kv[1])
                for k, _ in oldest[: len(cls._revoked_owners) - cls._MAX_REVOKED_OWNERS]:
                    cls._revoked_owners.pop(k, None)
        return True

    @classmethod
    def is_owner_revoked(cls, owner_token):
        """True when owner_token has an active revocation tombstone."""
        owner_hash = cls._hash_owner_token(owner_token)
        if not owner_hash:
            return False
        now = time.time()
        with cls._revoked_owners_lock:
            exp = cls._revoked_owners.get(owner_hash)
            if exp is None:
                return False
            if exp <= now:
                cls._revoked_owners.pop(owner_hash, None)
                return False
            return True

    @classmethod
    def is_job_cancelled(cls, job_id):
        """True when job metadata is cancelled or its owner session has been revoked."""
        if not cls.is_valid_job_id(job_id):
            return False
        job_file = cls._get_job_file(job_id)
        if not job_file:
            return False
        with cls._job_lock(job_id):
            if not os.path.isfile(job_file) or os.path.islink(job_file):
                return False
            try:
                with open(job_file, 'r', encoding='utf-8') as f:
                    job_data = json.load(f)
            except (OSError, json.JSONDecodeError):
                return False
        if not isinstance(job_data, dict):
            return False
        if job_data.get('status') == 'cancelled' or job_data.get('cancelled') is True:
            return True
        return cls.is_owner_revoked(job_data.get('owner_token'))

    @classmethod
    def cancel_jobs_for_owner(cls, owner_token, upload_folder=None):
        """
        Owner-scoped cancellation: revokes owner_token, marks active jobs
        cancelled (stripping data), deletes finished job JSON files for that
        owner, purges matching queued items from _pending_queue without leaking
        admission slots, and removes inactive temp PDFs owned by those jobs.
        Never affects any other user's jobs, queue entries, or files.
        """
        summary = {
            'revoked': False,
            'cancelled_ids': [],
            'removed_pending': 0,
            'deleted_job_files': 0,
        }
        if not owner_token or not isinstance(owner_token, str):
            return summary

        summary['revoked'] = cls.revoke_owner(owner_token)
        effective_upload = upload_folder
        if effective_upload is None and has_app_context():
            effective_upload = current_app.config.get('UPLOAD_FOLDER')
        if not effective_upload:
            return summary

        jobs_dir = os.path.join(effective_upload, 'jobs')
        if not os.path.isdir(jobs_dir) or os.path.islink(jobs_dir):
            return summary

        jobs_real = os.path.realpath(jobs_dir)
        owner_filenames = set()
        now = time.time()
        scanned = 0

        with os.scandir(jobs_real) as entries:
            for entry in entries:
                if scanned >= cls._MAX_SCAN_ENTRIES:
                    break
                scanned += 1
                if not entry.name.endswith('.json'):
                    continue
                filepath = os.path.join(jobs_real, entry.name)
                stem = os.path.splitext(entry.name)[0]
                if not cls.is_valid_job_id(stem):
                    continue
                if os.path.islink(filepath):
                    continue
                fp_real = os.path.realpath(filepath)
                try:
                    if os.path.commonpath([jobs_real, fp_real]) != jobs_real or os.path.dirname(fp_real) != jobs_real:
                        continue
                except ValueError:
                    continue
                with cls._job_lock(stem):
                    if not os.path.isfile(fp_real) or os.path.islink(fp_real):
                        continue
                    try:
                        with open(fp_real, 'r', encoding='utf-8') as f:
                            job_data = json.load(f)
                    except (OSError, json.JSONDecodeError):
                        continue
                    if not isinstance(job_data, dict) or job_data.get('owner_token') != owner_token:
                        continue
                    fn = job_data.get('filename')
                    if isinstance(fn, str) and fn:
                        owner_filenames.add(fn)
                    if job_data.get('status') in ('queued', 'running'):
                        cancelled_record = {
                            'status': 'cancelled',
                            'cancelled': True,
                            'cancelled_at': now,
                            'created_at': job_data.get('created_at', now),
                            'owner_token': owner_token,
                            'filename': fn,
                            'role': job_data.get('role'),
                            'error': 'Session was cleared.',
                            'retryable': False,
                            'resume_retained': False,
                            'retain_until': None,
                            'data': None,
                        }
                        cls._atomic_write_json(fp_real, cancelled_record)
                        summary['cancelled_ids'].append(stem)
                    else:
                        try:
                            os.remove(fp_real)
                            summary['deleted_job_files'] += 1
                        except OSError:
                            pass

        cancelled_set = set(summary['cancelled_ids'])
        if cancelled_set:
            with cls._admission_lock:
                if cls._pending_queue:
                    kept = deque()
                    removed = 0
                    while cls._pending_queue:
                        item = cls._pending_queue.popleft()
                        if item[2] in cancelled_set:
                            removed += 1
                        else:
                            kept.append(item)
                    cls._pending_queue = kept
                    cls._queued_jobs = len(cls._pending_queue)
                    summary['removed_pending'] = removed

        if owner_filenames:
            try:
                from utils.file_validator import delete_resume_if_inactive
                for fn in owner_filenames:
                    delete_resume_if_inactive(effective_upload, fn)
            except Exception:
                pass

        return summary

    @classmethod
    def get_capacity_snapshot(cls):
        """Returns current in-process admission counters for diagnostics/testing."""
        with cls._admission_lock:
            return {
                'active': cls._active_jobs,
                'queued': cls._queued_jobs,
                'queue_depth': len(cls._pending_queue),
            }

    @classmethod
    def _run_job_item(cls, item):
        target, args, job_id = item
        if job_id and has_app_context() and cls.is_job_cancelled(job_id):
            try:
                job_meta = cls.get_job(job_id)
                if isinstance(job_meta, dict) and job_meta.get('filename'):
                    from utils.file_validator import delete_resume_if_inactive
                    delete_resume_if_inactive(current_app.config.get('UPLOAD_FOLDER'), job_meta.get('filename'))
            except Exception:
                pass
            return
        try:
            target(*args)
        except Exception as exc:
            logging.error(
                "background_job_failed job=%s error_class=%s",
                str(job_id or "-")[:8],
                type(exc).__name__,
            )
            if job_id and has_app_context():
                try:
                    cls.update_job(
                        job_id,
                        "failed",
                        error="An unexpected error occurred during analysis.",
                        retryable=False,
                        failure_category="internal_error",
                    )
                except Exception:
                    pass

    @classmethod
    def _worker_loop(cls, initial_item):
        item = initial_item
        while item is not None:
            try:
                cls._run_job_item(item)
            finally:
                with cls._admission_lock:
                    if cls._pending_queue:
                        next_item = cls._pending_queue.popleft()
                        cls._queued_jobs = max(0, cls._queued_jobs - 1)
                        item = next_item
                    else:
                        cls._active_jobs = max(0, cls._active_jobs - 1)
                        item = None

    @classmethod
    def _start_worker_thread(cls, item):
        _, _, job_id = item
        label = str(job_id or "job")[:8]
        t = threading.Thread(
            target=cls._worker_loop,
            args=(item,),
            name=f"ace-job-{label}",
        )
        t.start()
        return t

    @classmethod
    def _release_active_slot_or_drain(cls):
        """
        Releases one reserved active slot if a job failed before its thread
        started, promoting a queued job if one is already waiting.
        """
        promoted = None
        with cls._admission_lock:
            if cls._pending_queue:
                promoted = cls._pending_queue.popleft()
                cls._queued_jobs = max(0, cls._queued_jobs - 1)
            else:
                cls._active_jobs = max(0, cls._active_jobs - 1)
                return
        try:
            cls._start_worker_thread(promoted)
        except Exception as exc:
            logging.error("background_job_promote_failed error_class=%s", type(exc).__name__)
            with cls._admission_lock:
                cls._active_jobs = max(0, cls._active_jobs - 1)

    @classmethod
    def submit_with_admission(
        cls,
        create_job_fn,
        target,
        args_builder,
        *,
        max_concurrent=2,
        max_queued=4,
    ):
        """
        Atomically admits a job within strict in-process limits (max_concurrent
        executing + max_queued waiting), creates job metadata, and either starts
        a worker thread or enqueues for execution by the next finishing worker.

        Raises JobCapacityError immediately when capacity is exhausted — never
        creates unbounded threads or queues, and never leaks slots on error.
        """
        max_c = max(1, int(max_concurrent))
        max_q = max(0, int(max_queued))

        with cls._admission_lock:
            if cls._active_jobs < max_c:
                cls._active_jobs += 1
                mode = 'run'
            elif cls._queued_jobs < max_q:
                cls._queued_jobs += 1
                mode = 'queue'
            else:
                raise JobCapacityError(
                    "Resume analysis capacity is currently full. Please retry shortly."
                )

        job_id = None
        try:
            job_id = create_job_fn()
            args = args_builder(job_id)
        except Exception:
            if mode == 'run':
                cls._release_active_slot_or_drain()
            else:
                with cls._admission_lock:
                    cls._queued_jobs = max(0, cls._queued_jobs - 1)
            raise

        item = (target, args, job_id)
        if mode == 'run':
            try:
                cls._start_worker_thread(item)
            except Exception:
                cls._release_active_slot_or_drain()
                try:
                    cls.update_job(
                        job_id,
                        "failed",
                        error="Unable to start analysis worker right now. Please retry shortly.",
                        retryable=True,
                        failure_category="worker_start_error",
                    )
                except Exception:
                    pass
                raise
            return job_id

        # mode == 'queue': if an active slot freed while job metadata was being
        # created, promote immediately so queued work can never be stranded.
        promote_now = False
        with cls._admission_lock:
            if cls._active_jobs < max_c:
                cls._queued_jobs = max(0, cls._queued_jobs - 1)
                cls._active_jobs += 1
                promote_now = True
            else:
                cls._pending_queue.append(item)
        if promote_now:
            try:
                cls._start_worker_thread(item)
            except Exception:
                cls._release_active_slot_or_drain()
                try:
                    cls.update_job(
                        job_id,
                        "failed",
                        error="Unable to start analysis worker right now. Please retry shortly.",
                        retryable=True,
                        failure_category="worker_start_error",
                    )
                except Exception:
                    pass
                raise
        return job_id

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

            job_data = {}
            try:
                with open(job_file, 'r', encoding='utf-8') as f:
                    job_data = json.load(f)
                if not isinstance(job_data, dict):
                    job_data = {}
            except (json.JSONDecodeError, FileNotFoundError, OSError):
                job_data = {}

            # Never let a background worker overwrite or resurrect a cancelled/revoked job.
            if status != 'cancelled' and (
                job_data.get('status') == 'cancelled'
                or job_data.get('cancelled') is True
                or cls.is_owner_revoked(job_data.get('owner_token'))
            ):
                return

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
        if os.path.islink(jobs_dir) or not os.path.isdir(jobs_dir):
            return None
        now = time.time()
        scanned = 0
        with os.scandir(jobs_dir) as entries:
            for entry in entries:
                if scanned >= cls._MAX_SCAN_ENTRIES:
                    break
                scanned += 1
                if not entry.name.endswith('.json'):
                    continue
                stem = os.path.splitext(entry.name)[0]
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
    def cleanup_stale_jobs(cls, max_age_seconds=900, max_entries=None):
        """Deletes job files and leftover temp files older than max_age_seconds (bounded scan)."""
        jobs_dir = cls._get_jobs_dir()
        if os.path.islink(jobs_dir) or not os.path.isdir(jobs_dir):
            return
        limit = cls._MAX_SCAN_ENTRIES if max_entries is None else max(1, int(max_entries))
        now = time.time()
        scanned = 0

        try:
            with os.scandir(jobs_dir) as entries:
                for entry in entries:
                    if scanned >= limit:
                        break
                    scanned += 1
                    name = entry.name
                    if not (name.endswith('.json') or name.endswith('.tmp')):
                        continue
                    filepath = os.path.join(jobs_dir, name)
                    try:
                        if os.path.isfile(filepath) and not os.path.islink(filepath):
                            file_mtime = os.path.getmtime(filepath)
                            if now - file_mtime > max_age_seconds:
                                stem = os.path.splitext(name)[0]
                                if cls.is_valid_job_id(stem):
                                    with cls._job_lock(stem):
                                        if os.path.isfile(filepath) and not os.path.islink(filepath):
                                            os.remove(filepath)
                                    with cls._locks_guard:
                                        entry_lock = cls._job_locks.get(stem)
                                        if entry_lock and entry_lock[1] <= 0:
                                            cls._job_locks.pop(stem, None)
                                else:
                                    os.remove(filepath)
                    except Exception:
                        pass  # Ignore permission errors or concurrent deletions
        except OSError:
            pass
