"""
tests/test_phase9cb1_session_lifecycle.py

Phase 9C-B1 regression tests for:
- Explicit owner-derived session deletion (POST /api/session/clear) & CSRF
- Server-side flask_session/ file deletion & stale-cookie replay safety
- Owner-scoped background-job cancellation (pending & running) without slot leaks
- Owner-scoped resume_cache eviction (no global clear)
- Planner-state isolation & standalone planner-only 24-hour expiration
- Fresh-opportunity upload isolation & non-destructive GET /upload
- Periodic symlink-proof flask_session/ sweep (expired, corrupt, unrelated, active)
- Reusable JS helper browser-storage cleanup (4 exact keys, storage failures, HTTP errors)
"""

import io
import json
import os
import re
import shutil
import struct
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from agents.resume.resume_agent import (
    _owner_cache_keys,
    analyze_resume,
    build_resume_cache_key,
    evict_resume_cache_for_owner,
    resume_cache,
)
from services.resume_service import run_dashboard_analysis
from tests.conftest import build_synthetic_pdf
from utils.job_manager import JobManager
from utils.session_manager import (
    OPPORTUNITY_LOCAL_STORAGE_KEYS,
    OPPORTUNITY_SESSION_STORAGE_KEYS,
    SESSION_LIFETIME_SECONDS,
    _SESSION_COUNT_FILE_HASH,
    _session_sweep_lock,
    cleanup_expired_session_files,
)


def _extract_csrf_token(html):
    match = re.search(r'<meta\s+name="csrf-token"\s+content="([^"]+)"', html)
    assert match, "Missing csrf-token meta tag"
    return match.group(1)


def _write_cachelib_session_file(session_dir, filename, expire_ts, payload_bytes):
    path = os.path.join(session_dir, filename)
    with open(path, "wb") as fh:
        fh.write(struct.pack("I", int(expire_ts)))
        fh.write(payload_bytes)
    return path


def _make_padded_pdf(label="Python Flask Developer with SQL, AWS, and Docker experience."):
    raw = build_synthetic_pdf(label)
    if len(raw) < 1024:
        raw = raw + b"\n%" + (b"x" * (1024 - len(raw) - 2))
    return raw


def _upload_pdf(client, label="Candidate Resume"):
    data = {
        "role": "Backend Developer",
        "seniority": "mid_level",
        "job_description": "Build Python Flask REST APIs with PostgreSQL.",
        "resume": (io.BytesIO(_make_padded_pdf(label)), "resume.pdf"),
    }
    return client.post("/api/upload", data=data, content_type="multipart/form-data")


def _list_session_hashes(session_dir):
    return sorted(
        name
        for name in os.listdir(session_dir)
        if re.match(r"^[0-9a-f]{64}$", name) and name != _SESSION_COUNT_FILE_HASH
    )


