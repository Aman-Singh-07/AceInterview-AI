"""
tests/test_phase9b_production_hardening.py

Phase 9B regression tests covering:
- Workstream A (F-01): Reverse-proxy-aware client IP extraction & rate-limit storage validation
- Workstream B: Bounded in-process background-job admission, queuing, draining & cleanup
- Workstream C (F-09): PDF size, page-count, per-page/total text caps & failure cleanup
- Workstream D (F-06): Shared Watsonx HTTPX client timeout isolation across short/normal deadlines
- Workstream E (F-03 & F-15): Fail-closed CODE_RUNNER_ORIGIN & production config validation
"""

import io
import json
import logging
import os
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import pytest

from agents.clients import granite_client as gc
from app import create_app
from config import Config, _parse_trust_proxy_count, _validate_rate_limit_storage_uri
from utils.file_validator import MAX_FILE_SIZE, validate_file
from utils.job_manager import JobCapacityError, JobManager
from utils.pdf_parser import extract_resume_from_pdf


def _build_multipage_pdf(page_texts):
    """Builds a minimal valid multi-page PDF purely in memory (zero PII)."""
    objs = []
    # Obj 1: Catalog, Obj 2: Pages, Obj 3: Font
    kids_refs = []
    page_objs = []
    next_id = 4
    for text in page_texts:
        safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 10 Tf 36 750 Td ({safe}) Tj ET".encode("latin-1", errors="replace")
        page_id = next_id
        content_id = next_id + 1
        next_id += 2
        kids_refs.append(f"{page_id} 0 R")
        page_objs.append(
            f"{page_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {content_id} 0 R /Resources << /Font << /F1 3 0 R >> >> >>\nendobj\n".encode("ascii")
        )
        page_objs.append(
            f"{content_id} 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"\nendstream\nendobj\n"
        )
    objs.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    objs.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{' '.join(kids_refs)}] /Count {len(page_texts)} >>\nendobj\n".encode("ascii")
    )
    objs.append(b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n")
    objs.extend(page_objs)

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return buf.getvalue()


def _make_isolated_app(tmp_path, monkeypatch, **config_overrides):
    upload_dir = tmp_path / "uploads"
    session_dir = tmp_path / "flask_session"
    upload_dir.mkdir(parents=True, exist_ok=True)
    session_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(upload_dir))
    monkeypatch.setattr(Config, "SESSION_FILE_DIR", str(session_dir))
    for k, v in config_overrides.items():
        monkeypatch.setattr(Config, k, v)
    app = create_app()
    app.config.update({"TESTING": True, "WTF_CSRF_ENABLED": False})
    return app


# ---------------------------------------------------------------------------
# Workstream A (F-01): Reverse-proxy IP extraction & rate-limit storage
# ---------------------------------------------------------------------------

