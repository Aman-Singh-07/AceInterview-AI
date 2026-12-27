"""
Regression tests for Phase 9F-C:
  A. Trusted proxy spoofing resistance, rate limiting, bounded temp cleanup & session expiry (F-01 / F-02)
  B. HTTPX client explicit timeouts, config-fingerprint invalidation, closed-client recovery,
     clean close lifecycle, and bounded backoff jitter (F-06)
  C. Bounded PDF validation concurrency (503 on saturation), symlink-safe bounded scans,
     synthetic boundary/malformed/cleanup checks (F-09)
  D. Browser worker network/nested-worker/BroadcastChannel blocking & unload cleanup (F-14)
  E. JobManager bounded scans, idempotent cancellation, no resurrection after revocation,
     and coding.js INIT_RUNTIME/BUSY contention contract (F-18)
"""

import io
import json
import os
from pathlib import Path
import threading
import time
from unittest.mock import MagicMock, patch

import httpx
import pytest

from agents.clients import granite_client
import config as cfg_mod
from utils import file_validator
from utils.job_manager import JobManager
from utils.session_manager import cleanup_expired_session_files

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_isolated_app(tmp_path, monkeypatch, **overrides):
    sess_dir = tmp_path / "sessions"
    up_dir = tmp_path / "uploads"
    sess_dir.mkdir(exist_ok=True)
    up_dir.mkdir(exist_ok=True)
    monkeypatch.setenv("FLASK_ENV", "development")
    monkeypatch.setenv("FLASK_DEBUG", "0")
    monkeypatch.setattr(cfg_mod.Config, "SESSION_FILE_DIR", str(sess_dir))
    monkeypatch.setattr(cfg_mod.Config, "UPLOAD_FOLDER", str(up_dir))
    monkeypatch.setattr(cfg_mod.Config, "TESTING", True, raising=False)
    for k, v in overrides.items():
        monkeypatch.setattr(cfg_mod.Config, k, v, raising=False)
    from app import create_app
    app = create_app()
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    return app


# ---------------------------------------------------------------------------
# Workstream A — Trusted Proxy, Rate Limiting & Temporary Session Lifecycle
# ---------------------------------------------------------------------------

