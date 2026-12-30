import io
import json
import logging
import os
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
from ibm_watsonx_ai.wml_client_error import ApiRequestFailure

from agents.clients import granite_client as gc
from services.resume_service import run_dashboard_analysis
from utils.file_validator import (
    RESUME_RETENTION_SECONDS,
    cleanup_abandoned_resumes,
    resolve_safe_resume_path,
)
from utils.job_manager import JobManager
from utils.session_manager import STATUS_COMPLETED, STATUS_FAILED, STATUS_IN_PROGRESS


def _make_sdk_error(status_code, body_dict, headers=None):
    req = httpx.Request("POST", "https://us-south.ml.cloud.ibm.com/ml/v1/text/chat?version=2026-06-10")
    resp = httpx.Response(
        status_code=status_code,
        json=body_dict,
        headers=headers or {},
        request=req,
    )
    return ApiRequestFailure("Failure during chat.", resp)


def _upload_pdf(client, pdf_bytes, name="cand.pdf", role="Frontend Developer"):
    res = client.post(
        "/api/upload",
        data={"role": role, "resume": (io.BytesIO(pdf_bytes), name)},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    return res.get_json()


def _poll_until_terminal(client, job_id, max_tries=40):
    data = None
    for _ in range(max_tries):
        res = client.get(f"/api/dashboard/status/{job_id}")
        assert res.status_code == 200
        data = res.get_json()
        if data.get("status") in ("completed", "failed"):
            return data
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not terminate in time: {data}")


# ---------------------------------------------------------------------------
# 1–9. Structured SDK Error Classification (no bare numeric substring scanning)
# ---------------------------------------------------------------------------

def test_sdk_nested_http_429_variants_and_no_bare_substring_false_positives():
    # 1 & 2. Actual IBM SDK ApiRequestFailure: 429 consumption_limit_reached (concurrent limit 10)
    exc_conc = _make_sdk_error(
        429,
        {
            "errors": [{
                "code": "consumption_limit_reached",
                "message": "The usage limit for the current plan has been reached: the total number of free concurrent requests for model meta-llama/llama-3-3-70b-instruct has reached its limit 10. Please try again later",
            }],
            "trace": "768096c0507e5227961299c254b9daf6",
            "status_code": 429,
        },
        headers={"Retry-After": "12"},
    )
    c_conc = gc._classify_ibm_error(exc_conc)
    assert isinstance(c_conc, gc.TransientIBMError)
    assert c_conc.category == "concurrency_limit"
    assert c_conc.http_status == 429
    assert c_conc.provider_code == "consumption_limit_reached"
    assert c_conc.retry_after == 12.0
    assert c_conc.auto_retry is False  # No immediate retry amplification
    assert c_conc.retryable is True
    assert "busy" in str(c_conc).lower()
    assert "monthly" not in str(c_conc).lower()
    assert c_conc.trace_id == "768096c0507e5227961299c254b9daf6"

    # 3. Ordinary temporary rate limit (429)
    exc_rl = _make_sdk_error(429, {"errors": [{"code": "rate_limit_exceeded", "message": "Rate limit exceeded. Too many requests."}]})
    c_rl = gc._classify_ibm_error(exc_rl)
    assert isinstance(c_rl, gc.TransientIBMError)
    assert c_rl.category == "rate_limit"
    assert c_rl.retryable is True
    assert c_rl.auto_retry is True

    # 4. Explicit monthly quota exhaustion (429) -> permanent, non-retryable
    exc_mq = _make_sdk_error(429, {"errors": [{"code": "monthly_quota_exceeded", "message": "Monthly token quota exhausted until next reset."}]})
    c_mq = gc._classify_ibm_error(exc_mq)
    assert isinstance(c_mq, gc.PermanentIBMError)
    assert c_mq.category == "monthly_quota_exhausted"
    assert c_mq.retryable is False
    assert c_mq.auto_retry is False

    # 5. Unknown/ambiguous HTTP 429 without sufficient evidence
    exc_unk = _make_sdk_error(429, {"errors": [{"code": "limit_hit", "message": "Request denied."}]})
    c_unk = gc._classify_ibm_error(exc_unk)
    assert isinstance(c_unk, gc.TransientIBMError)
    assert c_unk.category == "rate_or_usage_limit_unknown"
    assert c_unk.auto_retry is False

    # 6. HTTP 401 and 403 distinguished cleanly
    c_401 = gc._classify_ibm_error(_make_sdk_error(401, {"errors": [{"code": "unauthorized", "message": "Invalid API key"}]}))
    c_403 = gc._classify_ibm_error(_make_sdk_error(403, {"errors": [{"code": "forbidden", "message": "No project access"}]}))
    assert c_401.category == "auth_error" and not c_401.retryable
    assert c_403.category == "authorization_error" and not c_403.retryable

    # 7. HTTP 404 and 503
    c_404 = gc._classify_ibm_error(_make_sdk_error(404, {"errors": [{"code": "model_not_supported", "message": "Withdrawn"}]}))
    c_503 = gc._classify_ibm_error(_make_sdk_error(503, {"errors": [{"code": "service_unavailable", "message": "Down"}]}))
    assert c_404.category == "model_unavailable" and not c_404.retryable
    assert c_503.category == "provider_unavailable" and c_503.retryable

    # 8. Network and timeout failures
    assert gc._classify_ibm_error(httpx.ConnectError("refused")).category == "network_error"
    assert gc._classify_ibm_error(httpx.ReadTimeout("timed out")).category == "timeout"

    # 9. Bare numeric HTTP-like strings inside unrelated exception/trace IDs MUST NOT misclassify
    weird = Exception("unexpected object trace=abc401def403ghi429jkl503mno")
    c_weird = gc._classify_ibm_error(weird)
    assert isinstance(c_weird, gc.PermanentIBMError)
    assert c_weird.category == "internal_or_unknown_error"
    assert c_weird.http_status is None


# ---------------------------------------------------------------------------
# 10–15. Retry-After, Deadline Init, No Amplification, Local Saturation & Permits
# ---------------------------------------------------------------------------

def test_retry_after_within_and_exceeding_budget_and_no_amplification():
    fake_model = MagicMock(model_id="meta-llama/llama-3-3-70b-instruct")

    # 10. Retry-After within remaining deadline sleeps and retries once
    exc_rl_short = _make_sdk_error(
        429,
        {"errors": [{"code": "rate_limit_exceeded", "message": "Rate limit exceeded."}]},
        headers={"Retry-After": "1"},
    )
    ok_resp = {"choices": [{"message": {"content": "{\"ok\": true}"}}]}
    with patch.object(gc, "get_watsonx_model", return_value=fake_model), \
         patch.object(gc, "_invoke_chat_with_timeout", side_effect=[exc_rl_short, ok_resp]) as m_inv, \
         patch("time.sleep") as m_sleep:
        text, err = gc.generate_ai_response("sys", "usr", deadline=time.monotonic() + 20.0)
        assert err is None and text == '{"ok": true}'
        assert m_inv.call_count == 2
        m_sleep.assert_called_once_with(1.0)

    # 11. Retry-After exceeding remaining deadline stops immediately without sleeping
    exc_rl_long = _make_sdk_error(
        429,
        {"errors": [{"code": "rate_limit_exceeded", "message": "Rate limit exceeded."}]},
        headers={"Retry-After": "30"},
    )
    with patch.object(gc, "get_watsonx_model", return_value=fake_model), \
         patch.object(gc, "_invoke_chat_with_timeout", side_effect=exc_rl_long) as m_inv, \
         patch("time.sleep") as m_sleep:
        text, err = gc.generate_ai_response("sys", "usr", deadline=time.monotonic() + 15.0)
        assert text is None and "rate limit" in err.lower()
        assert m_inv.call_count == 1
        m_sleep.assert_not_called()

    # 13. Concurrency saturation (429 consumption_limit_reached) performs ZERO immediate auto-retries
    exc_conc = _make_sdk_error(
        429,
        {"errors": [{"code": "consumption_limit_reached", "message": "total number of free concurrent requests reached its limit 10"}]},
    )
    with patch.object(gc, "get_watsonx_model", return_value=fake_model), \
         patch.object(gc, "_invoke_chat_with_timeout", side_effect=exc_conc) as m_inv, \
         patch("time.sleep") as m_sleep:
        text, err = gc.generate_ai_response("sys", "usr", deadline=time.monotonic() + 50.0)
        assert text is None and "busy" in err.lower()
        assert m_inv.call_count == 1
        m_sleep.assert_not_called()
        assert gc.get_last_ai_error_meta()["retryable"] is True

    # Permanent 401/403/monthly quota perform ZERO retries
    for perm_exc in (
        _make_sdk_error(401, {"errors": [{"code": "unauthorized", "message": "Bad key"}]}),
        _make_sdk_error(403, {"errors": [{"code": "forbidden", "message": "No access"}]}),
        _make_sdk_error(429, {"errors": [{"code": "monthly_quota_exceeded", "message": "Monthly quota exceeded"}]}),
    ):
        with patch.object(gc, "get_watsonx_model", return_value=fake_model), \
             patch.object(gc, "_invoke_chat_with_timeout", side_effect=perm_exc) as m_inv:
            text, _ = gc.generate_ai_response("sys", "usr", deadline=time.monotonic() + 50.0)
            assert text is None and m_inv.call_count == 1
            assert gc.get_last_ai_error_meta()["retryable"] is False


def test_init_consuming_deadline_and_timed_out_worker_permit_not_released_early():
    # 12. Expired deadline prevents model init / lock blocking
    gc.reset_watsonx_model()
    with patch.object(gc, "Credentials") as m_cred:
        text, err = gc.generate_ai_response("sys", "usr", deadline=time.monotonic() - 0.1)
        assert text is None and "busy" in err.lower() or "timed out" in err.lower()
        m_cred.assert_not_called()

    # 14 & 15. Timed-out HTTP worker holds its _chat_slots permit until _call finishes
    release = threading.Event()

    class SlowModel:
        model_id = "mock"

        def chat(self, **kwargs):
            release.wait(timeout=1.5)
            return {"choices": [{"message": {"content": "ok"}}]}

    initial_permits = gc._chat_slots._value
    try:
        try:
            gc._invoke_chat_with_timeout(SlowModel(), [{"role": "user", "content": "hi"}], timeout_seconds=0.05)
            raise AssertionError("Expected timeout")
        except gc.TransientIBMError as exc:
            assert exc.category == "timeout"

        # Immediately after timeout, permit MUST still be held (not prematurely released!)
        assert gc._chat_slots._value == initial_permits - 1
    finally:
        release.set()
        deadline = time.monotonic() + 2.0
        while gc._chat_slots._value != initial_permits and time.monotonic() < deadline:
            time.sleep(0.02)
    assert gc._chat_slots._value == initial_permits


# ---------------------------------------------------------------------------
# 16–26. Resume Preservation, Retry In-Place, Cleanup, Isolation & Duplicate Guards
# ---------------------------------------------------------------------------

def test_recoverable_429_preserves_pdf_and_role_retries_without_reupload_and_deletes_on_success(app, client, synthetic_pdf_bytes):
    # Upload as Frontend Developer -> verify server workflow payload included for navbar sync (28)
    up = _upload_pdf(client, synthetic_pdf_bytes, name="fe.pdf", role="Frontend Developer")
    fn = up["filename"]
    assert up["role"] == "Frontend Developer"
    assert up["workflow"]["dashboard_unlocked"] is True
    assert up["workflow"]["interview_unlocked"] is False
    assert up["workflow"]["coding_unlocked"] is False
    assert up["workflow"]["roadmap_unlocked"] is False
    assert up["workflow"]["report_unlocked"] is False

    resume_path = Path(app.config["UPLOAD_FOLDER"]) / "resumes" / fn
    assert resume_path.is_file()

    # Attempt 1 hits SDK 429 concurrency limit (recoverable)
    exc_conc = _make_sdk_error(
        429,
        {"errors": [{"code": "consumption_limit_reached", "message": "concurrent requests limit 10 reached"}]},
    )
    fake_model = MagicMock(model_id="meta-llama/llama-3-3-70b-instruct")
    with patch.object(gc, "get_watsonx_model", return_value=fake_model), \
         patch.object(gc, "_invoke_chat_with_timeout", side_effect=exc_conc):
        start1 = client.post("/api/dashboard/start", json={"filename": fn, "role": "Software Engineer"})  # spoofed role ignored!
        assert start1.status_code == 200
        job1 = start1.get_json()["job_id"]
        st1 = _poll_until_terminal(client, job1)

    # 16, 18, 29: PDF retained, Frontend Developer preserved, downstream still locked!
    assert st1["status"] == "failed"
    assert st1["retryable"] is True
    assert st1["resume_available"] is True
    assert st1["role"] == "Frontend Developer"
    assert "busy" in st1["error"].lower()
    assert resume_path.is_file()
    # Phase 9C-B2: /interview opens in Role-Only Mode and /coding exposes curated bank
    # while resume analysis remains incomplete (no resume personalization claimed).
    assert "Role-Only Mode" in client.get("/interview").get_data(as_text=True)
    assert 'id="coding-no-resume-notice"' in client.get("/coding").get_data(as_text=True)

    # 26 & 27: Legacy owned URL redirects to clean /dashboard; refresh renders failed state with NO spinner and NO auto-start!
    legacy_redir = client.get(f"/dashboard?filename={fn}&role=Backend+Developer", follow_redirects=False)
    assert legacy_redir.status_code == 302
    assert legacy_redir.headers.get("Location", "").endswith("/dashboard")
    dash_failed = client.get("/dashboard").get_data(as_text=True)
    assert 'id="initial-state-data" value="failed"' in dash_failed
    assert 'id="loading-active" class="d-none"' in dash_failed
    assert 'id="retry-analysis-btn"' in dash_failed
    assert "Frontend Developer" in dash_failed
    assert "busy" in dash_failed.lower()
    # Non-retry start POST must NOT silently restart failed job
    no_restart = client.post("/api/dashboard/start", json={"filename": fn, "role": "Frontend Developer"})
    assert no_restart.get_json()["status"] == "failed"
    assert no_restart.get_json()["job_id"] == job1

    # 17 & 19: Explicit retry succeeds without re-upload, preserves role, computes deterministic score, and deletes PDF afterward!
    good_json = json.dumps({
        "candidate_summary": "Strong backend/frontend dev.",
        "ats_score": 87,  # Ignored by Phase 3C deterministic scoring engine
        "strengths": ["Engineering"],
        "improvements": ["Unit tests"],
        "recommended_topics": ["Accessibility"],
        "suggestions": ["Add metrics"],
        "profile": {
            "experience_level": "entry_level",
            "programming_languages": [
                {"name": "Python", "usage": "listed", "ref": "L1", "q": "Python Flask Developer with AWS and SQL experience"},
                {"name": "SQL", "usage": "listed", "ref": "L1", "q": "Python Flask Developer with AWS and SQL experience"},
            ],
            "frameworks": [
                {"name": "Flask", "usage": "listed", "ref": "L1", "q": "Python Flask Developer with AWS and SQL experience"},
            ],
            "cloud_devops_tools": [
                {"name": "AWS", "usage": "listed", "ref": "L1", "q": "Python Flask Developer with AWS and SQL experience"},
            ],
        },
    })
    with patch.object(gc, "get_watsonx_model", return_value=fake_model), \
         patch.object(gc, "_invoke_chat_with_timeout", return_value={"choices": [{"message": {"content": good_json}}]}):
        retry = client.post("/api/dashboard/start", json={"filename": fn, "role": "Frontend Developer", "retry": True})
        assert retry.status_code == 200
        job2 = retry.get_json()["job_id"]
        assert job2 != job1
        st2 = _poll_until_terminal(client, job2)

    assert st2["status"] == "completed"
    assert st2["score_is_fallback"] is False
    assert not resume_path.exists()
    with client.session_transaction() as sess:
        assert sess["target_role"] == "Frontend Developer"
        assert isinstance(sess["ats_score"], int) and 0 <= sess["ats_score"] <= 100
        assert sess["ats_score"] != 87  # LLM-emitted score never controls official score
        assert sess["assessment_status"] == "completed"
        assert sess["resume_status"] == STATUS_COMPLETED
    assert client.get("/interview").status_code == 200
    assert client.get("/coding").status_code == 200


def test_expired_pdf_recovery_and_abandoned_cleanup_respects_active_jobs(app, client, synthetic_pdf_bytes):
    # 20. Expired retained PDF cannot be retried -> 410 and cleanup
    up = _upload_pdf(client, synthetic_pdf_bytes, name="old.pdf", role="Frontend Developer")
    fn = up["filename"]
    path = Path(app.config["UPLOAD_FOLDER"]) / "resumes" / fn
    old_ts = time.time() - (RESUME_RETENTION_SECONDS + 120)
    os.utime(path, (old_ts, old_ts))

    exp = client.post("/api/dashboard/start", json={"filename": fn, "role": "Frontend Developer", "retry": True})
    assert exp.status_code == 410
    assert exp.get_json()["resume_available"] is False
    assert not path.exists()

    # 21. Abandoned cleanup deletes old inactive PDF while preserving active-job PDF and unrelated files
    resumes_dir = Path(app.config["UPLOAD_FOLDER"]) / "resumes"
    resumes_dir.mkdir(parents=True, exist_ok=True)
    abandoned = resumes_dir / ("resume_" + "d" * 32 + ".pdf")
    active_pdf = resumes_dir / ("resume_" + "e" * 32 + ".pdf")
    unrelated = resumes_dir / "notes.txt"
    abandoned.write_bytes(synthetic_pdf_bytes)
    active_pdf.write_bytes(synthetic_pdf_bytes)
    unrelated.write_text("keep", encoding="utf-8")
    os.utime(abandoned, (old_ts, old_ts))
    os.utime(active_pdf, (old_ts, old_ts))

    with app.app_context():
        active_job = JobManager.create_job(filename=active_pdf.name, role="SWE", owner_token="t")
        JobManager.update_job(active_job, "running")
        # JobManager.create_job() already cleans abandoned PDFs automatically
        assert not abandoned.exists()
        assert active_pdf.exists()
        # Re-create an abandoned file to test direct cleanup_abandoned_resumes() return count too
        abandoned.write_bytes(synthetic_pdf_bytes)
        os.utime(abandoned, (old_ts, old_ts))
        removed = cleanup_abandoned_resumes(app.config["UPLOAD_FOLDER"])

    assert removed == 1
    assert not abandoned.exists()
    assert active_pdf.exists()
    assert unrelated.exists()


def test_duplicate_clicks_multitab_replacement_and_cross_session_isolation(app, client, synthetic_pdf_bytes):
    up = _upload_pdf(client, synthetic_pdf_bytes, name="mt.pdf", role="Frontend Developer")
    fn = up["filename"]
    with client.session_transaction() as sess:
        owner = sess["job_owner_token"]

    gate = threading.Event()
    release = threading.Event()

    def slow_analyze(*args, **kwargs):
        gate.set()
        release.wait(timeout=2.0)
        return {"status": "error", "message": "busy", "retryable": True, "failure_category": "concurrency_limit"}

    with patch("services.resume_service.analyze_resume", side_effect=slow_analyze):
        # 24 & 25: Two tabs starting same file share ONE single active job_id
        r1 = client.post("/api/dashboard/start", json={"filename": fn, "role": "Frontend Developer"})
        assert r1.status_code == 200
        jid1 = r1.get_json()["job_id"]
        assert gate.wait(timeout=1.5)

        tab2 = app.test_client()
        with tab2.session_transaction() as sess:
            sess["uploaded_filename"] = fn
            sess["uploaded_role"] = "Frontend Developer"
            sess["active_job_id"] = jid1
            sess["active_job_role"] = "Frontend Developer"
            sess["job_owner_token"] = owner
        r2 = tab2.post("/api/dashboard/start", json={"filename": fn, "role": "Frontend Developer"})
        assert r2.status_code == 200
        assert r2.get_json()["job_id"] == jid1

        # 22: Separate session cannot access fn or jid1
        stranger = app.test_client()
        assert stranger.post("/api/dashboard/start", json={"filename": fn, "role": "Frontend Developer"}).status_code == 403
        assert stranger.get(f"/api/dashboard/status/{jid1}").status_code == 403

        # 23: Replacement upload during older analysis preserves new upload; old job cannot contaminate
        up2 = _upload_pdf(client, synthetic_pdf_bytes, name="mt2.pdf", role="Backend Developer")
        fn2 = up2["filename"]
        assert fn2 != fn
        release.set()

    time.sleep(0.2)
    assert client.get(f"/api/dashboard/status/{jid1}").status_code == 403
    with client.session_transaction() as sess:
        assert sess["uploaded_filename"] == fn2
        assert sess["uploaded_role"] == "Backend Developer"
        assert sess["resume_status"] == STATUS_IN_PROGRESS


# ---------------------------------------------------------------------------
# 31. Privacy-Safe Structured Diagnostic Logging
# ---------------------------------------------------------------------------

def test_diagnostic_logs_contain_structured_fields_and_zero_secrets_or_pii(caplog, app, synthetic_pdf_bytes):
    caplog.set_level(logging.INFO)
    secret_key = "SUPER_SECRET_API_KEY_12345"
    resume_pii = "PrivateCandidateName_999888777"
    fake_model = MagicMock(model_id="meta-llama/llama-3-3-70b-instruct")
    exc = _make_sdk_error(
        429,
        {
            "errors": [{"code": "consumption_limit_reached", "message": f"free concurrent requests limit 10 {secret_key}"}],
            "trace": "trace-abc-123",
        },
        headers={"Retry-After": "9"},
    )
    with patch.dict(os.environ, {"WATSONX_API_KEY": secret_key}), \
         patch.object(gc, "get_watsonx_model", return_value=fake_model), \
         patch.object(gc, "_invoke_chat_with_timeout", side_effect=exc):
        gc.set_ai_log_context(operation="resume_analysis", correlation_id="job12345")
        try:
            text, err = gc.generate_ai_response("SYS_PROMPT_SECRET", f"USER_PROMPT_{resume_pii}")
        finally:
            gc.clear_ai_log_context()

    assert text is None and "busy" in err.lower()
    joined = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "ai_call op=resume_analysis" in joined
    assert "corr=job12345" in joined
    assert "status=429" in joined
    assert "provider_code=consumption_limit_reached" in joined
    assert "category=concurrency_limit" in joined
    assert "retryable=True" in joined
    assert "retry_after=9.0" in joined
    assert "trace=trace-abc-123" in joined
    # Zero sensitive leakage!
    assert secret_key not in joined
    assert resume_pii not in joined
    assert "SYS_PROMPT_SECRET" not in joined


# ---------------------------------------------------------------------------
# 27 & 28. Frontend JS Static Contract Check (no innerHTML, centralized nav sync)
# ---------------------------------------------------------------------------

def test_frontend_uses_centralized_nav_sync_and_safe_dom():
    root = Path(__file__).resolve().parent.parent
    main_js = (root / "static" / "js" / "main.js").read_text(encoding="utf-8")
    upload_js = (root / "static" / "js" / "upload.js").read_text(encoding="utf-8")
    dash_js = (root / "static" / "js" / "dashboard.js").read_text(encoding="utf-8")
    assert "window.syncNavbarWorkflow" in main_js
    assert "window.syncNavbarWorkflow(response.workflow)" in upload_js
    assert "loading-active" in dash_js
    assert "retry-analysis-btn" in dash_js
    for txt in (main_js, upload_js, dash_js):
        assert ".innerHTML" not in txt
        assert "onclick=" not in txt.lower()