def test_session_clear_deletes_only_owner_data_and_server_file(app):
    client_a = app.test_client()
    client_b = app.test_client()

    up_a = _upload_pdf(client_a, "User A Resume Python Backend Engineer API")
    up_b = _upload_pdf(client_b, "User B Resume Java Spring Engineer Microservices")
    assert up_a.status_code == 200
    assert up_b.status_code == 200
    fn_a = up_a.get_json()["filename"]
    fn_b = up_b.get_json()["filename"]

    client_a.post("/api/planner/profile", json={"target_track": "backend_engineer", "weak_topics": ["Trees"]})
    client_b.post("/api/planner/profile", json={"target_track": "ai_ml_engineer", "weak_topics": ["Graphs"]})

    with client_a.session_transaction() as sess_a:
        owner_a = sess_a["job_owner_token"]
        sid_a = sess_a.sid
        sess_a["interview_score"] = 85
        sess_a["coding_score"] = 90
        sess_a["overall_readiness"] = 88

    with client_b.session_transaction() as sess_b:
        owner_b = sess_b["job_owner_token"]
        sid_b = sess_b.sid

    with app.app_context():
        iface = app.session_interface
        file_a = iface.cache._get_filename(iface._get_store_id(sid_a))
        file_b = iface.cache._get_filename(iface._get_store_id(sid_b))
        assert os.path.isfile(file_a)
        assert os.path.isfile(file_b)

        # Seed finished job JSON files for both owners
        job_a = JobManager.create_job(filename=fn_a, role="Backend Developer", owner_token=owner_a)
        JobManager.update_job(job_a, "completed", data={"ats_score": 77})
        job_b = JobManager.create_job(filename=fn_b, role="Backend Developer", owner_token=owner_b)
        JobManager.update_job(job_b, "completed", data={"ats_score": 91})

        # Seed owner-scoped resume_cache entries
        key_a = build_resume_cache_key(owner_a, "hash_a", "Backend Developer")
        key_b = build_resume_cache_key(owner_b, "hash_b", "Backend Developer")
        from agents.resume.resume_agent import _hash_owner_for_cache
        resume_cache[key_a] = {"status": "success", "data": {"owner": "a"}}
        resume_cache[key_b] = {"status": "success", "data": {"owner": "b"}}
        _owner_cache_keys[_hash_owner_for_cache(owner_a)] = {key_a}
        _owner_cache_keys[_hash_owner_for_cache(owner_b)] = {key_b}

    # Attempt spoofed client-supplied IDs targeting User B — must be ignored!
    cookie_a_before = client_a.get_cookie(app.config["SESSION_COOKIE_NAME"])
    assert cookie_a_before is not None
    res = client_a.post(
        f"/api/session/clear?owner_token={owner_b}&filename={fn_b}&sid={sid_b}",
        json={"owner_token": owner_b, "filename": fn_b, "sid": sid_b, "job_id": job_b},
    )
    assert res.status_code == 200
    assert "no-store" in (res.headers.get("Cache-Control") or "")
    body = res.get_json()
    assert body["status"] == "success"
    assert body["redirect_url"] == "/upload"
    assert body["cleared_browser_storage_keys"] == {
        "localStorage": list(OPPORTUNITY_LOCAL_STORAGE_KEYS),
        "sessionStorage": list(OPPORTUNITY_SESSION_STORAGE_KEYS),
    }

    resumes_dir = os.path.join(app.config["UPLOAD_FOLDER"], "resumes")
    assert not os.path.exists(os.path.join(resumes_dir, fn_a))
    assert os.path.isfile(os.path.join(resumes_dir, fn_b))

    with app.app_context():
        assert not os.path.exists(file_a)
        assert os.path.isfile(file_b)
        assert JobManager.get_job(job_a) is None
        assert JobManager.get_job(job_b)["status"] == "completed"
        assert key_a not in resume_cache
        assert key_b in resume_cache

    # Replaying User A's old signed cookie cannot restore deleted session data
    replay_client = app.test_client()
    replay_client.set_cookie(
        app.config["SESSION_COOKIE_NAME"],
        cookie_a_before.value,
    )
    replay_state = replay_client.get("/api/planner/state").get_json()["data"]
    assert replay_state["profile"]["target_track"] == "software_engineer"
    assert replay_state["profile"]["user_weak_topics"] == []
    with replay_client.session_transaction() as r_sess:
        assert "interview_score" not in r_sess
        assert "uploaded_filename" not in r_sess
        assert "job_owner_token" not in r_sess

    # User B's session remains completely intact
    b_state = client_b.get("/api/planner/state").get_json()["data"]
    assert b_state["profile"]["target_track"] == "ai_ml_engineer"
    assert b_state["profile"]["user_weak_topics"] == ["Graphs"]

    # Repeated deletion is safe and idempotent
    res2 = client_a.post("/api/session/clear", json={})
    assert res2.status_code == 200
    assert res2.get_json()["status"] == "success"


def test_session_clear_enforces_csrf(app):
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        client = app.test_client()
        denied = client.post("/api/session/clear", json={})
        assert denied.status_code == 400

        page = client.get("/upload")
        token = _extract_csrf_token(page.get_data(as_text=True))
        ok = client.post("/api/session/clear", json={}, headers={"X-CSRFToken": token})
        assert ok.status_code == 200
        assert ok.get_json()["status"] == "success"
    finally:
        app.config["WTF_CSRF_ENABLED"] = False