class TestProxyAndSessionReliability:
    def test_spoofed_xff_ignored_when_trust_proxy_count_zero(self, tmp_path, monkeypatch):
        app = _make_isolated_app(tmp_path, monkeypatch, TRUST_PROXY_COUNT=0, RATELIMIT_STORAGE_URI="memory://")
        client = app.test_client()

        statuses = []
        for i in range(6):
            res = client.post(
                "/api/upload",
                headers={"X-Forwarded-For": f"198.51.100.{i + 1}"},
                environ_base={"REMOTE_ADDR": "192.0.2.50"},
            )
            statuses.append(res.status_code)
        # 5 per minute on /api/upload -> 6th request MUST be 429 despite spoofed XFF
        assert statuses[-1] == 429

    def test_proxy_count_one_uses_rightmost_hop_not_attacker_prefix(self, tmp_path, monkeypatch):
        app = _make_isolated_app(tmp_path, monkeypatch, TRUST_PROXY_COUNT=1, RATELIMIT_STORAGE_URI="memory://")
        client = app.test_client()

        statuses = []
        for i in range(6):
            res = client.post(
                "/api/upload",
                headers={"X-Forwarded-For": f"198.51.100.{i + 1}, 203.0.113.99"},
                environ_base={"REMOTE_ADDR": "10.0.0.1"},
            )
            statuses.append(res.status_code)
        # Rightmost trusted hop (203.0.113.99) is constant -> 6th request MUST hit 429
        assert statuses[-1] == 429

        # Different real client IP through same proxy still gets its own bucket
        other = client.post(
            "/api/upload",
            headers={"X-Forwarded-For": "203.0.113.200"},
            environ_base={"REMOTE_ADDR": "10.0.0.1"},
        )
        assert other.status_code == 400

    def test_cleanup_abandoned_resumes_bounded_and_preserves_active_and_symlinks(self, tmp_path):
        up_dir = tmp_path / "uploads"
        resumes = up_dir / "resumes"
        jobs = up_dir / "jobs"
        resumes.mkdir(parents=True)
        jobs.mkdir(parents=True)

        old_ts = time.time() - 3600
        active_fn = "resume_" + "a" * 32 + ".pdf"
        stale_fn = "resume_" + "b" * 32 + ".pdf"
        extra_stale = "resume_" + "c" * 32 + ".pdf"
        unrelated = "notes.txt"

        for fn in (active_fn, stale_fn, extra_stale, unrelated):
            p = resumes / fn
            p.write_bytes(b"%PDF-1.4\n")
            os.utime(p, (old_ts, old_ts))

        job_id = "11111111-1111-4111-8111-111111111111"
        (jobs / f"{job_id}.json").write_text(
            json.dumps({"status": "running", "created_at": time.time(), "filename": active_fn}),
            encoding="utf-8",
        )

        # Bound max_entries=2 verifies scan stops without monopolizing threads
        removed_bounded = file_validator.cleanup_abandoned_resumes(str(up_dir), max_age_seconds=900, max_entries=2)
        assert removed_bounded <= 2
        assert (resumes / active_fn).exists()
        assert (resumes / unrelated).exists()

        # Full sweep removes all remaining stale PDFs while preserving active & unrelated
        file_validator.cleanup_abandoned_resumes(str(up_dir), max_age_seconds=900, max_entries=50)
        assert (resumes / active_fn).exists()
        assert not (resumes / stale_fn).exists()
        assert not (resumes / extra_stale).exists()
        assert (resumes / unrelated).exists()

    def test_cleanup_expired_session_files_preserves_active_and_ignores_unrelated(self, tmp_path):
        import struct
        sess_dir = tmp_path / "sessions"
        sess_dir.mkdir()
        keep_unrelated = sess_dir / "keep.txt"
        keep_unrelated.write_text("hi", encoding="utf-8")

        class _FakeSerializer:
            def load(self, fh):
                return json.loads(fh.read().decode("utf-8"))

        class _FakeCache:
            serializer = _FakeSerializer()
            _fs_count_file = "__wz_count"
            _file_count = 2
            def _get_filename(self, key): return "0" * 64
            def _update_count(self, value=None): pass

        class _FakeIface:
            cache = _FakeCache()

        class _FakeApp:
            config = {"SESSION_FILE_DIR": str(sess_dir)}
            session_interface = _FakeIface()

        from datetime import datetime, timezone
        now = time.time()
        expired_file = sess_dir / ("1" * 64)
        active_file = sess_dir / ("2" * 64)
        expired_iso = datetime.fromtimestamp(now - 90000, tz=timezone.utc).isoformat()
        # Header uint32 = 0 (no cachelib ttl expiry yet) -> app lifecycle ISO timestamp decides
        expired_file.write_bytes(struct.pack("I", 0) + json.dumps({"planner_state": {"created_at": expired_iso}}).encode())
        active_file.write_bytes(struct.pack("I", 0) + json.dumps({"session_started_at": now - 60}).encode())

        res = cleanup_expired_session_files(_FakeApp(), max_age_seconds=86400)
        assert res["removed"] == 1
        assert not expired_file.exists()
        assert active_file.exists()
        assert keep_unrelated.exists()


# ---------------------------------------------------------------------------
# Workstream B — HTTPX Client Lifecycle, Timeouts, Rotation & Jitter
# ---------------------------------------------------------------------------