class TestProxyAwareRateLimiting:
    def test_proxy_count_rejects_invalid_values(self):
        assert _parse_trust_proxy_count(None) == 0
        assert _parse_trust_proxy_count("") == 0
        assert _parse_trust_proxy_count("0") == 0
        assert _parse_trust_proxy_count("1") == 1
        assert _parse_trust_proxy_count("3") == 3
        for bad in ("-1", "4", "abc", "1.5", True):
            with pytest.raises(ValueError, match="TRUST_PROXY_COUNT"):
                _parse_trust_proxy_count(bad)

    def test_storage_uri_validation_never_leaks_credentials(self):
        assert _validate_rate_limit_storage_uri(None) == "memory://"
        assert _validate_rate_limit_storage_uri("memory://") == "memory://"
        assert _validate_rate_limit_storage_uri("redis://cache.example:6379/0") == "redis://cache.example:6379/0"
        assert _validate_rate_limit_storage_uri("rediss://user:secret_pw@cache.example:6380/0").startswith("rediss://")

        secret_uri = "ftp://admin:TOP_SECRET_PW_987@evil.example/db"
        with pytest.raises(ValueError) as exc_info:
            _validate_rate_limit_storage_uri(secret_uri, raise_on_invalid=True)
        assert "TOP_SECRET_PW_987" not in str(exc_info.value)

        with pytest.raises(ValueError, match="host"):
            _validate_rate_limit_storage_uri("redis://", raise_on_invalid=True)

    def test_untrusted_proxy_ignores_spoofed_xff_header(self, tmp_path, monkeypatch):
        app = _make_isolated_app(tmp_path, monkeypatch, TRUST_PROXY_COUNT=0)

        @app.route("/__test_ip")
        def _ip():
            from flask import request
            return {"ip": request.remote_addr}

        c = app.test_client()
        r = c.get("/__test_ip", environ_base={"REMOTE_ADDR": "10.0.0.1"}, headers={"X-Forwarded-For": "203.0.113.99"})
        assert r.get_json()["ip"] == "10.0.0.1"

    def test_trusted_single_proxy_extracts_rightmost_hop_and_blocks_spoofing(self, tmp_path, monkeypatch):
        app = _make_isolated_app(tmp_path, monkeypatch, TRUST_PROXY_COUNT=1)

        @app.route("/__test_ip")
        def _ip():
            from flask import request
            return {"ip": request.remote_addr}

        c = app.test_client()
        # Client spoofs 198.51.100.7; proxy appends real client IP 203.0.113.42
        r = c.get(
            "/__test_ip",
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
            headers={"X-Forwarded-For": "198.51.100.7, 203.0.113.42"},
        )
        assert r.get_json()["ip"] == "203.0.113.42"

    def test_trusted_two_proxies_extracts_correct_hop(self, tmp_path, monkeypatch):
        app = _make_isolated_app(tmp_path, monkeypatch, TRUST_PROXY_COUNT=2)

        @app.route("/__test_ip")
        def _ip():
            from flask import request
            return {"ip": request.remote_addr}

        c = app.test_client()
        r = c.get(
            "/__test_ip",
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
            headers={"X-Forwarded-For": "192.0.2.5, 203.0.113.10, 10.20.0.2"},
        )
        assert r.get_json()["ip"] == "203.0.113.10"

    def test_limiter_isolates_distinct_client_ips_and_preserves_upload_limit(self, tmp_path, monkeypatch):
        app = _make_isolated_app(tmp_path, monkeypatch, TRUST_PROXY_COUNT=1, RATELIMIT_STORAGE_URI="memory://")
        app.config["RATELIMIT_ENABLED"] = True
        c = app.test_client()

        # Client A hits /api/upload 5 times -> 6th returns 429
        for i in range(5):
            r = c.post(
                "/api/upload",
                data={},
                environ_base={"REMOTE_ADDR": "10.0.0.1"},
                headers={"X-Forwarded-For": "203.0.113.11"},
            )
            assert r.status_code == 400, f"request {i + 1} expected 400 (no file), got {r.status_code}"
        r_limited = c.post(
            "/api/upload",
            data={},
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
            headers={"X-Forwarded-For": "203.0.113.11"},
        )
        assert r_limited.status_code == 429

        # Client B behind the exact same proxy IP is isolated and NOT blocked
        r_other = c.post(
            "/api/upload",
            data={},
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
            headers={"X-Forwarded-For": "203.0.113.22"},
        )
        assert r_other.status_code == 400

        # /health remains exempt
        for _ in range(10):
            assert c.get("/health", environ_base={"REMOTE_ADDR": "10.0.0.1"}, headers={"X-Forwarded-For": "203.0.113.11"}).status_code == 200

    def test_limiter_shared_across_concurrent_threads_single_worker(self, tmp_path, monkeypatch):
        app = _make_isolated_app(tmp_path, monkeypatch, TRUST_PROXY_COUNT=1, RATELIMIT_STORAGE_URI="memory://")
        app.config["RATELIMIT_ENABLED"] = True
        statuses = []
        lock = threading.Lock()

        def hit():
            c = app.test_client()
            r = c.post(
                "/api/upload",
                data={},
                environ_base={"REMOTE_ADDR": "10.0.0.1"},
                headers={"X-Forwarded-For": "203.0.113.55"},
            )
            with lock:
                statuses.append(r.status_code)

        threads = [threading.Thread(target=hit) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        assert statuses.count(400) == 5
        assert statuses.count(429) == 3

    def test_limiter_init_failure_fails_closed_without_secret_leak(self, tmp_path, monkeypatch):
        upload_dir = tmp_path / "uploads"
        session_dir = tmp_path / "flask_session"
        upload_dir.mkdir()
        session_dir.mkdir()
        monkeypatch.setattr(Config, "UPLOAD_FOLDER", str(upload_dir))
        monkeypatch.setattr(Config, "SESSION_FILE_DIR", str(session_dir))
        monkeypatch.setattr(Config, "RATELIMIT_STORAGE_URI", "redis://u:MY_SUPER_SECRET_PW@127.0.0.1:1/0")
        with patch("extensions.limiter.init_app", side_effect=ConnectionError("cannot reach MY_SUPER_SECRET_PW")):
            with pytest.raises(RuntimeError, match="Failed to initialize rate limiter") as exc_info:
                create_app()
        assert "MY_SUPER_SECRET_PW" not in str(exc_info.value)


# ---------------------------------------------------------------------------
# Workstream B: Bounded background-job admission & draining
# ---------------------------------------------------------------------------

class TestBoundedBackgroundJobAdmission:
    def test_accepts_within_capacity_rejects_overflow_drains_and_releases(self, app):
        gate = threading.Event()
        started_lock = threading.Lock()
        active_now = 0
        peak_active = 0
        completed = []
        done_all = threading.Event()
        total_expected = 3  # max_concurrent=1 + max_queued=2

        def worker(jid):
            nonlocal active_now, peak_active
            with started_lock:
                active_now += 1
                peak_active = max(peak_active, active_now)
            gate.wait(timeout=3.0)
            with started_lock:
                active_now -= 1
                completed.append(jid)
                if len(completed) == total_expected:
                    done_all.set()

        with app.app_context():
            j1 = JobManager.submit_with_admission(lambda: JobManager.create_job(role="SWE"), worker, lambda jid: (jid,), max_concurrent=1, max_queued=2)
            j2 = JobManager.submit_with_admission(lambda: JobManager.create_job(role="SWE"), worker, lambda jid: (jid,), max_concurrent=1, max_queued=2)
            j3 = JobManager.submit_with_admission(lambda: JobManager.create_job(role="SWE"), worker, lambda jid: (jid,), max_concurrent=1, max_queued=2)

            # 4th job exceeds max_concurrent(1) + max_queued(2) -> rejected immediately
            with pytest.raises(JobCapacityError):
                JobManager.submit_with_admission(lambda: JobManager.create_job(role="SWE"), worker, lambda jid: (jid,), max_concurrent=1, max_queued=2)

            gate.set()
            assert done_all.wait(timeout=5.0)
            # Wait briefly for worker loop finally block to decrement counters
            deadline = time.time() + 2.0
            while time.time() < deadline and JobManager.get_capacity_snapshot()["active"] != 0:
                time.sleep(0.02)

            assert peak_active == 1
            assert set(completed) == {j1, j2, j3}
            snap = JobManager.get_capacity_snapshot()
            assert snap["active"] == 0
            assert snap["queued"] == 0
            assert snap["queue_depth"] == 0

    def test_capacity_released_on_create_error_worker_exception_and_start_failure(self, app):
        with app.app_context():
            # 1. create_job_fn failure releases reserved active slot
            with pytest.raises(RuntimeError, match="disk full"):
                JobManager.submit_with_admission(
                    lambda: (_ for _ in ()).throw(RuntimeError("disk full")),
                    lambda: None,
                    lambda jid: (),
                    max_concurrent=1,
                    max_queued=0,
                )
            assert JobManager.get_capacity_snapshot() == {"active": 0, "queued": 0, "queue_depth": 0}

            # 2. Worker exception does not leak capacity
            done = threading.Event()

            def boom(jid):
                try:
                    raise ValueError("synthetic boom")
                finally:
                    done.set()

            JobManager.submit_with_admission(lambda: JobManager.create_job(role="SWE"), boom, lambda jid: (jid,), max_concurrent=1, max_queued=0)
            assert done.wait(timeout=3.0)
            deadline = time.time() + 2.0
            while time.time() < deadline and JobManager.get_capacity_snapshot()["active"] != 0:
                time.sleep(0.02)
            assert JobManager.get_capacity_snapshot() == {"active": 0, "queued": 0, "queue_depth": 0}

            # 3. thread.start() failure marks job failed and releases slot
            with patch("utils.job_manager.threading.Thread.start", side_effect=RuntimeError("cannot start thread")):
                with pytest.raises(RuntimeError, match="cannot start thread"):
                    JobManager.submit_with_admission(
                        lambda: JobManager.create_job(role="SWE"),
                        lambda jid: None,
                        lambda jid: (jid,),
                        max_concurrent=1,
                        max_queued=0,
                    )
            assert JobManager.get_capacity_snapshot() == {"active": 0, "queued": 0, "queue_depth": 0}

    def test_api_dashboard_start_returns_503_with_retry_after_when_full_and_reuses_duplicates(
        self, client, app, synthetic_pdf_bytes, mock_granite_ai
    ):
        app.config["MAX_CONCURRENT_ANALYSIS_JOBS"] = 1
        app.config["MAX_QUEUED_ANALYSIS_JOBS"] = 0
        up = client.post("/api/upload", data={"role": "Backend Developer", "resume": (io.BytesIO(synthetic_pdf_bytes), "r.pdf")}, content_type="multipart/form-data")
        assert up.status_code == 200
        fname = up.get_json()["filename"]

        # Hold capacity with a synthetic admitted job
        release = threading.Event()
        entered = threading.Event()

        def blocker():
            entered.set()
            release.wait(timeout=3.0)

        with app.app_context():
            JobManager.submit_with_admission(lambda: JobManager.create_job(role="OTHER"), blocker, lambda jid: (), max_concurrent=1, max_queued=0)
            assert entered.wait(timeout=2.0)

            r_full = client.post("/api/dashboard/start", json={"filename": fname, "role": "Backend Developer"})
            assert r_full.status_code == 503
            assert r_full.headers.get("Retry-After") == "5"
            assert r_full.get_json()["retryable"] is True

            # Verify no orphan job was left in session
            with client.session_transaction() as sess:
                assert not sess.get("active_job_id")

            release.set()
            deadline = time.time() + 2.0
            while time.time() < deadline and JobManager.get_capacity_snapshot()["active"] != 0:
                time.sleep(0.02)

        # Now capacity is free -> first request creates job; duplicate reuses same job_id
        mock_granite_ai.return_value = (json.dumps({"candidate_summary": "ok"}), None)
        with patch("routes.upload_routes.run_dashboard_analysis"):
            r1 = client.post("/api/dashboard/start", json={"filename": fname, "role": "Backend Developer"})
            assert r1.status_code == 200
            jid1 = r1.get_json()["job_id"]
            r2 = client.post("/api/dashboard/start", json={"filename": fname, "role": "Backend Developer"})
            assert r2.status_code == 200
            assert r2.get_json()["job_id"] == jid1

    def test_cleanup_preserves_active_job_and_removes_stale_completed_job(self, app, tmp_path):
        with app.app_context():
            active_id = JobManager.create_job(filename="resume_" + "a" * 32 + ".pdf", role="SWE")
            old_id = JobManager.create_job(filename="resume_" + "b" * 32 + ".pdf", role="SWE")
            JobManager.update_job(old_id, "completed", data={"ok": True})
            old_path = tmp_path / "uploads" / "jobs" / f"{old_id}.json"
            past = time.time() - 1200
            os.utime(old_path, (past, past))

            JobManager.cleanup_stale_jobs(max_age_seconds=900)
            assert not old_path.exists()
            assert (tmp_path / "uploads" / "jobs" / f"{active_id}.json").exists()


# ---------------------------------------------------------------------------
# Workstream C (F-09): PDF validation & extraction resource bounds
# ---------------------------------------------------------------------------

class TestPdfResourceBounds:
    def test_validate_file_valid_exact_limit_oversize_page_cap_empty_corrupt_encrypted(self, synthetic_pdf_bytes):
        class _FS(io.BytesIO):
            def __init__(self, data, name="cv.pdf"):
                super().__init__(data)
                self.filename = name

        # Valid small PDF
        ok, err = validate_file(_FS(synthetic_pdf_bytes))
        assert ok is True and err is None

        # Exact limit passes (use 1024-byte boundary matching minimum configured floor)
        padded_1024 = synthetic_pdf_bytes + b" " * max(0, 1024 - len(synthetic_pdf_bytes))
        assert len(padded_1024) == 1024
        ok, err = validate_file(_FS(padded_1024), max_file_size=1024, max_pages=5)
        assert ok is True and err is None

        # Misreporting stream (tell() lies and returns 10 bytes) still caught by bounded read
        class _LyingStream(io.BytesIO):
            filename = "lie.pdf"
            def tell(self):
                return 10

        ok, err = validate_file(_LyingStream(padded_1024 + b"0"), max_file_size=1024)
        assert ok is False and "limit" in err.lower()

        # Exceeds max_file_size rejected before parsing
        oversize = _FS(padded_1024 + b"0")
        with patch("utils.file_validator.pdfplumber.open") as mock_open:
            ok, err = validate_file(oversize, max_file_size=1024)
            assert ok is False
            assert "limit" in err.lower()
            mock_open.assert_not_called()

        # Default 5 MB limit rejects 5 MB + 1 byte
        big = _FS(b"%PDF-1.4" + b"x" * (MAX_FILE_SIZE))
        ok, err = validate_file(big)
        assert ok is False and "5 MB" in err

        # Excessive page count rejected cleanly
        pdf_21 = _build_multipage_pdf([f"Experience page {i}" for i in range(21)])
        ok, err = validate_file(_FS(pdf_21), max_pages=20)
        assert ok is False and "20 pages" in err

        # Empty file & 0-page PDF
        ok, err = validate_file(_FS(b""))
        assert ok is False and "empty" in err.lower()

        # Malformed PDF -> generic message without path/traceback
        ok, err = validate_file(_FS(b"%PDF-1.4 not really valid pdf content"))
        assert ok is False and "corrupted" in err.lower() and "Traceback" not in err

        # Encrypted PDF error
        class PDFPasswordIncorrect(Exception):
            pass

        with patch("utils.file_validator.pdfplumber.open", side_effect=PDFPasswordIncorrect("/private/path/secret.pdf")):
            ok, err = validate_file(_FS(synthetic_pdf_bytes))
        assert ok is False and "password" in err.lower() and "/private/path" not in err

    def test_extract_resume_bounds_per_page_and_total_text(self, tmp_path):
        long_line = "Python SQL Docker API " * 80  # ~1,760 chars per page
        pdf_bytes = _build_multipage_pdf([long_line for _ in range(4)])
        pdf_path = tmp_path / "dense.pdf"
        pdf_path.write_bytes(pdf_bytes)

        res = extract_resume_from_pdf(
            str(pdf_path),
            max_pages=4,
            max_page_chars=700,
            max_total_chars=1500,
        )
        assert res["error"] is None
        assert res["metadata"]["partial_extraction"] is True
        assert res["metadata"]["page_text_truncated"] is True
        assert res["metadata"]["total_text_truncated"] is True
        assert all(c <= 700 for c in res["metadata"]["chars_per_page"])
        assert sum(res["metadata"]["chars_per_page"]) <= 1500

    def test_extract_resume_handles_parser_exception_without_path_leak(self, tmp_path):
        pdf_path = tmp_path / "secret_dir_name.pdf"
        pdf_path.write_bytes(b"%PDF-1.4")
        with patch("utils.pdf_parser.pdfplumber.open", side_effect=RuntimeError("/mnt/secret/user_cv.pdf boom")):
            res = extract_resume_from_pdf(str(pdf_path))
        assert res["text"] is None
        assert res["error_category"] == "corrupted_pdf"
        assert "/mnt/secret" not in res["error"]
        assert "Traceback" not in res["error"]

    def test_upload_cleans_up_temp_pdf_when_registration_fails(self, client, app, synthetic_pdf_bytes):
        resumes_dir = os.path.join(app.config["UPLOAD_FOLDER"], "resumes")
        with patch("routes.upload_routes.register_uploaded_resume", side_effect=RuntimeError("session failure")):
            r = client.post(
                "/api/upload",
                data={"role": "Backend Developer", "resume": (io.BytesIO(synthetic_pdf_bytes), "cv.pdf")},
                content_type="multipart/form-data",
            )
        assert r.status_code == 500
        leftovers = os.listdir(resumes_dir) if os.path.isdir(resumes_dir) else []
        assert leftovers == []


# ---------------------------------------------------------------------------
# Workstream D (F-06): Shared Watsonx HTTPX timeout not pinned on cold start
# ---------------------------------------------------------------------------

class TestWatsonxClientTimeoutIsolation:
    def test_short_cold_start_deadline_does_not_pin_shared_httpx_timeout(self, monkeypatch):
        gc.reset_watsonx_model()
        fake_httpx = SimpleNamespace(timeout=httpx.Timeout(1800.0))
        fake_model = SimpleNamespace(_client=SimpleNamespace(httpx_client=fake_httpx))

        monkeypatch.setenv("WATSONX_API_KEY", "dummy_test_key_only")
        monkeypatch.setenv("WATSONX_PROJECT_ID", "dummy_test_proj_only")
        monkeypatch.setattr(Config, "GRANITE_MODEL_ID", Config.ACTIVE_MODELS[0])

        with patch("agents.clients.granite_client.Credentials", return_value=MagicMock()), \
             patch("agents.clients.granite_client.ModelInference", return_value=fake_model):
            # First call has only 1.5s remaining on its deadline
            m1 = gc.get_watsonx_model(deadline=time.monotonic() + 1.5)
            assert m1 is fake_model
            assert fake_httpx.timeout.read == float(gc.DEFAULT_REQUEST_TIMEOUT)
            assert fake_httpx.timeout.connect == 10.0

            # Subsequent call with normal deadline reuses singleton with normal timeout
            m2 = gc.get_watsonx_model(deadline=time.monotonic() + gc.TOTAL_AI_BUDGET_SECONDS)
            assert m2 is m1
            assert fake_httpx.timeout.read == float(gc.DEFAULT_REQUEST_TIMEOUT)

        gc.reset_watsonx_model()

    def test_timeout_error_and_retry_behavior_without_credential_leak(self, monkeypatch, caplog):
        caplog.set_level(logging.WARNING)
        secret_key = "NEVER_LOG_THIS_KEY_999"
        monkeypatch.setenv("WATSONX_API_KEY", secret_key)
        monkeypatch.setenv("WATSONX_PROJECT_ID", "proj_123")
        fake_model = MagicMock()

        with patch.object(gc, "get_watsonx_model", return_value=fake_model), \
             patch.object(gc, "_invoke_chat_with_timeout", side_effect=httpx.ReadTimeout(f"timeout {secret_key}")):
            text, err = gc.generate_ai_response("sys", "user", timeout_seconds=1.0, deadline=time.monotonic() + 2.0)

        assert text is None
        assert "took too long" in err.lower()
        assert secret_key not in err
        assert secret_key not in "\n".join(r.getMessage() for r in caplog.records)


# ---------------------------------------------------------------------------
# Workstream E (F-03 & F-15): Fail-closed CODE_RUNNER_ORIGIN & prod config
# ---------------------------------------------------------------------------

class TestProductionConfigValidation:
    def test_empty_runner_origin_allowed_in_production(self):
        strong = "s" * 32
        Config.validate_for_runtime(
            {
                "TESTING": False,
                "DEBUG": False,
                "SECRET_KEY": strong,
                "GRANITE_MODEL_ID": Config.ACTIVE_MODELS[0],
                "SESSION_COOKIE_SECURE": True,
                "RAW_CODE_RUNNER_ORIGIN": "",
                "CODE_RUNNER_ORIGIN": "",
            },
            env={"FLASK_ENV": "production", "SECRET_KEY": strong},
        )

    def test_valid_https_runner_origin_allowed_in_production(self):
        strong = "s" * 32
        Config.validate_for_runtime(
            {
                "TESTING": False,
                "DEBUG": False,
                "SECRET_KEY": strong,
                "GRANITE_MODEL_ID": Config.ACTIVE_MODELS[0],
                "SESSION_COOKIE_SECURE": True,
                "RAW_CODE_RUNNER_ORIGIN": "https://runner.example.com",
                "CODE_RUNNER_ORIGIN": "https://runner.example.com",
            },
            env={"FLASK_ENV": "production", "SECRET_KEY": strong},
        )

    @pytest.mark.parametrize(
        "bad_origin",
        [
            "http://runner.example.com",
            "http://localhost:8766",
            "https://runner.example.com/path",
            "*",
        ],
    )
    def test_invalid_raw_runner_origin_fails_even_when_normalized_empty(self, bad_origin):
        strong = "s" * 32
        with pytest.raises(ValueError):
            Config.validate_for_runtime(
                {
                    "TESTING": False,
                    "DEBUG": False,
                    "SECRET_KEY": strong,
                    "GRANITE_MODEL_ID": Config.ACTIVE_MODELS[0],
                    "SESSION_COOKIE_SECURE": True,
                    # Simulates Config import-time normalization to '' while preserving raw env
                    "RAW_CODE_RUNNER_ORIGIN": bad_origin,
                    "CODE_RUNNER_ORIGIN": "",
                },
                env={"FLASK_ENV": "production", "SECRET_KEY": strong},
            )

    def test_development_allows_localhost_runner_and_rejects_malformed(self):
        Config.validate_for_runtime(
            {
                "TESTING": False,
                "DEBUG": True,
                "SECRET_KEY": "dev",
                "RAW_CODE_RUNNER_ORIGIN": "http://localhost:8766",
                "CODE_RUNNER_ORIGIN": "http://localhost:8766",
            },
            env={"FLASK_ENV": "development"},
        )
        with pytest.raises(ValueError):
            Config.validate_for_runtime(
                {
                    "TESTING": False,
                    "DEBUG": True,
                    "SECRET_KEY": "dev",
                    "RAW_CODE_RUNNER_ORIGIN": "https://bad.example.com/subpath",
                    "CODE_RUNNER_ORIGIN": "",
                },
                env={"FLASK_ENV": "development"},
            )

    def test_production_secret_not_leaked_in_error_message(self):
        weak_secret = "your_secret_12"
        with pytest.raises(ValueError) as exc_info:
            Config.validate_for_runtime(
                {
                    "TESTING": False,
                    "DEBUG": False,
                    "SECRET_KEY": weak_secret,
                    "GRANITE_MODEL_ID": Config.ACTIVE_MODELS[0],
                    "SESSION_COOKIE_SECURE": True,
                },
                env={"FLASK_ENV": "production", "SECRET_KEY": weak_secret},
            )
        assert weak_secret not in str(exc_info.value)

    def test_pdf_limit_cannot_exceed_max_content_length(self):
        with pytest.raises(ValueError, match="PDF_MAX_FILE_SIZE_BYTES"):
            Config.validate_for_runtime(
                {
                    "TESTING": False,
                    "MAX_CONTENT_LENGTH": 2 * 1024 * 1024,
                    "PDF_MAX_FILE_SIZE_BYTES": 5 * 1024 * 1024,
                },
                env={"FLASK_ENV": "development"},
            )

    def test_startup_validation_dev_prod_and_invalid_prod_subprocess(self, tmp_path):
        """Exercises real create_app() startup validation in isolated env snapshots."""
        import subprocess
        import sys
        base_env = {
            **os.environ,
            "WATSONX_API_KEY": "",
            "WATSONX_PROJECT_ID": "",
            "PYTEST_CURRENT_TEST": "",
        }
        code = (
            "import app, config, tempfile, shutil\n"
            "d = tempfile.mkdtemp(prefix='ace9b_')\n"
            "try:\n"
            "    config.Config.UPLOAD_FOLDER = d + '/u'\n"
            "    config.Config.SESSION_FILE_DIR = d + '/s'\n"
            "    a = app.create_app()\n"
            "    print('OK', a.config['IS_PRODUCTION'], a.config['MAX_CONTENT_LENGTH'])\n"
            "finally:\n"
            "    shutil.rmtree(d, ignore_errors=True)\n"
        )

        # 1. Valid development config with explicit localhost runner
        dev_env = {**base_env, "FLASK_ENV": "development", "FLASK_DEBUG": "0", "CODE_RUNNER_ORIGIN": "http://localhost:8766", "TRUST_PROXY_COUNT": "0"}
        r_dev = subprocess.run([sys.executable, "-c", code], env=dev_env, capture_output=True, text=True, timeout=60)
        assert r_dev.returncode == 0, r_dev.stderr
        assert "OK False 8388608" in r_dev.stdout

        # 2. Valid production-like config with HTTPS runner & TRUST_PROXY_COUNT=1
        prod_env = {
            **base_env,
            "FLASK_ENV": "production",
            "FLASK_DEBUG": "0",
            "SECRET_KEY": "p" * 32,
            "SESSION_COOKIE_SECURE": "1",
            "TRUST_PROXY_COUNT": "1",
            "RATELIMIT_STORAGE_URI": "memory://",
            "CODE_RUNNER_ORIGIN": "https://runner.example.com",
        }
        r_prod = subprocess.run([sys.executable, "-c", code], env=prod_env, capture_output=True, text=True, timeout=60)
        assert r_prod.returncode == 0, r_prod.stderr
        assert "OK True 8388608" in r_prod.stdout

        # 3. Invalid production config with non-HTTPS runner MUST fail fast at boot
        bad_prod_env = {**prod_env, "CODE_RUNNER_ORIGIN": "http://insecure.example.com"}
        r_bad = subprocess.run([sys.executable, "-c", code], env=bad_prod_env, capture_output=True, text=True, timeout=60)
        assert r_bad.returncode != 0
        assert "HTTPS" in r_bad.stderr
        assert ("p" * 32) not in r_bad.stderr