def test_pending_and_running_jobs_cannot_restore_deleted_session_or_leak_slots(app):
    client_a = app.test_client()
    client_b = app.test_client()

    up_a = _upload_pdf(client_a, "Owner A Long Running Resume PDF Content Here")
    up_b = _upload_pdf(client_b, "Owner B Normal Resume PDF Content Here")
    fn_a = up_a.get_json()["filename"]
    fn_b = up_b.get_json()["filename"]
    path_a = os.path.join(app.config["UPLOAD_FOLDER"], "resumes", fn_a)
    path_b = os.path.join(app.config["UPLOAD_FOLDER"], "resumes", fn_b)

    with client_a.session_transaction() as sess_a:
        owner_a = sess_a["job_owner_token"]
    with client_b.session_transaction() as sess_b:
        owner_b = sess_b["job_owner_token"]

    running_entered = threading.Event()
    allow_finish = threading.Event()
    queued_a_ran = threading.Event()
    b_ran = threading.Event()

    def _blocking_analyze(pdf_path, role, **kwargs):
        if kwargs.get("owner_token") == owner_a:
            running_entered.set()
            allow_finish.wait(timeout=5.0)
            return {
                "status": "success",
                "data": {
                    "target_role": role,
                    "target_seniority": "mid_level",
                    "jd_provided": False,
                    "raw_markdown": '{"candidate_summary":"Should not persist"}',
                    "source_lines": [("L1", "general", "Python Developer")],
                    "jd_lines": [],
                    "extraction_metadata": {"page_count": 1, "extraction_quality": "good", "warnings": []},
                },
            }
        b_ran.set()
        return {
            "status": "error",
            "message": "Simulated stop for owner B",
            "retryable": False,
            "failure_category": "provider_error",
        }

    def _pending_a_worker(*args):
        queued_a_ran.set()

    def _b_worker(target_app, fp, role, jid, fn, tok):
        run_dashboard_analysis(target_app, fp, role, jid, fn, owner_token=tok)

    with patch("services.resume_service.analyze_resume", side_effect=_blocking_analyze), app.app_context():
        # Slot cap = 1 active + 2 queued
        job_a_running = JobManager.submit_with_admission(
            lambda: JobManager.create_job(filename=fn_a, role="Backend Developer", owner_token=owner_a),
            run_dashboard_analysis,
            lambda jid: (app, path_a, "Backend Developer", jid, fn_a, owner_a),
            max_concurrent=1,
            max_queued=2,
        )
        assert running_entered.wait(timeout=3.0)

        job_a_queued = JobManager.submit_with_admission(
            lambda: JobManager.create_job(filename=fn_a, role="Backend Developer", owner_token=owner_a),
            _pending_a_worker,
            lambda jid: (jid,),
            max_concurrent=1,
            max_queued=2,
        )
        job_b_queued = JobManager.submit_with_admission(
            lambda: JobManager.create_job(filename=fn_b, role="Backend Developer", owner_token=owner_b),
            _b_worker,
            lambda jid: (app, path_b, "Backend Developer", jid, fn_b, owner_b),
            max_concurrent=1,
            max_queued=2,
        )

        # Delete Owner A's session while job_a_running is active and job_a_queued is queued
        clear_resp = client_a.post("/api/session/clear", json={})
        assert clear_resp.status_code == 200

        # Immediately: Owner A's queued job must be cancelled and removed from queue; Owner B stays queued
        snap = JobManager.get_capacity_snapshot()
        assert snap["queued"] == 1
        assert snap["queue_depth"] == 1
        assert JobManager.get_job(job_a_running)["status"] == "cancelled"
        assert JobManager.get_job(job_a_queued)["status"] == "cancelled"
        assert JobManager.get_job(job_b_queued)["status"] == "queued"

        # Now let Owner A's running worker finish
        allow_finish.set()
        deadline = time.time() + 5.0
        while time.time() < deadline:
            if b_ran.is_set() and JobManager.get_capacity_snapshot()["active"] == 0:
                break
            time.sleep(0.05)

        # Running job must NOT overwrite cancelled status or write data, queued A never ran, B did run
        assert not queued_a_ran.is_set()
        assert b_ran.is_set()
        final_a_run = JobManager.get_job(job_a_running)
        assert final_a_run["status"] == "cancelled"
        assert final_a_run.get("data") is None
        assert not os.path.exists(path_a)
        assert JobManager.get_job(job_b_queued)["status"] == "failed"  # simulated stop ran cleanly
        # Refusing late update_job on cancelled job
        JobManager.update_job(job_a_running, "completed", data={"ats_score": 99})
        assert JobManager.get_job(job_a_running)["status"] == "cancelled"
        assert JobManager.get_capacity_snapshot() == {"active": 0, "queued": 0, "queue_depth": 0}


