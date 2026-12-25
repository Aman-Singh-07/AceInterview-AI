import io
import json
import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import app as app_module
from agents.clients import granite_client as gc
from agents.resume.resume_agent import resume_cache
from config import Config
from utils.file_validator import RESUME_RETENTION_SECONDS
from utils.job_manager import JobManager
from utils.session_manager import STATUS_COMPLETED, STATUS_FAILED


def _upload_pdf(client, pdf_bytes, name="cand.pdf", role="Frontend Developer"):
    res = client.post(
        "/api/upload",
        data={"role": role, "resume": (io.BytesIO(pdf_bytes), name)},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    return res.get_json()


def test_startup_sweep_and_deduplicated_periodic_sweeper(tmp_path, monkeypatch, synthetic_pdf_bytes):
    upload_dir = tmp_path / "uploads"
    resumes_dir = upload_dir / "resumes"
    jobs_dir = upload_dir / "jobs"
    resumes_dir.mkdir(parents=True)
    jobs_dir.mkdir(parents=True)
    sess_dir = tmp_path / "flask_session"
    sess_dir.mkdir()

    old_ts = time.time() - (RESUME_RETENTION_SECONDS + 300)
    expired_pdf = resumes_dir / ("resume_" + "a" * 32 + ".pdf")
    active_pdf = resumes_dir / ("resume_" + "b" * 32 + ".pdf")
    expired_job = jobs_dir / "11111111-1111-4111-8111-111111111111.json"
    active_job = jobs_dir / "22222222-2222-4222-8222-222222222222.json"

    expired_pdf.write_bytes(synthetic_pdf_bytes)
    active_pdf.write_bytes(synthetic_pdf_bytes)
    expired_job.write_text(json.dumps({"status": "failed", "created_at": old_ts, "filename": expired_pdf.name}), encoding="utf-8")
    active_job.write_text(json.dumps({"status": "running", "created_at": time.time(), "filename": active_pdf.name}), encoding="utf-8")
    os.utime(expired_pdf, (old_ts, old_ts))
    os.utime(active_pdf, (old_ts, old_ts))
    os.utime(expired_job, (old_ts, old_ts))

    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(upload_dir))
    monkeypatch.setattr(Config, "SESSION_FILE_DIR", str(sess_dir))

    # Startup sweep runs immediately inside create_app() with zero traffic!
    test_app = app_module.create_app()
    assert not expired_pdf.exists()
    assert not expired_job.exists()
    assert active_pdf.exists()
    assert active_job.exists()

    # Periodic sweeper deduplicates strictly to 1 thread per canonical upload folder
    key = os.path.realpath(str(upload_dir))
    try:
        assert app_module._ensure_cleanup_sweeper(test_app) is True
        assert app_module._ensure_cleanup_sweeper(test_app) is False
        assert app_module._cleanup_sweepers[key]["thread"].is_alive()

        # Re-add an abandoned PDF and verify _run_retention_sweep removes it without uploads
        orphan = resumes_dir / ("resume_" + "c" * 32 + ".pdf")
        orphan.write_bytes(synthetic_pdf_bytes)
        os.utime(orphan, (old_ts, old_ts))
        app_module._run_retention_sweep(test_app)
        assert not orphan.exists()
        assert active_pdf.exists()
    finally:
        entry = app_module._cleanup_sweepers.pop(key, None)
        if entry:
            entry["stop"].set()
            entry["thread"].join(timeout=1.0)


def test_delayed_sdk_init_exhausting_deadline_skips_inference_and_retries(monkeypatch):
    gc.reset_watsonx_model()
    monkeypatch.setenv("WATSONX_API_KEY", "fake_key")
    monkeypatch.setenv("WATSONX_PROJECT_ID", "fake_proj")
    fake_model = MagicMock(model_id="meta-llama/llama-3-3-70b-instruct")

    def slow_model_inference(**kwargs):
        time.sleep(0.75)
        return fake_model

    with patch.object(gc, "Credentials", return_value=MagicMock()), \
         patch.object(gc, "ModelInference", side_effect=slow_model_inference), \
         patch.object(gc, "_invoke_chat_with_timeout") as m_chat:
        # Budget 0.6s -> slow init (0.75s) exhausts deadline before attempt 1
        text, err = gc.generate_ai_response("sys", "usr", deadline=time.monotonic() + 0.6)
        assert text is None
        assert "took too long" in err.lower()
        m_chat.assert_not_called()
        assert gc.get_last_ai_error_meta()["category"] == "timeout"

    gc.reset_watsonx_model()