class TestHttpxClientLifecycle:
    def _make_fake_model(self):
        m = MagicMock()
        hx = MagicMock()
        hx.is_closed = False
        hx.timeout = None
        m._client = MagicMock(httpx_client=hx)
        return m, hx

    def test_explicit_httpx_timeouts_and_close_lifecycle(self, monkeypatch):
        granite_client.reset_watsonx_model()
        monkeypatch.setenv("WATSONX_API_KEY", "key_one")
        monkeypatch.setenv("WATSONX_PROJECT_ID", "proj_one")
        fake_model, fake_hx = self._make_fake_model()

        with patch("agents.clients.granite_client.ModelInference", return_value=fake_model), \
             patch("agents.clients.granite_client.Credentials", return_value=MagicMock()):
            m = granite_client.get_watsonx_model()
            assert m is fake_model
            assert isinstance(fake_hx.timeout, httpx.Timeout)
            assert fake_hx.timeout.connect == 10.0
            assert fake_hx.timeout.read == float(granite_client.DEFAULT_REQUEST_TIMEOUT)
            assert fake_hx.timeout.write == float(granite_client.DEFAULT_REQUEST_TIMEOUT)
            assert fake_hx.timeout.pool == 10.0

            granite_client.close_watsonx_model()
            fake_hx.close.assert_called_once()

    def test_config_change_and_closed_client_reinitialize_safely(self, monkeypatch):
        granite_client.reset_watsonx_model()
        monkeypatch.setenv("WATSONX_API_KEY", "key_alpha")
        monkeypatch.setenv("WATSONX_PROJECT_ID", "proj_alpha")

        m1, hx1 = self._make_fake_model()
        m2, hx2 = self._make_fake_model()
        m3, hx3 = self._make_fake_model()

        with patch("agents.clients.granite_client.ModelInference", side_effect=[m1, m2, m3]), \
             patch("agents.clients.granite_client.Credentials", return_value=MagicMock()):
            assert granite_client.get_watsonx_model() is m1
            # Same config -> cached singleton reused
            assert granite_client.get_watsonx_model() is m1

            # Rotating API key -> old client closed, new singleton created
            monkeypatch.setenv("WATSONX_API_KEY", "key_beta")
            assert granite_client.get_watsonx_model() is m2
            hx1.close.assert_called_once()

            # Closed underlying HTTPX client -> transparently re-initialized
            hx2.is_closed = True
            assert granite_client.get_watsonx_model() is m3

        granite_client.reset_watsonx_model()

    def test_backoff_uses_bounded_jitter_and_recovers_after_transient_error(self):
        fake_model = MagicMock()
        good_resp = {"choices": [{"message": {"content": "Recovered response"}}]}
        with patch("agents.clients.granite_client.get_watsonx_model", return_value=fake_model), \
             patch(
                 "agents.clients.granite_client._invoke_chat_with_timeout",
                 side_effect=[httpx.ConnectError("transient"), good_resp],
             ) as mock_inv, \
             patch("agents.clients.granite_client.random.uniform", return_value=0.25), \
             patch("agents.clients.granite_client.time.sleep") as mock_sleep:
            text, err = granite_client.generate_ai_response("sys", "usr")
            assert err is None
            assert text == "Recovered response"
            assert mock_inv.call_count == 2
            mock_sleep.assert_called_once()
            slept = mock_sleep.call_args[0][0]
            assert 1.5 <= slept <= 1.85

    def test_httpx_pool_and_read_timeout_error_classification(self):
        for exc in (httpx.PoolTimeout("pool full"), httpx.ReadTimeout("slow read")):
            classified = granite_client._classify_ibm_error(exc)
            assert classified.category == "timeout"
            assert classified.retryable is True


# ---------------------------------------------------------------------------
# Workstream C — PDF Concurrency Bounds, Symlink Safety & Cleanup
# ---------------------------------------------------------------------------

class TestPdfResourceHardening:
    def test_upload_returns_503_when_pdf_validation_slots_saturated(self, client, synthetic_pdf_bytes, monkeypatch):
        monkeypatch.setattr(file_validator, "PDF_VALIDATION_WAIT_SECONDS", 0.05)
        acquired = 0
        try:
            for _ in range(file_validator.MAX_CONCURRENT_PDF_VALIDATIONS):
                assert file_validator._pdf_validation_slots.acquire(blocking=False)
                acquired += 1
            res = client.post(
                "/api/upload",
                data={"role": "Backend Engineer", "resume": (io.BytesIO(synthetic_pdf_bytes), "r.pdf")},
                content_type="multipart/form-data",
            )
            assert res.status_code == 503
            assert "busy" in res.get_json()["message"].lower()
        finally:
            for _ in range(acquired):
                file_validator._pdf_validation_slots.release()

    def test_oversized_and_corrupt_pdfs_rejected_with_no_temp_files(self, app, client, monkeypatch):
        resumes_dir = Path(app.config["UPLOAD_FOLDER"]) / "resumes"
        before = set(resumes_dir.iterdir()) if resumes_dir.exists() else set()

        # Corrupt bytes claiming .pdf extension and PDF MIME type
        bad = client.post(
            "/api/upload",
            data={"role": "Backend Engineer", "resume": (io.BytesIO(b"not a pdf"), "fake.pdf", "application/pdf")},
            content_type="multipart/form-data",
        )
        assert bad.status_code == 400

        # Slightly above configured PDF_MAX_FILE_SIZE_BYTES
        cap = app.config["PDF_MAX_FILE_SIZE_BYTES"]
        over = client.post(
            "/api/upload",
            data={"role": "Backend Engineer", "resume": (io.BytesIO(b"%PDF-" + b"0" * cap), "big.pdf")},
            content_type="multipart/form-data",
        )
        assert over.status_code == 400

        after = set(resumes_dir.iterdir()) if resumes_dir.exists() else set()
        assert after == before

    def test_active_job_scan_respects_symlink_and_max_entries_guards(self, tmp_path):
        up_dir = tmp_path / "uploads"
        jobs_dir = up_dir / "jobs"
        jobs_dir.mkdir(parents=True)
        outside = tmp_path / "outside.json"
        outside.write_text(json.dumps({"status": "running", "created_at": time.time(), "filename": "resume_" + "d" * 32 + ".pdf"}), encoding="utf-8")
        try:
            (jobs_dir / "22222222-2222-4222-8222-222222222222.json").symlink_to(outside)
        except OSError:
            pytest.skip("symlinks unsupported on this filesystem")
        assert file_validator._get_active_job_filenames(str(up_dir)) == set()