def test_revoked_owner_cannot_populate_resume_cache(app):
    owner_revoked = "revoked-owner-token-12345"
    owner_active = "active-owner-token-67890"
    pdf_path = os.path.join(app.config["UPLOAD_FOLDER"], "synthetic.pdf")
    with open(pdf_path, "wb") as fh:
        fh.write(_make_padded_pdf("Python developer with five years of Flask and SQL experience"))

    JobManager.revoke_owner(owner_revoked)
    with patch("agents.resume.resume_agent.generate_ai_response", return_value=('{"ok": true}', None)):
        analyze_resume(pdf_path, "Backend Developer", owner_token=owner_revoked)
        analyze_resume(pdf_path, "Backend Developer", owner_token=owner_active)

    with open(pdf_path, "rb") as fh:
        import hashlib
        fhash = hashlib.sha256(fh.read()).hexdigest()

    key_revoked = build_resume_cache_key(owner_revoked, fhash, "Backend Developer")
    key_active = build_resume_cache_key(owner_active, fhash, "Backend Developer")
    assert key_revoked not in resume_cache
    assert key_active in resume_cache
    assert evict_resume_cache_for_owner(owner_active) == 1
    assert key_active not in resume_cache


def test_fresh_opportunity_upload_and_non_destructive_visit(app):
    client = app.test_client()
    first = _upload_pdf(client, "First Opportunity Resume Python Developer")
    assert first.status_code == 200
    first_fn = first.get_json()["filename"]

    p_res = client.post("/api/planner/profile", json={
        "target_track": "backend_engineer",
        "weak_topics": ["Dynamic Programming"],
    })
    assert p_res.status_code == 200
    prog_res = client.post("/api/planner/progress", json={
        "item_id": "dsa_arrays_strings",
        "status": "self_reported_complete",
        "note": "First opp note",
    })
    assert prog_res.status_code == 200
    with client.session_transaction() as sess:
        sess["interview_score"] = 72
        sess["coding_score"] = 84
        sess["overall_readiness"] = 80
        sess["roadmap_status"] = "completed"
        sess["roadmap_data"] = {"phase": 1}

    # Merely visiting GET /upload MUST NOT clear active session
    visit = client.get("/upload")
    assert visit.status_code == 200
    visit_html = visit.get_data(as_text=True)
    assert 'id="active-session-notice"' in visit_html
    assert 'data-action="start-fresh-opportunity"' in visit_html
    p_after_visit = client.get("/api/planner/state").get_json()["data"]
    assert p_after_visit["profile"]["target_track"] == "backend_engineer"
    assert p_after_visit["progress_summary"]["dsa_self_reported_complete"] == 1

    # Invalid upload MUST NOT clear active session
    bad_up = client.post(
        "/api/upload",
        data={"role": "Backend Developer", "resume": (io.BytesIO(b"not a pdf"), "bad.txt")},
        content_type="multipart/form-data",
    )
    assert bad_up.status_code == 400
    assert client.get("/api/planner/state").get_json()["data"]["profile"]["target_track"] == "backend_engineer"

    # Valid new upload starts a fresh opportunity and clears previous state + planner_state
    second = client.post(
        "/api/upload",
        data={
            "role": "Frontend Developer",
            "seniority": "junior",
            "resume": (io.BytesIO(_make_padded_pdf("Second Opportunity React TypeScript Resume")), "second.pdf"),
        },
        content_type="multipart/form-data",
    )
    assert second.status_code == 200
    s_json = second.get_json()
    assert s_json["cleared_browser_storage_keys"] == {
        "localStorage": list(OPPORTUNITY_LOCAL_STORAGE_KEYS),
        "sessionStorage": list(OPPORTUNITY_SESSION_STORAGE_KEYS),
    }

    assert not os.path.exists(os.path.join(app.config["UPLOAD_FOLDER"], "resumes", first_fn))
    p_after_new = client.get("/api/planner/state").get_json()["data"]
    assert p_after_new["profile"]["target_track"] == "software_engineer"
    assert p_after_new["profile"]["user_weak_topics"] == []
    assert p_after_new["progress_summary"]["dsa_self_reported_complete"] == 0
    with client.session_transaction() as sess:
        assert "interview_score" not in sess
        assert "coding_score" not in sess
        assert "overall_readiness" not in sess
        assert "roadmap_data" not in sess
        assert "uploaded_jd" not in sess
        assert sess["uploaded_role"] == "Frontend Developer"
        assert "session_started_at" in sess