def test_two_tabs_retrying_failed_job_with_stale_session_share_one_new_job(app, client, synthetic_pdf_bytes):
    up = _upload_pdf(client, synthetic_pdf_bytes, name="two_tab.pdf", role="Frontend Developer")
    fn = up["filename"]
    with client.session_transaction() as sess:
        owner = sess["job_owner_token"]

    with app.app_context():
        failed_jid = JobManager.create_job(filename=fn, role="Frontend Developer", owner_token=owner)
        JobManager.update_job(failed_jid, "failed", error="busy", retryable=True, resume_retained=True)
    with client.session_transaction() as sess:
        sess["active_job_id"] = failed_jid
        sess["active_job_role"] = "Frontend Developer"
        sess["resume_status"] = STATUS_FAILED

    # Tab 2 holds a pre-commit stale snapshot still pointing at failed_jid
    tab2 = app.test_client()
    with tab2.session_transaction() as sess:
        sess["uploaded_filename"] = fn
        sess["uploaded_role"] = "Frontend Developer"
        sess["active_job_id"] = failed_jid
        sess["active_job_role"] = "Frontend Developer"
        sess["job_owner_token"] = owner
        sess["resume_status"] = STATUS_FAILED

    gate = threading.Event()
    release = threading.Event()
    created_count = 0
    cnt_lock = threading.Lock()

    def slow_analyze(*args, **kwargs):
        nonlocal created_count
        with cnt_lock:
            created_count += 1
        gate.set()
        release.wait(timeout=2.0)
        return {"status": "error", "message": "busy", "retryable": True, "failure_category": "concurrency_limit"}

    with patch("services.resume_service.analyze_resume", side_effect=slow_analyze):
        r1 = client.post("/api/dashboard/start", json={"filename": fn, "role": "Frontend Developer", "retry": True})
        assert r1.status_code == 200
        new_jid1 = r1.get_json()["job_id"]
        assert new_jid1 != failed_jid
        assert gate.wait(timeout=1.5)

        # Tab 2 retries while still having failed_jid in its stale session -> MUST reuse new_jid1!
        r2 = tab2.post("/api/dashboard/start", json={"filename": fn, "role": "Frontend Developer", "retry": True})
        assert r2.status_code == 200
        assert r2.get_json()["job_id"] == new_jid1
        release.set()

    time.sleep(0.15)
    assert created_count == 1


def test_status_poll_purges_expired_failed_pdf_and_cache_ttl_bounded(app, client, synthetic_pdf_bytes):
    assert resume_cache.ttl == 900
    assert resume_cache.maxsize == 32

    up = _upload_pdf(client, synthetic_pdf_bytes, name="exp_poll.pdf", role="Frontend Developer")
    fn = up["filename"]
    path = Path(app.config["UPLOAD_FOLDER"]) / "resumes" / fn
    with client.session_transaction() as sess:
        owner = sess["job_owner_token"]
    with app.app_context():
        jid = JobManager.create_job(filename=fn, role="Frontend Developer", owner_token=owner)
        JobManager.update_job(jid, "failed", error="busy", retryable=True, resume_retained=True)
    with client.session_transaction() as sess:
        sess["active_job_id"] = jid
        sess["active_job_role"] = "Frontend Developer"

    old_ts = time.time() - (RESUME_RETENTION_SECONDS + 60)
    os.utime(path, (old_ts, old_ts))

    poll = client.get(f"/api/dashboard/status/{jid}")
    assert poll.status_code == 200
    body = poll.get_json()
    assert body["resume_available"] is False
    assert body["retryable"] is False
    assert not path.exists()


def test_timed_out_stale_worker_cannot_overwrite_newer_completed_resume(app, client, synthetic_pdf_bytes):
    # Reach completed Frontend Developer analysis via upload 1
    up1 = _upload_pdf(client, synthetic_pdf_bytes, name="v1.pdf", role="Frontend Developer")
    fn1 = up1["filename"]
    with client.session_transaction() as sess:
        owner1 = sess["job_owner_token"]
    with app.app_context():
        jid1 = JobManager.create_job(filename=fn1, role="Frontend Developer", owner_token=owner1)

    # Replacement upload 2 happens before job1 finishes
    up2 = _upload_pdf(client, synthetic_pdf_bytes, name="v2.pdf", role="Backend Developer")
    fn2 = up2["filename"]
    path2 = Path(app.config["UPLOAD_FOLDER"]) / "resumes" / fn2

    # Late worker 1 writes a stale completed result to job1
    with app.app_context():
        JobManager.update_job(jid1, "completed", data={"ats_score": 11}, filename=fn1, role="Frontend Developer")

    # Session must reject job1 (403) and keep v2 PDF & role intact
    assert client.get(f"/api/dashboard/status/{jid1}").status_code == 403
    assert path2.is_file()
    with client.session_transaction() as sess:
        assert sess["uploaded_filename"] == fn2
        assert sess["uploaded_role"] == "Backend Developer"
        assert sess.get("ats_score") is None