# ---------------------------------------------------------------------------
# Workstream D — Browser Worker Isolation & Unload Cleanup
# ---------------------------------------------------------------------------

class TestBrowserWorkerHardening:
    @pytest.mark.parametrize(
        "worker_rel",
        [
            "browser_runner/workers/js-worker.js",
            "browser_runner/workers/py-worker.js",
            "browser_runner/workers/cpp-worker.js",
            "browser_runner/workers/teavm-exec-worker.js",
        ],
    )
    def test_all_execution_workers_block_network_nested_workers_and_broadcast_channel(self, worker_rel):
        text = (REPO_ROOT / worker_rel).read_text(encoding="utf-8")
        for api in ("fetch", "XMLHttpRequest", "WebSocket", "EventSource", "importScripts", "Worker", "SharedWorker", "BroadcastChannel"):
            assert f"'{api}'" in text, f"{worker_rel} missing block for {api}"

    def test_runner_cleans_up_workers_on_pagehide_and_beforeunload(self):
        text = (REPO_ROOT / "browser_runner" / "runner.js").read_text(encoding="utf-8")
        assert "addEventListener('pagehide', cleanupWorkersOnUnload)" in text
        assert "addEventListener('beforeunload', cleanupWorkersOnUnload)" in text


# ---------------------------------------------------------------------------
# Workstream E — Job Lifecycle, Cancellation & INIT_RUNTIME Contention UX
# ---------------------------------------------------------------------------

class TestJobAndRuntimeLifecycle:
    def test_repeated_cancel_is_idempotent_and_blocks_resurrection(self, app):
        with app.app_context():
            owner = "owner_token_phase9fc_1"
            fn = "resume_" + "e" * 32 + ".pdf"
            resumes = Path(app.config["UPLOAD_FOLDER"]) / "resumes"
            resumes.mkdir(parents=True, exist_ok=True)
            pdf_path = resumes / fn
            pdf_path.write_bytes(b"%PDF-1.4\n")

            job_id = JobManager.create_job(owner_token=owner, filename=fn, role="Backend Engineer")
            JobManager.update_job(job_id, "running")

            s1 = JobManager.cancel_jobs_for_owner(owner)
            assert s1["revoked"] is True
            assert job_id in s1["cancelled_ids"]
            assert not pdf_path.exists()

            # Late worker completion MUST NOT overwrite cancelled job or publish data
            JobManager.update_job(job_id, "completed", data={"ats_score": 99})
            job = JobManager.get_job(job_id)
            assert job["status"] == "cancelled"
            assert job.get("data") is None

            # Repeated cancel removes the already-cancelled job record cleanly and stays idempotent
            s2 = JobManager.cancel_jobs_for_owner(owner)
            assert s2["revoked"] is True
            assert s2["cancelled_ids"] == []
            assert s2["deleted_job_files"] == 1
            JobManager.update_job(job_id, "completed", data={"ats_score": 100})
            assert JobManager.get_job(job_id) is None

    def test_cleanup_stale_jobs_honors_max_entries_limit(self, app):
        with app.app_context():
            jobs_dir = Path(JobManager._get_jobs_dir())
            old_ts = time.time() - 3600
            for i in range(5):
                p = jobs_dir / f"33333333-3333-4333-8333-33333333330{i}.json"
                p.write_text("{}", encoding="utf-8")
                os.utime(p, (old_ts, old_ts))

            JobManager.cleanup_stale_jobs(max_age_seconds=900, max_entries=2)
            remaining = [p for p in jobs_dir.glob("33333333-3333-4333-8333-33333333330*.json")]
            assert len(remaining) >= 3

    def test_coding_js_handles_init_runtime_contention_and_pagehide(self):
        text = (REPO_ROOT / "static" / "js" / "coding.js").read_text(encoding="utf-8")
        assert "waitingForActiveInit" in text
        assert "Waiting for self-hosted" in text
        assert 'msg.errorCode === "BUSY"' in text
        assert "Runtime busy" in text
        assert 'addEventListener("pagehide", handlePageExit)' in text
        assert 'addEventListener("beforeunload", handlePageExit)' in text