def test_planner_only_session_has_timestamp_and_expires(app):
    client = app.test_client()
    r = client.post("/api/planner/profile", json={"target_track": "ai_ml_engineer", "weak_topics": ["DP"]})
    assert r.status_code == 200

    with client.session_transaction() as sess:
        assert "session_started_at" in sess
        assert "created_at" in sess["planner_state"]
        # Simulate legacy planner-only session having only planner_state.created_at >24h old
        old_iso = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
        sess["planner_state"]["created_at"] = old_iso
        sess.pop("session_started_at", None)
        sess.pop("pipeline_start_time", None)

    after_exp = client.get("/api/planner/state").get_json()["data"]
    assert after_exp["profile"]["target_track"] == "software_engineer"
    assert after_exp["profile"]["user_weak_topics"] == []


def test_session_directory_sweep_safety_and_correctness(app, tmp_path):
    session_dir = app.config["SESSION_FILE_DIR"]
    serializer = app.session_interface.cache.serializer
    now = int(time.time())

    # 1. Active valid session -> MUST BE PRESERVED
    active_hash = "1" * 64
    _write_cachelib_session_file(
        session_dir,
        active_hash,
        now + 3600,
        serializer.dumps({"session_started_at": now - 60, "target_role": "Backend Developer"}),
    )

    # 2. Fresh missing-timestamp session -> MUST BE PRESERVED
    missing_fresh_hash = "2" * 64
    _write_cachelib_session_file(
        session_dir,
        missing_fresh_hash,
        now + 3600,
        serializer.dumps({"csrf_token": "tok"}),
    )

    # 3. Expired by CacheLib header -> DELETED
    hdr_exp_hash = "3" * 64
    _write_cachelib_session_file(
        session_dir,
        hdr_exp_hash,
        now - 10,
        serializer.dumps({"session_started_at": now - 10}),
    )

    # 4. Future header but expired session_started_at (resume) -> DELETED
    app_exp_hash = "4" * 64
    _write_cachelib_session_file(
        session_dir,
        app_exp_hash,
        now + 3600,
        serializer.dumps({"session_started_at": now - (SESSION_LIFETIME_SECONDS + 100)}),
    )

    # 5. Future header but expired planner_state.created_at -> DELETED
    planner_exp_hash = "5" * 64
    old_iso = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    _write_cachelib_session_file(
        session_dir,
        planner_exp_hash,
        now + 3600,
        serializer.dumps({"planner_state": {"created_at": old_iso}}),
    )

    # 6. Missing timestamp with old mtime (>24h) -> DELETED
    missing_old_hash = "6" * 64
    missing_old_path = _write_cachelib_session_file(
        session_dir,
        missing_old_hash,
        now + 3600,
        serializer.dumps({"csrf_token": "old"}),
    )
    old_ts = now - (SESSION_LIFETIME_SECONDS + 120)
    os.utime(missing_old_path, (old_ts, old_ts))

    # 7. Corrupted header & corrupted payload -> DELETED
    corrupt_short = "7" * 64
    with open(os.path.join(session_dir, corrupt_short), "wb") as fh:
        fh.write(b"ab")
    corrupt_bad = "8" * 64
    _write_cachelib_session_file(session_dir, corrupt_bad, now + 3600, b"NOT_A_PICKLE_BLOB")

    # 8. Orphaned .__wz_cache temp file (>15 min) -> DELETED
    stale_tmp = os.path.join(session_dir, "orphan.__wz_cache")
    with open(stale_tmp, "wb") as fh:
        fh.write(b"tmp")
    os.utime(stale_tmp, (now - 1800, now - 1800))

    # 9. Unrelated file -> MUST BE PRESERVED
    unrelated = os.path.join(session_dir, "notes.txt")
    with open(unrelated, "w", encoding="utf-8") as fh:
        fh.write("keep me")

    # 10. Symlink pointing outside session_dir -> MUST BE SKIPPED (target untouched)
    outside_target = tmp_path / "outside_secret.txt"
    outside_target.write_text("do not delete", encoding="utf-8")
    symlink_hash = "9" * 64
    symlink_path = os.path.join(session_dir, symlink_hash)
    symlink_created = False
    try:
        os.symlink(str(outside_target), symlink_path)
        symlink_created = True
    except (OSError, NotImplementedError):
        pass

    # 11. Management count file -> MUST BE PRESERVED
    mgmt_path = os.path.join(session_dir, _SESSION_COUNT_FILE_HASH)
    if not os.path.exists(mgmt_path):
        _write_cachelib_session_file(session_dir, _SESSION_COUNT_FILE_HASH, 0, serializer.dumps(1))

    # Non-blocking when lock is already held
    assert _session_sweep_lock.acquire(blocking=False)
    try:
        busy = cleanup_expired_session_files(app)
        assert busy["skipped_busy"] is True
    finally:
        _session_sweep_lock.release()

    res1 = cleanup_expired_session_files(app)
    assert res1["removed"] == 6
    assert res1["removed_tmp"] == 1
    assert res1["skipped_unrelated"] >= 1
    if symlink_created:
        assert res1["skipped_symlinks"] == 1
        assert os.path.islink(symlink_path)
        assert outside_target.read_text(encoding="utf-8") == "do not delete"

    assert os.path.isfile(os.path.join(session_dir, active_hash))
    assert os.path.isfile(os.path.join(session_dir, missing_fresh_hash))
    assert os.path.isfile(mgmt_path)
    assert os.path.isfile(unrelated)
    for gone in (hdr_exp_hash, app_exp_hash, planner_exp_hash, missing_old_hash, corrupt_short, corrupt_bad):
        assert not os.path.exists(os.path.join(session_dir, gone))
    assert not os.path.exists(stale_tmp)

    # Repeated sweep is idempotent
    res2 = cleanup_expired_session_files(app)
    assert res2["removed"] == 0
    assert res2["removed_tmp"] == 0


