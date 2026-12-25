import glob
import os
import threading
import time
import uuid
from unittest.mock import patch

from utils.job_manager import JobManager


def test_concurrent_job_reads_and_writes_never_corrupt(app):
    with app.app_context():
        job_id = JobManager.create_job(filename="resume_" + "a" * 32 + ".pdf", role="SWE")

    corrupt_hits = []
    exceptions = []
    stop_flag = threading.Event()

    def writer():
        with app.app_context():
            for i in range(250):
                try:
                    JobManager.update_job(job_id, "running", progress=i, payload="x" * 400)
                except Exception as exc:
                    exceptions.append(("writer", exc))

    def reader():
        with app.app_context():
            while not stop_flag.is_set():
                try:
                    data = JobManager.get_job(job_id)
                    if data is None or data.get("error") in ("Corrupt job file", "Invalid job state"):
                        corrupt_hits.append(data)
                except Exception as exc:
                    exceptions.append(("reader", exc))

    readers = [threading.Thread(target=reader) for _ in range(2)]
    w = threading.Thread(target=writer)
    for r in readers:
        r.start()
    w.start()
    w.join()
    stop_flag.set()
    for r in readers:
        r.join()

    assert exceptions == []
    assert corrupt_hits == []

    with app.app_context():
        final_job = JobManager.get_job(job_id)
        assert final_job["status"] == "running"
        assert final_job["progress"] == 249


def test_atomic_write_cleans_temp_file_on_failure(app):
    with app.app_context():
        job_id = JobManager.create_job()
        jobs_dir = JobManager._get_jobs_dir()

        with patch("utils.job_manager.os.replace", side_effect=OSError("disk error")):
            try:
                JobManager.update_job(job_id, "running", step=1)
            except OSError:
                pass

        leftover_tmps = glob.glob(os.path.join(jobs_dir, "*.tmp"))
        assert leftover_tmps == []
        # Original job file remains intact and parseable
        assert JobManager.get_job(job_id)["status"] == "queued"


def test_invalid_job_states_and_cleanup_races(app):
    with app.app_context():
        job_id = JobManager.create_job()
        job_file = JobManager._get_job_file(job_id)

        # Corrupt JSON
        with open(job_file, "w", encoding="utf-8") as f:
            f.write("{broken")
        assert JobManager.get_job(job_id) == {"status": "failed", "error": "Corrupt job file"}

        # Non-dict JSON
        with open(job_file, "w", encoding="utf-8") as f:
            f.write("[1, 2, 3]")
        assert JobManager.get_job(job_id) == {"status": "failed", "error": "Invalid job state"}

        # Timeout handling writes failed state atomically
        JobManager.update_job(job_id, "running", created_at=time.time() - 600)
        timed_out = JobManager.get_job(job_id, timeout_seconds=300)
        assert timed_out["status"] == "failed"
        assert timed_out["error"] == "Job timed out."


def test_job_locks_remain_bounded(app):
    JobManager._job_locks.clear()
    with app.app_context():
        for _ in range(JobManager._MAX_LOCK_ENTRIES + 40):
            jid = str(uuid.uuid4())
            with JobManager._job_lock(jid):
                pass
        assert len(JobManager._job_locks) <= JobManager._MAX_LOCK_ENTRIES