def test_session_lifecycle_js_helper_behavior():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not available")

    js_path = os.path.join(
        os.path.dirname(os.path.dirname(__file__)),
        "static",
        "js",
        "session_lifecycle.js",
    )
    script = f"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const src = fs.readFileSync({json.dumps(js_path)}, 'utf8');

function makeStorage(seed = {{}}) {{
  const map = new Map(Object.entries(seed));
  return {{
    map,
    clearCalled: false,
    clear() {{ this.clearCalled = true; map.clear(); }},
    removeItem(k) {{ map.delete(k); }},
    getItem(k) {{ return map.has(k) ? map.get(k) : null; }},
  }};
}}

async function run() {{
  // Case 1: Only the 4 exact keys cleared; unrelated keys preserved; .clear() never called
  const ls = makeStorage({{
    ace_practice_drafts_v1: 'd',
    ace_practice_tests_v1: 't',
    ace_practice_history_v1: 'h',
    unrelated_theme: 'dark',
  }});
  const ss = makeStorage({{
    ace_local_practice_last_run_v1: 'r',
    unrelated_tab: 'keep',
  }});
  let navigatedTo = null;
  const ctx = {{
    localStorage: ls,
    sessionStorage: ss,
    location: {{ assign(u) {{ navigatedTo = u; }} }},
    confirm: () => true,
    showToast: () => {{}},
    document: {{
      querySelector: () => ({{ getAttribute: () => 'csrf-123' }}),
      querySelectorAll: () => [],
      addEventListener: () => {{}},
    }},
  }};
  ctx.window = ctx;
  vm.runInNewContext(src, ctx);
  const okRes = await ctx.AceSessionLifecycle.startFreshOpportunity({{
    fetchFn: async () => ({{
      ok: true,
      status: 200,
      json: async () => ({{
        status: 'success',
        redirect_url: '/upload',
        cleared_browser_storage_keys: {{
          localStorage: ['ace_practice_drafts_v1', 'ace_practice_tests_v1', 'ace_practice_history_v1', 'evil_key'],
          sessionStorage: ['ace_local_practice_last_run_v1', 'other_evil'],
        }},
      }}),
    }}),
  }});
  assert.strictEqual(okRes.ok, true);
  assert.strictEqual(navigatedTo, '/upload');
  assert.strictEqual(ls.clearCalled, false);
  assert.strictEqual(ss.clearCalled, false);
  assert.strictEqual(ls.map.has('ace_practice_drafts_v1'), false);
  assert.strictEqual(ls.map.has('ace_practice_tests_v1'), false);
  assert.strictEqual(ls.map.has('ace_practice_history_v1'), false);
  assert.strictEqual(ls.map.get('unrelated_theme'), 'dark');
  assert.strictEqual(ss.map.has('ace_local_practice_last_run_v1'), false);
  assert.strictEqual(ss.map.get('unrelated_tab'), 'keep');

  // Case 2: Server failure MUST NOT clear browser keys or claim success
  const lsFail = makeStorage({{ ace_practice_drafts_v1: 'keep-on-error' }});
  const ssFail = makeStorage({{ ace_local_practice_last_run_v1: 'keep-on-error' }});
  const ctxFail = {{
    localStorage: lsFail,
    sessionStorage: ssFail,
    location: {{ assign() {{ throw new Error('must not navigate'); }} }},
    showToast: () => {{}},
    document: {{ querySelector: () => ({{ getAttribute: () => 't' }}), querySelectorAll: () => [], addEventListener: () => {{}} }},
  }};
  ctxFail.window = ctxFail;
  vm.runInNewContext(src, ctxFail);
  const failRes = await ctxFail.AceSessionLifecycle.startFreshOpportunity({{
    skipConfirm: true,
    fetchFn: async () => ({{
      ok: false,
      status: 500,
      json: async () => ({{ status: 'error', message: 'Boom' }}),
    }}),
  }});
  assert.strictEqual(failRes.ok, false);
  assert.strictEqual(lsFail.map.get('ace_practice_drafts_v1'), 'keep-on-error');
  assert.strictEqual(ssFail.map.get('ace_local_practice_last_run_v1'), 'keep-on-error');

  // Case 3: Blocked/unavailable storage does not crash (idempotent)
  // Define throwing getters inside the VM realm so Node's context proxy invokes them.
  const ctxBlocked = {{
    document: {{ querySelectorAll: () => [], addEventListener: () => {{}} }},
  }};
  ctxBlocked.window = ctxBlocked;
  vm.runInNewContext(`
    Object.defineProperty(globalThis, 'localStorage', {{
      get() {{ throw new Error('SecurityError'); }},
      configurable: true,
    }});
    Object.defineProperty(globalThis, 'sessionStorage', {{
      get() {{ throw new Error('SecurityError'); }},
      configurable: true,
    }});
  ` + src, ctxBlocked);
  const blockedRes = ctxBlocked.AceSessionLifecycle.clearOpportunityBrowserStorage();
  assert.strictEqual(blockedRes.ok, false);
  assert.ok(blockedRes.errors.includes('localStorage_unavailable'));
  assert.ok(blockedRes.errors.includes('sessionStorage_unavailable'));
  console.log('JS_LIFECYCLE_OK');
}}

run().catch((e) => {{ console.error(e); process.exit(1); }});
"""
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=15)
    assert proc.returncode == 0, f"Node test failed: {proc.stderr}\n{proc.stdout}"
    assert "JS_LIFECYCLE_OK" in proc.stdout
